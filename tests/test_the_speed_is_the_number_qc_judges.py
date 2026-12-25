# -*- coding: utf-8 -*-
"""الرقم اللي على الشاشة هو الرقم اللي الفحص بيحكم بيه.

لوحة المحرر كانت بتحسب `len(line.text) / seconds`، فالوسوم بتتحسب حروف:
`<i>Hello world</i>` على 2.0 ثانية كانت بتقول 9 حروف/ث بدل 5، والرقم اللي
الشخص بيشوفه بيخالف الرقم اللي `qc` و`delivery_qa` بيحكموا بيه على نفس السطر -
وهما على نفس الشاشة.
"""
import ast
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import subtitles  # noqa: E402

MEDIA = os.path.join(HERE, "subflow_qt", "media.py")


class TheSpeedIsTheReadableCount(unittest.TestCase):
    def test_tags_do_not_change_the_speed(self):
        plain = subtitles.reading_speed("Hello world", 2.0)
        tagged = subtitles.reading_speed("<i>Hello world</i>", 2.0)
        self.assertEqual(plain, tagged,
                         "a tag changed the reading speed a person sees")

    def test_a_top_tag_does_not_change_the_speed(self):
        self.assertEqual(subtitles.reading_speed("hello there", 1.5),
                         subtitles.reading_speed("{\\an8}hello there", 1.5))

    def test_the_number_is_the_one_qc_counts(self):
        """نفس الدالة اللي qc بيستعملها، فالرقمين ما يقدروش يختلفوا."""
        text, seconds = "<i>Hello world</i>", 2.0
        self.assertEqual(subtitles.text_length(text) / seconds,
                         subtitles.reading_speed(text, seconds))

    def test_the_number_is_the_one_delivery_qa_counts(self):
        import delivery_qa
        text, seconds = "{\\pos(10,20)\\an8}hello world", 3.0
        self.assertAlmostEqual(delivery_qa._cps(text, seconds),
                               subtitles.reading_speed(text, seconds), places=6)

    def test_a_zero_or_missing_duration_is_zero_not_a_crash(self):
        self.assertEqual(0.0, subtitles.reading_speed("hello", 0))
        self.assertEqual(0.0, subtitles.reading_speed("hello", -1))
        self.assertEqual(0.0, subtitles.reading_speed("hello", None))

    def test_an_empty_line_is_zero(self):
        self.assertEqual(0.0, subtitles.reading_speed("", 2.0))

    def test_the_panel_asks_the_rule(self):
        """اللوحة بتسأل الدالة، مش بتحسب الطول بنفسها."""
        with open(MEDIA, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), filename="media.py")
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        self.assertIn("reading_speed", names,
                      "the panel no longer asks the rule for the speed")
        for node in ast.walk(tree):
            if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)):
                continue
            left = node.left
            if not (isinstance(left, ast.Call) and isinstance(left.func, ast.Name)
                    and left.func.id == "len" and left.args):
                continue
            argument = left.args[0]
            if isinstance(argument, ast.Attribute) and argument.attr == "text":
                self.fail("media.py divides len(<something>.text) again: that is the raw "
                          "length, and it is the number a person sees")


if __name__ == "__main__":
    unittest.main()
