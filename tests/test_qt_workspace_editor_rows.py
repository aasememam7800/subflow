# -*- coding: utf-8 -*-
"""Workspace editor rows, quality, and undo."""
import re
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, make_srt

if HAVE_QT:
    from test_qt import LEVEL_COLORS, QtWidgets, paint_row


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_tidy_asks_before_it_changes_any_line(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        before = [line.text for line in window.lineset.lines]
        window.ask_quit = lambda: True
        answers = []
        window._confirm_tidy = lambda plan: answers.append(plan) or False
        self.assertFalse(window.tidy_lines())
        self.assertEqual([line.text for line in window.lineset.lines], before)
        self.assertEqual(len(answers), 1)
        self.assertIn("after", answers[0])

    def test_tidy_runs_after_the_user_agrees(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        window._confirm_tidy = lambda plan: True
        self.assertTrue(window.tidy_lines())
        self.assertEqual(getattr(engine, "tidied", 0), 1)

    def test_tidy_says_there_is_nothing_to_do_without_asking(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        asked = []
        window._confirm_tidy = lambda plan: asked.append(plan) or True
        engine.tidy_plan = lambda rows, _family=None: {"changed": False, "before": len(rows)}
        self.assertFalse(window.tidy_lines())
        self.assertEqual(asked, [])

    def test_check_quality_counts_the_problems(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        self.app.processEvents()
        engine.check_rows = lambda rows: {"lines": len(rows), "too_long": 2, "overlap": 1}
        self.assertTrue(window.check_quality())
        self.assertIn("2", window.workspace.lines.strip_text.text())

    def test_check_quality_says_when_there_is_nothing_wrong(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        self.app.processEvents()
        engine.check_rows = lambda rows: {"lines": len(rows)}
        self.assertTrue(window.check_quality())
        self.assertIn("No problems", window.workspace.lines.strip_text.text())

    def test_the_protection_summary_says_how_many_lines_are_locked(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        panel = window.workspace.lines
        self.assertTrue(panel.protection.isHidden())
        window.lineset.toggle_protection([0, 2])
        self.app.processEvents()
        self.assertFalse(panel.protection.isHidden())
        self.assertIn("2 line(s) protected", panel.protection.text())

    def test_an_autosave_failure_is_shown_to_the_user(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.saveFailed.emit("disk is full")
        self.app.processEvents()
        self.assertIn("disk is full", window.workspace.lines.strip_text.text())
        self.assertTrue(any("Autosave failed" in line for line in engine.logs))

    def test_loading_a_file_fills_the_lines_and_the_chips(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=4, low=[0.4, 0.9, 0.8, 0.95])
        window.lineset.load(path)
        self.app.processEvents()
        self.assertEqual(len(window.lineset), 4)
        self.assertEqual(window.lineset.low_count(), 2)
        self.assertIn("4", window.workspace.lines.counts.text())
        model = window.workspace.lines.model
        self.assertEqual(model.rowCount(), 4)
        self.assertEqual(model.line(0).level, "bad")
        self.assertEqual(model.line(2).level, "medium")

    def test_editing_commits_and_autosaves_and_undo_restores(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=2)
        window.lineset.load(path)
        window.lineset.set_text(0, "edited line")
        self.assertTrue(window.lineset.has_unsaved())
        self.assertTrue(window.lineset.undo())
        self.assertEqual(window.lineset.at(0).text, "line 1")
        window.lineset.redo()
        self.assertEqual(window.lineset.at(0).text, "edited line")
        window.lineset.flush()
        self.assertTrue(engine.saved)
        self.assertFalse(window.lineset.has_unsaved())
        self.assertIn("edited line", open(path, encoding="utf-8").read())

    def test_filter_chips_filter_the_list(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=4, low=[0.4, 0.9, 0.8, 0.95])
        window.lineset.load(path)
        panel = window.workspace.lines
        panel.set_filter("low")
        self.assertEqual(panel.model.rowCount(), 2)
        panel.set_filter("flagged")
        self.assertEqual(panel.model.rowCount(), 0)
        window.lineset.toggle_flag(1)
        panel.set_filter("flagged")
        self.assertEqual(panel.model.rowCount(), 1)
        panel.set_filter("all")
        self.assertEqual(panel.model.rowCount(), 4)

    def test_selection_reads_as_one_object(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=5, low=[0.9] * 5)
        window.lineset.load(path)
        window.workspace.lines.select_source(2)
        self.app.processEvents()
        self.assertEqual(window.lineset.selected, 2)
        self.assertIn("3", window.workspace.detail.title.text())
        self.assertEqual(window.workspace.waveform.selected, 3)
        self.assertEqual(window.workspace.player.surface.text, "line 3")

    def test_a_time_change_goes_through_the_model(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        window.workspace._time_changed(0, "start", 1.5)
        self.assertAlmostEqual(window.lineset.at(0).start, 1.5, places=3)
        self.assertTrue(window.lineset.undo())
        self.assertAlmostEqual(window.lineset.at(0).start, 0.0, places=3)

    def test_a_line_row_paints_no_confidence_number(self):
        """الصف بيعرض لون الثقة، مش رقمها: القيمة مش معايَرة فمينفعش تتعرض."""
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=2, low=[0.4, 0.9])
        window.lineset.load(path)
        self.app.processEvents()
        painted, colours = paint_row(window.workspace.lines, 0)
        joined = " ".join(painted)
        self.assertIn("00:00:00,000", joined)             # الصف نفسه اترسم
        self.assertIn("line 1", joined)
        self.assertNotIn("0.40", joined)                  # مش الرقم
        self.assertIsNone(re.search(r"\d\.\d\d", joined), painted)
        self.assertTrue(set(LEVEL_COLORS["bad"]) & set(colours), colours)  # اللون باقي

    def test_the_detail_card_shows_no_confidence_number(self):
        """بانل التفاصيل بيقول اسم السطر، مش رقم ثقة ولا كلمة حكم من عتبات مش معايَرة."""
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=2, low=[0.4, 0.9])
        window.lineset.load(path)
        self.app.processEvents()
        detail = window.workspace.detail
        detail.show_line(0, window.lineset.at(0))
        self.assertTrue(detail.title.text())
        texts = [widget.text() for widget in detail.findChildren(QtWidgets.QLabel)]
        joined = " ".join(texts)
        self.assertNotIn("0.40", joined)
        self.assertIsNone(re.search(r"\d\.\d\d", joined), texts)

    def test_tidy_goes_through_the_engine_and_can_be_undone(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        calls = []
        def tidy(rows, family=None):
            calls.append(1)
            shifted = [list(row) for row in rows]
            shifted[0][1] = shifted[0][1] + 0.5          # تغيير حقيقي يبان في التراجع
            return shifted

        engine.tidy_rows = tidy
        window.lineset.tidy()
        self.assertEqual(len(calls), 1)
        self.assertTrue(window.lineset.can_undo())


if __name__ == "__main__":
    unittest.main()
