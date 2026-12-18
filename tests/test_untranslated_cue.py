# -*- coding: utf-8 -*-
"""السطر اللي رجع من غير ترجمة: النصين اللي بيمسكوه، والإعفاءات.

القياس اللي الحالات دي مبنية عليه: 110 سطر من 1012 في اتجاه إنجليزي→عربي
اتعلّموا، منهم 77 نسخة حرفية من الأصل و33 اتعدّلوا شوية ولسه إنجليزي.
فحص المساواة لوحده بيمسك الـ77 ويسيب الـ33، فالنص التاني مش ترف.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import translation_qa  # noqa: E402


class UntranslatedCueTests(unittest.TestCase):
    def check(self, source, target, src="en", dst="ar"):
        return translation_qa.is_untranslated_cue(source, target, src, dst)

    def test_a_long_line_that_came_back_identical_is_untranslated(self):
        line = "the committee approved the budget for next year"
        self.assertTrue(self.check(line, line))

    def test_the_same_line_with_one_word_swapped_is_still_caught(self):
        # ده النوع اللي فحص المساواة بيسيبه: كلمة اتغيرت والجملة لسه إنجليزي
        source = "the committee approved the budget for next year"
        target = "the committee approved the plan for next year"
        self.assertTrue(self.check(source, target))

    def test_short_lines_that_are_identical_are_not_counted(self):
        # «OK.» و«2019» و«Dr. Smith» متطابقة وده صح فيها
        for line in ("OK.", "2019", "Dr. Smith", "SubFlow"):
            self.assertFalse(self.check(line, line), line)

    def test_a_real_translation_is_not_flagged(self):
        self.assertFalse(self.check("the committee approved the budget",
                                    "اللجنة وافقت على الموازنة للسنة الجاية"))

    def test_a_short_arabic_line_is_not_flagged_for_script(self):
        self.assertFalse(self.check("yes", "نعم"))

    def test_numbers_and_urls_are_exempt(self):
        for line in ("2024-12-17", "https://example.com/a/b", "1,250.00"):
            self.assertFalse(self.check(line, line), line)

    def test_the_same_language_twice_is_not_a_defect(self):
        # ترجمة من العربية للعربية مش شغل التطبيق أصلًا
        self.assertFalse(self.check("مرحبا بالعالم", "مرحبا بالعالم", "ar", "ar"))

    def test_an_english_line_in_an_arabic_file_is_caught_by_script(self):
        # أطول من 12 حرف، ومفيش حروف عربية: النص التاني بيمسكه
        self.assertTrue(self.check("good morning everyone", "good morning everyone!"))


if __name__ == "__main__":
    unittest.main()
