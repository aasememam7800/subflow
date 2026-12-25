# -*- coding: utf-8 -*-
"""القطع ما بيقسّمش بلوك ASS نصّه في سطر ونصّه في التاني.

الفحص بيعدّ اللي بيتقري (بلا وسوم) وبيقصّ على مكان خام. من غير التحويل بين
الاتنين، `{\\pos(10,20)\\an8}hello world` كان بيتقسم
`{\\pos(10,` / `20)\\an8}he` / `llo world` - ASS مكسور في الفيديو، والسطر
اللي القارئ بيشوفه مالوش معنى.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import qc  # noqa: E402
import subtitles  # noqa: E402

PLAIN = "hello world this is a long line"
TAGGED = "{\\pos(10,20)\\an8}" + PLAIN
ITALIC = "<i>" + PLAIN + "</i>"


def readable_lengths(pieces):
    return [subtitles.text_length(piece) for piece in pieces]


class TheCutNeverSplitsATag(unittest.TestCase):
    def test_a_piece_never_has_half_a_block(self):
        for piece in qc._split_text(TAGGED, 12):
            self.assertEqual(piece.count("{"), piece.count("}"),
                             "a piece carries half an ASS block: %r" % (piece,))

    def test_a_piece_never_has_half_an_html_tag(self):
        for piece in qc._split_text(ITALIC, 12):
            self.assertEqual(piece.count("<"), piece.count(">"),
                             "a piece carries half a tag: %r" % (piece,))

    def test_the_break_points_are_the_clean_line_s_break_points(self):
        self.assertEqual(readable_lengths(qc._split_text(PLAIN, 12)),
                         readable_lengths(qc._split_text(TAGGED, 12)),
                         "the tag moved where the line is cut")

    def test_the_cut_is_not_inside_the_tag(self):
        cut = qc._cut_point(TAGGED, 5)
        prefix = TAGGED[:cut]
        self.assertEqual(prefix.count("{"), prefix.count("}"),
                         "the cut landed inside the tag: %r" % (prefix,))

    def test_the_cut_does_not_land_on_a_comma_inside_a_block(self):
        """الفاصلة اللي جوه \\pos مش مكان قطع: القارئ ما بيشوفهاش."""
        cut = qc._cut_point(TAGGED, 12)
        self.assertGreater(cut, TAGGED.index("}"),
                           "the cut is inside the position block")

    def test_a_comma_inside_the_block_is_never_the_cut(self):
        """لما مفيش ترقيم ولا مسافة بعد الوسم، الفاصلة اللي جواه هي المرشح الوحيد -
        ولو الفحص شافها بيقطع جوه البلوك."""
        text = "{\\pos(10,20)\\an8}abcd"
        cut = qc._cut_point(text, 2)
        self.assertGreaterEqual(cut, text.index("}") + 1,
                                "the cut landed inside the position block: %r"
                                % (text[:cut],))

    def test_an_untagged_line_is_cut_where_it_always_was(self):
        self.assertEqual(qc._cut_point(PLAIN, 12), PLAIN.rindex(" ", 0, 13)
                         if " " in PLAIN[:13] else 12)


class RawIndexTests(unittest.TestCase):
    def test_the_index_skips_the_block(self):
        """حرف واحد بيتقري بعد البلوك: المكان الخام بعد البلوك وفيه الحرف."""
        self.assertEqual(len("{\\an8}a"), subtitles.raw_index_for_readable("{\\an8}abc", 1))
        self.assertEqual(len("{\\an8}ab"), subtitles.raw_index_for_readable("{\\an8}abc", 2))

    def test_a_count_past_the_end_is_the_end(self):
        text = "{\\an8}abc"
        self.assertEqual(len(text), subtitles.raw_index_for_readable(text, 99))

    def test_a_zero_or_negative_count_is_the_start(self):
        self.assertEqual(0, subtitles.raw_index_for_readable("abc", 0))
        self.assertEqual(0, subtitles.raw_index_for_readable("abc", -3))

    def test_bidi_marks_are_not_counted(self):
        self.assertEqual(len("a\u200eb"),
                         subtitles.raw_index_for_readable("a\u200eb", 2))


if __name__ == "__main__":
    unittest.main()
