# -*- coding: utf-8 -*-
"""اتجاه الترجمة مكان واحد: القالب. مفيش نسخة تانية تقدر تخالفه.

اللي اتجرّب على ويندوز: ملف الإعدادات فيه القالب auto→ar وفيه كمان
translate_from=ar / translate_to=en، فالصفحة بتقول اتجاه والقالب بيقول عكسه.

القرار اللي الاختبارات دي بتحرسه: القالب هو المرجع، لأنه اللي التشغيل بيقراه
(start_batch بيحوّله لـ language وauto_translate_to، واسم الملف الناتج بيتحسب
منه). translate_from/translate_to كانوا نسخة تانية مالهاش مالك، فبتتشال.

الاختبارات دي بتفشل على الكود القديم: الدوال مش موجودة، والصفحة لسه بتكتب
المفتاحين، وstate مش بينضّفهم.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import langs


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


# نفس قايمة صفحة الترجمة: أربع لغات، مفيش auto
CODES = ["ar", "en", "ko", "ja"]


class ThePresetIsTheStoredPair(unittest.TestCase):
    def test_the_preset_says_the_pair(self):
        settings = {"client_preset": {"src": "auto", "dst": "ar"},
                    "translate_from": "ar", "translate_to": "en"}
        self.assertEqual(langs.preset_pair(settings), ("auto", "ar"))

    def test_an_old_file_without_a_preset_dict_still_reads(self):
        self.assertEqual(langs.preset_pair({"preset_src": "en", "preset_dst": "ja"}),
                         ("en", "ja"))

    def test_a_file_with_nothing_says_the_defaults(self):
        self.assertEqual(langs.preset_pair({}), ("ar", "en"))
        self.assertEqual(langs.preset_pair(None), ("ar", "en"))

    def test_an_empty_preset_dict_is_not_a_pair(self):
        # قاموس فاضي مش اتجاه: بنقرا المفاتيح المفردة بدل ما نرجع ar/en
        self.assertEqual(langs.preset_pair({"client_preset": {},
                                            "preset_src": "en", "preset_dst": "ko"}),
                         ("en", "ko"))


class TheTranslatePageFollowsIt(unittest.TestCase):
    def test_the_target_comes_from_the_preset(self):
        # القالب auto→ar: الصفحة بترجم لـ ar، مش لـ en
        src, dst = langs.translate_pair({"client_preset": {"src": "auto", "dst": "ar"}}, CODES)
        self.assertEqual(dst, "ar")
        self.assertEqual(src, "en")

    def test_a_source_the_page_can_offer_is_kept(self):
        self.assertEqual(langs.translate_pair({"preset_src": "en", "preset_dst": "ar"}, CODES),
                         ("en", "ar"))
        self.assertEqual(langs.translate_pair({"preset_src": "ar", "preset_dst": "ja"}, CODES),
                         ("ar", "ja"))

    def test_the_source_is_never_the_target(self):
        # قالب ar→ar مش اتجاه ترجمة: الصفحة بتختار مصدر تاني بدل ما ترفض
        src, dst = langs.translate_pair({"preset_src": "ar", "preset_dst": "ar"}, CODES)
        self.assertEqual(dst, "ar")
        self.assertNotEqual(src, dst)

    def test_the_page_never_offers_a_language_outside_its_list(self):
        src, dst = langs.translate_pair({"preset_src": "auto", "preset_dst": "de"}, CODES)
        self.assertIn(dst, CODES)
        self.assertIn(src, CODES)
        self.assertNotEqual(src, dst)


class TheOldPairIsRemoved(unittest.TestCase):
    def test_both_old_keys_go(self):
        settings = {"client_preset": {"src": "auto", "dst": "ar"},
                    "translate_from": "ar", "translate_to": "en", "quality": "small"}
        self.assertEqual(langs.forget_stale_pair(settings), ["translate_from", "translate_to"])
        self.assertEqual(settings, {"client_preset": {"src": "auto", "dst": "ar"},
                                    "quality": "small"})

    def test_nothing_to_remove_is_not_an_error(self):
        self.assertEqual(langs.forget_stale_pair({"quality": "small"}), [])
        self.assertEqual(langs.forget_stale_pair(None), [])

    def test_the_page_no_longer_stores_a_pair_of_its_own(self):
        text = _read(os.path.join("subflow_qt", "pages_tools.py"))
        self.assertNotIn("translate_from", text)
        self.assertNotIn("translate_to", text)
        self.assertIn("langs.translate_pair(", text)

    def test_the_settings_drop_the_old_pair_on_load_and_on_save(self):
        text = _read(os.path.join("subflow_qt", "state.py"))
        # مرة عند التحميل (فأول حفظ بعد الترقية بيمسحهم) ومرة عند الحفظ
        self.assertEqual(text.count("langs.forget_stale_pair("), 2)
        self.assertIn("preset.src, preset.dst = langs.preset_pair(", text)


if __name__ == "__main__":
    unittest.main()
