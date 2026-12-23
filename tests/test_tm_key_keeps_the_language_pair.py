# -*- coding: utf-8 -*-
"""مفتاح الذاكرة بيحمل زوج اللغة، فترجمة عربية ما ترجعش لطلب كوري.

المفتاح كان (نص مطبّع + محرك + صيغة + نوع محتوى). نفس الجملة بنفس المحرك
وبنفس الصيغة = نفس المفتاح مهما كانت اللغة المطلوبة، فترجمة محفوظة من عربي
كانت بترجع لطلب كوري كأنها ترجمة كورية.

الاختبار بيدخل من الباب اللي العيب بيدخل منه: `Memory.put` و`Memory.get` نفسهم،
وبعدهم `engine.translate_file` اللي بيقرا ويكتب الذاكرة.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import tkstub  # noqa: E402

tkstub.install()          # engine pulls video_clean, which imports tkinter

import tm  # noqa: E402


class KeyCarriesThePairTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.memory = tm.Memory(os.path.join(self.folder, "tm.sqlite"))
        self.addCleanup(self.memory.close)

    def test_a_translation_saved_for_one_pair_is_not_returned_for_another(self):
        self.assertTrue(self.memory.put("Good morning", "صباح الخير", "argos",
                                        source_lang="en", target_lang="ar"))
        self.assertEqual(
            self.memory.get("Good morning", "argos", source_lang="en", target_lang="ar"),
            "صباح الخير")
        self.assertIsNone(
            self.memory.get("Good morning", "argos", source_lang="en", target_lang="ko"),
            "a Korean request was answered with the Arabic translation")

    def test_the_same_text_in_a_different_direction_is_a_different_entry(self):
        self.memory.put("Good morning", "صباح الخير", "argos", source_lang="en", target_lang="ar")
        self.memory.put("Good morning", "Bonjour", "argos", source_lang="en", target_lang="fr")
        self.assertEqual(self.memory.get("Good morning", "argos", source_lang="en", target_lang="fr"),
                         "Bonjour")
        self.assertEqual(self.memory.get("Good morning", "argos", source_lang="en", target_lang="ar"),
                         "صباح الخير")

    def test_an_imported_row_with_no_pair_still_answers_its_own_lookup(self):
        # المستورد بيتخزن بمحرك فاضي وبزوج فاضي، والبحث التاني في المحرك بيلقطه
        self.memory.put_many([("Good morning", "صباح الخير")], "")
        self.assertEqual(self.memory.get("Good morning", ""), "صباح الخير")

    def test_a_row_with_no_pair_is_not_served_to_a_real_pair(self):
        self.memory.put_many([("Good morning", "صباح الخير")], "")
        self.assertIsNone(
            self.memory.get("Good morning", "argos", source_lang="en", target_lang="ko"))


class TheEngineAsksForThePairTests(unittest.TestCase):
    """الباب الحقيقي: translate_file هو اللي بيقرا ويكتب الذاكرة."""

    def setUp(self):
        import engine as engine_module
        self.engine = engine_module
        self.folder = tempfile.mkdtemp()
        self.memory = tm.Memory(os.path.join(self.folder, "tm.sqlite"))
        self.addCleanup(self.memory.close)
        self.old_memory = engine_module.tm_memory
        engine_module.tm_memory = lambda: self.memory
        self.addCleanup(setattr, engine_module, "tm_memory", self.old_memory)
        self.old_rows = engine_module._translate.translate_rows
        self.asked = []

        def fake_rows(models, src, dst, rows, **kwargs):
            self.asked.append((src, dst, [row[2] for row in rows]))
            # ترجمة بحروف اللغة الهدف: فحص الجودة بيرفض النص اللاتيني كترجمة
            # لكوري، فالمؤشر لازم يكون من نفس الحروف
            marker = {"fr": "Bonjour ", "de": "Guten Tag ", "ar": "صباح "}.get(dst, "x ")
            return [[start, end, marker + text] for start, end, text in rows]

        engine_module._translate.translate_rows = fake_rows
        self.addCleanup(setattr, engine_module._translate, "translate_rows", self.old_rows)
        self.old_validate = engine_module._translate.validate_output
        engine_module._translate.validate_output = lambda rows, texts, src, dst: (True, "")
        self.addCleanup(setattr, engine_module._translate, "validate_output", self.old_validate)

    def srt(self, name, lines):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            for index, text in enumerate(lines, 1):
                handle.write("%d\n00:00:0%d,000 --> 00:00:0%d,500\n%s\n" % (index, index, index, text))
        return path

    def test_a_german_run_does_not_reuse_a_french_translation(self):
        # لغتين بنفس الحروف: فحص الجودة ما بيميزهمش، فالمفتاح هو اللي لازم يفرّق
        source = self.srt("movie.srt", ["Good morning", "See you"])
        self.engine.translate_file(source, "en", "fr", "argos", None, None)
        german = self.engine.translate_file(source, "en", "de", "argos", None, None)
        with open(german[0], encoding="utf-8") as handle:
            produced = handle.read()
        self.assertNotIn("Bonjour ", produced,
                         "the German run reused the French translation from the memory")
        self.assertIn("Guten Tag ", produced, "the German run did not translate at all")


if __name__ == "__main__":
    unittest.main(verbosity=2)
