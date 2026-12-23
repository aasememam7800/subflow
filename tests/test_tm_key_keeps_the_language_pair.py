# -*- coding: utf-8 -*-
"""مفتاح الذاكرة بيحمل زوج اللغة، فترجمة عربية ما ترجعش لطلب كوري.

المفتاح كان (نص مطبّع + محرك + صيغة + نوع محتوى). نفس الجملة بنفس المحرك
وبنفس الصيغة = نفس المفتاح مهما كانت اللغة المطلوبة، فترجمة محفوظة من عربي
كانت بترجع لطلب كوري كأنها ترجمة كورية.

الاختبار بيدخل من الباب اللي العيب بيدخل منه: `Memory.put` و`Memory.get` نفسهم،
وبعدهم `engine.translate_file` اللي بيقرا ويكتب الذاكرة.
"""
import hashlib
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

    def test_a_pair_less_row_answers_when_the_scripts_agree(self):
        """صف من غير زوج لسه بيرد - بشرط إن خط حروفه ينفع للغة الهدف."""
        self.memory.put_many([("Good morning", "صباح الخير")], "")
        self.assertEqual(
            self.memory.get("Good morning", "", source_lang="en", target_lang="ar"),
            "صباح الخير",
            "a memory row with no pair stopped answering, so an old memory goes quiet")

    def test_a_pair_less_arabic_row_is_not_served_to_a_latin_target(self):
        self.memory.put_many([("Good morning", "صباح الخير")], "")
        self.assertIsNone(
            self.memory.get("Good morning", "", source_lang="en", target_lang="de"),
            "an Arabic row was published into a German slot")

    def test_a_pair_less_latin_row_is_not_served_to_an_arabic_target(self):
        self.memory.put_many([("Good morning", "Bonjour")], "")
        self.assertIsNone(
            self.memory.get("Good morning", "", source_lang="en", target_lang="ar"),
            "a Latin row was published into an Arabic slot")

    def test_a_pair_less_row_of_digits_has_no_script_and_is_served(self):
        """صف فيه أرقام بس مالوش خط، فمالوش رأي: يعدّي."""
        self.memory.put_many([("Chapter 12", "١٢")], "")
        self.assertEqual(
            self.memory.get("Chapter 12", "", source_lang="en", target_lang="de"), "١٢")
        self.memory.put_many([("Page 7", "7")], "")
        self.assertEqual(
            self.memory.get("Page 7", "", source_lang="en", target_lang="ar"), "7")

    def test_a_row_with_a_pair_is_matched_by_the_pair_and_never_by_script(self):
        self.memory.put("Good morning", "صباح الخير", "argos",
                        source_lang="en", target_lang="ar")
        self.assertEqual(
            self.memory.get("Good morning", "argos", source_lang="en", target_lang="ar"),
            "صباح الخير")


class TheOldMemoryStillAnswersTests(unittest.TestCase):
    """ذاكرة 4.0.0: المفتاح القديم أربعة أجزاء، والصفوف مكتوبة بيه.

    الاختبار بيكتب الصف بالمفتاح اللي 4.0.0 كانت بتحسبه - الأربعة أجزاء
    بفاصل واحد - مش بينادي الدالة الجديدة بوسايط فاضية ويسمّي الناتج «القديم».
    """

    OLD_SEPARATOR = "\x1f"

    def legacy_key(self, source, engine, formality="", content=""):
        """المفتاح زي ما tm.py في 50d0c354 بيحسبه، مكتوب هنا بالنص."""
        raw = self.OLD_SEPARATOR.join([tm.normalize(source), str(engine or "").lower(),
                                       str(formality or ""), str(content or "")])
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.memory = tm.Memory(os.path.join(self.folder, "tm.sqlite"))
        self.addCleanup(self.memory.close)

    def seed_as_v4_wrote_it(self, source, target, engine):
        """INSERT بنفس الأعمدة اللي 4.0.0 كانت بتكتبها، بالمفتاح القديم."""
        self.memory.conn.execute(
            "INSERT INTO tm (key, source, target, engine, formality, content) "
            "VALUES (?,?,?,?,?,?)",
            (self.legacy_key(source, engine), " ".join(source.split()), target,
             engine, "", ""))
        self.memory.conn.commit()

    def test_the_key_without_a_pair_is_the_old_key_byte_for_byte(self):
        for source, engine in [("Good morning", "argos"),
                               ("صباح الخير", "Argos"),
                               ("Line one\nline two", "argos")]:
            self.assertEqual(
                tm.key_for(source, engine), self.legacy_key(source, engine),
                "the pair-less key is not the key 4.0.0 wrote, so every row in "
                "an existing memory becomes unreachable")
            self.assertEqual(
                tm.key_for(source, engine, "", "", "", ""), self.legacy_key(source, engine),
                "an explicit empty pair changed the key")

    def test_a_pair_carrying_lookup_finds_a_row_v4_wrote(self):
        self.seed_as_v4_wrote_it("Good morning", "صباح الخير", "argos")
        self.assertEqual(
            self.memory.get("Good morning", "argos", source_lang="en", target_lang="ar"),
            "صباح الخير",
            "a translation saved by 4.0.0 was not found by a pair-carrying lookup")
        self.assertIsNone(
            self.memory.get("Good morning", "argos", source_lang="en", target_lang="de"),
            "an Arabic row from 4.0.0 was published into a German slot")

    def test_a_pair_carrying_write_does_not_land_on_the_old_key(self):
        self.seed_as_v4_wrote_it("Good morning", "صباح الخير", "argos")
        self.memory.put("Good morning", "Guten Tag", "argos",
                        source_lang="en", target_lang="de")
        self.assertEqual(
            self.memory.get("Good morning", "argos", source_lang="en", target_lang="ar"),
            "صباح الخير", "a German write overwrote the Arabic row 4.0.0 saved")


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

    def imported(self, source, target):
        """صف زي اللي بييجي من TMX: محرك فاضي وزوج فاضي."""
        self.memory.put_many([(source, target)], "")

    def test_an_imported_row_in_another_script_is_skipped_and_the_line_is_translated(self):
        """الحماية على باب الاستيراد كمان: الصف بيتخطى قبل ما النص يتاخد."""
        self.imported("Good morning", "صباح الخير")
        source = self.srt("import.srt", ["Good morning"])
        result = self.engine.translate_file(source, "en", "de", "argos", None, None)
        with open(result[0], encoding="utf-8") as handle:
            produced = handle.read()
        self.assertNotIn("صباح", produced,
                         "an Arabic imported row was published into a German file")
        self.assertIn("Guten Tag Good morning", produced,
                      "the line was not translated afresh; a later check left it as it was")
        self.assertEqual([batch for _src, _dst, batch in self.asked], [["Good morning"]],
                         "the Arabic row answered the lookup before the guard could run")

    def test_an_imported_row_in_the_same_script_is_used(self):
        self.imported("Good morning", "Guten Tag aus der Datei")
        source = self.srt("import2.srt", ["Good morning"])
        result = self.engine.translate_file(source, "en", "de", "argos", None, None)
        with open(result[0], encoding="utf-8") as handle:
            produced = handle.read()
        self.assertIn("Guten Tag aus der Datei", produced,
                      "a matching imported row was not used")
        self.assertEqual(self.asked, [], "the model was asked for a line the memory had")


if __name__ == "__main__":
    unittest.main(verbosity=2)
