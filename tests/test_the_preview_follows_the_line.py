# -*- coding: utf-8 -*-
"""المعاينة مربوطة بالسطر اللي على الشاشة، مش برقمه.

العيب: `_on_frames` كانت بتقبل الكادرين لو `cue[0]` - رقم السطر - زي اللي
اترسم. وإصلاح الجودة بيغيّر **نص** السطر ويسيبه بنفس الرقم، فالضغطة العشرين
كانت بتعرض صورة اترسمت للنص الأول. الشخص يصلّح ويشوف صورة قديمة ويحسب إن
الإصلاح مش بيأثر.

الاختبار هنا بيعدّي العشرين ضغطة زي ما بتحصل، ويسأل السؤال اللي بيتسأل في
الكود: الكادرين دول بتوع السطر الحالي؟
"""
import ast
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "subflow_qt"))

import cue_preview  # noqa: E402

PANEL = os.path.join(HERE, "subflow_qt", "cuepreview_panel.py")


def cue(index, text, start=1.0, end=2.0):
    return (index, start, end, text)


def _panel_source():
    with open(PANEL, encoding="utf-8") as handle:
        return handle.read()


def _method(name):
    tree = ast.parse(_panel_source(), filename="cuepreview_panel.py")
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError("no %s in the panel" % name)


class StillCurrentTests(unittest.TestCase):
    def test_the_same_cue_is_current(self):
        self.assertTrue(cue_preview.still_current(cue(3, "hello"), cue(3, "hello")))

    def test_a_fix_on_the_same_line_makes_the_frames_stale(self):
        self.assertFalse(cue_preview.still_current(cue(3, "hello"), cue(3, "hello there")),
                         "a QA fix changes the text and keeps the number, so the "
                         "frames drawn for the old text are not this line's")

    def test_twenty_presses_only_the_last_one_is_current(self):
        """التكرار هو اللي بيكشف العيب: رقم السطر ما بيتغيّرش ولا مرة."""
        pressed = [cue(7, "fix number %d" % n) for n in range(20)]
        for earlier in pressed[:-1]:
            self.assertFalse(cue_preview.still_current(earlier, pressed[-1]),
                             "press %r is still reported as the current line"
                             % (earlier[3],))
        self.assertTrue(cue_preview.still_current(pressed[-1], pressed[-1]))

    def test_the_index_only_rule_is_the_defect_and_it_accepts_every_press(self):
        """إثبات إن الفرق حقيقي: قاعدة الرقم لوحدها بتقبل العشرين كلهم."""
        pressed = [cue(7, "fix number %d" % n) for n in range(20)]
        index_only = [earlier[0] == pressed[-1][0] for earlier in pressed[:-1]]
        self.assertEqual([True] * 19, index_only,
                         "the index-only rule stopped accepting stale frames, so this "
                         "test no longer describes the defect it was written for")

    def test_something_that_is_not_a_cue_is_not_current(self):
        """رقم قديم أو أي حاجة مش كارت: لا، مش استثناء جوه مسار الرسم."""
        self.assertFalse(cue_preview.still_current(0, cue(1, "x")))
        self.assertFalse(cue_preview.still_current(cue(1, "x"), 7))

    def test_nothing_previewed_is_not_current(self):
        self.assertFalse(cue_preview.still_current(None, cue(1, "x")))
        self.assertFalse(cue_preview.still_current(cue(1, "x"), None))

    def test_the_times_are_part_of_the_identity(self):
        self.assertFalse(cue_preview.still_current(cue(1, "x", 1.0, 2.0),
                                                   cue(1, "x", 1.0, 2.5)),
                         "a retimed line is a different line to preview")


class ThePanelAsksTheRuleTests(unittest.TestCase):
    def test_the_result_is_checked_against_the_whole_cue(self):
        source = _panel_source()
        self.assertIn("cue_preview.still_current", source,
                      "the panel no longer asks the rule whether the frames are current")
        self.assertNotIn("cue[0] != self._preview_cue", source,
                         "the panel compares the row number again, which accepts "
                         "frames drawn for an older text of the same row")

    def test_the_panel_remembers_the_whole_cue_it_rendered(self):
        source = _panel_source()
        self.assertNotIn("self._preview_cue = row", source,
                         "the panel remembers only the row number of what it rendered")
        self.assertIn("self._preview_cue = cue", source,
                      "the panel does not remember the cue it rendered")

    def test_a_press_during_a_render_is_rendered_when_it_finishes(self):
        finished = _method("_on_finished")
        names = {node.attr for node in ast.walk(finished)
                 if isinstance(node, ast.Attribute)}
        self.assertIn("render", names,
                      "_on_finished does not re-render, so a press that arrives while "
                      "a render is running is dropped and the panel keeps the old frame")
        self.assertIn("still_current", ast.dump(finished),
                      "_on_finished re-renders without asking whether the line moved")


if __name__ == "__main__":
    unittest.main()
