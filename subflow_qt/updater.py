"""Opt-in installer download. Never launches an installer or restarts SubFlow."""
import ctypes
import shutil
import time
from pathlib import Path
import tempfile

from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets

from subflow_update import (CHECK_ENABLED_SETTING, FEED_LIMIT, FEED_URL, INSTALL_MUTEX,
                            STAGING_MARKER, InstallerVerifier, UpdateError,
                            asset_redirect_allowed, check_due, check_enabled,
                            installed_staging_dirs, record_check, parse_release)
from .strings import tr


def hold_install_mutex():
    """Inno waits for this process to exit; Windows releases the handle on exit."""
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateMutexW
    create.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    create.restype = ctypes.c_void_p
    if not create(None, False, INSTALL_MUTEX):
        raise ctypes.WinError(ctypes.get_last_error())


def mark_internet_download(path):
    # Retain Windows' security prompts for a file downloaded by an app rather
    # than a browser. If the volume can't store this mark, do not offer the EXE.
    Path(str(path) + ":Zone.Identifier").write_bytes(b"[ZoneTransfer]\r\nZoneId=3\r\n")


class UpdateNotice(QtCore.QObject):
    def __init__(self, window, installed, download_dir, log, settings=None,
                 save_settings=None):
        super().__init__(window)
        self.window, self.installed, self.download_dir, self.log = window, installed, download_dir, log
        # The switch and the last-check stamp live in the app settings, so they
        # survive a restart. Both are optional so a test can pass a plain dict.
        if settings is None:
            settings = getattr(getattr(window, "prefs", None), "settings", None) or {}
        if save_settings is None:
            save_settings = getattr(getattr(window, "engine", None), "save_settings", None)
        self.settings, self.save_settings = settings, save_settings
        self.network = QtNetwork.QNetworkAccessManager(self)
        self.reply = self.update = self.target = self.staged = self.output = None
        self.verifier = None
        self.mode = "check"
        self.redirects = 0
        self.feed = bytearray()
        self.file_ready = False
        # A manual check is the person asking, not the daily schedule: it runs
        # even when today's stamp is already there, and it says what it found.
        self.manual = False
        self.checked_note = ""
        self.notice = QtWidgets.QLabel()
        self.button = QtWidgets.QPushButton()
        self.button.clicked.connect(self._clicked)
        window.statusBar().addWidget(self.notice, 1)
        window.statusBar().addPermanentWidget(self.button)
        window.statusBar().hide()
        # صفحة الإعدادات القديمة كانت بتقول له لما اللغة تتغيّر. الشاشة
        # الواحدة مافيهاش الصفحة دي، فبتقولها من النافذة نفسها.
        prefs = getattr(window, "prefs", None)
        if prefs is not None:
            prefs.languageChanged.connect(self._render)
        else:
            changed = getattr(window, "languageChanged", None)
            if changed is not None:
                changed.connect(lambda _code: self._render())
        QtWidgets.QApplication.instance().aboutToQuit.connect(self.stop)
        window.installEventFilter(self)
        # الفلتر بيفضل مركّب في Qt بعد ما وبرة بايثون بتتقفل. لما الحدث ييجي،
        # shiboken بيعمل وبرة جديدة من غير __init__، فمفيش self.window — وده
        # طلع AttributeError من جوه حدث Qt مرة على ويندوز. النافذة بتمسك مرجع
        # قوي، والفلتر ما بيقراش حالة مش موجودة.
        window._update_notice_keepalive = self
        self._sweep_installed_staging()
        QtCore.QTimer.singleShot(0, self, self.check)

    def _sweep_installed_staging(self):
        """فولدر تحديث اتركب خلاص بيتشال؛ اللي لسه ما اتركبش بيفضل.

        الفولدر اللي فيه مثبّت متحقق منه هو النسخة الوحيدة اللي الشخص اتقال
        يشغّلها، فما بيتشالش غير لما الإصدار اللي جواه يبقى هو الشغال أو أقدم.
        """
        try:
            for folder in installed_staging_dirs(self.download_dir, self.installed):
                shutil.rmtree(folder, ignore_errors=True)
                self.log("Update: removed the staging folder of an update already installed")
        except Exception as exc:      # إصدار شغال مش مفهوم: مفيش تنضيف، والفحص بيكمل
            self.log("Update: could not tidy old staging folders (%s)" % exc)

    def eventFilter(self, watched, event):
        window = getattr(self, "window", None)
        if window is None:
            # وبرة اتعملت من جديد على كائن C++ لسه عايش: مفيش حالة تتقرا،
            # والصح إن الفلتر يعدّي الحدث مش يرمي.
            return False
        if watched is window and event.type() == QtCore.QEvent.Type.Show:
            QtCore.QTimer.singleShot(0, self, self._check_when_shown)
        return super().eventFilter(watched, event)

    def _check_when_shown(self):
        if self.window.isVisible():
            self.check()

    def check(self, force=False):
        # Keep an approved transfer or verified installer handoff intact.
        if self.mode not in ("check", "offer") or self.reply is not None:
            return False
        # Read the switch and the stamp here, at the call itself. Hiding the
        # offer is not enough: a person who turned the check off must not have
        # the app talk to GitHub at all.
        #
        # force is the visible "check now" entry: the person asked, so the
        # once-a-day stamp does not apply. The switch is about the automatic
        # check, and it is not touched here.
        if not force and not check_due(self.settings, time.time()):
            return False
        self.manual = bool(force)
        self.checked_note = ""
        self.mode = "check"
        self._render()
        self._request(FEED_URL)
        return True

    def set_enabled(self, enabled):
        """Apply the saved preference only to automatic release discovery."""
        self.settings[CHECK_ENABLED_SETTING] = bool(enabled)
        if not enabled and self.mode == "check":
            self._drop_reply()
            self.feed.clear()
            self.mode = "offer"
        self._render()

    def _save_settings(self):
        if self.save_settings is None:
            return
        try:
            saved = self.save_settings(self.settings)
        except Exception:
            saved = False
        if saved is False:
            self.log("Could not save the last update check; Mihbar may check again on next launch.")

    def _stamp_check(self):
        record_check(self.settings, time.time())
        self._save_settings()

    def _request(self, url):
        request = QtNetwork.QNetworkRequest(QtCore.QUrl(url))
        request.setAttribute(request.Attribute.RedirectPolicyAttribute, request.RedirectPolicy.ManualRedirectPolicy)
        # Accept only raw transfer bytes so the size and digest apply to what we save.
        request.setRawHeader(b"Accept-Encoding", b"identity")
        if self.mode == "check":
            request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", b"SubFlow4-Updater")
        request.setTransferTimeout(15000 if self.mode == "check" else 30000)
        reply = self.reply = self.network.get(request)
        reply.setReadBufferSize(256 * 1024)
        reply.readyRead.connect(self._consume)
        reply.finished.connect(self._finished)
        if self.mode == "check":
            # Inactivity timeout is not a deadline if the server trickles bytes.
            QtCore.QTimer.singleShot(20000, self, lambda: self._expire_check(reply))

    def _expire_check(self, reply):
        if reply is self.reply:
            reply.abort()

    def _consume(self):
        reply = self.reply
        if reply is None:
            return
        if reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute) != 200:
            reply.readAll()  # Drain errors and redirect bodies without buffering them.
            return
        while reply.bytesAvailable():
            data = bytes(reply.read(64 * 1024))
            if not data:
                break
            try:
                if self.mode == "check":
                    if len(self.feed) + len(data) > FEED_LIMIT:
                        raise UpdateError("Release JSON exceeds its size limit")
                    self.feed.extend(data)
                else:
                    self.verifier.add(data)
                    if self.output.write(data) != len(data):
                        raise OSError("Failed to write installer")
            except (UpdateError, OSError) as exc:
                self._fail(str(exc), invalid=isinstance(exc, UpdateError))
                return
        self._render()

    def _finished(self):
        reply = self.reply
        if reply is None:
            return
        self._consume()
        if reply is not self.reply:  # _consume can fail and dispose of the reply.
            return
        status = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        redirect = reply.attribute(QtNetwork.QNetworkRequest.Attribute.RedirectionTargetAttribute)
        success = reply.error() == QtNetwork.QNetworkReply.NetworkError.NoError and status == 200
        self._drop_reply(abort=False)
        if self.mode == "check":
            # Only a definitive answer is stamped. A timeout, a 5xx or a
            # malformed feed is retried on the next launch instead of being
            # remembered as "already asked today".
            answered = success or status == 404
            try:
                if success:
                    self.update = parse_release(bytes(self.feed), self.installed)
                elif status == 404:
                    self.update = None
                else:
                    self.log("Update check unavailable (HTTP %s)" % status)
            except UpdateError as exc:
                answered = False
                self.log("Update check ignored: %s" % exc)
            finally:
                if answered:
                    self._stamp_check()
                if self.manual and self.update is None:
                    self.checked_note = tr("update_up_to_date")
                    QtCore.QTimer.singleShot(15000, self, self._clear_note)
                self.manual = False
                self.feed.clear()
                self.mode = "offer"
                self._render()
        elif status in (301, 302, 303, 307, 308) and self.redirects < 3 and redirect:
            url = bytes(redirect.toEncoded()).decode("ascii")
            if asset_redirect_allowed(url):
                self.redirects += 1
                self._request(url)
            else:
                self._fail("Unexpected installer redirect", invalid=True)
        elif not success:
            self._fail("Download interrupted (HTTP %s)" % status)
        else:
            try:
                self.verifier.finish()
                if not self.output.commit():
                    raise OSError("Could not save installer")
                self.output = None
                mark_internet_download(self.staged)
                self.staged.replace(self.target)
            except (UpdateError, OSError) as exc:
                self._fail(str(exc), invalid=isinstance(exc, UpdateError))
                return
            self.file_ready = True
            self.mode = "ready"
            self._render()

    def _drop_reply(self, abort=True):
        reply, self.reply = self.reply, None
        if reply is not None:
            if abort and reply.isRunning():
                reply.abort()
            reply.deleteLater()

    def _discard_download(self):
        if self.output is not None:
            if self.output.isOpen():
                self.output.cancelWriting()
                self.output.commit()  # Discards the incomplete temporary file.
            self.output = None
        if self.target is not None and not self.file_ready:
            # الفولدر كله بيتشال: جواه علامة الإصدار اللي اتكتبت قبل التنزيل،
            # فـrmdir لوحده كان بيسيب الفولدر ورا كل محاولة فاشلة.
            shutil.rmtree(self.target.parent, ignore_errors=True)
            self.target = self.staged = None

    def stop(self):
        self._drop_reply()
        self._discard_download()

    def _fail(self, reason, invalid=False):
        self.log("Update: " + reason)
        self.stop()
        self.mode = "offer"
        self._render()
        if self.update:
            QtWidgets.QMessageBox.warning(self.window, tr("update_title"),
                                          tr("update_invalid" if invalid else "update_failed"))

    def _clicked(self):
        if self.mode == "download":
            self.stop()
            self.mode = "offer"
            self._render()
        elif self.mode == "ready":
            if not self.target.is_file():
                self.file_ready, self.target = False, None
                self._fail("Verified installer was moved or removed")
                return
            QtWidgets.QMessageBox.information(self.window, tr("update_title"),
                                              tr("update_instructions") % self.update.name)
            if not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.target.parent))):
                QtWidgets.QMessageBox.information(self.window, tr("update_title"), str(self.target))
        elif self.mode == "offer" and self.update is not None:
            yes = QtWidgets.QMessageBox.StandardButton.Yes
            no = QtWidgets.QMessageBox.StandardButton.No
            if QtWidgets.QMessageBox.question(self.window, tr("update_title"),
                    tr("update_ask") % (self.update.version, self.update.size / 1_000_000), yes | no, no) == yes:
                self._download()

    def _download(self):
        try:
            self.download_dir.mkdir(parents=True, exist_ok=True)
            target_dir = Path(tempfile.mkdtemp(prefix="Mihbar-", dir=self.download_dir))
            # العلامة بتتكتب قبل التنزيل: فولدر من تنزيل انقطع لسه بيعرف
            # الإصدار اللي كان بيتنزّل، فالتنضيف بعد كده بيلاقيه.
            (target_dir / STAGING_MARKER).write_text(self.update.version, encoding="utf-8")
            self.target = target_dir / self.update.name
            self.staged = target_dir / "installer.verified"
            self.output = QtCore.QSaveFile(str(self.staged))
            if not self.output.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
                raise OSError("Could not open update file")
        except OSError:
            self._fail("Cannot write installer to download folder")
            return
        self.verifier = InstallerVerifier(self.update)
        self.mode = "download"
        self.redirects = 0
        self._render()
        self._request(self.update.url)

    def _clear_note(self):
        if self.checked_note:
            self.checked_note = ""
            self._render()

    def _hide_notice(self):
        self.notice.hide()
        self.button.hide()
        self.window.statusBar().hide()

    def _render(self, *_args):
        if self.mode == "check":
            # The automatic check stays silent; a manual one says it is running,
            # otherwise the entry looks like it did nothing.
            if self.manual:
                self.notice.setText(tr("update_checking"))
                self.notice.show()
                self.button.hide()
                self.window.statusBar().show()
            else:
                self._hide_notice()
            return
        if self.checked_note:
            self.notice.setText(self.checked_note)
            self.notice.show()
            self.button.hide()
            self.window.statusBar().show()
            return
        if (self.update is None
                or (self.mode == "offer" and not check_enabled(self.settings))):
            self._hide_notice()
            return
        if self.mode == "download":
            percent = self.verifier.received * 100 // self.update.size
            message = tr("update_progress") % (self.update.version, percent)
            action = "update_cancel"
        elif self.mode == "ready":
            message = tr("update_ready") % self.update.version
            action = "update_show"
        else:
            message = tr("update_available") % (self.update.version, self.update.size / 1_000_000)
            action = "update_button"
        self.notice.setText(message)
        self.button.setText(tr(action))
        self.notice.show()
        self.button.show()
        self.window.statusBar().show()
