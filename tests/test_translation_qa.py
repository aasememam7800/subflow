# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import translation_qa as qa


def codes(issues):
    return [item["code"] for item in issues]


class CheckLineTest(unittest.TestCase):
    def test_clean_arabic(self):
        self.assertEqual(qa.check_line(
            "We paid 1,000 dollars on 2026-01-05.",
            "دفعنا ١٠٠٠ دولار في 2026-01-05.", src="en", dst="ar"), [])

    def test_clean_english(self):
        self.assertEqual(qa.check_line(
            "دفعنا ٥٠ جنيهًا أمس.", "We paid 50 pounds yesterday.",
            src="ar", dst="en"), [])

    def test_number_changed_is_blocking(self):
        issues = qa.check_line("The price is 50 dollars.",
                               "السعر 15 دولارًا.", src="en", dst="ar")
        self.assertIn("numbers", codes(issues))
        self.assertTrue(any(i["severity"] == "error" for i in issues))

    def test_decimal_comma_and_thousands_pass(self):
        self.assertNotIn("numbers", codes(qa.check_line(
            "It weighs 1.5 kg, about 2,000 grams in total here.",
            "وزنه 1,5 كجم، حوالي 2000 جرام في المجموع هنا.",
            src="en", dst="ar")))

    def test_glossary_mandatory(self):
        issues = qa.check_line("Ahmed arrived early today.",
                               "وصل الرجل مبكرًا اليوم.", src="en", dst="ar",
                               glossary={"Ahmed": "أحمد"})
        self.assertIn("glossary", codes(issues))
        self.assertEqual(qa.check_line(
            "Ahmed arrived early today.", "وصل أحمد مبكرًا اليوم.",
            src="en", dst="ar", glossary={"Ahmed": "أحمد"}), [])

    def test_empty_and_copy_blocking(self):
        self.assertIn("empty", codes(qa.check_line(
            "Hello there friend.", "", src="en", dst="ar")))
        # نسخ كامل لست كلمات ذات معنى: حجر. النسخ القصير (<4 كلمات)
        # مراجعة فقط، لأن الأسماء والردود القصيرة قد تبقى مشروعة.
        self.assertIn("untranslated_copy", codes(qa.check_line(
            "Hello there my good friend today.",
            "Hello there my good friend today.",
            src="en", dst="ar")))
        self.assertIn("untranslated_copy_review", codes(qa.check_line(
            "Hello there friend.", "Hello there friend.",
            src="en", dst="ar")))

    def test_placeholder_and_tag_loss(self):
        issues = qa.check_line(r"⟦1⟧ said <i>hello</i> {name}",
                               "قال مرحبًا", src="en", dst="ar")
        self.assertIn("placeholders", codes(issues))
        self.assertIn("tags", codes(issues))

    def test_repetition_loop(self):
        issues = qa.check_line(
            "He kept saying the same thing again and again.",
            "قال قال قال قال قال قال قال قال", src="en", dst="ar")
        self.assertIn("repetition_loop", codes(issues))

    def test_wrong_script_blocking(self):
        issues = qa.check_line("مرحبًا بكم في القاهرة اليوم.",
                               "Welcome to Cairo today everyone.",
                               src="ar", dst="ar")
        self.assertIn("wrong_script", codes(issues))

    def test_length_ratio_warning_only(self):
        # نسبة طول خارج الحدود من جهة الإطالة: تحذير فقط. أما الحذف
        # الشديد فبوابة too_short منفصلة بخطورة error.
        issues = qa.check_line(
            "Short line here.",
            "هذه ترجمة طويلة جدًا مقارنة بالمصدر القصير هنا اليوم في المدينة الكبيرة.",
            src="en", dst="ar")
        self.assertIn("length_ratio", codes(issues))
        self.assertTrue(all(i["severity"] == "warning" for i in issues))
        short = qa.check_line(
            "This is a fairly long sentence with several words in it.",
            "نعم.", src="en", dst="ar")
        self.assertIn("too_short", codes(short))

    def test_arabic_display_warnings(self):
        long_line = " ".join(["كلمة"] * 30)
        issues = qa.check_line("A long line of speech here today.",
                               long_line, src="en", dst="ar", duration=2.0)
        self.assertIn("display_cps", codes(issues))
        three = "سطر أول هنا\nسطر ثان هنا\nسطر ثالث هنا"
        self.assertIn("display_lines", codes(qa.check_line(
            "Three short lines of speech.", three, src="en", dst="ar")))


class CheckRowsTest(unittest.TestCase):
    def test_report_and_quarantine(self):
        source = [[0, 2, "We paid 50 dollars."],
                  [2, 4, "See you tomorrow morning."]]
        target = [[0, 2, "دفعنا 15 دولارًا."],
                  [2, 4, "أراك غدًا صباحًا."]]
        report = qa.check_rows(source, target, src="en", dst="ar")
        self.assertEqual(report["summary"]["total"], 2)
        self.assertEqual(report["summary"]["quarantined"], 1)
        self.assertFalse(qa.tm_safe(report, 0))
        self.assertTrue(qa.tm_safe(report, 1))
        # النصوص لا تتعدل
        self.assertEqual(target[0][2], "دفعنا 15 دولارًا.")


if __name__ == "__main__":
    unittest.main()
