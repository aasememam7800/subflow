# -*- coding: utf-8 -*-
import sys
import types
import unittest

sys.modules.setdefault("diag", types.ModuleType("diag"))

import translation_qa
import translate


class ViewerGateTests(unittest.TestCase):
    def test_identical_output_blocked(self):
        report = translation_qa.check_rows(
            [[0, 1, "Hello there, how are you today?"]],
            [[0, 1, "Hello there, how are you today?"]], src="en", dst="ar")
        self.assertEqual(translation_qa.viewer_blocked_lines(report), [0])
        self.assertEqual(report["summary"]["viewer_blocked"], 1)

    def test_shorter_than_half_blocked(self):
        report = translation_qa.check_rows(
            [[0, 1, "Thank you very much indeed, my friend"]],
            [[0, 1, "شكرًا"]], src="en", dst="ar")
        self.assertEqual(translation_qa.viewer_blocked_lines(report), [0])

    def test_normal_translation_passes(self):
        rows = [[0, 1, "Hello there, how are you today?"]]
        ok, _ = translate.validate_output(
            rows, ["مرحبًا، كيف حالك اليوم؟"], "en", "ar")
        self.assertTrue(ok)

    def test_validate_output_rejects_unchanged_for_fallback(self):
        rows = [[0, 1, "Hello there, how are you today?"],
                [1, 2, "مرحبًا، كيف حالك اليوم؟"]]
        ok, reason = translate.validate_output(
            rows, ["Hello there, how are you today?",
                   "مرحبًا، كيف حالك اليوم؟"], "en", "ar")
        self.assertFalse(ok)
        self.assertIn("unchanged", reason)


if __name__ == "__main__":
    unittest.main()


class CopyDeletionGateTests(unittest.TestCase):
    def codes(self, source, target, src="en", dst="ar"):
        return {i["code"]: i["severity"] for i in
                translation_qa.check_line(source, target, src=src, dst=dst)}

    def test_names_numbers_short_line_review_not_blocked(self):
        codes = self.codes("Alexander, 2024!", "Alexander, 2024!")
        self.assertEqual(codes.get("untranslated_copy_review"), "warning")
        self.assertNotIn("untranslated_copy", codes)

    def test_code_and_dates_excluded_from_copy(self):
        codes = self.codes("Open file X-200 on 2024-01-05 now please",
                           "افتح ملف X-200 في 2024-01-05 الآن من فضلك")
        self.assertNotIn("untranslated_copy", codes)

    def test_near_copy_blocked(self):
        codes = self.codes("Hello there my friend, how are you today?",
                           "Hello there my friend, how are you?")
        self.assertEqual(codes.get("untranslated_copy"), "error")

    def test_partial_copy_review(self):
        codes = self.codes("Hello there my friend, how are you today?",
                           "Hello there my friend, how كيف حالك؟")
        self.assertIn("untranslated_copy_review", codes)
        self.assertNotIn("untranslated_copy", codes)

    def test_deletion_requires_length_and_words(self):
        # مكثفة لكن كلمات كافية: لا حذف مؤكد
        codes = self.codes("Thank you very much indeed my dear friend",
                           "شكرا جزيلا لك يا صديقي العزيز")
        self.assertNotIn("too_short", codes)
        codes = self.codes("Thank you very much indeed my dear friend", "شكرًا")
        self.assertEqual(codes.get("too_short"), "error")

    def test_long_source_deletion_review_only(self):
        source = " ".join(["word%d" % i for i in range(31)])
        codes = self.codes(source, "كلمة")
        self.assertEqual(codes.get("deletion_review"), "warning")
        self.assertNotIn("too_short", codes)

    def test_project_thresholds(self):
        rows = [[i, i + 1, "Hello there my friend how are you today"]
                for i in range(100)]
        target = [[i, i + 1, "مرحبًا يا صديقي كيف حالك اليوم"] for i in range(100)]
        for i in range(4):
            target[i][2] = rows[i][2]
        verdict = translation_qa.assess_project(
            translation_qa.check_rows(rows, target, src="en", dst="ar"))
        self.assertTrue(verdict["reject_engine"])  # نسخ 4% > 3%

    def test_single_blocked_line_not_project_reject(self):
        rows = [[i, i + 1, "Hello there my friend how are you today"]
                for i in range(100)]
        target = [[i, i + 1, "مرحبًا يا صديقي كيف حالك اليوم"] for i in range(100)]
        target[50][2] = rows[50][2]
        verdict = translation_qa.assess_project(
            translation_qa.check_rows(rows, target, src="en", dst="ar"))
        self.assertFalse(verdict["reject_engine"])
        self.assertEqual(verdict["blocked"], [50])
