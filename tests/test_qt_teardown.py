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

    def test_destroy_is_safe_on_a_widget_that_is_already_gone(self):
        window = self.window()
        destroy(window)
        destroy(window)          # مش بيرمي، ومش محتاج حماية من اللي بينادي


if __name__ == '__main__':
    unittest.main(verbosity=2)
