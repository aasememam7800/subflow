# -*- coding: utf-8 -*-
"""خط النص بيتحدد من أغلب حروفه، مش من أول تطابق في الجدول.

`script_of` كان بيرجع أول خط بيتلاقى له حرف في النص، والجدول بيبدأ بالعربي:
جملة إنجليزي فيها كلمة عربية كانت بتترجع «عربي»، فالترجمة اللاتينية اللي فيها
كانت بتترفض لهدف لاتيني - والحماية دي بالذات هي اللي بتقرر.

الاختبار بيدخل من الباب: `tm.script_fits`، وده اللي الكود بينده عشان يقرر
إذا كان الصف ينفع للغة الهدف.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tm  # noqa: E402


class ScriptOfTests(unittest.TestCase):
    def test_a_single_script_is_named_whatever_the_table_order(self):
        self.assertEqual(tm.script_of("مرحبا بالعالم"), "arabic")
        self.assertEqual(tm.script_of("hello world"), "latin")
        self.assertEqual(tm.script_of("Привет"), "cyrillic")
        self.assertEqual(tm.script_of("שלום"), "hebrew")

    def test_the_majority_of_letters_decides_not_the_first_match(self):
        # إنجليزي فيه كلمة عربية واحدة: عربي كان بيفوز لأنه أول الجدول
        self.assertEqual(tm.script_of("the export finished مرحبا"), "latin")
        # والعكس: عربي فيه كلمة إنجليزية واحدة
        self.assertEqual(tm.script_of("التصدير خلص export"), "arabic")

    def test_a_tie_goes_to_the_earlier_script_in_the_table(self):
        # نص متساوي الحروف: النتيجة لازم تكون ثابتة، مش تابعة لترتيب الحروف
        self.assertEqual(tm.script_of("مرحبا hello"), tm.script_of("hello مرحبا"))
        self.assertEqual(tm.script_of("مرحبا hello"), "arabic")

    def test_digits_and_punctuation_have_no_opinion(self):
        self.assertEqual(tm.script_of("123 456 - 789"), "")
        self.assertEqual(tm.script_of(""), "")
        self.assertEqual(tm.script_of("١٢٣ ٤٥٦"), "")

    def test_a_latin_row_with_one_arabic_word_fits_a_latin_target(self):
        """الباب اللي الكود بيقفل منه: صف إنجليزي فيه كلمة عربية.

        قبل الإصلاح كان بيتحسب عربي، فكان بيترفض لهدف إنجليزي - الصف الصح
        بيتشال من الذاكرة بدل ما يترجع.
        """
        self.assertTrue(tm.script_fits("the export finished مرحبا", "en"))
        self.assertFalse(tm.script_fits("the export finished مرحبا", "ar"))

    def test_an_arabic_row_with_one_english_word_fits_an_arabic_target(self):
        self.assertTrue(tm.script_fits("التصدير خلص export", "ar"))
        self.assertFalse(tm.script_fits("التصدير خلص export", "en"))


if __name__ == "__main__":
    unittest.main()
