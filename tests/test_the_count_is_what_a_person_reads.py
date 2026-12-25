# -*- coding: utf-8 -*-
"""العدّاد بيعدّ اللي القارئ بيقراه، مش الوسوم اللي بتترسم.

`{\\an8}` و`<i>` وRLM مش حروف: سطر مليان وسوم كان بيطلع طويل، وسطر فيه كلمة
واحدة وسط وسوم كان بيطلع أطول من الحقيقة. وكل حكم CPS مبني على الرقم ده كان
غلط معاه - الرقم بيقول «السطر ده سريع» أو «طويل» بناءً على حاجة القارئ
مش بيشوفها.
"""
import unittest

import delivery_qa
import subtitles


class TheCountIsWhatAPersonReads(unittest.TestCase):
    def test_a_line_of_nothing_but_tags_counts_zero(self):
        self.assertEqual(0, subtitles.text_length("{\\an8}"))
        self.assertEqual(0, subtitles.text_length("{\\pos(10,20)\\b1}<i></i>"))
        # `{}` الفاضي مش وسم أمر: مفيش أمر جواه، فبيفضل نص زي أي قوس
        # كتبه إنسان. الوسم هو `{\\...}` بس.

    def test_tags_around_a_word_count_the_word_only(self):
        self.assertEqual(5, subtitles.text_length("{\\an8}Hello"))
        self.assertEqual(6, subtitles.text_length("<i>Hello</i>!"))
        self.assertEqual(11, subtitles.text_length("{\\i1}Hello<i> world</i>"))

    def test_a_direction_mark_is_not_a_character(self):
        self.assertEqual(5, subtitles.text_length("مرحبا" + subtitles.RLM))
        self.assertEqual(5, subtitles.text_length(subtitles.RLM + "مرحبا"))

    def test_braces_a_person_typed_are_text(self):
        """الأقواس الحرفية اللي الحرق بيهرّبها نص، مش وسم."""
        self.assertEqual(len("\\{name\\} world"),
                         subtitles.text_length("\\{name\\} world"))

    def test_the_reading_speed_uses_the_same_count(self):
        # 5 حروف في ثانيتين = 2.5، مش 9 حروف
        self.assertEqual(2.5, delivery_qa._cps("{\\an8}Hello", 2.0))
        self.assertEqual(0.0, delivery_qa._cps("{\\an8}", 2.0))

    def test_the_line_check_uses_the_same_count(self):
        rows = [(0.0, 2.0, "{\\an8}short")]
        result = delivery_qa.check_chars_per_line(rows, {"cpl_max": 10})
        self.assertEqual("pass", result["status"],
                         "a line of 5 readable characters was measured as %r and "
                         "failed a 10-character limit" % result["value"])
        self.assertEqual(5, result["value"])

    def test_the_speed_check_uses_the_same_count(self):
        rows = [(0.0, 2.0, "{\\an8}Hello")]
        result = delivery_qa.check_speed(rows, {"cps_max": 3.0})
        self.assertEqual("pass", result["status"],
                         "5 readable characters in 2 seconds were measured as %r "
                         "cps against a 3 cps limit" % result["value"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
