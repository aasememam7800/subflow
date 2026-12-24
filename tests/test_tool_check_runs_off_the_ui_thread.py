# -*- coding: utf-8 -*-
"""فحص الأدوات بيتنفّذ بره خيط الواجهة، والنافذة بتفضل حيّة وهو شغال.

الباب: أول ظهور للنافذة. `showEvent` بتبعت الفحص لمؤقّت صفر، والمؤقّت ده
بيشغّل `engine.check_status()` — اللي بيستورد torch (demucs) وبيشغّل ffmpeg
وffprobe وffsubsync. التأجيل خلّى النافذة ترسم الأول، بس الشاشة كانت بتقف بعد
الرسم بنفس المدة، وعلى جهاز أول مرة يستورد torch المدة دي طويلة.

الفحص هنا بيمسك اللحظة: بيقف جوّه `check_status` (بوابة)، والاختبار بيسأل
سؤالين في اللحظة دي — على أنهي خيط بينفّذ، والنافذة بتستجيب ولا لأ.
"""
import threading
import unittest

from test_qt import FakeEngine, HAVE_QT, WorkspaceFixture, destroy, wait_until

if HAVE_QT:
    from PySide6 import QtCore


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ToolCheckRunsOffTheUiThread(WorkspaceFixture, unittest.TestCase):
    def build(self, check):
        from subflow_qt.window import MainWindow
        self.i18n.set_language("en")
        engine = FakeEngine()
        engine.check_status = check
        values = engine.load_settings()
        values["ui_language"] = "en"
        self.theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        window.apply_direction()
        window.resize(1440, 900)
        self.addCleanup(destroy, window)
        return engine, window

    def test_the_first_show_runs_the_check_on_another_thread(self):
        seen = {}
        started = threading.Event()
        gate = threading.Event()
        returned = threading.Event()

        def check():
            seen["thread"] = threading.current_thread()
            started.set()
            gate.wait(3)
            returned.set()
            return [{"key": "ffmpeg", "label": "ffmpeg", "value": "1", "state": "ok"}]

        _engine, window = self.build(check)
        window.show()
        self.app.processEvents()
        try:
            self.assertTrue(started.wait(5), "the first show never ran the tool check")
            self.assertIsNot(
                seen["thread"], threading.main_thread(),
                "engine.check_status() ran on the UI thread, so the window is "
                "frozen for the length of the import and the four tool calls")
            fired = []
            QtCore.QTimer.singleShot(0, lambda: fired.append(1))
            self.assertTrue(
                wait_until(self.app, lambda: fired, timeout=5),
                "the window's event loop was blocked while the tool check ran")
            self.assertTrue(window.isVisible(), "the window was not on screen")
        finally:
            gate.set()
            self.assertTrue(wait_until(self.app, returned.is_set, timeout=10))

    def test_a_missing_tool_still_opens_setup_once_the_check_returns(self):
        """الحارس: القرار اللي كان متاخد من نفس الفحص فضل بياخد نفس النتيجة."""
        _engine, window = self.build(
            lambda: [{"key": "ffmpeg", "label": "ffmpeg", "value": "", "state": "missing"}])
        window.show()
        self.assertTrue(wait_until(self.app, lambda: window._setup_panel is not None,
                                   timeout=15),
                        "a missing tool no longer opens the setup panel")

    def test_nothing_missing_opens_nothing(self):
        done = threading.Event()

        def check():
            done.set()
            return [{"key": "ffmpeg", "label": "ffmpeg", "value": "1", "state": "ok"}]

        _engine, window = self.build(check)
        window.show()
        self.assertTrue(wait_until(self.app, done.is_set, timeout=15),
                        "the first show never ran the tool check")
        for _ in range(20):
            self.app.processEvents()
        self.assertIsNone(window._setup_panel,
                          "the setup panel opened although every tool is present")


if __name__ == "__main__":
    unittest.main(verbosity=2)
