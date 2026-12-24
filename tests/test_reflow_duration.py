# -*- coding: utf-8 -*-
"""سقف مدة الكارت في reflow: كل كارت <= 7 ثواني، والقطع عند حد كلمة."""
import unittest

import subtitles


class ReflowDurationTests(unittest.TestCase):
    def test_long_arabic_cue_is_split_under_the_cap(self):
        text = ("هذه جملة أولى طويلة بعض الشيء، وهذه جملة ثانية طويلة أيضًا، "
                "وهذه جملة ثالثة تكمل المعنى إلى آخره.")
        rows = subtitles.reflow([[0.0, 20.0, text]], "arabic")
        self.assertGreater(len(rows), 1)
        for start, end, _text in rows:
            self.assertLessEqual(end - start, subtitles.MAX_CUE_SECONDS + 0.001)
        words_in = text.split()
        words_out = [word for _s, _e, piece in rows
                     for word in piece.replace("\n", " ").split()]
        self.assertEqual(words_in, words_out)

    def test_no_cut_inside_a_word(self):
        rows = subtitles.reflow([[0.0, 20.0, "كلمة " * 1 + "طويلة جدا " * 12]], "arabic")
        for _s, _e, piece in rows:
            for word in piece.replace("\n", " ").split():
                self.assertIn(word, ("كلمة", "طويلة", "جدا"))

    def test_a_single_word_longer_than_the_cap_stays_whole_and_the_cue_is_capped(self):
        # القاعدة القديمة كانت: الكلمة تفضل كاملة والكارت ياخد المدى كله،
        # وlong_cues يعلّمه. دي اللي طلّعت كارت 139.55 ثانية من كلمة واحدة.
        # الكلمة لسه بتفضل كاملة (ما اتقطعش)، بس الكارت بيقف عند السقف.
        rows = subtitles.reflow([[0.0, 10.0, "Supercalifragilisticexpialidocious"]], "latin")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][2], "Supercalifragilisticexpialidocious")
        self.assertLessEqual(rows[0][1] - rows[0][0], subtitles.MAX_CUE_SECONDS + 0.001)
        self.assertEqual(subtitles.long_cues(rows), [])

    def test_a_noun_phrase_is_not_split_when_there_is_a_choice(self):
        text = ("ويتوزع متحدثوها في الوطن العربي كله، وأيضًا في مصر والسودان "
                "وتشاد ومالي والسنغال")
        rows = subtitles.reflow([[0.0, 14.0, text]], "arabic")
        self.assertGreater(len(rows), 1)
        for _start, _end, piece in rows:
            words = piece.replace("\n", " ").split()
            if "الوطن" in words:
                self.assertIn("العربي", words, "الوطن and العربي ended up in different cues")

    def test_dense_definite_articles_still_split_under_the_cap(self):
        # كل الكلمات تقريبًا معرّفة بـ«ال»، فمفيش حد كلمة يمنع كسر جملة اسمية؛
        # المطلوب هنا إن السقف يتحقق والنص مايضيعش.
        text = ("اللغة العربية هي أكثر اللغات السامية تحدثًا في الوطن العربي "
                "ويتوزع متحدثوها في الوطن العربي كله")
        rows = subtitles.reflow([[0.0, 16.0, text]], "arabic")
        self.assertGreater(len(rows), 1)
        for start, end, _text in rows:
            self.assertLessEqual(end - start, subtitles.MAX_CUE_SECONDS + 0.001)
        self.assertEqual(" ".join(text.split()),
                         " ".join(piece.replace("\n", " ") for _s, _e, piece in rows).strip())

    def test_cjk_long_cue_keeps_every_character(self):
        text = "その中で結構きな割り合いを染めてるから例えばそれは動態にあたるかなとかね"
        rows = subtitles.reflow([[0.0, 12.0, text]], "japanese")
        self.assertGreater(len(rows), 1)
        self.assertEqual("".join(piece.replace("\n", "").replace(" ", "") for _s, _e, piece in rows), text)
        for start, end, _text in rows:
            self.assertLessEqual(end - start, subtitles.MAX_CUE_SECONDS + 0.001)

    def test_a_short_cue_is_left_alone(self):
        rows = subtitles.reflow([[0.0, 2.0, "كلام قصير"]], "arabic")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][2], "كلام قصير")

    def test_no_piece_is_shorter_than_the_family_floor(self):
        text = ("هذه جملة أولى طويلة بعض الشيء، وهذه جملة ثانية طويلة أيضًا، "
                "وهذه جملة ثالثة تكمل المعنى إلى آخره.")
        rows = subtitles.reflow([[0.0, 20.0, text]], "arabic")
        floor = subtitles.limits_for("arabic")["min_seconds"]
        for start, end, _text in rows:
            self.assertGreaterEqual(round(end - start, 3), floor - 0.001)


if __name__ == "__main__":
    unittest.main()
