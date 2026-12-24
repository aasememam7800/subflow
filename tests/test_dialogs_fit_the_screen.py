# -*- coding: utf-8 -*-
"""نوافذ الترجمة والموسيقى بتفتح جوّه الشاشة، مش أطول منها.

الباب: زرار «الترجمة» أو «الموسيقى» في القايمة الجانبية. النافذتين كانوا
بيتفتحوا بمقاس أدنى ثابت (٧٦٠×٦٢٠ و٥٦٠×٣٢٠)، والنافذة مش بتصغّر عنه، فعلى
شاشة ١٣٦٦×٧٦٨ بمقاس ١٤٠٪ النافذة بتطلع أطول من المساحة المتاحة والزراير
اللي تحت (الإغلاق) بره الشاشة.

الاختبار بيحط شاشة صغيرة قبل ما يفتح النافذة، وبيسأل سؤالين: المقاس الأدنى
جوّه الشاشة، والنافذة بتصغّر (يعني المستخدم يقدر يظبطها بنفسه).
"""
import os
import unittest
from unittest import mock

from test_qt import HAVE_QT, WorkspaceFixture, make_srt

if HAVE_QT:
    from PySide6 import QtCore


# 1366×768 عند 140٪: المساحة المنطقية اللي المستخدم بيشوفها
SMALL = QtCore.QRect(0, 0, 976, 548) if HAVE_QT else None


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class DialogsFitTheScreen(WorkspaceFixture, unittest.TestCase):
    def test_the_translate_dialog_fits_a_small_screen(self):
        engine, window = self.make(lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        with mock.patch.object(type(window), "_available", staticmethod(lambda: SMALL)):
            dialog = window.open_translate(path).parent()
        size = dialog.minimumSize()
        self.assertLessEqual(size.width(), SMALL.width(),
                             "the translate dialog is wider than the screen")
        self.assertLessEqual(size.height(), SMALL.height(),
                             "the translate dialog is taller than the screen, so "
                             "its bottom controls are off it")
        self.assertNotEqual(dialog.minimumSize(), dialog.maximumSize(),
                            "the dialog cannot be resized at all")

    def test_the_music_dialog_fits_a_small_screen(self):
        """حارس: ٥٦٠×٣٢٠ بتدخل في ٩٧٦×٥٤٨ أصلًا، فالحالة دي بتعدّي على القديم كمان.

        قيمتها إنها بتمنع السقف الجديد من إنه يقلب على نافذة صغيرة أصلًا.
        """
        engine, window = self.make(lang="en")
        seen = {}
        with mock.patch.object(type(window), "_available", staticmethod(lambda: SMALL)):
            with mock.patch("PySide6.QtWidgets.QDialog.exec",
                            lambda self: seen.setdefault("dialog", self) and 0):
                window.open_music()
        dialog = seen.get("dialog")
        self.assertIsNotNone(dialog, "the music dialog never opened")
        size = dialog.minimumSize()
        self.assertLessEqual(size.width(), SMALL.width())
        self.assertLessEqual(size.height(), SMALL.height(),
                             "the music dialog is taller than the screen")


if __name__ == "__main__":
    unittest.main(verbosity=2)
