# -*- coding: utf-8 -*-
"""تعليمة اللهجة: بتوصل للمحركات اللي بتاخد سياق، ومش بتتبعت لغيرها.

اللي بنحرسه هنا: مفيش محرك بيتقال له «خليها مصرية» وهو أصلاً بيترجم كلمة
بكلمة؛ وفي نفس الوقت المحرك اللي بياخد سياق لازم يشوف التعليمة فعلًا.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import langs
import translate

ROWS = [[0, 1000, "hello"], [1000, 2000, "world"]]


class Recorder:
    """محرك وهمي بيسجّل السياق اللي وصله."""

    def __init__(self, name, context):
        self.name = name
        self.context = context
        self.contexts = []

    def __call__(self, texts, ctx):
        self.contexts.append(dict(ctx))
        return ["t:" + text for text in texts]


class Instruction(unittest.TestCase):
    def setUp(self):
        self.added = []

    def tearDown(self):
        for name in self.added:
            for table in (translate.ENGINE_SPECS, translate.ENGINE_CALLS,
                          translate.CAPABILITIES, translate.ENGINE_LABEL):
                table.pop(name, None)

    def register(self, name, context):
        fake = Recorder(name, context)
        translate.ENGINE_SPECS[name] = {"label": name, "kind": "local_model",
                                        "batch": 4, "context": context,
                                        "glossary": context, "formality": context,
                                        "bar_passed": True}
        translate.CAPABILITIES[name] = {"context": context, "glossary": context,
                                        "formality": context, "batch": 4}
        translate.ENGINE_LABEL[name] = name
        translate.ENGINE_CALLS[name] = fake
        self.added.append(name)
        return fake

    def test_an_engine_with_context_receives_the_instruction(self):
        fake = self.register("ctx-fake", True)
        translate.translate_rows("m", "en", "ar", ROWS, engine="ctx-fake",
                                 instruction="Write the translation in Egyptian Arabic.")
        self.assertTrue(fake.contexts)
        self.assertEqual(fake.contexts[0]["instruction"],
                         "Write the translation in Egyptian Arabic.")

    def test_an_engine_without_context_never_sees_it(self):
        fake = self.register("plain-fake", False)
        translate.translate_rows("m", "en", "ar", ROWS, engine="plain-fake",
                                 instruction="Write the translation in Egyptian Arabic.")
        self.assertTrue(fake.contexts)
        self.assertEqual(fake.contexts[0]["instruction"], "")

    def test_no_instruction_means_no_instruction_content(self):
        fake = self.register("empty-fake", True)
        translate.translate_rows("m", "en", "ar", ROWS, engine="empty-fake")
        self.assertEqual(fake.contexts[0]["instruction"], "")

    def test_the_chain_prefers_context_engines_when_there_is_an_instruction(self):
        self.assertEqual(translate._chain_for(""), translate.AUTO_ORDER)
        ordered = translate._chain_for("Write it in Egyptian Arabic.")
        self.assertEqual(sorted(ordered), sorted(translate.AUTO_ORDER))
        capable = [name for name in ordered
                   if translate.CAPABILITIES.get(name, {}).get("context")]
        if capable:
            self.assertEqual(ordered[:len(capable)], tuple(capable))


class InstructionsFromPlans(unittest.TestCase):
    def test_the_default_dialect_needs_no_instruction(self):
        plan = langs.plan("en", "ar", "subtitle", "msa", engine="hymt")
        self.assertEqual(langs.dialect_instruction(plan), "")

    def test_a_dialect_becomes_a_sentence_naming_it(self):
        plan = langs.plan("en", "ar", "subtitle", "arz", engine="hymt")
        text = langs.dialect_instruction(plan)
        self.assertIn("Egyptian Arabic", text)
        self.assertIn("Modern Standard Arabic", text)

    def test_a_non_arabic_dialect_does_not_mention_standard_arabic(self):
        plan = langs.plan("ar", "en", "subtitle", "gb", engine="hymt")
        text = langs.dialect_instruction(plan)
        self.assertIn("British English", text)
        self.assertNotIn("Modern Standard Arabic", text)

    def test_an_unknown_language_still_returns_a_plain_empty_string(self):
        self.assertEqual(langs.dialect_instruction(langs.plan("ar", "xx")), "")
        self.assertEqual(langs.dialect_instruction({}), "")
