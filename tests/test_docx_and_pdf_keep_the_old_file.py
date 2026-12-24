# -*- coding: utf-8 -*-
"""تصدير Word/PDF: قفل في النص بيسيب الملف القديم زي ما هو، مش ملف مقطوع.

`exports.write_docx` كان بيفتح `ZipFile(path, "w")` على الهدف نفسه: الأرشيف
بيتكتب على الملف القديم خطوة بخطوة، فأي فشل في النص بيسيب ملف Word مقطوع مكان
ملف كان سليم. `write_pdf` بيكتب على المسار بنفس الطريقة.

الاختبار بيدخل من الباب: `exports.write_docx` نفسه، على ملف موجود، والكتابة
بتفشل في نصها.
"""
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import exports  # noqa: E402

ROWS = [[0.0, 2.0, "hello"], [3.0, 5.0, "world"]]
OLD = b"the old document, which a failed export must not touch"


class DocxKeepsTheOldFileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "subs.docx")
        with open(self.path, "wb") as handle:
            handle.write(OLD)

    def test_a_failure_inside_the_archive_leaves_the_old_file_byte_for_byte(self):
        real = zipfile.ZipFile.writestr
        calls = {"n": 0}

        def failing(bundle, name, data, *args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 3:
                raise OSError("disk went away")
            return real(bundle, name, data, *args, **kwargs)

        zipfile.ZipFile.writestr = failing
        try:
            with self.assertRaises(OSError):
                exports.write_docx(self.path, ROWS, title="t")
        finally:
            zipfile.ZipFile.writestr = real

        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), OLD,
                             "a failed export replaced the old document")
        leftovers = [name for name in os.listdir(self.folder) if name != "subs.docx"]
        self.assertEqual(leftovers, [], "a temp file was left beside the document")

    def test_a_complete_export_replaces_the_file_with_a_real_archive(self):
        exports.write_docx(self.path, ROWS, title="t")
        with zipfile.ZipFile(self.path) as bundle:
            names = bundle.namelist()
        self.assertIn("word/document.xml", names)
        self.assertIn("[Content_Types].xml", names)
        self.assertNotEqual(os.path.getsize(self.path), len(OLD))


class PdfKeepsTheOldFileTests(unittest.TestCase):
    """fpdf2 و python-bidi من requirements.txt: التصدير لـPDF مش بيشتغل من غيرهم،
    فالاختبار بيفشل لو مش موجودين بدل ما يعدّي من غير ما يجرّب حاجة."""

    def setUp(self):
        try:
            import fpdf  # noqa: F401
        except Exception as error:
            self.fail("fpdf2 is a release dependency (requirements.txt) and the PDF "
                      "export cannot run without it: %s" % error)
        self.assertTrue(exports._find_font()[0],
                        "no Arabic-capable font on this machine, so the PDF export "
                        "cannot produce a file and this test would prove nothing")
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "subs.pdf")
        with open(self.path, "wb") as handle:
            handle.write(OLD)

    def test_a_failure_while_writing_the_pdf_leaves_the_old_file(self):
        import fpdf

        real = fpdf.FPDF.output

        def failing(self, name="", *args, **kwargs):
            if isinstance(name, str) and name:
                with open(name, "wb") as handle:
                    handle.write(b"%PDF-1.4 half")
            raise RuntimeError("the pdf writer died")

        fpdf.FPDF.output = failing
        try:
            with self.assertRaises(RuntimeError):
                exports.write_pdf(self.path, ROWS, title="t")
        finally:
            fpdf.FPDF.output = real

        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), OLD,
                             "a failed pdf export replaced the old file")
        leftovers = [name for name in os.listdir(self.folder) if name != "subs.pdf"]
        self.assertEqual(leftovers, [], "a temp file was left beside the pdf")


if __name__ == "__main__":
    unittest.main(verbosity=2)
