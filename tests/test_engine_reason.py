# -*- coding: utf-8 -*-
"""سبب اختيار المحرك: كل محرك بيتعرض، والسبب بيظهر جنبه، والرفضين مختلفين.

الرفض الأول: زوج لغات مفيش ليه مسار بالمحرك المحلي. الرفض التاني: محرك
بيشتغل بمفتاح محفوظ والقبو ما اتقراش — وده مش "مفيش مفتاح".
"""
import sys
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import translate


class EngineReasonTest(unittest.TestCase):
    def tearDown(self):
        translate.set_key_state({})
        translate.configure({})

    def test_every_engine_in_this_version_is_listed_whatever_the_settings(self):
        names = [code for _label, code in translate.engine_choices({})]
        for expected in ("auto", "argos", "mymemory", "deepl", "google_cloud"):
            self.assertIn(expected, names)
        # إعدادات مقفولة ومفيش مفاتيح: القايمة زي ما هي
        self.assertEqual(names, [code for _label, code in translate.engine_choices(
            {"online_engines": False})])
        self.assertEqual(len(names), len(set(names)))

    def test_an_argos_pair_with_no_route_is_its_own_refusal(self):
        self.assertEqual(translate.route("en", "zh"), [])
        self.assertEqual(translate.engine_blocker("argos", {}, src="en", dst="zh"), "no_route")
        # زوج ليه مسار ما بيقولش حاجة
        self.assertEqual(translate.route("en", "ar"), ["en_ar"])
        self.assertEqual(translate.engine_blocker("argos", {}, src="en", dst="ar"), "")

    def test_a_key_that_cannot_be_read_is_not_a_missing_key(self):
        settings = {"online_engines": True}
        self.assertEqual(translate.engine_blocker("deepl", settings), "key_missing")
        translate.set_key_state({"deepl": "vault_failed"})
        self.assertEqual(translate.engine_blocker("deepl", settings), "key_vault_failed")
        # ومفتاح متسجل بيتشال من الحالة دي
        translate.configure({"deepl": "abc"})
        self.assertEqual(translate.engine_blocker("deepl", settings), "key_vault_failed")

    def test_the_note_says_the_reason_or_what_leaves_the_machine(self):
        translate.configure({"deepl": "abc"})
        settings = {"online_engines": True}
        self.assertEqual(translate.engine_note("deepl", settings), "keyed")
        self.assertEqual(translate.engine_note("mymemory", settings), "online")
        self.assertEqual(translate.engine_note("argos", settings, src="en", dst="ar"), "")
        self.assertEqual(translate.engine_note("mymemory", {"online_engines": False}),
                         "online_off")


if __name__ == "__main__":
    unittest.main()
