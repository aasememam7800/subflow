# -*- coding: utf-8 -*-
"""رسالة "نسخة تانية مفتوحة" لازم تطلع بثيم البرنامج، مش مستطيل أبيض.

الإقلاع بيرفع رسالة على المستخدم لما تكون فيه نسخة تانية ماسكة الجلسة. الرسالة
دي كانت بتطلع قبل theme.apply، فتطلع بصندوق النظام الفاتح فوق برنامج غامق.
الترتيب هو الإصلاح، والاختبار هنا بيقيس اللي المستخدم بيشوفه: بكسلات الصندوق
نفسه وقت ما بيتفتح، مش إن دالة الثيم اتنادت في مكان ما.

اختبار "اتنادت" كان هيبقى أخضر والإصلاح مش موجود: الترتيب ممكن يتغيّر والدالة
تفضل موجودة. اللي مش ممكن يعدّي هو صندوق فاتح.
"""
import os
import statistics
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtGui, QtWidgets  # noqa: E402

import engine  # noqa: E402
import i18n  # noqa: E402
import subflow_qt_main  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt.strings import tr  # noqa: E402

QMessageBoxBase = QtWidgets.QMessageBox
# الثيم الغامق bg = #151617 (سطوع 0.09)، والفاتح #f5f3f1 (0.95)، وصندوق مش
# متلوّن #efefef (0.94). الحد في النص بينهم، مش قريب من أي واحد.
DARK_CUTOFF = 0.35


def luminance(color):
    return 0.2126 * color.redF() + 0.7152 * color.greenF() + 0.0722 * color.blueF()


def seen_luminance(box):
    """وسط سطوع بكسلات الصندوق اللي اترسم فعلًا."""
    image = box.grab().toImage()
    step_y = max(1, image.height() // 12)
    step_x = max(1, image.width() // 12)
    values = []
    for y in range(2, image.height() - 2, step_y):
        for x in range(2, image.width() - 2, step_x):
            values.append(luminance(image.pixelColor(x, y)))
    return statistics.median(values)


class StartupThemeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def setUp(self):
        self._style = self.app.style().objectName()
        self._palette = QtGui.QPalette(self.app.palette())
        self._qss = self.app.styleSheet()
        self.addCleanup(self.restore_look)

    def restore_look(self):
        self.app.setStyleSheet("")
        self.app.setStyle(self._style or "Fusion")
        self.app.setPalette(self._palette)
        self.app.setStyleSheet(self._qss)

    def start_unthemed(self):
        """أول لحظة بعد QApplication: لا ثيم ولا ستايل شيت."""
        self.app.setStyle("Fusion")
        self.app.setStyleSheet("")
        self.app.setPalette(self.app.style().standardPalette())
        self.assertGreater(
            luminance(self.app.palette().color(QtGui.QPalette.Window)), 0.5,
            "the app was already themed before the test ran, so a light box proves nothing")

    def startup_second_copy(self, dark):
        """يشغّل الإقلاع الحقيقي على مسار "نسخة تانية مفتوحة" ويسجّل الصندوق."""
        app = self.app
        shown = []
        saved = []

        def patch(target, name, value):
            saved.append((target, name, getattr(target, name)))
            setattr(target, name, value)

        class Box(QMessageBoxBase):
            @staticmethod
            def information(parent, title, text, *args, **kwargs):
                box = QMessageBoxBase(parent)
                box.setWindowTitle(title)
                box.setText(text)
                box.setIcon(QMessageBoxBase.Information)
                box.setStandardButtons(QMessageBoxBase.Ok)
                box.show()
                app.processEvents()
                shown.append({"text": text, "brightness": seen_luminance(box)})
                box.close()
                return QMessageBoxBase.Ok

        class App:
            @staticmethod
            def setHighDpiScaleFactorRoundingPolicy(policy):
                return None

            def __call__(self, argv):
                return AppProxy(app)

        class AppProxy:
            """الـQApplication الحقيقي، وexec بترجع فورًا: الاختبار مش هيفتح برنامج."""

            def __init__(self, real):
                self._real = real

            def __getattr__(self, name):
                return getattr(self._real, name)

            def exec(self):
                return 0

        argv = sys.argv
        excepthook = sys.excepthook
        try:
            patch(QtWidgets, "QMessageBox", Box)
            patch(QtWidgets, "QApplication", App())
            patch(engine, "start_log", lambda: None)
            patch(engine, "log", lambda text: None)
            patch(engine, "load_settings",
                  lambda: {"ui_language": "ar", "dark": dark, "font_scale": 100})
            patch(engine, "claim_session", lambda: False)
            patch(engine, "raise_other_window", lambda wait=None: False)
            sys.argv = ["subflow_qt_main.py"]
            subflow_qt_main.main()
        finally:
            sys.argv = argv
            sys.excepthook = excepthook
            for target, name, value in reversed(saved):
                setattr(target, name, value)
        return shown

    def test_the_already_open_box_is_dark_when_the_app_is_dark(self):
        self.start_unthemed()
        shown = self.startup_second_copy(dark=True)
        self.assertEqual(len(shown), 1, "the user is told once, not never and not twice")
        self.assertEqual(shown[0]["text"], tr("already_open_manual"))
        self.assertLess(
            shown[0]["brightness"], DARK_CUTOFF,
            "the box the user sees at startup is light (brightness %.2f, dark theme is 0.09): "
            "it was shown before the theme was applied" % shown[0]["brightness"])

    def test_the_already_open_box_follows_a_light_theme(self):
        """حارس ضد الإصلاح الغلط: صندوق غامق على برنامج فاتح نفس الغلطة بالعكس."""
        self.start_unthemed()
        shown = self.startup_second_copy(dark=False)
        self.assertEqual(len(shown), 1)
        self.assertGreater(shown[0]["brightness"], 0.5)


if __name__ == "__main__":
    unittest.main()
