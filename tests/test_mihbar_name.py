# -*- coding: utf-8 -*-
"""الاسم اللي الشخص بيقراه: Mihbar، مش الاسم القديم.

الاسم اتغيّر بقرار صاحبه. وهو علامة تجارية بتتكتب لاتيني في كل مكان، حتى جوه
الجملة العربي، فمفيش نسخة عربية من الاسم في نصوص الواجهة.

الاختبار ده مش بيتأكد إن الملف بيتقرا: بيتأكد إن مفيش سطر واحد في جدول النصوص
ولا في عنوان النافذة ولا في عنوان صناديق الرسايل رجع للاسم القديم. لو حد رجّع
سطر واحد، أو رجّع العنوان، بيفشل.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402

from subflow_qt import UI_NAME, UI_VERSION, strings  # noqa: E402

OLD = "SubFlow"
NEW = "Mihbar"


class InterfaceStringsTest(unittest.TestCase):
    def test_no_interface_string_carries_the_old_name(self):
        offenders = []
        for key, pair in strings._TABLE.items():
            for side in pair:
                if isinstance(side, str) and OLD in side:
                    offenders.append("%s: %s" % (key, side[:70]))
        self.assertEqual([], offenders,
                         "the old name is still in the interface strings")

    def test_the_strings_that_name_the_product_name_the_new_one(self):
        naming = [key for key, pair in strings._TABLE.items()
                  if NEW in pair[0] or NEW in pair[1]]
        self.assertGreaterEqual(len(naming), 10,
                                "almost nothing in the table names the product any more: %r"
                                % (naming,))

    def test_the_interface_identity_is_the_new_brand(self):
        self.assertIn(NEW, UI_NAME)
        self.assertNotIn(OLD, UI_NAME)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WindowTitleTest(WorkspaceFixture, unittest.TestCase):
    def test_the_window_title_is_the_new_brand(self):
        _engine, window = self.make()
        self.assertEqual("%s %s" % (NEW, UI_VERSION), window.windowTitle())
        self.assertNotIn(OLD, window.windowTitle(),
                         "the window title still carries the old name")


if __name__ == "__main__":
    unittest.main(verbosity=2)
