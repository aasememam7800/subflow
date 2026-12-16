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
