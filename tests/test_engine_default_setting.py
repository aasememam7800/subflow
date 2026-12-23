# -*- coding: utf-8 -*-
"""المحرك الافتراضي لما المفتاح مش موجود: محرك البرنامج، مش "google".

`video_clean.py` كان فيه تلات نسخ من نفس القرار - `self.settings.get(
"translate_engine", "google")` في مسار الترجمة (:3231)، ونفس الحاجة في بانل
اختيار المحرك (:5913)، و`getattr(self, "_engine", "google")` في `engine()`
(:5956). و"google" مش في `translate.ENGINES` أصلًا في البايلد ده: ENGINES هي
["auto"] + OFFLINE_ENGINES، والكود بيحوّل أي قيمة برّاها لـDEFAULT_ENGINE عند
التحميل. يعني الافتراضي ده بيسمّي محرك البرنامج مش بيوفّره.

الحالة اللي المفتاح فيها مش موجود حقيقية: أي قاموس إعدادات اتبني بإيد (اختبار،
أداة، استيراد قديم) بيوصل للافتراضي ده. الاختبارات دي بتقيس القرار من مكان
واحد، والمسار اللي بيوصله.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402
import video_clean  # noqa: E402


class TheDefaultEngine(unittest.TestCase):
    def test_a_settings_dict_without_the_key_gets_the_shipped_engine(self):
        self.assertEqual(video_clean.engine_from_settings({}), translate.DEFAULT_ENGINE)
        self.assertEqual(video_clean.engine_from_settings(None), translate.DEFAULT_ENGINE)

    def test_a_chosen_engine_is_kept(self):
        for name in translate.OFFLINE_ENGINES + ["auto"]:
            self.assertEqual(video_clean.engine_from_settings({"translate_engine": name}),
                             name)

    def test_the_default_is_an_engine_this_build_offers(self):
        """الافتراضي لازم يكون من ENGINES - "google" مش منها في البايلد ده."""
        self.assertIn(translate.DEFAULT_ENGINE, translate.ENGINES)
        self.assertNotIn("google", translate.ENGINES)
        self.assertNotEqual(video_clean.engine_from_settings({}), "google")

    def test_the_three_call_sites_use_the_one_decision(self):
        """مفيش نسخة تانية من القرار بالحرف القديم في الملف."""
        with open(os.path.join(HERE, "video_clean.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertTrue('translate_engine", "google"' not in source,
                        "a call site still defaults the engine to google")
        self.assertTrue('_engine", "google"' not in source,
                        "engine() still falls back to google")


if __name__ == "__main__":
    unittest.main()
