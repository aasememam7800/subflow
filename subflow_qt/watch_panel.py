# -*- coding: utf-8 -*-
"""Watched conversion lives as long as MainWindow, not as long as it is shown."""
import os
import sqlite3
import threading
import time
from datetime import datetime

from PySide6 import QtCore, QtWidgets

import filestate
import i18n
from .folder_watch import (DEFAULT_POLL_SECONDS, POLL_INTERVALS, History, Inbox,
                           UnsafeFolder, scan_directory)
from .strings import tr
from .widgets import button, card, label


_STATE_LABEL = {"settling": "watch_waiting", "ready": "watch_ready", "running": "watch_running",
                "skipped": "watch_skipped", "interrupted": "watch_interrupted",
                "cancelled": "watch_cancelled", filestate.DONE: "state_done",
                filestate.DONE_WITHOUT_TRANSLATION: "state_without_translation",
                filestate.DONE_WITHOUT_BURN: "state_without_burn",
                filestate.DONE_WITHOUT_TRANSLATION_AND_BURN: "state_without_translation_and_burn",
                filestate.DONE_CHECK_TAIL: "state_check_tail", filestate.NO_SPEECH: "state_no_speech",
                filestate.FAILED: "state_failed"}


def is_current(request, request_id):
    """نتيجة المسح اللي وصلت بتخصّ الطلب الحالي؟

    `request_id` علامة هوية وبس: `object()` جديد لكل مسح، وبيتقارن بالهوية عشان
    نتيجة مسح قديم (مجلد اتغيّر، أو مسح بطيء رجع متأخر) تتشال بدل ما تتقرا على
    إنها الحالة الحالية. مش سر ولا رمز دخول.
    """
    return request is not None and request[0] is request_id


class WatchPanel(QtWidgets.QWidget):
    configured = QtCore.Signal()
    notice = QtCore.Signal(str)
    scan_finished = QtCore.Signal(object)

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.engine = page.engine
        self.settings = page.settings
        self.folder = str(self.settings.get("watch_folder") or "")
        interval = self.settings.get("watch_poll_seconds")
        self.interval = int(interval) if interval in POLL_INTERVALS else DEFAULT_POLL_SECONDS
        self.history_path = os.path.join(self.engine.logs_dir(), "folder-watch.sqlite3")
        self.history = self.inbox = self.active = None
        self.request = None
        self.stopping = False
        self.closing = False
        self.has_tray = False
        self.status_key = ""
        self.status_detail = ""
        self.journal_error = ""
        self.settings_unsaved = False
        self.last_outcome = self.last_issue = None
        self.activity_dialog = None
        self.before = None

        self.frame, layout = card(margins=(14, 10, 14, 10), spacing=6)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        self.frame.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.frame)
        head = QtWidgets.QHBoxLayout()
        self.heading = label("", "H2")
        self.choose = button("")
        self.disable = button("")
        head.addWidget(self.heading, 1)
        self.activity_button = button("")
        head.addWidget(self.activity_button)
        layout.addLayout(head)
        self.status = label("", "Status", wrap=True)
        self.hint = label("", "Muted", wrap=True)
        self.latest = label("", "Status", wrap=True)
        self.issue = label("", "Warn", wrap=True)
        for item in (self.status, self.latest, self.issue, self.hint):
            item.setTextFormat(QtCore.Qt.PlainText)
            item.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            layout.addWidget(item)

        # السطر اللي بيقول النص بيروح فين، جنب إعداد الفولدر: هنا الشخص
        # بيقرر يراقب فولدر، فهنا بيعرف اللي هيحصل للملفات اللي هتنزل فيه -
        # مش في بطاقة بيعدّي عليها مرة واحدة.
        self.disclosure = label("", "Muted", wrap=True)
        self.disclosure.setTextFormat(QtCore.Qt.PlainText)
        layout.addWidget(self.disclosure)

        row = QtWidgets.QHBoxLayout()
        self.period_label = label("", "Muted")
        self.period = QtWidgets.QComboBox()
        self.period_label.setBuddy(self.period)
        row.addWidget(self.period_label)
        row.addWidget(self.period)
        row.addStretch(1)
        row.addWidget(self.choose)
        row.addWidget(self.disable)
        layout.addLayout(row)
        self.choose.clicked.connect(self.choose_folder)
        self.disable.clicked.connect(lambda: self.set_folder(""))
        self.period.currentIndexChanged.connect(self._set_interval)
        self.activity_button.clicked.connect(self.show_activity)

        self.timer = QtCore.QTimer(self)
        self.timer.setTimerType(QtCore.Qt.CoarseTimer)
        self.timer.setInterval(self.interval * 1000)
        self.timer.timeout.connect(self.poll)
        self.scan_finished.connect(self._scan_result, QtCore.Qt.QueuedConnection)
        page.watchedOutcome.connect(self._outcome)
        page.watchedDeferred.connect(self._deferred)
        if self.folder or os.path.isfile(self.history_path):
            self._open_history()
        self.retranslate()
        if self.folder and self.history:
            self.timer.start()
            self.poll()

    def _open_history(self):
        if self.history is not None:
            return True
        try:
            history = History(self.history_path)
            history.initialize()
            self.last_outcome, self.last_issue = history.summaries()
            self.history, self.inbox = history, Inbox(history)
        except (OSError, sqlite3.Error) as error:
            self._journal_failed(error)
            return False
        self.journal_error = ""
        return True

    def _journal_failed(self, error):
        self.journal_error = str(error)
        self.timer.stop()
        self.engine.log_exception("Folder watch activity history failed")
        self._refresh_status()
        self.notice.emit(tr("watch_history_error"))

    def _set_interval(self, index):
        value = self.period.itemData(index)
        if value not in POLL_INTERVALS:
            return
        self.interval = value
        self.timer.setInterval(self.interval * 1000)
        self.settings["watch_poll_seconds"] = value
        self.settings_unsaved = self.engine.save_settings(self.settings) is False
        self._refresh_status()

    def choose_folder(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, tr("watch_choose"), self.folder)
        if folder:
            self.set_folder(folder)

    def set_folder(self, folder):
        folder = os.path.abspath(folder) if folder else ""
        if folder == self.folder and (not folder or self.timer.isActive()):
            return
        if folder and not self._open_history():
            return
        if self.inbox:
            try:
                self.inbox.stop("watch_disabled")
                self.inbox = Inbox(self.history)
                self._history_changed()
            except sqlite3.Error as error:
                self._journal_failed(error)
                if folder:
                    return
        self.timer.stop()
        self.folder = folder
        self.settings["watch_folder"] = folder
        self.page._collect()  # Remember the conversion options shown when enabling watch.
        self.settings_unsaved = self.engine.save_settings(self.settings) is False
        self.status_key = self.status_detail = ""
        self.configured.emit()
        self._refresh_status()
        if folder and self.history:
            self.timer.start()
            self.poll()

    def poll(self):
        if not self.folder or not self.history or self.journal_error or self.stopping or self.closing:
            return
        if self.request is not None:
            _request_id, _inbox, started = self.request
            if time.monotonic() - started > max(15, self.interval * 2):
                self._set_scan_error("watch_slow", "")
            return  # Never pile up reads on a blocked share.
        # علامة هوية للمسح الجاري (مش سر): نتيجة أي مسح تاني بتتشال في _scan_result.
        request_id = object()
        self.request = (request_id, self.inbox, time.monotonic())
        excluded = [self.engine.output_dir()]
        if hasattr(self.engine, "work_dir"):
            excluded.append(self.engine.work_dir())
        args = (self.folder, tuple(self.engine.INPUT_EXTS), excluded)
        deliver = self.scan_finished.emit

        def run():
            try:
                files = scan_directory(*args)
            except UnsafeFolder:
                result = (request_id, None, "watch_unsafe", "", time.monotonic())
            except Exception as error:
                result = (request_id, None, "watch_folder_error", str(error), time.monotonic())
            else:
                result = (request_id, files, "", "", time.monotonic())
            try:
                deliver(result)
            except RuntimeError:
                pass  # The application closed while a filesystem call was outstanding.

        try:
            threading.Thread(target=run, name="SubFlow folder snapshot", daemon=True).start()
        except RuntimeError as error:
            self.request = None
            self._set_scan_error("watch_scan_failed", str(error))

    @QtCore.Slot(object)
    def _scan_result(self, result):
        request_id, files, error, detail, sampled_at = result
        if not is_current(self.request, request_id):
            return
        source = self.request[1]
        self.request = None
        if self.stopping or not self.folder or self.journal_error:
            return
        if source is not self.inbox:
            self.poll()  # The old folder finished after a folder change.
            return
        if error:
            self._set_scan_error(error, detail)
            return
        recovered = bool(self.status_key)
        self.status_key = self.status_detail = ""
        try:
            if self.inbox.observe(files, sampled_at, self.interval):
                self._history_changed()
            elif recovered:
                self._refresh_status()
            if time.monotonic() - sampled_at <= self.interval:
                self._dispatch(files)
        except sqlite3.Error as journal_error:
            self._journal_failed(journal_error)

    def _set_scan_error(self, error, detail):
        if (error, detail) == (self.status_key, self.status_detail):
            return
        self.status_key, self.status_detail = error, detail
        self._refresh_status()
        self.notice.emit(tr(error))

    def _dispatch(self, files):
        if (self.active or self.stopping or self.closing or self.page.is_busy() or self.page.locked
                or QtWidgets.QApplication.activeModalWidget() is not None):
            return
        next_item = self.inbox.next_ready()
        if next_item is None:
            return
        path, item = next_item
        self.inbox.claim(path)
        self.active = (self.inbox, path, item)
        try:
            self.page.start_watched(path, files[path])
        except Exception as error:
            self.engine.log_exception("Could not start watched conversion")
            self._outcome(path, filestate.FAILED, "watch_start_failed", str(error), "")
        self._refresh_status()

    @QtCore.Slot(str, str, str, str, str)
    def _outcome(self, path, state, reason, detail, output):
        if not self.active or path != self.active[1]:
            return
        _inbox, _path, item = self.active
        self.active = None
        try:
            self.history.update(item.item_id, state, reason, detail, output)
            self._history_changed()
        except sqlite3.Error as error:
            self._journal_failed(error)
        if state not in (filestate.DONE, "cancelled", "interrupted"):
            self.notice.emit("%s: %s" % (os.path.basename(path), tr(_STATE_LABEL.get(state, "watch_interrupted"))))

    @QtCore.Slot(str, str)
    def _deferred(self, path, detail):
        if not self.active or path != self.active[1]:
            return
        inbox, _path, item = self.active
        self.active = None
        try:
            if inbox is self.inbox and not self.stopping:
                self.inbox.defer(path, item, detail)
            else:
                self.history.update(item.item_id, "interrupted", "watch_disabled", detail)
            self._history_changed()
        except sqlite3.Error as error:
            self._journal_failed(error)

    def shutdown(self):
        self.stopping = True
        self.timer.stop()
        if self.inbox:
            try:
                self.inbox.stop("watch_quit_pending")
                if self.active:
                    self._outcome(self.active[1], "interrupted", "watch_quit_active", "", "")
            except sqlite3.Error as error:
                self._journal_failed(error)
            finally:
                self.history = self.inbox = None

    def _history_changed(self):
        self.last_outcome, self.last_issue = self.history.summaries()
        self._refresh_status()
        if self.activity_dialog and self.activity_dialog.isVisible() and self.before is None:
            self._render_activity()

    @staticmethod
    def _describe(row):
        line = tr(_STATE_LABEL.get(row["state"], "watch_interrupted"))
        if row["reason"]:
            line += ". " + tr(row["reason"])
        if row["detail"]:
            line += "\n" + row["detail"]
        return line

    def _refresh_status(self):
        self.disable.setVisible(bool(self.folder))
        self.period.setVisible(bool(self.folder))
        self.period_label.setVisible(bool(self.folder))
        self.choose.setText(tr("watch_change" if self.folder else "watch_choose"))
        if self.journal_error:
            text = tr("watch_history_error") + "\n" + self.journal_error
        elif self.status_key:
            text = tr(self.status_key) + "\n" + self._display_path(self.folder)
            if self.status_detail:
                text += "\n" + self.status_detail
        elif self.folder and self.inbox and self.inbox.previous is None:
            text = tr("watch_initializing") % self._display_path(self.folder)
        elif self.folder:
            pending = len(self.inbox.pending) if self.inbox else 0
            text = (tr("watch_active") % self._display_path(self.folder) + "\n" + tr("watch_pending_count") % pending)
            if self.active:
                text += " · " + tr("watch_converting") % self._display_path(os.path.basename(self.active[1]))
        else:
            text = tr("watch_off")
            if self.active:
                text += "\n" + tr("watch_converting") % self._display_path(os.path.basename(self.active[1]))
        if self.settings_unsaved:
            text += "\n" + tr("settings_not_saved")
        self.status.setText(text)
        self.hint.setText(tr("watch_tray_hint" if self.has_tray else "watch_no_tray"))
        self.hint.setVisible(bool(self.folder))
        self._summary(self.latest, "watch_latest", self.last_outcome)
        older_issue = (self.last_issue if self.last_outcome and self.last_issue and
                       self.last_issue["id"] != self.last_outcome["id"] else None)
        self._summary(self.issue, "watch_latest_issue", older_issue)
        # Size hints can be stale when a new outcome lands while the window is
        # hidden. Invalidate both nested layouts before the tray restores it.
        self.frame.layout().invalidate()
        self.layout().invalidate()
        self.updateGeometry()

    def _summary(self, widget, key, row):
        widget.setVisible(row is not None)
        if row:
            result = " · ".join(self._describe(row).splitlines())
            if len(result) > 220:
                result = result[:217] + "..."
            widget.setText(tr(key) % (self._display_path(os.path.basename(row["path"])), result))

    @staticmethod
    def _display_path(path):
        # Keep drive letters/directory separators in filesystem order in RTL.
        return "\u2066" + path + "\u2069" if i18n.language() == "ar" else path

    def retranslate(self):
        self.heading.setText(tr("watch_title"))
        self.disable.setText(tr("watch_stop"))
        self.period_label.setText(tr("watch_interval"))
        self.period_label.setToolTip(tr("watch_interval_hint"))
        self.period.setToolTip(tr("watch_interval_hint"))
        self.period.blockSignals(True)
        self.period.clear()
        for value in POLL_INTERVALS:
            self.period.addItem(tr("watch_seconds") % value, value)
        self.period.setCurrentIndex(self.period.findData(self.interval))
        self.period.blockSignals(False)
        self.activity_button.setText(tr("watch_activity"))
        self.refresh_disclosure()
        self._refresh_status()
        if self.activity_dialog:
            self._render_activity()

    def refresh_disclosure(self, engine_name=None):
        """السطر اللي بيقول النص بيروح فين، من نفس تصنيف المحرك اللي في الطابور."""
        from . import queue as queue_module
        if engine_name is None:
            engine_name = str(self.settings.get("translate_engine") or "")
        place = queue_module.engine_place(engine_name)
        self.disclosure.setText(queue_module.disclosure_text(engine_name, place))
        self.disclosure.setToolTip(queue_module.disclosure_text(engine_name, place))

    def _show_newest(self):
        self.before = None
        self._render_activity()

    def _show_older(self):
        self.before = self.older_than
        self._render_activity()

    def show_activity(self):
        if not self.activity_dialog:
            self.activity_dialog = QtWidgets.QDialog(self.window())
            self.activity_dialog.resize(640, 460)
            layout = QtWidgets.QVBoxLayout(self.activity_dialog)
            self.activity_text = QtWidgets.QPlainTextEdit(readOnly=True)
            layout.addWidget(self.activity_text)
            row = QtWidgets.QHBoxLayout()
            self.newest = button("")
            self.older = button("")
            self.close_activity = button("")
            self.open_output = button("")
            self.open_output.clicked.connect(lambda: self.engine.open_folder(self.engine.output_dir()))
            self.newest.clicked.connect(self._show_newest)
            self.older.clicked.connect(self._show_older)
            self.close_activity.clicked.connect(self.activity_dialog.close)
            row.addWidget(self.newest)
            row.addWidget(self.older)
            row.addStretch(1)
            row.addWidget(self.open_output)
            row.addWidget(self.close_activity)
            layout.addLayout(row)
        self._show_newest()
        self.activity_dialog.show()
        self.activity_dialog.raise_()
        self.activity_dialog.activateWindow()

    def _render_activity(self):
        self.activity_dialog.setWindowTitle(tr("watch_activity"))
        self.newest.setText(tr("watch_newest"))
        self.older.setText(tr("watch_older"))
        self.close_activity.setText(tr("watch_close_dialog"))
        self.open_output.setText(tr("open_folder"))
        self.newest.setEnabled(self.before is not None)
        rows = []
        if self.history:
            try:
                rows = self.history.recent(51, self.before)
            except sqlite3.Error as error:
                self._journal_failed(error)
        self.older_than = rows[49]["id"] if len(rows) == 51 else None
        self.older.setEnabled(self.older_than is not None)
        lines = []
        if self.journal_error:
            lines.extend((tr("watch_history_error"), self.journal_error, ""))
        for row in rows[:50]:
            timestamp = datetime.fromtimestamp(row["seen"]).strftime("%Y-%m-%d %H:%M:%S")
            lines.extend((timestamp + "  " + row["path"], self._describe(row)))
            if row["output"]:
                lines.append(tr("watch_saved") % row["output"])
            lines.append("")
        self.activity_text.setPlainText("\n".join(lines) or tr("watch_activity_empty"))
