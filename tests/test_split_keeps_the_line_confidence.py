# -*- coding: utf-8 -*-
"""تقسيم سطر ضعيف الثقة بيسيب الثقة على النصين، مش على نص واحد.

الباب: فعل «تقسيم» في المحرر (Ctrl+Shift+S أو من قايمة السطر). `split_row`
بترجّع سطرين، و`_apply_rows` كانت بترجّع الثقة للسطر اللي في `keep_index` بس.
النص التاني نصه وتوقيته جداد، فمش بيطابق أي سطر قديم، فكان بيتولد من غير ثقة:
النقطة البرتقالية بتختفي عنه، وعدّاد «منخفض الثقة» بينزل واحد من غير ما حد
يصلّح أي حاجة. ده أسوأ من علامة غلط: رقم بيكدب على الشخص إن الشغل بقى أنضف.
"""
import os
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SplitKeepsTheLineConfidence(WorkspaceFixture, unittest.TestCase):
    def test_both_halves_keep_the_confidence_of_the_line_they_came_from(self):
        engine, window = self.make(lang="en")
        # السطر الأول ثقته 0.50 (ضعيف)، والتاني 0.95 (تمام)
        path = make_srt(None, "clip.srt", lines=2, low=[0.50, 0.95])
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        lines = window.lineset
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines.low_count(), 1)

        lines.select(0)
        window.workspace.lines.select_source(0)
        self.app.processEvents()
        self.assertTrue(window.workspace.lines.run_editor_action("split"),
                        "the split action refused a line with two words")
        self.assertEqual(len(lines), 3, "the split did not produce a second line")

        self.assertEqual(lines.lines[0].confidence, 0.50,
                         "the first half lost the confidence of its own line")
        self.assertEqual(lines.lines[1].confidence, 0.50,
                         "the new half of a low-confidence line has no confidence "
                         "at all, so its badge disappears and the low-confidence "
                         "counter drops without anything being fixed")
        self.assertEqual(lines.low_count(), 2,
                         "the low-confidence count went down by splitting a line")
        # والسطر اللي بعده مش بتاع التقسيم: ثقته زي ما هي
        self.assertEqual(lines.lines[2].confidence, 0.95)

    def test_a_flagged_line_stays_flagged_on_both_halves(self):
        engine, window = self.make(lang="en")
        path = make_srt(None, "clip.srt", lines=2, low=[0.50, 0.95])
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        lines = window.lineset
        lines.select(0)
        lines.toggle_flag(0)
        self.assertTrue(lines.lines[0].flagged)
        window.workspace.lines.select_source(0)
        self.app.processEvents()
        self.assertTrue(window.workspace.lines.run_editor_action("split"))
        self.assertTrue(lines.lines[0].flagged, "the first half lost the flag")
        self.assertTrue(lines.lines[1].flagged,
                        "the new half of a flagged line is not flagged")


if __name__ == "__main__":
    unittest.main(verbosity=2)
