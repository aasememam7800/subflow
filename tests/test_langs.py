# -*- coding: utf-8 -*-
"""طبقة اللغة: كل تركيبة ممكنة من مصدر × هدف × محتوى × لهجة، والاتجاه من النص.

القاعدة اللي الاختبارات دي بتحرسها: أي تركيبة تعرضها الواجهة لازم ترجع خطة
كاملة من غير استثناء، والمجهول يرجع لافتراضي مفهوم، واللهجة اللي المحرك ما
يقدرهاش تتقال صريح في الخطة بدل ما تتظاهر إنها اتنفذت.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import langs
import subtitles
import translate

KEYS = ("source", "target", "content", "content_label", "dialect", "dialect_label",
        "family", "rtl", "limits", "pairs", "pivot", "needs_source", "engine",
        "dialect_supported", "note")


class PlanMatrix(unittest.TestCase):
    def test_every_combination_the_ui_can_offer_resolves(self):
        sources = ["auto"] + list(langs.KNOWN_LANGUAGES)
        for engine in (translate.DEFAULT_ENGINE, "argos"):
            for source in sources:
                for target in langs.KNOWN_LANGUAGES:
                    for content, _label in langs.content_types():
                        for dialect, _name in langs.dialects_for(target):
                            self._check_one(engine, source, target, content, dialect)

    def _check_one(self, engine, source, target, content, dialect):
        plan = langs.plan(source, target, content, dialect, engine=engine)
        where = "%s %s->%s %s %s" % (engine, source, target, content, dialect)
        self.assertEqual(set(plan), set(KEYS), where)
        self.assertEqual(plan["target"], target, where)
        self.assertEqual(plan["content"], content, where)
        self.assertEqual(plan["dialect"], dialect, where)
        self.assertIn(plan["family"], ("arabic", "latin", "japanese", "korean"), where)
        self.assertEqual(plan["rtl"], plan["family"] == "arabic", where)
        self.assertGreater(plan["limits"]["max_chars"], 0, where)
        if source == "auto":
            self.assertTrue(plan["needs_source"], where)
            self.assertEqual(plan["pairs"], [], where)
        elif source == target:
            self.assertEqual(plan["pairs"], [], where)
        elif engine == "argos":
            # أرجوس بيغطي أربع لغات بس: يا حزم، يا سبب مكتوب
            self.assertTrue(plan["pairs"] or plan["note"], where)
        else:
            # المحركات التانية بتسأل الخدمة نفسها، فمفيش حزم أوفلاين
            self.assertEqual(plan["pairs"], [], where)

    def test_direct_and_pivot_routes_are_both_reported(self):
        direct = langs.plan("ar", "en", engine="argos")
        self.assertEqual(direct["pairs"], ["ar_en"])
        self.assertFalse(direct["pivot"])
        pivot = langs.plan("ko", "ar", engine="argos")
        self.assertEqual(pivot["pairs"], ["ko_en", "en_ar"])
        self.assertTrue(pivot["pivot"])

    def test_a_pair_argos_has_no_model_for_says_so(self):
        plan = langs.plan("ar", "de", engine="argos")
        self.assertEqual(plan["pairs"], [])
        self.assertIn("no offline model", plan["note"])

    def test_engines_that_are_not_argos_do_not_claim_offline_packages(self):
        plan = langs.plan("ar", "de", engine="hymt")
        self.assertEqual(plan["pairs"], [])
        self.assertEqual(plan["note"], "")

    def test_an_unknown_target_falls_back_instead_of_failing(self):
        plan = langs.plan("ar", "xx", "unknown-content", "whatever")
        self.assertEqual(plan["content"], langs.DEFAULT_CONTENT)
        self.assertEqual(plan["dialect"], langs.NEUTRAL)
        self.assertEqual(plan["pairs"], [])

    def test_an_unknown_dialect_falls_back_to_the_language_default(self):
        self.assertEqual(langs.resolve_dialect("ar", "klingon")[0], "msa")
        self.assertEqual(langs.resolve_dialect("fr", "arz")[0], langs.NEUTRAL)

    def test_dialect_codes_route_through_their_language(self):
        self.assertEqual(langs.base_language("arz"), "ar")
        self.assertEqual(langs.base_language("pt-BR"), "pt")
        self.assertEqual(langs.plan("arz", "en", engine="argos")["pairs"], ["ar_en"])


class DirectionIsAScriptProperty(unittest.TestCase):
    def test_arabic_text_is_rtl_even_when_the_code_is_not(self):
        self.assertEqual(langs.text_direction("كلام عربي هنا"), "rtl")
        self.assertEqual(langs.plan("ar", "en")["rtl"], False)

    def test_latin_text_is_ltr_even_when_the_code_is_arabic(self):
        self.assertEqual(langs.text_direction("this is english"), "ltr")

    def test_the_rtl_helpers_are_the_ones_the_burner_uses(self):
        self.assertTrue(subtitles.needs_rtl_mark("نسخة 4.0.1 (2026)"))
        self.assertEqual(langs.RLM if hasattr(langs, "RLM") else subtitles.RLM,
                         subtitles.RLM)


class ContentShape(unittest.TestCase):
    def test_narration_gets_longer_lines_than_dialogue(self):
        subtitle = langs.limits("arabic", "subtitle")
        narration = langs.limits("arabic", "narration")
        self.assertGreater(narration["max_chars"], subtitle["max_chars"])
        self.assertLess(narration["cps"], subtitle["cps"])

    def test_limits_keep_the_family_base_and_the_two_line_cap(self):
        for content in langs.CONTENT_CODES:
            for family in ("arabic", "latin", "japanese", "korean"):
                limits = langs.limits(family, content)
                self.assertEqual(limits["max_lines"], subtitles.LIMITS[family]["max_lines"])


class ReflowFollowsTheContent(unittest.TestCase):
    LONG = "نص عربي طويل شوية عشان نبين الفرق بين نوعين محتوى في نفس اللغة"

    def test_the_reflow_uses_the_limits_from_the_plan(self):
        rows = [[0, 3000, self.LONG]]
        plan = langs.plan("en", "ar", "narration")
        expected = subtitles.reflow(subtitles.fix_timings(rows), "arabic",
                                    max_chars=plan["limits"]["max_chars"])
        self.assertEqual(langs.reflow(rows, plan), expected)

    def test_a_reflowed_file_keeps_the_narration_limit_after_merging(self):
        # نفس شكل الملف الحقيقي: كروت نصها أطول من سطرين بحد الحوار، وتوقيتها
        # ضيّق؛ بعد إعادة الترتيب بحدود السرد مفيش سطر يعدّي ٥٠
        plan = langs.plan("en", "ar", "narration")
        rows = []
        for index in range(60):
            start = index * 3.0
            text = " ".join(["كلمة%d" % (index + step) for step in range(12)])
            rows.append([start, start + 1.2, text])
        fixed = langs.reflow(rows, plan)
        limit = plan["limits"]["max_chars"]
        for row in fixed:
            for line in row[2].split("\n"):
                self.assertLessEqual(subtitles.text_length(line), limit)

    def test_balance_uses_the_limit_it_is_given(self):
        # كرتان ورا بعض بيتدمجوا في balance: النص المدمج لازم يتلف على الحد
        # اللي جاي من نوع المحتوى، مش على حد العائلة الافتراضي
        rows = [[0.0, 0.3, "قصير"], [0.3, 4.0, ("كلمة " * 9).strip()]]
        wide = subtitles.balance([list(row) for row in rows], "arabic", 50)
        narrow = subtitles.balance([list(row) for row in rows], "arabic")
        wide_max = max(subtitles.text_length(line)
                       for row in wide for line in row[2].split("\n"))
        narrow_max = max(subtitles.text_length(line)
                         for row in narrow for line in row[2].split("\n"))
        self.assertLessEqual(wide_max, 50)
        self.assertGreaterEqual(narrow_max, wide_max)

    def test_every_content_type_stays_within_its_own_line_limit(self):
        rows = [[0, 3000, self.LONG]]
        for content in ("subtitle", "narration", "lecture"):
            plan = langs.plan("en", "ar", content)
            limit = plan["limits"]["max_chars"]
            for row in langs.reflow(rows, plan):
                for line in row[2].split("\n"):
                    self.assertLessEqual(len(line), limit, content)


class DialectHonesty(unittest.TestCase):
    def test_an_engine_without_context_says_it_cannot_do_the_dialect(self):
        plan = langs.plan("en", "ar", "subtitle", "arz", engine="argos")
        self.assertFalse(plan["dialect_supported"])
        self.assertIn("Egyptian Arabic", plan["note"])
        self.assertIn("Modern Standard Arabic", plan["note"])

    def test_an_engine_with_context_accepts_the_dialect(self):
        capable = langs.dialect_capable_engines()
        self.assertTrue(capable)
        plan = langs.plan("en", "ar", "subtitle", "arz", engine=capable[0])
        self.assertTrue(plan["dialect_supported"])
        self.assertEqual(plan["note"], "")

    def test_standard_arabic_is_never_flagged_on_any_engine(self):
        for engine in translate.ENGINE_SPECS:
            plan = langs.plan("en", "ar", "subtitle", "msa", engine=engine)
            self.assertTrue(plan["dialect_supported"], engine)
            self.assertEqual(plan["note"], "", engine)


class SettingsShape(unittest.TestCase):
    def test_an_old_settings_file_gets_the_new_keys(self):
        data = langs.normalize_settings({"auto_translate_to": "ar", "dark": True})
        self.assertEqual(data["content_type"], langs.DEFAULT_CONTENT)
        self.assertEqual(data["dialect"], "msa")
        self.assertTrue(data["dark"])

    def test_a_dialect_that_does_not_fit_the_target_is_replaced(self):
        data = langs.normalize_settings({"auto_translate_to": "fr", "dialect": "arz"})
        self.assertEqual(data["dialect"], langs.NEUTRAL)

    def test_no_target_language_yet_keeps_a_neutral_dialect(self):
        data = langs.normalize_settings({"auto_translate_to": "off", "dialect": "arz"})
        self.assertEqual(data["dialect"], langs.NEUTRAL)
        self.assertEqual(data["content_type"], langs.DEFAULT_CONTENT)

    def test_valid_choices_are_kept(self):
        data = langs.normalize_settings({"auto_translate_to": "ar",
                                         "content_type": "lecture", "dialect": "arz"})
        self.assertEqual(data["content_type"], "lecture")
        self.assertEqual(data["dialect"], "arz")
