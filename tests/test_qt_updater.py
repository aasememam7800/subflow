"""Exercise the updater's real Qt network and filesystem path with a loopback server."""
from dataclasses import replace
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets

from subflow_qt import updater
from subflow_update import CHECKED_AT_SETTING, CHECK_INTERVAL_SECONDS, GH_REPO
from qt_teardown import destroy  # noqa: E402

BODY = b"installer test data" * 1000
VERSION = "3.4.99"
NAME = f"Sardoon_Setup_v{VERSION}.exe"


class Preferences(QtCore.QObject):
    languageChanged = QtCore.Signal()


class Server(ThreadingHTTPServer):
    feed_status = 200
    feed_body = None          # جسم بديل للخلاصة: صفحة HTML مثلاً
    asset_status = 200
    asset = BODY
    asset_length = len(BODY)
    asset_part_sent = None
    send_rest = None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.path)
        if self.path == "/feed" and self.server.feed_body is not None:
            data = self.server.feed_body
            status = self.server.feed_status
            length = len(data)
        elif self.path == "/feed":
            data = json.dumps({"tag_name": "v" + VERSION, "draft": False, "prerelease": False,
                               "assets": [{"name": NAME, "state": "uploaded", "size": len(BODY),
                                           "digest": "sha256:" + hashlib.sha256(BODY).hexdigest(),
                                           "browser_download_url": f"https://github.com/{GH_REPO}/releases/download/v{VERSION}/{NAME}"}]}).encode()
            status = self.server.feed_status
            length = len(data)
        else:
            data = self.server.asset
            status = self.server.asset_status
            length = self.server.asset_length
        self.send_response(status)
        self.send_header("Content-Length", str(length))
        self.end_headers()
        if self.path != "/feed" and self.server.asset_part_sent is not None:
            self.wfile.write(data[:500])
            self.server.asset_part_sent.set()
            if self.server.send_rest.wait(4):
                try:
                    self.wfile.write(data[500:])
                except (BrokenPipeError, ConnectionResetError):
                    pass  # Cancel/opt-out may have closed the connection.
            return
        self.wfile.write(data)

    def log_message(self, *_):
        pass


class QtUpdaterTests(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.tmp = self.enterContext(TemporaryDirectory())
        self.dir = Path(self.tmp) / "updates"
        self.server = Server(("127.0.0.1", 0), Handler)
        self.server.requests = []
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.enterContext(patch.object(updater, "FEED_URL", self.base + "/feed"))
        self.mark = self.enterContext(patch.object(updater, "mark_internet_download"))
        self.error = self.enterContext(patch.object(QtWidgets.QMessageBox, "warning"))
        self.window = QtWidgets.QMainWindow()
        self.window.prefs = Preferences(self.window)
        self.window.show()
        self.addCleanup(destroy, self.window)
        self.log = []

    def start(self, settings=None):
        self.notice = updater.UpdateNotice(self.window, "3.4.36", self.dir, self.log.append, settings)
        self.window.update_notice = self.notice
        self.addCleanup(self.notice.stop)
        self.wait_until(lambda: self.notice.mode == "offer", "the feed answer to become an offer")

    def wait_until(self, check, what="the update event"):
        """Spin the loop until the named event happens, bounded by the program's own abort.

        The old helper gave a loopback answer four seconds and then failed with
        "Timed out waiting for update event" - no event named, no elapsed time,
        no state. Four seconds is shorter than the updater's own
        CHECK_EXPIRY_MS, so a slow but legitimate answer failed the test, and
        the message said nothing that would tell a slow answer from a wrong one.
        """
        started = time.monotonic()
        bound = (updater.CHECK_EXPIRY_MS / 1000.0) + 5.0
        while time.monotonic() - started < bound:
            self.app.processEvents()
            if check():
                return
            time.sleep(0.003)
        self.fail("Waited %.1f s for %s (the updater aborts a check at %.1f s); "
                  "mode=%r checked_note=%r update=%r reply=%r"
                  % (time.monotonic() - started, what,
                     updater.CHECK_EXPIRY_MS / 1000.0,
                     getattr(self.notice, "mode", None),
                     getattr(self.notice, "checked_note", None),
                     getattr(self.notice, "update", None),
                     getattr(self.notice, "reply", None)))

    def click(self, answer):
        with patch.object(QtWidgets.QMessageBox, "question", return_value=answer):
            self.notice.button.click()

    def begin_download(self):
        self.notice.update = replace(self.notice.update, url=self.base + "/installer")
        self.click(QtWidgets.QMessageBox.StandardButton.Yes)

    def test_the_filter_survives_a_wrapper_with_no_state(self):
        """الفلتر بيفضل مركّب في Qt بعد ما وبرة بايثون بتتقفل.

        شوفناه مرة على ويندوز: Qt نادى الفلتر والوبرة كانت اتعملت من جديد فاضية
        من غير __init__، فـself.window رمى AttributeError من جوه الحدث نفسه.
        هنا بنعمل نفس الشكل بالظبط: كائن من غير حالة، والفلتر لازم يعدّي.
        """
        from PySide6 import QtGui
        self.start()
        bare = updater.UpdateNotice.__new__(updater.UpdateNotice)
        self.assertFalse(hasattr(bare, "window"))
        self.assertFalse(bare.eventFilter(self.window, QtGui.QShowEvent()))
        # والنافذة بتمسك مرجع قوي للكائن، فالوبرة ما بتتقفلش من تحت الفلتر
        self.assertIs(getattr(self.window, "_update_notice_keepalive", None), self.notice)

    def test_discovery_and_decline_never_request_installer(self):
        self.start()
        self.assertTrue(self.notice.button.isVisible())
        self.assertIn(VERSION, self.notice.notice.text())
        self.assertIn("0.0", self.notice.notice.text())
        self.click(QtWidgets.QMessageBox.StandardButton.No)
        self.app.processEvents()
        self.assertEqual(self.server.requests, ["/feed"])
        self.assertFalse(self.dir.exists())
        self.assertTrue(self.notice.button.isVisible())

    def test_missing_or_unreachable_feed_leaves_the_window_usable(self):
        for status in (404, 503):
            with self.subTest(status=status):
                self.server.feed_status = status
                self.start()
                self.assertFalse(self.notice.button.isVisible())
                self.assertTrue(self.window.isVisible())
                self.assertFalse(self.dir.exists())
                self.notice.deleteLater()
                self.app.processEvents()

    def test_verified_installer_requires_a_separate_user_action(self):
        self.start()
        self.begin_download()
        self.wait_until(lambda: self.notice.mode == "ready", "the download to finish and the update to be ready")
        self.assertEqual(self.server.requests, ["/feed", "/installer"])
        self.assertEqual(self.notice.target.read_bytes(), BODY)
        self.mark.assert_called_once_with(self.notice.target.with_name("installer.verified"))
        with patch.object(QtWidgets.QMessageBox, "information") as info, \
                patch.object(updater.QtGui.QDesktopServices, "openUrl", return_value=True) as open_url:
            self.notice.button.click()
        info.assert_called_once()
        open_url.assert_called_once_with(QtCore.QUrl.fromLocalFile(str(self.notice.target.parent)))
        self.notice.stop()
        self.assertTrue(self.notice.target.is_file())

    def test_corrupt_then_interrupted_download_cleans_up_and_can_retry(self):
        self.start()
        for data in (BODY[:-1] + b"!", BODY[:100]):
            with self.subTest(size=len(data)):
                self.server.asset = data
                self.begin_download()
                self.wait_until(lambda: self.notice.mode == "offer", "the feed answer to become an offer")
                self.assertEqual(list(self.dir.iterdir()), [])
                self.assertTrue(self.notice.button.isVisible())
        self.assertEqual(self.error.call_count, 2)
        self.mark.assert_not_called()
        self.server.asset = BODY
        self.begin_download()
        self.wait_until(lambda: self.notice.mode == "ready", "the download to finish and the update to be ready")

    def test_cancel_during_transfer_discards_partial(self):
        self.server.asset_part_sent = threading.Event()
        self.server.send_rest = threading.Event()
        self.addCleanup(self.server.send_rest.set)
        self.start()
        self.begin_download()
        self.wait_until(lambda: self.notice.verifier.received > 0, "the first bytes of the download")
        self.notice.button.click()
        self.server.send_rest.set()
        self.app.processEvents()
        self.assertEqual(self.notice.mode, "offer")
        self.assertEqual(list(self.dir.iterdir()), [])
        self.error.assert_not_called()

    def test_disabling_checks_keeps_the_approved_download_and_handoff(self):
        import engine
        from subflow_qt.window import MainWindow

        self.enterContext(patch.object(engine, "tm_stats", return_value={"entries": 0}))
        save = self.enterContext(patch.object(engine, "save_settings", return_value=True))
        settings = {}
        self.window = MainWindow(engine, settings)
        # الاختبار بيبني نافذته بنفسه، فبياخد صفحة الإعدادات الحقيقية اللي
        # فيها الـcheckbox، مش نسخة بتحاكيها.
        from subflow_qt.pages import SettingsPage
        self.window.prefs = SettingsPage(engine, settings)
        self.window.show()
        self.addCleanup(destroy, self.window)
        self.server.asset_part_sent = threading.Event()
        self.server.send_rest = threading.Event()
        self.addCleanup(self.server.send_rest.set)
        self.start(settings)
        self.begin_download()
        self.wait_until(lambda: self.notice.verifier.received > 0, "the first bytes of the download")
        # مفيش صفحات في الشاشة الواحدة: الـstub هنا مش صفحة، والاختبار بيعرضه
        # على نافذة عادية. اللي بيتأكد منه هو الـcheckbox وسلوك الحفظ.
        self.assertTrue(self.window.prefs.update_cb.isChecked())
        # الـcheckbox الحقيقي بيعلن التغيير بإشارة الصفحة، مش بينادي على
        # notice.set_enabled زي الـstub القديم. اللي بيتأكد منه هنا إن الضغطة
        # بتوصل للتطبيق بقيمة False؛ إن حد سامعها هو شغل النافذة مش الصفحة.
        seen = []
        self.window.prefs.updateCheckChanged.connect(seen.append)
        self.window.prefs.update_cb.click()
        self.assertEqual(seen, [False], "the checkbox did not reach the app")
        self.assertFalse(settings["update_check_enabled"])
        # الصفحة الحقيقية بتحفظ بنفسها لما الـcheckbox يتغيّر، فالعدد بقى
        # من شغلها مش رقم ثابت في الاختبار؛ المهم إن الختم والـcheckbox
        # الاتنين اتحفظوا، وإن آخر حفظ شايل القيمة الجديدة (تحت).
        self.assertGreaterEqual(save.call_count, 2,
                                "the check stamp and the checkbox must both save")
        self.assertFalse(save.call_args.args[0]["update_check_enabled"])
        self.assertIsNotNone(self.notice.reply, "opt-out canceled the approved installer transfer")
        self.assertTrue(self.notice.button.isVisible())
        self.server.send_rest.set()
        self.wait_until(lambda: self.notice.mode == "ready", "the download to finish and the update to be ready")
        self.assertEqual(self.notice.target.read_bytes(), BODY)
        self.assertTrue(self.notice.button.isVisible(), "opt-out hid the verified installer")
        self.assertEqual(self.server.requests, ["/feed", "/installer"])

    def test_translation_never_reshows_a_disabled_offer(self):
        import i18n

        previous = i18n.language()
        self.addCleanup(i18n.set_language, previous)
        self.start()
        self.assertTrue(self.window.statusBar().isVisible())
        self.notice.set_enabled(False)
        for language in ("ar", "en"):
            i18n.set_language(language)
            self.window.prefs.languageChanged.emit()
            self.assertFalse(self.window.statusBar().isVisible(), "disabled offer was shown again")
            self.assertFalse(self.notice.button.isVisible())
        self.assertEqual(self.server.requests, ["/feed"])

    def test_a_manual_check_asks_now_even_after_todays_automatic_check(self):
        """المدخل اليدوي بيسأل دلوقتي: الختم اليومي بيخص الفحص التلقائي بس."""
        settings = {CHECKED_AT_SETTING: int(time.time())}
        self.notice = updater.UpdateNotice(self.window, "3.4.36", self.dir,
                                          self.log.append, settings)
        self.addCleanup(self.notice.stop)
        self.app.processEvents()
        self.assertEqual(self.server.requests, [], "the daily stamp was ignored")
        self.assertTrue(self.notice.check(force=True))
        self.assertEqual(self.notice.notice.text(), updater.tr("update_checking"),
                         "a manual check has to say it is running")
        self.wait_until(lambda: self.notice.mode == "offer", "the feed answer to become an offer")
        self.assertEqual(self.server.requests, ["/feed"])
        self.assertIn(VERSION, self.notice.notice.text())

    def test_a_manual_check_with_nothing_new_says_so_and_stops_saying_it(self):
        settings = {CHECKED_AT_SETTING: int(time.time())}
        self.notice = updater.UpdateNotice(self.window, "9.9.9", self.dir,
                                          self.log.append, settings)
        self.addCleanup(self.notice.stop)
        self.app.processEvents()
        self.assertTrue(self.notice.check(force=True))
        self.wait_until(lambda: self.notice.mode == "offer", "the feed answer to become an offer")
        self.assertTrue(self.notice.notice.isVisible())
        self.assertEqual(self.notice.notice.text(), updater.tr("update_up_to_date"))
        self.assertFalse(self.notice.button.isVisible(), "nothing to download")
        self.notice._clear_note()
        self.assertFalse(self.notice.notice.isVisible(),
                         "the line has to go, not sit there forever")

    def _failed_manual_check(self, shape):
        """فحص يدوي على شكل فشل معيّن، وبيرجّع السطر اللي اتكتب.

        كل الأشكال دي عدّت من نفس الباب: `check(force=True)` على الـUpdateNotice
        الحقيقي، بسيرفر محلي حقيقي على 127.0.0.1. مفيش mock للشبكة هنا.
        """
        if shape == "html":
            self.server.feed_body = b"<html><body>Rate limited</body></html>"
        elif shape == "offline":
            self.enterContext(patch.object(updater, "FEED_URL", "http://127.0.0.1:9/feed"))
        else:
            self.server.feed_status = int(shape)
        notice = updater.UpdateNotice(self.window, "3.4.36", self.dir,
                                      self.log.append,
                                      {CHECKED_AT_SETTING: int(time.time())})
        self.addCleanup(notice.stop)
        self.app.processEvents()
        self.assertTrue(notice.check(force=True))
        self.wait_until(lambda: notice.checked_note != "")
        return notice

    def test_a_feed_that_answers_with_html_is_not_up_to_date(self):
        notice = self._failed_manual_check("html")
        self.assertNotEqual(updater.tr("update_up_to_date"), notice.notice.text(),
                            "a feed we could not read was reported as 'you are current'")
        self.assertEqual(updater.tr("update_check_failed"), notice.notice.text())
        self.assertTrue(notice.notice.isVisible(), "the person asked and got no answer on screen")

    def test_a_server_error_is_not_up_to_date(self):
        notice = self._failed_manual_check("500")
        self.assertNotEqual(updater.tr("update_up_to_date"), notice.notice.text())
        self.assertEqual(updater.tr("update_check_failed"), notice.notice.text())

    def test_a_rate_limited_check_is_not_up_to_date(self):
        notice = self._failed_manual_check("403")
        self.assertNotEqual(updater.tr("update_up_to_date"), notice.notice.text())
        self.assertEqual(updater.tr("update_check_failed"), notice.notice.text())

    def test_an_offline_check_is_not_up_to_date(self):
        notice = self._failed_manual_check("offline")
        self.assertNotEqual(updater.tr("update_up_to_date"), notice.notice.text(),
                            "being offline was reported as 'you are current'")
        self.assertEqual(updater.tr("update_check_failed"), notice.notice.text())

    def test_a_failed_check_clears_the_up_to_date_line_from_an_earlier_one(self):
        """سطر «آخر نسخة» من فحص ناجح ما يفضلش بعد فحص فاشل."""
        notice = updater.UpdateNotice(self.window, "9.9.9", self.dir,
                                      self.log.append,
                                      {CHECKED_AT_SETTING: int(time.time())})
        self.addCleanup(notice.stop)
        self.app.processEvents()
        self.assertTrue(notice.check(force=True))
        self.wait_until(lambda: notice.checked_note != "")
        self.assertEqual(updater.tr("update_up_to_date"), notice.notice.text())
        self.server.feed_status = 500
        self.assertTrue(notice.check(force=True))
        self.wait_until(lambda: notice.checked_note != "")
        self.assertEqual(updater.tr("update_check_failed"), notice.notice.text(),
                         "the earlier 'you are current' line survived a failed check")

    def test_the_automatic_check_still_says_nothing_while_it_runs(self):
        self.start()
        self.assertFalse(self.notice.manual)
        self.assertFalse(self.notice.notice.isVisible() and
                         self.notice.notice.text() == updater.tr("update_checking"))

    def test_showing_the_window_refreshes_once_only_when_due_and_enabled(self):
        now = int(time.time())
        settings = {}
        with patch.object(updater.time, "time", return_value=now):
            self.start(settings)
            self.assertEqual(self.server.requests, ["/feed"])
            self.assertEqual(settings[CHECKED_AT_SETTING], now)

            def pump_events():
                for _ in range(6):
                    self.app.processEvents()
                    time.sleep(0.005)

            self.window.hide()
            self.window.show()
            pump_events()
            self.assertEqual(self.server.requests, ["/feed"], "fresh stamp fetched again")

            self.window.hide()
            settings[CHECKED_AT_SETTING] = now - CHECK_INTERVAL_SECONDS - 1
            pump_events()
            self.assertEqual(self.server.requests, ["/feed"], "hidden window fetched the feed")
            self.window.show()
            self.wait_until(lambda: len(self.server.requests) == 2 and self.notice.mode == "offer", "the second feed request to become an offer")
            self.assertEqual(settings[CHECKED_AT_SETTING], now)
            self.window.hide()
            self.window.show()
            pump_events()
            self.assertEqual(self.server.requests, ["/feed", "/feed"], "show caused duplicate requests")

            self.notice.set_enabled(False)
            self.window.hide()
            settings[CHECKED_AT_SETTING] = now - CHECK_INTERVAL_SECONDS - 1
            self.window.show()
            pump_events()
            self.assertEqual(self.server.requests, ["/feed", "/feed"], "opt-out fetched the feed")
