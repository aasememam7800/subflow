# -*- coding: utf-8 -*-
'''تحرير نافذة الاختبار: close() بيسيبها حيّة، destroy() بيحرّرها هي وأولادها.

الفرق ده هو السبب اللي #190 موجود عشانه: كل تست كان بيسيب نافذة كاملة مسجّلة
في QApplication، والعداد بيطلع من 0 لآلاف. الاختبار هنا بيقيس الفرق نفسه،
مش عدد الويدجت في تشغيل كامل، عشان يبقى دليل مباشر على إن الدالة بتعمل اللي
اسمها بيقوله.
'''
import os
import sys
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtWidgets  # noqa: E402
    from shiboken6 import isValid  # noqa: E402

    from qt_teardown import destroy  # noqa: E402
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, 'PySide6 is not installed')
class TeardownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def window(self):
        window = QtWidgets.QMainWindow()
        window.setCentralWidget(QtWidgets.QWidget(window))
        window.centralWidget().setObjectName('inside')
        window.show()
        self.app.processEvents()
        return window

    def busy_window(self):
        """نافذة بنفس عقد MainWindow: شغالة، والسؤال بيرجع «لأ» زي مستخدم رافض."""
        class BusyWindow(QtWidgets.QMainWindow):
            _standing_down = False
            busy = True

            def __init__(self):
                super().__init__()
                self.asked = []
                self.setCentralWidget(QtWidgets.QWidget(self))

            def ask_quit(self):
                self.asked.append(True)
                return False

            def closeEvent(self, event):
                # نفس السطور اللي في subflow_qt/window.py:2392-2395
                if self.busy and not self._standing_down and not self.ask_quit():
                    event.ignore()
                    return
                super().closeEvent(event)

        window = BusyWindow()
        window.show()
        self.app.processEvents()
        return window

    def test_close_alone_leaves_the_object_alive(self):
        """ده اللي كان بيحصل: close() بيخفي النافذة بس، الـC++ object فاضل."""
        window = self.window()
        window.close()
        self.app.processEvents()
        self.assertTrue(isValid(window))
        window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)

    def test_destroy_frees_the_widget_and_its_children(self):
        window = self.window()
        child = window.centralWidget()
        destroy(window)
        self.assertFalse(isValid(window), 'destroy left the window alive')
        self.assertFalse(isValid(child), 'destroy left the child alive')

    def test_teardown_never_asks_while_the_window_is_busy(self):
        """التحرير مش إغلاق من المستخدم: ما بيسألش، بيوقف الشغل ويقفل.

        العقد ده منسوخ من `MainWindow.closeEvent` -> `_close_app`: الشغل شغال
        يعني سؤال قبل الإغلاق. في تشغيل اختبار مفيش حد يجاوب، فالسؤال بيعمل
        تعليق أبدي بدل فشل - وده اللي حصل على ويندوز في شظية #173.
        """
        window = self.busy_window()
        destroy(window)
        self.assertEqual(window.asked, [],
                         'teardown asked the quit question; on a runner that blocks forever')
        self.assertFalse(isValid(window), 'the busy window survived teardown')

    def test_destroy_is_safe_on_a_widget_that_is_already_gone(self):
        window = self.window()
        destroy(window)
        destroy(window)          # مش بيرمي، ومش محتاج حماية من اللي بينادي


if __name__ == '__main__':
    unittest.main(verbosity=2)
