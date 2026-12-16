# -*- coding: utf-8 -*-
"""تقصير السطور السريعة: بيلمس بس اللي فوق الحد، وبيحفظ الأصل، وبيعدّ اللي فشل."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import langs
import measure
import tighten

LIMITS = langs.plan("en", "ar", "subtitle")["limits"]     # 42 حرف، 18 cps، 0.9 ثانية


def row(start, end, text):
    return [start, end, text]


class Targets(unittest.TestCase):
    def test_only_lines_over_the_reading_speed_are_targets(self):
        rows = [row(0.0, 4.0, "نص عادي قصير"),
                row(4.0, 5.0, "هذا السطر طويل أوي بالنسبة للثانية الواحدة اللي عنده")]
        found = tighten.targets(rows, LIMITS)
        self.assertEqual([item["index"] for item in found], [1])
        self.assertGreater(found[0]["excess"], 0)

    def test_the_budget_is_the_reading_speed_times_the_time(self):
        found = tighten.targets([row(0.0, 2.0, "x" * 50)], LIMITS)
        self.assertEqual(found[0]["budget"], int(LIMITS["cps"] * 2))

    def test_a_fast_file_with_nothing_over_the_limit_has_no_targets(self):
        self.assertEqual(tighten.targets([row(0.0, 10.0, "قصير")], LIMITS), [])


class Accept(unittest.TestCase):
    def test_a_shorter_line_that_fits_is_accepted(self):
        ok, reason = tighten.accept("هذا السطر طويل أوي بالنسبة للثانية الواحدة", "سطر أقصر شوية", LIMITS)
        self.assertTrue(ok, reason)
        self.assertEqual(reason, "")

    def test_an_empty_answer_is_refused(self):
        self.assertEqual(tighten.accept("نص أصلي طويل شوية هنا", "   ", LIMITS),
                         (False, "empty"))

    def test_a_longer_or_equal_answer_is_refused(self):
        self.assertEqual(tighten.accept("نص", "نص", LIMITS), (False, "not shorter"))
        self.assertEqual(tighten.accept("نص", "نص أطول", LIMITS), (False, "not shorter"))

    def test_an_answer_that_drops_the_meaning_is_refused(self):
        original = "هذا سطر طويل فيه كلام كتير جدا على الشاشة"
        ok, reason = tighten.accept(original, "لا", LIMITS)
        self.assertFalse(ok)
        self.assertEqual(reason, "too short to be the same line")


class Shorten(unittest.TestCase):
    def setUp(self):
        self.rows = [row(0.0, 4.0, "سطر عادي داخل الحد"),
                     row(4.0, 5.0, "هذا السطر طويل أوي بالنسبة للثانية الواحدة اللي عنده"),
                     row(5.0, 9.0, "سطر تاني عادي داخل الحد")]

    def test_only_the_fast_line_is_rewritten_and_the_original_is_kept(self):
        seen = []

        def rewriter(items):
            seen.extend(items)
            return {items[0][0]: "سطر قصير ينفع"}

        rows, report = tighten.shorten(self.rows, LIMITS, rewriter)
        self.assertEqual([item[0] for item in seen], [1])
        self.assertEqual(rows[1][2], "سطر قصير ينفع")
        self.assertEqual(rows[0][2], self.rows[0][2])
        self.assertEqual(rows[2][2], self.rows[2][2])
        self.assertEqual(report["shortened"], 1)
        self.assertEqual(report["changes"][0]["original"], self.rows[1][2])
        self.assertEqual(report["changes"][0]["shortened"], "سطر قصير ينفع")

    def test_a_refused_answer_leaves_the_line_alone_and_is_counted(self):
        rows, report = tighten.shorten(self.rows, LIMITS, lambda items: {1: self.rows[1][2]})
        self.assertEqual(rows[1][2], self.rows[1][2])
        self.assertEqual(report["shortened"], 0)
        self.assertEqual(report["unchanged"], 1)
        self.assertEqual(report["rejected"], {"not shorter": 1})

    def test_no_answer_is_counted_as_no_answer(self):
        rows, report = tighten.shorten(self.rows, LIMITS, lambda items: {})
        self.assertEqual(report["rejected"], {"no answer": 1})
        self.assertEqual(rows[1][2], self.rows[1][2])

    def test_a_file_with_no_fast_lines_does_not_call_the_engine(self):
        called = []
        rows, report = tighten.shorten([row(0.0, 10.0, "قصير")], LIMITS,
                                       lambda items: called.append(items) or {})
        self.assertEqual(called, [])
        self.assertEqual(report["targets"], 0)
        self.assertEqual(report["shortened"], 0)

    def test_the_rows_given_in_are_not_modified(self):
        before = [list(item) for item in self.rows]
        tighten.shorten(self.rows, LIMITS, lambda items: {1: "سطر قصير ينفع"})
        self.assertEqual(self.rows, before)


class MeasuredEffect(unittest.TestCase):
    def test_shortening_reduces_over_cps_and_touches_nothing_else(self):
        rows = [row(0.0, 4.0, "سطر عادي داخل الحد"),
                row(4.0, 5.0, "هذا السطر طويل أوي بالنسبة للثانية الواحدة اللي عنده"),
                row(5.0, 9.0, "سطر تاني عادي داخل الحد")]
        before = measure.measure_rows(rows, langs.plan("en", "ar", "subtitle"))
        shortened, report = tighten.shorten(rows, LIMITS, lambda items: {1: "سطر قصير ينفع"})
        after = measure.measure_rows(shortened, langs.plan("en", "ar", "subtitle"))
        self.assertEqual(report["shortened"], 1)
        self.assertEqual(after["over_cps"], before["over_cps"] - 1)
        self.assertEqual(after["lines"], before["lines"])
        self.assertLessEqual(after["longest_line"], before["longest_line"])
