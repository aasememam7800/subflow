# -*- coding: utf-8 -*-
"""PDF output layout with real FPDF, both with and without HarfBuzz."""
import sys
import tempfile
import unicodedata
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from fpdf import FPDF

import exports


class PdfLayout(unittest.TestCase):
    def render(self, text, native):
        # Record FPDF's final line fragments, not the input to cell() or
        # multi_cell(), and let the real renderer write them to the PDF.
        drawn = []

        class RecordingPDF(FPDF):
            def _render_styled_text_line(self, text_line, h=None, *args, **kwargs):
                if h == 6:
                    drawn.append(("".join(fragment.string for fragment in text_line.fragments),
                                  self.y, text_line.text_width,
                                  self.epw - 2 * self.c_margin, bool(self.text_shaping)))
                return super()._render_styled_text_line(text_line, h, *args, **kwargs)

        if native:
            import uharfbuzz  # noqa: F401; the Windows build must test this path
        modules = {} if native else {"uharfbuzz": None}
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, modules), \
                patch("fpdf.FPDF", RecordingPDF):
            target = Path(folder) / "sample.pdf"
            self.assertTrue(exports.pdf_available())
            exports.write_pdf(str(target), [[0, 2, text]])
            self.assertTrue(target.read_bytes().startswith(b"%PDF-"))
        self.assertTrue(drawn)
        for _, _, width, limit, _ in drawn:
            self.assertLessEqual(width, limit + 0.01)
        self.assertEqual([line[1] for line in drawn], sorted({line[1] for line in drawn}))
        return drawn

    def test_long_arabic_cue_wraps_in_logical_order(self):
        text = "بداية " + "الكلمات الأولى " * 18 + "نهاية"
        for native in (True, False):
            with self.subTest(native=native):
                lines = self.render(text, native)
                self.assertGreater(len(lines), 1)
                first, last = (unicodedata.normalize("NFKC", row[0]) for row in (lines[0], lines[-1]))
                if native:
                    self.assertTrue(first.startswith("بداية "))
                    self.assertTrue(last.endswith("نهاية"))
                else:
                    self.assertTrue(first.endswith("ةيادب"))
                    self.assertTrue(last.startswith("ةياهن"))

    def test_explicit_line_breaks_survive(self):
        for native in (True, False):
            with self.subTest(native=native):
                lines = self.render("First source line.\r\nSecond source line.", native)
                self.assertEqual([line[0] for line in lines],
                                 ["First source line.", "Second source line."])

    def test_arabic_vowel_marks_survive(self):
        text = "إِنَّ اللُّغَةَ الْعَرَبِيَّةَ جَمِيلَةٌ."

        def marks(value):
            return Counter(c for c in value if unicodedata.category(c) == "Mn")

        for native in (True, False):
            with self.subTest(native=native):
                [(rendered, _, _, _, shaping)] = self.render(text, native)
                self.assertEqual(marks(rendered), marks(text))
                self.assertEqual(shaping, native)
                if native:
                    # FPDF needs logical characters to apply mark-to-base
                    # and mark-to-mark positioning from the selected font.
                    self.assertEqual(rendered, text)

    def test_mixed_cue_does_not_fuse_its_lines_or_move_punctuation(self):
        arabic, english = "النصف الأول بالعربية.", "The second line is in English."
        for native in (True, False):
            with self.subTest(native=native):
                lines = self.render(arabic + "\n" + english, native)
                self.assertEqual(len(lines), 2)
                first, second = lines
                # The fallback feeds a visual RTL line to FPDF, while
                # HarfBuzz is given the original logical RTL line.
                self.assertTrue(first[0].endswith(".") if native else first[0].startswith("."))
                self.assertEqual(second[0], english)
