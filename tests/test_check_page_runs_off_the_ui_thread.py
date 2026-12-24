# -*- coding: utf-8 -*-
"""صفحة الفحص بتفحص الأدوات بره خيط الواجهة.

الباب: صفحة «الفحص» في الإعدادات، وزرار «افحص» اللي جواها — الاتنين بينادوا
`CheckPage.refresh`، واللي كان بينادي `engine.check_status()` على خيط
الواجهة. الصفحة اللي شغلها كله إنها تفحص هي نفسها اللي كانت بتقف.
"""
import threading
import unittest

from test_qt import FakeEngine, HAVE_QT, wait_until

if HAVE_QT:
    from PySide6 import QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class CheckPageChecksOffTheUiThread(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        cls.i18n = i18n
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, check):
        from subflow_qt.pages_check import CheckPage
        engine = FakeEngine()
        engine.check_status = check
        page = CheckPage(engine, engine.load_settings())
        self.addCleanup(page.deleteLater)
        return engine, page

    def test_the_check_button_does_not_run_the_check_on_the_ui_thread(self):
        threads = []

        def check():
            threads.append(threading.current_thread())
            return [{"key": "ffmpeg", "label": "ffmpeg", "value": "1", "state": "ok"}]

        _engine, page = self.make(check)
        page.refresh()                      # الباب: زرار «افحص»
        self.assertTrue(wait_until(self.app, lambda: threads, timeout=10),
                        "the check never ran")
        self.assertIsNot(threads[0], threading.main_thread(),
                         "engine.check_status() ran on the UI thread, so the "
                         "check page freezes while it checks")
        self.assertTrue(wait_until(self.app, lambda: page.status.text(), timeout=10),
                        "the page never said what the check found")

    def test_a_missing_tool_is_still_reported_after_the_check_returns(self):
        """الحارس: نفس الكلام اللي كان بيتقال، بعد ما بقى بييجي متأخر."""
        _engine, page = self.make(
            lambda: [{"key": "ffmpeg", "label": "ffmpeg", "value": "", "state": "missing"}])
        page.refresh()
        self.assertTrue(wait_until(
            self.app, lambda: "ffmpeg" in page.status.text(), timeout=10),
            "a missing tool is no longer named on the check page: %r"
            % page.status.text())
        self.assertTrue(page.fix_btn.isEnabled(),
                        "the fix button did not come back enabled")

    def test_a_failing_check_is_still_reported(self):
        def broken():
            raise RuntimeError("probe exploded")

        _engine, page = self.make(broken)
        page.refresh()
        self.assertTrue(wait_until(self.app, lambda: "probe exploded" in page.status.text(),
                                   timeout=10),
                        "a check that raised no longer says why: %r" % page.status.text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
