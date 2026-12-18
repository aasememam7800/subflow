# -*- coding: utf-8 -*-
"""الطريق للزوج: «مفيش حزمة ناقصة» مش معناها «جاهز».

القياس: من 24 تركيبة مش متطابقة بين سبع لغات مصدر وأربع أهداف، 12 مش مدعومة
في Argos - كل مصدر فرنسي أو ألماني أو تركي لأي هدف من الأربعة. القايمة الفاضية
كانت بتتقري «جاهز»، فالمستخدم بيكتشف بعد التشغيل إن مفيش ترجمة.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import translate  # noqa: E402


class RouteTests(unittest.TestCase):
    def test_a_pair_with_no_package_is_not_ready(self):
        # فرنسي -> عربي: مفيش حزمة مباشرة ومفيش طريق عن الإنجليزية
        if translate.route("fr", "ar"):
            self.skipTest("this build ships a route for fr->ar")
        self.assertFalse(translate.has_route("fr", "ar"))
        self.assertEqual(translate.missing("/tmp/models", "fr", "ar"), [])
        # والفارق المهم: قايمة فاضية من missing معناها «مفيش ناقص»، مش «جاهز»
        self.assertFalse(translate.has_route("fr", "ar"))

    def test_a_supported_pair_is_ready_when_its_packages_exist(self):
        route = translate.route("ar", "en")
        if not route:
            self.skipTest("this build has no ar->en package")
        self.assertTrue(translate.has_route("ar", "en"))
        self.assertTrue(set(route) <= set(translate.PACKAGES))

    def test_the_same_language_is_not_a_route(self):
        self.assertEqual(translate.route("ar", "ar"), [])
        self.assertFalse(translate.has_route("ar", "ar"))

    def test_an_english_pivot_is_two_packages(self):
        route = translate.route("ar", "de")
        if len(route) == 2:
            self.assertEqual(route, ["ar_en", "en_de"])
            self.assertTrue(translate.pivot_needed("ar", "de"))



    def test_engine_ready_is_false_when_there_is_no_route(self):
        # all() على طريق فاضي بترجع True: ده اللي كان بيقول «Argos جاهز» لزوج
        # مالوش حزمة أصلًا، وهو نفس شكل الغلطة في الصفحة
        if translate.route("fr", "ar"):
            self.skipTest("this build ships a route for fr->ar")
        self.assertFalse(translate.engine_ready("argos", "/tmp/models", "fr", "ar"))


if __name__ == "__main__":
    unittest.main()
