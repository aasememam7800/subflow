# -*- coding: utf-8 -*-
"""المصطلحات من الأول للآخر: تعليمة للمحرك، وتحقق بعد الترجمة، ورفض مش صامت."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402

GLOSSARY = {"engine": "محرك", "pilot": "قبطان"}
ROWS = [[0.0, 1.0, "The engine is ready."],
        [1.0, 2.0, "The pilot is waiting."]]


class TheTermsTravelAsAnInstruction(unittest.TestCase):
    def test_every_term_and_its_translation_are_named(self):
        text = translate.glossary_instruction(GLOSSARY)
        self.assertIn("engine -> محرك", text)
        self.assertIn("pilot -> قبطان", text)

    def test_no_glossary_means_no_instruction(self):
        self.assertEqual(translate.glossary_instruction({}), "")
        self.assertEqual(translate.glossary_instruction(None), "")

    def test_an_empty_side_is_skipped(self):
        text = translate.glossary_instruction({"engine": "  ", "pilot": "قبطان"})
        self.assertNotIn("engine ->", text)
        self.assertIn("pilot -> قبطان", text)

    def _instruction_seen(self, engine):
        seen = {}
        original = dict(translate.ENGINE_CALLS)

        def capture(chunk, context):
            seen.update(context)
            return ["ترجمة" for _text in chunk]

        try:
            translate.ENGINE_CALLS[engine] = capture
            translate.translate_rows("", "en", "ar", ROWS, engine=engine,
                                     glossary=GLOSSARY)
        finally:
            translate.ENGINE_CALLS.clear()
            translate.ENGINE_CALLS.update(original)
        return seen.get("instruction", "")

    def test_a_glossary_capable_engine_is_told_the_terms(self):
        self.assertIn("engine -> محرك", self._instruction_seen("hymt"))

    def test_argos_is_not_told_terms_it_cannot_use(self):
        self.assertNotIn("engine -> محرك", self._instruction_seen("argos"))


class AWrongTermIsFlaggedAfterwards(unittest.TestCase):
    def test_a_line_that_lost_its_term_is_unacceptable(self):
        # "المحرك" فيها "محرك" فمش مخالفة؛ "الآلة" هي اللي ضيّعت المصطلح
        found = translate.unacceptable_indices(
            ROWS[:1], ["الآلة جاهزة"], "en", "ar", glossary=GLOSSARY)
        self.assertEqual(found, [0])

    def test_a_line_that_kept_its_term_passes(self):
        found = translate.unacceptable_indices(
            ROWS[:1], ["المحرك جاهز"], "en", "ar",
            glossary={"engine": "المحرك"})
        self.assertEqual(found, [])

    def test_without_a_glossary_the_term_rule_does_not_apply(self):
        found = translate.unacceptable_indices(ROWS[:1], ["الآلة جاهزة"], "en", "ar")
        self.assertEqual(found, [])


class TheChainDoesNotAcceptAWrongTerm(unittest.TestCase):
    def _run(self, answers):
        original_calls = dict(translate.ENGINE_CALLS)
        original_ready = translate.engine_ready
        original_order = translate.AUTO_ORDER
        qa_out = {}
        try:
            translate.engine_ready = lambda name, *_args: name in answers
            for name, answer in answers.items():
                translate.ENGINE_CALLS[name] = (
                    lambda chunk, context, _answer=answer: [_answer for _text in chunk])
            translate.AUTO_ORDER = tuple(answers)
            result, used, failures = translate.translate_rows_with_fallback(
                "", "en", "ar", ROWS[:1], engine="auto", glossary=GLOSSARY,
                qa_out=qa_out)
        finally:
            translate.ENGINE_CALLS.clear()
            translate.ENGINE_CALLS.update(original_calls)
            translate.engine_ready = original_ready
            translate.AUTO_ORDER = original_order
        return result, used, failures, qa_out

    def test_the_line_is_retried_on_the_next_engine(self):
        result, used, failures, qa_out = self._run({
            "hymt": "الآلة جاهزة",
            "argos": "الآلة جاهزة",
        })
        self.assertTrue(failures)
        self.assertGreaterEqual(qa_out.get("summary", {}).get("errors", 0), 1, qa_out)

    def test_a_correct_term_is_accepted_from_the_first_engine(self):
        result, used, failures, qa_out = self._run({"hymt": "المحرك جاهز"})
        self.assertEqual(used, "hymt")
        self.assertEqual(result[0][2], "المحرك جاهز")


if __name__ == "__main__":
    unittest.main()
