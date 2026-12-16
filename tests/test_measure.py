# -*- coding: utf-8 -*-
"""measure.py: الأرقام اللي بيطلعها لازم تكون حقيقية ومحسوبة، مش تقديرات."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import langs
import measure
import subtitles


def build_srt(path, count=120):
    """ملف طويل: سطور عادية، وسطر طويل، وسطر سريع، وسطر عربي محتاج علامة اتجاه."""
    rows = []
    for index in range(count):
        start = index * 3.0
        rows.append([start, start + 2.5, "This is subtitle line number %d, fairly normal." % index])
    rows[5] = [15.0, 17.5, ("a long sentence of ordinary words " * 4).strip()]  # كارت طويل
    rows[6] = [18.0, 18.2, "short but very fast reading here"]   # سرعة قراءة عالية
    rows[7] = [21.0, 23.5, "نسخة 4.0.1 (2026)"]           # عربي بينتهي بحاجة محايدة
    subtitles.write_srt(path, rows)
    return rows


class MeasureRows(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "long.srt")
        self.rows = build_srt(self.path)

    def test_the_line_count_is_the_real_one(self):
        data = measure.measure_file(self.path, "en", "ar")
        self.assertEqual(data["before"]["lines"], 120)

    def test_a_line_over_the_limit_is_counted(self):
        data = measure.measure_file(self.path, "en", "ar", "subtitle")
        limit = langs.plan("en", "ar", "subtitle")["limits"]["max_chars"]
        self.assertGreater(data["before"]["over_max_chars"], 0)
        self.assertGreater(data["before"]["longest_line"], limit)

    def test_a_fast_line_is_counted(self):
        data = measure.measure_file(self.path, "en", "ar")
        self.assertGreaterEqual(data["before"]["over_cps"], 1)
        self.assertGreater(data["before"]["fastest_cps"], 0)

    def test_an_arabic_line_needing_a_mark_is_counted(self):
        data = measure.measure_file(self.path, "en", "ar")
        self.assertGreaterEqual(data["before"]["needs_rtl_mark"], 1)

    def test_the_issues_are_counted_by_kind(self):
        data = measure.measure_file(self.path, "en", "ar")
        kinds = data["before"]["issues"]
        self.assertIn("too_long", kinds)
        self.assertEqual(data["before"]["issue_total"], sum(kinds.values()))

    def test_the_reflow_never_makes_a_line_longer_than_it_was(self):
        data = measure.measure_file(self.path, "en", "ar", "subtitle")
        self.assertIsNotNone(data["after"])
        self.assertLessEqual(data["after"]["longest_line"],
                             data["before"]["longest_line"])

    def test_the_reflow_does_not_add_lines_over_the_limit(self):
        # إعادة الترتيب بتقصّر السطور، بس مش بتضمن الحد: القياس بيسجّل الفرق
        # ده بدل ما يخفيه، عشان يفضل ظاهر لحد ما يتحل
        data = measure.measure_file(self.path, "en", "ar", "subtitle")
        self.assertLessEqual(data["after"]["over_max_chars"],
                             data["before"]["over_max_chars"])
        self.assertEqual(data["after"]["limit_max_chars"],
                         langs.plan("en", "ar", "subtitle")["limits"]["max_chars"])

    def test_a_single_unbreakable_word_over_the_limit_is_counted_not_hidden(self):
        # كلمة واحدة أطول من الحد ما ينفعش تتقسّم؛ الأداة بتعدّها وتقولها
        path = os.path.join(self.folder, "token.srt")
        subtitles.write_srt(path, [[0.0, 2.0, "x" * 90]])
        data = measure.measure_file(path, "en", "ar", "subtitle")
        self.assertEqual(data["after"]["over_max_chars"], 1)
        self.assertEqual(data["after"]["longest_line"], 90)

    def test_a_card_longer_than_two_lines_is_counted_as_a_card_problem(self):
        data = measure.measure_file(self.path, "en", "ar", "subtitle")
        limits = langs.plan("en", "ar", "subtitle")["limits"]
        card_limit = limits["max_chars"] * limits["max_lines"]
        self.assertGreaterEqual(data["before"]["over_card_limit"], 1)
        self.assertLessEqual(data["after"]["over_card_limit"], data["before"]["over_card_limit"])

    def test_the_content_type_changes_the_limits_in_the_numbers(self):
        dialogue = measure.measure_file(self.path, "en", "ar", "subtitle")
        narration = measure.measure_file(self.path, "en", "ar", "narration")
        self.assertLessEqual(narration["before"]["over_max_chars"],
                             dialogue["before"]["over_max_chars"])
        self.assertEqual(narration["before"]["limit_max_chars"],
                         langs.plan("en", "ar", "narration")["limits"]["max_chars"])

    def test_the_report_has_the_numbers_in_it(self):
        text = measure.report(measure.measure_file(self.path, "en", "ar"))
        self.assertIn("over_max_chars", text)
        self.assertIn("before", text)
        self.assertIn("after", text)

    def test_a_missing_file_is_an_error_not_a_zero(self):
        with self.assertRaises(Exception):
            measure.measure_file(os.path.join(self.folder, "gone.srt"), "en", "ar")
