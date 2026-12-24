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

    def test_a_tie_is_not_an_answer_and_the_row_is_translated_again(self):
        """تعادل ٥/٥: مفيش خط أغلب، فالسطر ما بيتاخدش من الذاكرة.

        قبل كده التعادل كان بيروح للعربي لأن العربي أول الجدول - قرار من ترتيبنا
        مش من النص. دلوقتي الاتنين بيترجموا من جديد، في أي ترتيب للكلمات.
        """
        for text in ("مرحبا hello", "hello مرحبا"):
            self.assertEqual(tm.script_of(text), tm.TIE_BETWEEN_SCRIPTS)
            self.assertFalse(tm.script_fits(text, "ar"))
            self.assertFalse(tm.script_fits(text, "en"))

    def test_the_cost_is_visible_a_longer_latin_name_declines_a_valid_arabic_line(self):
        """الثمن: سطر عربي سليم فيه اسم لاتيني أطول منه بيتترجم من جديد.

        الترجمة الزيادة أرخص من نشر سطر بلغة غلط، بس الثمن ده حقيقي ولازم يبان.
        """
        line = "التقرير جاهز Ahmed Mohamed Ali"
        self.assertEqual(tm.script_of(line), "latin")
        self.assertFalse(tm.script_fits(line, "ar"))

    def test_a_german_line_with_one_arabic_word_is_still_used(self):
        line = "Die Datei ist fertig يا صديق"
        self.assertEqual(tm.script_of(line), "latin")
        self.assertTrue(tm.script_fits(line, "de"))

    def test_a_script_outside_the_table_passes(self):
        """خط مش في الستة (الهندية) مالوش حكم هنا، فبيفوت زي الأول."""
        self.assertEqual(tm.script_of("नमस्ते"), "")
        self.assertTrue(tm.script_fits("नमस्ते", "hi"))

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
