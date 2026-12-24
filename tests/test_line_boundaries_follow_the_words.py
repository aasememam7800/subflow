# -*- coding: utf-8 -*-
"""حد السطر جوه المقطع بيقع على كلمة، ومكانها في الوقت هو اللي بيحدده.

القياس على 100 ثانية كلام حقيقي (تقرير 2026-12-25) طلّع حد فاصل متأخر 482
مللي: التقسيم كان بيحسب الوقت بنسبة حروف النص، والحرف مش وحدة صوت. لما توقيت
الكلمات يكون متاح، الحد بيتاخد من الساعة نفسها: أقرب كلمة لنص المدة.
"""
import unittest

import subtitles


TEXT = ("فإنك إن داومت النظر فيه لم تعدم فوائده وفهم معانيه على مر الأيام")
STARTS = [0.0, 0.6, 1.2, 1.9, 2.4, 3.1, 3.6, 4.4, 5.2, 5.9, 6.5, 7.0, 7.2]
END = 7.4
CAP = 7.0
FLOOR = 0.9


class TheBoundaryFollowsTheWordClock(unittest.TestCase):
    def setUp(self):
        self.words = TEXT.split()
        assert len(self.words) == len(STARTS), "the fixture must line up"

    def _split(self, word_starts=None):
        return subtitles._fit_duration(0.0, END, TEXT, "arabic", CAP, FLOOR,
                                       word_starts)

    def test_the_boundary_is_the_word_start_nearest_the_middle(self):
        rows = self._split(STARTS)
        self.assertEqual(len(rows), 2, "a %ss cue over a %ss cap splits in two"
                         % (END, CAP))
        middle = END / 2.0
        expected = min(range(1, len(STARTS)), key=lambda i: abs(STARTS[i] - middle))
        self.assertAlmostEqual(rows[0][1], STARTS[expected], places=3,
                               msg="the boundary is not on the word nearest the middle")
        self.assertAlmostEqual(rows[1][0], STARTS[expected], places=3)
        # النص بيتقسم عند نفس الكلمة اللي الساعة اختارتها، مش عند نص الحروف
        self.assertEqual(rows[0][2].split(), self.words[:expected])
        self.assertEqual(rows[1][2].split(), self.words[expected:])

    def test_the_text_and_the_time_cut_at_the_same_word(self):
        rows = self._split(STARTS)
        self.assertEqual(rows[0][2].split()[-1], self.words[
            len(rows[0][2].split()) - 1])
        self.assertNotEqual(rows[0][2], rows[1][2])

    def test_without_word_timings_the_old_character_share_stays(self):
        """مفيش توقيت كلمات: السلوك زي ما كان، فالفرق ما بيوصلش للمنتج."""
        plain = self._split(None)
        self.assertEqual(len(plain), 2)
        halves = subtitles._halve_text(TEXT, "arabic")
        self.assertIsNotNone(halves)
        left, right = halves
        weight = max(1, subtitles.text_length(left)) + max(1, subtitles.text_length(right))
        expected = END * (max(1, subtitles.text_length(left)) / float(weight))
        self.assertAlmostEqual(plain[0][1], round(expected, 3), places=3)

    def test_a_clock_that_does_not_match_the_words_is_ignored(self):
        """عدد توقيتات مش مطابق لعدد الكلمات: التطابق الغلط أسوأ من عدمه."""
        rows = self._split(STARTS[:-1])
        plain = self._split(None)
        self.assertEqual(rows, plain)


if __name__ == "__main__":
    unittest.main()
