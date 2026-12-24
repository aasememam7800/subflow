# -*- coding: utf-8 -*-
"""نافذة فيها شغل في خيط: القفل ما بيجمّدش الواجهة، وما بيقفلش على الشغل.

العيب اللي الاختبار بيمسكه: `_BusyPageDialog.closeEvent` كان بيستنى ٨ ثواني على
خيط الواجهة (فالنافذة بتتجمد قبل السؤال) وبعدين يقفل برضه (فالخيط بيفضل شغال
بعد ما النافذة تختفي).

الاختبار بيدخل من الباب: عامل حقيقي ما بيوقفش، وضغطة قفل على نافذة ظاهرة،
والسؤال، وكل اختيار من الاتنين.
"""
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

from subflow_qt import window as window_module  # noqa: E402


if HAVE_QT:
    class StubbornWorker(QtCore.QThread):
        """عامل حقيقي بيلفّ لحد ما يتقاله يقف - والطلب بيتجاهله.

        العامل اللي ما بيستجيبش للطلب هو الحالة اللي القفل القديم كان بيقفل
        عليها. الاختبار بيسيبه شغال فعلًا، مش بيدّعي إنه شغال.
        """

        def __init__(self):
            super(StubbornWorker, self).__init__()
            self.stop_requested = 0
            self.really_stop = False

        def run(self):
            # بيلفّ لحد ما الاختبار نفسه يقفل العملية: العامل «ما بيستجيبش» لطلب
            # الإلغاء، لكن الاختبار لازم يقدر يخلص
            while not self.really_stop:
                time.sleep(0.01)

    class BusyPage(QtWidgets.QWidget):
        """صفحة بخيط حقيقي: `is_busy` من الخيط نفسه، و`cancel` بتسجّل الطلب."""

        def __init__(self):
            super(BusyPage, self).__init__()
            self.runner = StubbornWorker()
            self.runner.start()
            self.cancelled = 0
            self.status = QtWidgets.QLabel(self)

        def is_busy(self):
            return self.runner.isRunning()

        def cancel(self):
            self.cancelled += 1


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class BusyPageCloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def tearDown(self):
        for page in getattr(self, "_pages", []):
            runner = getattr(page, "runner", None)
            if runner is not None:
                runner.really_stop = True
                if not runner.wait(2000):
                    runner.terminate()
                    runner.wait(2000)

    def dialog(self, page, grace_ms=None):
        self._pages = getattr(self, "_pages", [])
        self._pages.append(page)
        if grace_ms is not None:
            original = window_module.CLOSE_GRACE_MS
            window_module.CLOSE_GRACE_MS = grace_ms
            self.addCleanup(setattr, window_module, "CLOSE_GRACE_MS", original)
        dialog = window_module._BusyPageDialog(page)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_the_close_does_not_block_the_ui_thread(self):
        page = BusyPage()
        dialog = self.dialog(page)
        dialog.ask_wait_or_force = lambda: False      # «استنى»، والسؤال مش هو المقيس هنا
        dialog.show()
        started = time.time()
        dialog.reject()
        self.app.processEvents()
        spent = time.time() - started
        self.assertLess(spent, 0.5,
                        "the close blocked the UI thread for %.2f s on a stuck worker" % spent)
        self.assertTrue(dialog.isVisible(), "the window closed over a running worker")
        self.assertEqual(page.cancelled, 0,
                         "the work was asked to stop before the person chose anything")

    def test_waiting_keeps_the_window_open_and_the_work_running(self):
        page = BusyPage()
        dialog = self.dialog(page, grace_ms=150)
        asked = []
        dialog.ask_wait_or_force = lambda: asked.append(True) or False
        dialog.show()
        dialog.reject()
        self.assertTrue(self.wait_for(lambda: asked), "the prompt never appeared")
        self.assertTrue(dialog.isVisible(), "the window closed although the person chose to wait")
        self.assertTrue(page.runner.isRunning(), "the work was stopped although the person chose to wait")
        self.assertEqual(page.cancelled, 0,
                         "\"Wait\" was promised but the work had already been asked to stop")

    def test_closing_anyway_cancels_the_work_and_says_so(self):
        page = BusyPage()
        dialog = self.dialog(page, grace_ms=150)
        dialog.ask_wait_or_force = lambda: True
        dialog.show()
        dialog.reject()
        self.assertTrue(self.wait_for(lambda: page.cancelled >= 1),
                        "the force close did not ask the work to stop")
        self.assertTrue(self.wait_for(lambda: not dialog.isVisible()),
                        "the force close did not close the window")

    def test_a_programmatic_close_is_refused_without_a_prompt(self):
        page = BusyPage()
        dialog = self.dialog(page)
        asked = []
        dialog.ask_wait_or_force = lambda: asked.append(True) or True
        dialog.show()
        dialog.close_programmatically()
        self.app.processEvents()
        self.assertTrue(dialog.isVisible(), "a programmatic close closed over a running worker")
        self.assertEqual(asked, [], "a prompt nobody can answer was opened")
        self.assertIn("ما بتقفلش", page.status.text(),
                      "the refused close did not say why on the page")

    def test_an_idle_page_closes_without_asking(self):
        class Idle(QtWidgets.QWidget):
            def __init__(self):
                super(Idle, self).__init__()
                self.cancelled = 0

            def is_busy(self):
                return False

            def cancel(self):
                self.cancelled += 1

        page = Idle()
        dialog = self.dialog(page)
        asked = []
        dialog.ask_wait_or_force = lambda: asked.append(True) or True
        dialog.show()
        dialog.close()
        self.app.processEvents()
        self.assertFalse(dialog.isVisible(), "an idle window did not close")
        self.assertEqual(asked, [], "an idle window asked a question")
        self.assertEqual(page.cancelled, 0, "an idle window asked the work to stop")

    def test_the_question_is_the_one_a_person_reads(self):
        page = BusyPage()
        dialog = self.dialog(page)
        box, wait, force = dialog._build_the_question()
        self.addCleanup(box.deleteLater)
        self.assertIs(box.defaultButton(), wait,
                      "the default button is not Wait, so Enter closes over the work")
        self.assertIs(box.escapeButton(), wait,
                      "Escape does not map to Wait, so the safe key is not the safe choice")
        self.assertEqual(wait.text(), "استنى")
        self.assertEqual(force.text(), "اقفل غصب (الشغل هيتلغى)")
        self.assertIn("هيتلغى", box.text(),
                      "the question does not say the work would be cancelled")

    def wait_for(self, condition, seconds=5.0):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.processEvents()
            if condition():
                return True
            time.sleep(0.02)
        return False


WINDOWS = sys.platform.startswith("win")


@unittest.skipUnless(
    WINDOWS,
    "the X is a spontaneous close event, and a spontaneous close event needs a "
    "real window system: this platform cannot deliver one, so the case is not "
    "run here rather than being covered by inference")
class TheXButtonTests(unittest.TestCase):
    """زرار X نفسه: حدث قفل من نظام النوافذ، مش نداء على `close()`.

    الفرق مش شكلي: `event.spontaneous()` هو اللي بيفرّق بين «بني آدم طلب
    القفل» و«حاجة برمجية طلبته». الاختبارات التانية بتوصل لباب Escape، وده
    الباب اللي كل الناس بتستعمله.
    """

    WM_CLOSE = 0x0010

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def tearDown(self):
        for page in getattr(self, "_pages", []):
            runner = getattr(page, "runner", None)
            if runner is not None:
                runner.really_stop = True
                if not runner.wait(2000):
                    runner.terminate()
                    runner.wait(2000)

    def dialog(self, page, grace_ms=150):
        self._pages = getattr(self, "_pages", [])
        self._pages.append(page)
        original = window_module.CLOSE_GRACE_MS
        window_module.CLOSE_GRACE_MS = grace_ms
        self.addCleanup(setattr, window_module, "CLOSE_GRACE_MS", original)
        dialog = window_module._BusyPageDialog(page)
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        self.assertTrue(self.wait_for(lambda: dialog.isVisible()))
        return dialog

    def press_the_x(self, dialog):
        """WM_CLOSE على الشباك الحقيقي: نفس اللي بيحصل لما حد يدوس X."""
        import ctypes
        ctypes.windll.user32.PostMessageW(int(dialog.winId()), self.WM_CLOSE, 0, 0)

    def test_the_x_asks_and_waiting_keeps_the_window_and_the_work(self):
        page = BusyPage()
        dialog = self.dialog(page)
        asked = []
        dialog.ask_wait_or_force = lambda: asked.append(True) or False
        self.press_the_x(dialog)
        self.assertTrue(self.wait_for(lambda: asked),
                        "the X did not ask. Close event that arrived: %r" % (dialog._last_close,))
        self.assertTrue(dialog.isVisible(), "the window closed although the person chose to wait")
        self.assertTrue(page.runner.isRunning(), "the work was stopped although the person chose to wait")

    def test_the_x_with_close_anyway_cancels_the_work_and_closes(self):
        page = BusyPage()
        dialog = self.dialog(page)
        asked = []
        dialog.ask_wait_or_force = lambda: asked.append(True) or True
        self.press_the_x(dialog)
        self.assertTrue(self.wait_for(lambda: asked),
                        "the X did not ask. Close event that arrived: %r" % (dialog._last_close,))
        self.assertTrue(self.wait_for(lambda: page.cancelled >= 1),
                        "the force close did not ask the work to stop")
        self.assertTrue(self.wait_for(lambda: not dialog.isVisible()),
                        "the force close did not close the window")

    def wait_for(self, condition, seconds=10.0):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.processEvents()
            if condition():
                return True
            time.sleep(0.02)
        return False


if __name__ == "__main__":
    unittest.main(verbosity=2)
