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
class TheToolsStripChecksOffTheUiThread(unittest.TestCase):
    """الباب التاني لنفس العيب: شريط الأدوات فوق، اللي بيتبني مع النافذة.

    `ToolsStrip.refresh` بينادي `check_status` كمان - عند البناء، وبعد كل
    تغيير لغة، وبعد كل إصلاح. كان بيتنفّذ على خيط الواجهة، فالنافذة كانت
    بتقف عند الفتح وعند تغيير اللغة.
    """

    @classmethod
    def setUpClass(cls):
        import i18n
        from PySide6 import QtWidgets
        cls.i18n = i18n
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def test_building_the_strip_checks_on_another_thread(self):
        from subflow_qt.statusstrip import ToolsStrip
        threads = []
        engine = FakeEngine()

        def check():
            threads.append(threading.current_thread())
            return [{"key": "ffmpeg", "label": "ffmpeg", "value": "1", "state": "ok"}]

        engine.check_status = check
        strip = ToolsStrip(engine)              # الباب: بناء الشريط
        self.addCleanup(destroy, strip)
        self.assertTrue(wait_until(self.app, lambda: threads, timeout=10),
                        "building the strip never checked the tools")
        self.assertIsNot(threads[0], threading.main_thread(),
                         "the strip's tool check ran on the UI thread")

    def test_a_language_change_checks_on_another_thread_and_still_warns(self):
        from subflow_qt.statusstrip import ToolsStrip
        threads = []
        engine = FakeEngine()

        def check():
            threads.append(threading.current_thread())
            return [{"key": "ffmpeg", "label": "ffmpeg", "value": "not found",
                     "state": "missing"}]

        engine.check_status = check
        strip = ToolsStrip(engine)
        self.addCleanup(destroy, strip)
        self.assertTrue(wait_until(self.app, lambda: len(threads) >= 1, timeout=10))
        threads[:] = []
        strip.retranslate()                     # تغيير اللغة بيعيد الفحص
        self.assertTrue(wait_until(self.app, lambda: threads, timeout=10),
                        "a language change no longer re-checks the tools")
        self.assertIsNot(threads[0], threading.main_thread(),
                         "the language-change check ran on the UI thread")
        self.assertTrue(wait_until(self.app, lambda: strip.isVisible(), timeout=10),
                        "the warning about the missing tool never appeared")
        self.assertIn("ffmpeg", strip.text.text())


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
