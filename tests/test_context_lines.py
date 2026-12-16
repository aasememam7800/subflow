# -*- coding: utf-8 -*-
"""سياق السطور المجاورة: للمحركات اللي بتقبله بس، معلَّم، ومرفوض لو رجع السياق."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402

ROWS = [[0.0, 1.0, "First line."],
        [1.0, 2.0, "Second line."],
        [2.0, 3.0, "Third line."]]


class TheNeighboursComeFromTheFileOrder(unittest.TestCase):
    def test_each_line_knows_the_one_before_and_after(self):
        self.assertEqual(translate.neighbours_for(ROWS), [
            ("", "Second line."),
            ("First line.", "Third line."),
            ("Second line.", ""),
        ])

    def test_a_single_line_has_no_neighbours(self):
        self.assertEqual(translate.neighbours_for([ROWS[0]]), [("", "")])

    def test_an_empty_block_is_returned_when_there_is_nothing_around(self):
        self.assertEqual(translate.context_prompt("", ""), "")


class TheContextIsMarkedAsNotForTranslation(unittest.TestCase):
    def test_both_neighbours_are_marked(self):
        block = translate.context_prompt("First line.", "Third line.")
        self.assertEqual(block.count(translate.CONTEXT_MARK), 2, block)
        self.assertIn("First line.", block)
        self.assertIn("Third line.", block)

    def test_one_side_only_marks_one_line(self):
        block = translate.context_prompt("", "Third line.")
        self.assertEqual(block.count(translate.CONTEXT_MARK), 1, block)
        self.assertNotIn("Previous", block)

    def test_the_default_is_on(self):
        self.assertTrue(translate.DEFAULT_CONTEXT)


class AContextEchoIsRejected(unittest.TestCase):
    def test_the_previous_line_returned_as_the_answer_is_rejected(self):
        self.assertFalse(translate.context_answer_ok(
            "Second line.", "First line.", "First line.", "Third line."))

    def test_the_next_line_returned_as_the_answer_is_rejected(self):
        self.assertFalse(translate.context_answer_ok(
            "Second line.", "Third line.", "First line.", "Third line."))

    def test_both_neighbours_pasted_together_are_rejected(self):
        self.assertFalse(translate.context_answer_ok(
            "Second line.", "First line. Third line.", "First line.", "Third line."))

    def test_the_marker_leaking_into_the_answer_is_rejected(self):
        self.assertFalse(translate.context_answer_ok(
            "Second line.", "Context only, do not translate: Second line",
            "First line.", "Third line."))

    def test_an_answer_far_longer_than_the_line_is_rejected(self):
        self.assertFalse(translate.context_answer_ok(
            "Second line.", "x" * 400, "First line.", "Third line."))

    def test_a_normal_translation_is_accepted(self):
        self.assertTrue(translate.context_answer_ok(
            "Second line.", "السطر التاني.", "First line.", "Third line."))

    def test_an_empty_answer_is_rejected(self):
        self.assertFalse(translate.context_answer_ok(
            "Second line.", "   ", "First line.", "Third line."))


class OnlyContextCapableEnginesSeeIt(unittest.TestCase):
    def _context_seen(self, engine, **options):
        seen = {}
        original = dict(translate.ENGINE_CALLS)

        def capture(chunk, context):
            seen.update(context)
            return ["ترجمة" for _text in chunk]

        try:
            translate.ENGINE_CALLS[engine] = capture
            translate.translate_rows("", "en", "ar", ROWS, engine=engine, **options)
        finally:
            translate.ENGINE_CALLS.clear()
            translate.ENGINE_CALLS.update(original)
        return seen

    def test_a_context_engine_gets_the_neighbours(self):
        seen = self._context_seen("hymt")
        self.assertEqual(seen.get("neighbours"), translate.neighbours_for(ROWS))

    def test_argos_never_gets_the_neighbours(self):
        seen = self._context_seen("argos")
        self.assertNotIn("neighbours", seen)

    def test_the_setting_turns_it_off(self):
        seen = self._context_seen("hymt", use_context=False)
        self.assertNotIn("neighbours", seen)


if __name__ == "__main__":
    unittest.main()
