# -*- coding: utf-8 -*-
"""الكارت بيقف عند السقف حتى لو الكلام اللي جوّه قليل.

العيب: التقسيم بيقسم النص، فلما النص ما ينفعش يتقسم أكتر (كلمة واحدة) والمدى
لسه طويل، الكارت كان بياخد المدى كله. النتيجة اللي وصلت من تشغيل حقيقي: كارت
مدته 139.55 ثانية. مش كلام اتقال في دقيقتين وعشر، ده مدى طويل وفيه كلمة أو
اتنين، والكارت بيقعد على الشاشة طول المدى.

المطلوب: كل كارت <= السقف، والكلمة ما تتقطعش، والكلام كله يفضل موجود وبنفس
الترتيب، والكارت القصير ما يتلمسش، وقواعد التسليم (42 حرف للسطر، 20 حرف في
الثانية) تفضل شغالة على الكروت الجديدة.

البوابة: subtitles.reflow — الدالة اللي كل المسارات بتنادي عليها (المحرك،
الترجمة، الحرق، المحرر).
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import subtitles  # noqa: E402

CAP = subtitles.MAX_CUE_SECONDS
LONG_SPAN = 139.55          # أطول سطر في تشغيل حقيقي
FEW_WORDS = "كلمة واحدة بس هنا"


def words(rows):
    return [word for _start, _end, piece in rows
            for word in piece.replace("\n", " ").split()]


class ACueEndsAtTheCap(unittest.TestCase):
    def test_a_long_stretch_with_little_text_ends_each_cue_at_the_cap(self):
        rows = subtitles.reflow([[0.0, LONG_SPAN, FEW_WORDS]], "arabic")
        self.assertGreater(len(rows), 1, "a 139-second cue stayed one cue")
        for start, end, _text in rows:
            self.assertLessEqual(end - start, CAP + 0.001,
                                 "a cue ran %.2f s" % (end - start))

    def test_a_single_word_over_a_long_stretch_does_not_hold_the_screen(self):
        rows = subtitles.reflow([[0.0, LONG_SPAN, "كلمة"]], "arabic")
        self.assertEqual(words(rows), ["كلمة"], "the word was cut or duplicated")
        self.assertLessEqual(rows[0][1] - rows[0][0], CAP + 0.001,
                             "one word held the screen for %.2f s" % (rows[0][1] - rows[0][0]))

    def test_no_cue_boundary_falls_inside_a_word(self):
        for text in (FEW_WORDS, "كلمة", " ".join(["كلمة"] * 40)):
            rows = subtitles.reflow([[0.0, LONG_SPAN, text]], "arabic")
            self.assertEqual(words(rows), text.split(),
                             "the split cut a word or reordered them: %r" % (words(rows),))

    def test_the_words_are_all_still_there_in_order(self):
        text = "الكلام ده اتقال على مدى طويل، وفيه كلمات قليلة، ولازم كله يوصل"
        rows = subtitles.reflow([[0.0, LONG_SPAN, text]], "arabic")
        self.assertEqual(words(rows), text.split(),
                         "the split dropped or reordered words")

    def test_a_short_cue_is_left_exactly_as_it_was(self):
        rows = subtitles.reflow([[0.0, 2.0, "كلام قصير"]], "arabic")
        self.assertEqual(rows, [[0.0, 2.0, "كلام قصير"]])

    def test_the_line_and_speed_rules_hold_across_the_split(self):
        rows = subtitles.reflow([[0.0, LONG_SPAN, " ".join(["كلمة"] * 40)]], "arabic")
        info = subtitles.limits_for("arabic")
        # حلقة على صفر كروت بتعدّي من غير ما تقيس حاجة: بنقيس كل كارت ونعدّهم
        self.assertGreater(len(rows), 1, "the split produced one cue, so nothing was measured")
        measured = 0
        for start, end, piece in rows:
            for line in piece.split("\n"):
                self.assertLessEqual(len(line), info["max_chars"] * info["max_lines"],
                                     "a line is %d characters: %r" % (len(line), line))
            self.assertLessEqual(piece.count("\n") + 1, info["max_lines"])
            speed = subtitles.text_length(piece) / max(0.01, end - start)
            self.assertLessEqual(speed, info["cps"] + 0.001,
                                 "a cue reads at %.1f characters a second" % speed)
            measured += 1
        self.assertEqual(measured, len(rows), "the loop skipped cues")

    def test_the_delivery_check_passes_the_split_it_asked_for(self):
        """نفس الفحص اللي بيحكم على الملف المسلَّم، على الكروت اللي طلعت من التقسيم.

        الأرقام ما تتكتبش هنا: الفحص بياخد السقف من delivery_qa، والتقسيم
        بياخده من subtitles، فلو الاتنين اختلفوا الاختبار ده هو اللي يقول.
        """
        import delivery_qa

        rows = subtitles.reflow([[0.0, LONG_SPAN, FEW_WORDS]], "arabic")
        profile = delivery_qa.profile_for()
        check = delivery_qa.check_max_duration(rows, profile)
        self.assertEqual(check["status"], "pass",
                         "%d of the split cues are still over the cap: %r"
                         % (check["count"], check["cues"]))
        # والفحص نفسه كان بيرفض المصدر: يعني التقسيم هو اللي خلّاه يعدّي
        source = delivery_qa.check_max_duration([[0.0, LONG_SPAN, FEW_WORDS]], profile)
        self.assertEqual(source["status"], "fail")


if __name__ == "__main__":
    unittest.main()
