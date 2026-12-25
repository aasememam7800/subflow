# -*- coding: utf-8 -*-
"""اللف بيتقسم على اللي القارئ بيقراه، مش على طول السلسلة.

الوسم `{\\an8}` بياخد ستة حروف من حد السطر، و`<i>` بياخد تلاتة، وعلامة
الاتجاه واحدة. فسطر واحد بالكلمات نفسها كان بيتقسم في مكانين مختلفين حسب
وسومه: النص اللي بيتحرر (اللي بيشيل الوسوم) والنص المترجم (اللي بيرجّعها
`translate._keep_format`) بيتلفّوا بشكل مختلف، والفرق بيبان في الفيديو.

القاعدة: نفس الكلمات = نفس نقاط القطع.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import subtitles  # noqa: E402

PLAIN = "one two three four five six seven eight"
TAGGED = "{\\an8}" + PLAIN
ITALIC = "<i>" + PLAIN + "</i>"
MIXED = "one two <i>three four</i> five six seven eight"


def breaks(lines):
    """عدد الكلمات في كل سطر: ده اللي «نقطة القطع» بتعنيه."""
    return [len(line.split()) for line in lines]


class TheWrapCountsReadableText(unittest.TestCase):
    def test_a_top_tag_does_not_move_the_break(self):
        for limit in (12, 18, 24, 30):
            self.assertEqual(breaks(subtitles._split_words(PLAIN, limit)),
                             breaks(subtitles._split_words(TAGGED, limit)),
                             "the {\\an8} tag moved the break at limit %d" % limit)

    def test_italic_tags_do_not_move_the_break(self):
        for limit in (12, 18, 24, 30):
            self.assertEqual(breaks(subtitles._split_words(PLAIN, limit)),
                             breaks(subtitles._split_words(ITALIC, limit)),
                             "the <i> tags moved the break at limit %d" % limit)

    def test_a_tag_in_the_middle_does_not_move_the_break(self):
        for limit in (12, 18, 24):
            self.assertEqual(breaks(subtitles._split_words(PLAIN, limit)),
                             breaks(subtitles._split_words(MIXED, limit)),
                             "a tag inside the line moved the break at limit %d" % limit)

    def test_the_cjk_splitter_counts_readable_text_too(self):
        plain = "あいうえおかきくけこ"
        tagged = "{\\an8}" + plain
        # السطر الصيني مالوش مسافات، فالمقياس هو طول اللي بيتقري في كل سطر.
        def readable_lines(text):
            return [len(subtitles.readable_text(line))
                    for line in subtitles._split_cjk(text, 4)]
        self.assertEqual(readable_lines(plain), readable_lines(tagged),
                         "the {\\an8} tag moved the break in the CJK splitter")

    def test_the_tags_are_still_in_the_lines(self):
        """العدّ بيتجاهل الوسوم، واللف بيسيبها في مكانها."""
        lines = subtitles._split_words(TAGGED, 18)
        self.assertTrue(lines[0].startswith("{\\an8}"),
                        "the tag was stripped out of the line: the wrap must move words, "
                        "not edit them")

    def test_an_untagged_line_breaks_where_it_always_did(self):
        self.assertEqual(["one two three", "four five six", "seven eight"],
                         subtitles._split_words(PLAIN, 15))


if __name__ == "__main__":
    unittest.main()
