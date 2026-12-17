# -*- coding: utf-8 -*-
"""The PDF export must not write a page it cannot draw.

FPDF draws nothing for a character the font has no glyph for, and it does not
raise: the line is simply missing from a file that reports success. These tests
hold the export to knowing that before it writes. The refusal has to name the
script, and the same call has to succeed when the font does cover the text, so
the refusal is about the missing glyphs and not about writing at all.
"""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import exports  # noqa: E402

def app_font():
    """The font the exporter itself would pick on this machine.

    The assertions below are about the font the app will actually use, not about
    a font chosen to make the test pass, so they hold on Windows and on Linux
    without skipping anywhere.
    """
    path, _name = exports._find_font()
    return path


def coverage_of(text):
    """A fake font that can draw exactly these characters."""
    return frozenset(ord(char) for char in text)


class ScriptDetectionTests(unittest.TestCase):
    def test_latin_text_names_no_foreign_script(self):
        self.assertEqual(exports.scripts_in_text("Hello, world. 123"), set())

    def test_each_script_is_named(self):
        self.assertEqual(exports.scripts_in_text("مرحبا"), {"Arabic"})
        self.assertEqual(exports.scripts_in_text("नमस्ते"), {"Devanagari"})
        self.assertEqual(exports.scripts_in_text("你好"), {"CJK"})
        self.assertEqual(exports.scripts_in_text("こんにちは"), {"CJK"})
        self.assertEqual(exports.scripts_in_text("안녕하세요"), {"CJK"})
        self.assertEqual(exports.scripts_in_text("שלום"), {"Hebrew"})
        self.assertEqual(exports.scripts_in_text("Привет"), {"Cyrillic"})

    def test_mixed_text_names_every_script(self):
        self.assertEqual(exports.scripts_in_text("مرحبا नमस्ते 你好"),
                         {"Arabic", "Devanagari", "CJK"})


class CoverageTests(unittest.TestCase):
    def test_a_script_the_font_cannot_draw_is_reported_by_name(self):
        with patch.object(exports, "_font_codepoints", return_value=coverage_of("Aa ")):
            self.assertEqual(exports.unrenderable_scripts("Aa 你好", "fake.ttf"), ["CJK"])
            self.assertEqual(exports.unrenderable_scripts("Aa", "fake.ttf"), [])

    def test_every_missing_script_is_named_once(self):
        with patch.object(exports, "_font_codepoints", return_value=coverage_of("Aa ")):
            self.assertEqual(
                exports.unrenderable_scripts("Aa नमस्ते 你好", "fake.ttf"),
                ["CJK", "Devanagari"])

    def test_a_font_that_cannot_be_read_is_not_accused(self):
        with patch.object(exports, "_font_codepoints", return_value=None):
            self.assertEqual(exports.unrenderable_scripts("你好", "fake.ttf"), [])

    def test_a_real_font_reports_what_it_cannot_draw(self):
        font = app_font()
        self.assertTrue(font, "the exporter must find a font on this machine")
        # The font the app picks carries Latin and Arabic on both Windows and
        # Linux, and neither candidate family carries CJK glyphs.
        self.assertEqual(exports.unrenderable_scripts("Hello مرحبا", font), [])
        self.assertEqual(exports.unrenderable_scripts("你好", font), ["CJK"])


class RefusalTests(unittest.TestCase):
    def setUp(self):
        try:
            import fpdf  # noqa: F401
            import arabic_reshaper  # noqa: F401
            from bidi.algorithm import get_display  # noqa: F401
        except Exception:
            self.skipTest("PDF export needs fpdf2 and arabic-reshaper")

    def test_a_pdf_that_would_lose_lines_is_refused_and_not_written(self):
        folder = tempfile.mkdtemp()
        target = os.path.join(folder, "out.pdf")
        with patch.object(exports, "_find_font", return_value=("fake.ttf", "FakeFont")), \
                patch.object(exports, "_font_codepoints", return_value=coverage_of("Aa ")):
            with self.assertRaises(exports.PdfFontCoverageError) as caught:
                exports.write_pdf(target, [[0.0, 1.0, "Aa 你好"]], title="Mixed")
        self.assertIn("CJK", str(caught.exception))
        self.assertIn("FakeFont", str(caught.exception))
        self.assertFalse(os.path.exists(target), "a refused export must leave no file behind")

    def test_the_refusal_names_every_script_it_cannot_draw(self):
        folder = tempfile.mkdtemp()
        target = os.path.join(folder, "out.pdf")
        with patch.object(exports, "_find_font", return_value=("fake.ttf", "FakeFont")), \
                patch.object(exports, "_font_codepoints", return_value=coverage_of("Aa ")):
            with self.assertRaises(exports.PdfFontCoverageError) as caught:
                exports.write_pdf(target, [[0.0, 1.0, "Aa नमस्ते"], [1.0, 2.0, "你好"]])
        message = str(caught.exception)
        self.assertIn("Devanagari", message)
        self.assertIn("CJK", message)

    def test_the_same_export_is_written_when_the_font_covers_the_text(self):
        # Negative control for the two refusals above: same call, same rows,
        # the font the app picks can draw them, and the file is written.
        self.assertTrue(app_font(), "the exporter must find a font on this machine")
        folder = tempfile.mkdtemp()
        target = os.path.join(folder, "out.pdf")
        exports.write_pdf(target, [[0.0, 1.0, "Hello مرحبا"]], title="Covered")
        self.assertTrue(os.path.exists(target))
        self.assertGreater(os.path.getsize(target), 0)


if __name__ == "__main__":
    unittest.main()
