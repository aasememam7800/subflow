# -*- coding: utf-8 -*-
"""ربط التقصير بالمحرك: نفس سلسلة المحركات، ونفس تعليمة اللهجة، ومفيش تخمين."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine
import langs
import translate

PLAN = langs.plan("en", "ar", "subtitle")
ROWS = [[0.0, 4.0, "سطر عادي داخل الحد"],
        [4.0, 5.0, "هذا السطر طويل أوي بالنسبة للثانية الواحدة اللي عنده"]]


class ShortenThroughTheEngine(unittest.TestCase):
    def test_the_rewriter_gets_the_engine_the_instruction_and_the_targets(self):
        seen = {}

        def rewriter(engine_name, items, instruction="", models_dir="", log=None):
            seen.update({"engine": engine_name, "instruction": instruction,
                         "items": list(items)})
            return {items[0][0]: "سطر قصير ينفع"}

        rows, report = engine.shorten_rows(ROWS, PLAN, "hymt",
                                           instruction="Write it in Egyptian Arabic.",
                                           rewriter=rewriter)
        self.assertEqual(seen["engine"], "hymt")
        self.assertEqual(seen["instruction"], "Write it in Egyptian Arabic.")
        self.assertEqual([item[0] for item in seen["items"]], [1])
        self.assertEqual(rows[1][2], "سطر قصير ينفع")
        self.assertEqual(report["shortened"], 1)
        self.assertEqual(report["changes"][0]["original"], ROWS[1][2])

    def test_the_default_rewriter_is_the_translation_engine_path(self):
        called = []
        original = translate.rewrite_rows
        translate.rewrite_rows = lambda name, items, **kwargs: called.append(
            (name, [item[0] for item in items], kwargs.get("instruction"))) or {}
        try:
            engine.shorten_rows(ROWS, PLAN, "index", instruction="Keep it Egyptian.")
        finally:
            translate.rewrite_rows = original
        self.assertEqual(called, [("index", [1], "Keep it Egyptian.")])

    def test_an_engine_that_cannot_rewrite_says_so_and_changes_nothing(self):
        with self.assertRaises(translate.EngineError) as caught:
            engine.shorten_rows(ROWS, PLAN, "argos")
        self.assertIn("cannot shorten", str(caught.exception))

    def test_a_file_with_no_fast_lines_never_calls_the_engine(self):
        called = []
        engine.shorten_rows([[0.0, 10.0, "قصير"]], PLAN, "hymt",
                            rewriter=lambda *a, **k: called.append(True) or {})
        self.assertEqual(called, [])
