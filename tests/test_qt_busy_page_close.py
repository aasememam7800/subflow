# -*- coding: utf-8 -*-
"""نافذة فيها شغل في خيط: القفل ما بيقفلش على الخيط، وبيقول للمستخدم إيه اللي شغال.

العيب اللي الاختبار بيمسكه: `_BusyPageDialog.closeEvent` كان بيستنى ٨ ثواني
وبعدين يقفل برضه، سواء الخيط وقف أو لأ. النافذة تقفل والخيط لسه شغال: العملية
تفضل عايشة من غير نافذة، أو تكسر عند الخروج، والشغل اللي في الخيط يضيع.

الاختبار بيدخل من الباب: حدث قفل حقيقي على نافذة حقيقية، وصفحة خيطها ما بيوقفش.
"""
import os
import sys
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


class StuckPage(object):
    """صفحة خيطها ما بيوقفش: كل نداء انتظار بيرجع False."""

    def __init__(self, stops=False):
        self.stops = stops
        self.waited = []
        self.thread = object()          # الخيط نفسه: لازم يفضل في إيد الصفحة

    def is_busy(self):
        return True

    def wait_for_thread(self, timeout_ms=8000):
        self.waited.append(timeout_ms)
        return self.stops


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class BusyPageCloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def dialog(self, page):
        dialog = window_module._BusyPageDialog(page)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_a_close_over_a_thread_that_did_not_stop_leaves_the_window_open(self):
        page = StuckPage(stops=False)
        dialog = self.dialog(page)
        dialog.show()
        closed = []
        dialog.finished.connect(lambda result: closed.append(result))

        dialog.close()                    # حدث قفل حقيقي، مش نداء على الدالة
        self.app.processEvents()

        self.assertTrue(dialog.isVisible(),
                        "the window closed over a thread that never stopped")
        self.assertEqual(closed, [], "the window reported itself closed")
        self.assertEqual(page.waited, [window_module.CLOSE_GRACE_MS],
                         "the close did not wait the full grace before deciding")
        self.assertIsNotNone(page.thread,
                             "the thread was dropped by the window that refused to close")

    def test_a_close_after_the_thread_stopped_closes_the_window(self):
        page = StuckPage(stops=True)
        dialog = self.dialog(page)
        dialog.show()
        dialog.close()
        self.app.processEvents()
        self.assertFalse(dialog.isVisible(), "a stopped thread still blocked the close")
        self.assertEqual(page.waited, [window_module.CLOSE_GRACE_MS])

    def test_an_idle_page_closes_without_waiting(self):
        class Idle(object):
            def __init__(self):
                self.waited = []

            def is_busy(self):
                return False

            def wait_for_thread(self, timeout_ms=8000):
                self.waited.append(timeout_ms)
                return True

        page = Idle()
        dialog = self.dialog(page)
        dialog.show()
        dialog.close()
        self.app.processEvents()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(page.waited, [], "an idle window waited on a thread it has not got")

    def test_a_person_choosing_to_wait_keeps_the_window_open(self):
        page = StuckPage(stops=False)
        dialog = self.dialog(page)
        dialog.ask_wait_or_force = lambda: False
        self.assertFalse(dialog._close_allowed(True),
                         "the window closed although the person chose to wait")

    def test_a_person_choosing_to_force_closes_over_the_thread(self):
        page = StuckPage(stops=False)
        dialog = self.dialog(page)
        dialog.ask_wait_or_force = lambda: True
        self.assertTrue(dialog._close_allowed(True),
                        "the force choice did not close the window")

    def test_a_programmatic_close_never_asks_and_never_forces(self):
        page = StuckPage(stops=False)
        dialog = self.dialog(page)
        asked = []
        dialog.ask_wait_or_force = lambda: asked.append(True) or True
        self.assertFalse(dialog._close_allowed(False),
                         "a programmatic close forced itself over a running thread")
        self.assertEqual(asked, [], "a dialog nobody can answer was opened")


if __name__ == "__main__":
    unittest.main(verbosity=2)
