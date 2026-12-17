# -*- coding: utf-8 -*-
"""سؤال الترميز: القراءتين معروضتين، والاختيار بيتحفظ للملف.

الحالة دي هي بديل الرفض والتخمين: ملف زي «ÆØ,x» بيتقرا حروف لاتينية وحروف
عربية، ومفيش دليل في الملف يحسم - فالمستخدم يشوف الاتنين ويختار.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from PySide6 import QtWidgets
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False

import memory_io  # noqa: E402


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class EncodingDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()

    def error(self):
        return memory_io.EncodingNeeded(
            ["cp1252", "cp1256"],
            {"cp1252": ["ÆØ,x", "ß,ss"], "cp1256": ["ئط,x", "ك,ss"]},
            "case.csv")

    def test_both_readings_are_shown_and_one_is_chosen(self):
        from subflow_qt.pages import EncodingDialog
        dialog = EncodingDialog(self.error())
        texts = [edit.toPlainText() for edit in dialog.findChildren(QtWidgets.QPlainTextEdit)]
        self.assertTrue(any("ÆØ,x" in text for text in texts), texts)
        self.assertTrue(any("ئط,x" in text for text in texts), texts)
        self.assertEqual(dialog.choice, "")
        dialog.choose("cp1256")
        self.assertEqual(dialog.choice, "cp1256")

    def test_the_error_names_the_candidates_for_a_batch_run(self):
        message = str(self.error())
        self.assertIn("cp1252", message)
        self.assertIn("cp1256", message)


if __name__ == "__main__":
    unittest.main()
