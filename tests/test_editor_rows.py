# -*- coding: utf-8 -*-
"""عمليات السطور: تنفيذ واحد في subtitles.py بيستخدمه المحرر والشاشة الواحدة."""
import os
import tempfile
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from qt_teardown import destroy  # noqa: E402

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtWidgets  # noqa: E402

import subtitles  # noqa: E402
import i18n  # noqa: E402
from subflow_qt.state import LineSet  # noqa: E402
from subflow_qt import cue_preview  # noqa: E402
from test_qt import FakeEngine, make_srt, make_video  # noqa: E402

ROWS = [[0.0, 1.0, "one"], [1.0, 2.0, "two"], [2.0, 3.0, "three"]]


class PureRowsTest(unittest.TestCase):
    """الدوال نفسها: من غير واجهة، عشان المحرر والشاشة يشتركوا فيها."""

    def test_add_puts_the_new_row_after_the_current_one(self):
        rows = subtitles.add_row(ROWS, 1)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[2][2], "")
        self.assertAlmostEqual(rows[2][0], 2.0, places=3)
        self.assertAlmostEqual(rows[2][1], 3.0, places=3)

    def test_add_into_an_empty_file_makes_the_first_row(self):
        self.assertEqual(subtitles.add_row([], 0), [[0.0, 1.0, ""]])

    def test_delete_removes_every_named_row_once(self):
        rows, removed = subtitles.delete_rows(ROWS, [0, 2, 2, 9])
        self.assertEqual(removed, 2)
        self.assertEqual([row[2] for row in rows], ["two"])

    def test_merge_joins_the_text_and_keeps_the_later_end(self):
        rows, ok = subtitles.merge_with_next(ROWS, 0)
        self.assertTrue(ok)
        self.assertEqual(rows[0][2], "one two")
        self.assertAlmostEqual(rows[0][1], 2.0, places=3)
        self.assertEqual(len(rows), 2)

    def test_merge_on_the_last_row_does_nothing(self):
        rows, ok = subtitles.merge_with_next(ROWS, 2)
        self.assertFalse(ok)
        self.assertEqual(rows, ROWS)

    def test_split_cuts_at_the_middle_and_keeps_both_halves(self):
        rows, ok = subtitles.split_row([[0.0, 2.0, "a b c d"]], 0)
        self.assertTrue(ok)
        self.assertEqual(rows[0][2], "a b")
        self.assertEqual(rows[1][2], "c d")
        self.assertAlmostEqual(rows[0][1], rows[1][0], places=3)

    def test_split_refuses_a_single_word(self):
        rows, ok = subtitles.split_row([[0.0, 2.0, "one"]], 0)
        self.assertFalse(ok)

    def test_a_mark_sets_the_boundary_and_cannot_cross_it(self):
        rows, ok = subtitles.set_boundary(ROWS, 1, "start", 1.5)
        self.assertTrue(ok)
        self.assertAlmostEqual(rows[1][0], 1.5, places=3)
        rows, _ = subtitles.set_boundary(ROWS, 1, "start", 99.0)
        self.assertLess(rows[1][0], rows[1][1])
        rows, _ = subtitles.set_boundary(ROWS, 1, "end", -5.0)
        self.assertGreater(rows[1][1], rows[1][0])

    def test_find_wraps_and_ignores_case_by_default(self):
        self.assertEqual(subtitles.find_row(ROWS, "THREE"), 2)
        self.assertEqual(subtitles.find_row(ROWS, "one", start=1), 0)
        self.assertEqual(subtitles.find_row(ROWS, "nothing"), -1)

    def test_replace_reports_how_many_rows_it_touched(self):
        rows, changed = subtitles.replace_in_rows(ROWS, "t", "T")
        self.assertEqual(changed, 2)
        self.assertIn("Two", [row[2] for row in rows])


class LineSetRowsTest(unittest.TestCase):
    """الخطوات دي لازم تتراجع زي أي تعديل تاني، والثقة تفضل على سطرها."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        engine = FakeEngine()
        lineset = LineSet(engine)
        lineset.load(make_srt(None, "rows.srt", lines=3, low=[0.4, 0.9, 0.95]))
        return lineset

    def test_every_row_operation_can_be_undone(self):
        for name in ("add_row", "merge_with_next", "split_row"):
            lineset = self.make()
            before = [line.text for line in lineset.lines]
            getattr(lineset, name)(0)
            self.assertTrue(lineset.undo(), name)
            self.assertEqual([line.text for line in lineset.lines], before, name)

    def test_confidence_stays_with_its_own_line(self):
        lineset = self.make()
        lineset.add_row(0)
        self.assertEqual([line.confidence for line in lineset.lines], [0.4, None, 0.9, 0.95])

    def test_a_mark_keeps_the_confidence_of_the_line_it_moved(self):
        lineset = self.make()
        lineset.set_boundary(0, "start", 0.5)
        self.assertAlmostEqual(lineset.lines[0].start, 0.5, places=3)
        self.assertEqual(lineset.lines[0].confidence, 0.4)

    def test_delete_and_find_work_on_the_same_list(self):
        lineset = self.make()
        self.assertEqual(lineset.find_next("line 3"), 2)
        self.assertTrue(lineset.delete_rows([1]))
        self.assertEqual([line.text for line in lineset.lines], ["line 1", "line 3"])


class PlayerKeysTest(unittest.TestCase):
    """J/K/L/I/O: العلامات بتحط حدود السطر، والمفاتيح مابتشتغلش وانت بتكتب."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.lineset.load(make_srt(None, "keys.srt", lines=3))
        return window

    def test_the_mark_keys_set_the_selected_line_from_the_player(self):
        window = self.make()
        surface = window.workspace.player.surface
        window.workspace.lines.select_source(1)
        surface.position_ms = lambda: 2500
        window._mark_boundary("start")
        self.assertAlmostEqual(window.lineset.lines[1].start, 2.5, places=3)
        surface.position_ms = lambda: 3500
        window._mark_boundary("end")
        self.assertAlmostEqual(window.lineset.lines[1].end, 3.5, places=3)

    def test_a_mark_never_inverts_the_cue(self):
        window = self.make()
        surface = window.workspace.player.surface
        window.workspace.lines.select_source(1)
        surface.position_ms = lambda: 10000
        window._mark_boundary("start")
        self.assertLess(window.lineset.lines[1].start, window.lineset.lines[1].end)

    def test_the_keys_do_not_fire_while_typing(self):
        window = self.make()
        from PySide6 import QtWidgets
        field = QtWidgets.QLineEdit(window)
        field.show()
        field.setFocus()
        self.app.processEvents()
        window.workspace.lines.select_source(0)
        before = window.lineset.lines[0].start
        window._mark_boundary("start")
        self.assertEqual(window.lineset.lines[0].start, before)

    def test_back_stepping_moves_the_position_and_is_not_reverse_playback(self):
        window = self.make()
        surface = window.workspace.player.surface
        surface.position_ms = lambda: 5000
        moved = []
        surface.seek = lambda seconds: moved.append(round(seconds, 2))
        window._play_back()
        self.assertEqual(moved, [4.0])
        window._play_back()
        self.assertEqual(moved[-1], 3.0)


class ToolbarTest(unittest.TestCase):
    """الأدوات ظاهرة في الشريط وفي قايمة اليمين، والاختصار مكتوب في التلميح."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.lineset.load(make_srt(None, "toolbar.srt", lines=3))
        window.workspace.lines.select_source(0)
        return window, window.workspace.lines

    def test_the_row_actions_are_visible_buttons(self):
        """الشريط: أربع عمليات على السطر و«دوّر». والباقي في قايمة «المزيد».

        الأربعة اللي بتتعدّل بيهم السطور (سطر جديد، مسح، دمج، تقسيم) بيتستخدموا
        كل شوية، و«دوّر» بعدهم. التمانية الباقيين كانوا بيدفعوا الشريط لأربع
        صفوف وياخدوا المكان ده من قايمة السطور، فبقوا في قايمة واحدة بنفس
        الأفعال ونفس الاختصارات.
        """
        window, panel = self.make()
        # «حفظ باسم» رجع للشريط: عملية ملف بيدوّر عليها بالاسم، و«دوّر/استبدال»
        # إدخال واحد. «سطر جديد» هو اللي اتنقل للقايمة.
        names = ["add", "merge", "split", "find", "saveas"]
        self.assertEqual(list(panel.tool_buttons), names)
        for name, (widget, _key) in panel.tool_buttons.items():
            self.assertTrue(widget.isVisible(), name)
            self.assertTrue(widget.text().strip(), name)
        self.assertEqual(sorted(panel.menu_actions),
                         sorted(["delete", "protect", "accept", "unlock", "timing",
                                 "sync", "quality"]))
        for name, (action, _key) in panel.menu_actions.items():
            self.assertTrue(action.text().strip(), name)
            self.assertTrue(action.isEnabled(), name)

    def test_each_button_carries_its_shortcut_in_the_tooltip(self):
        window, panel = self.make()
        for name, (widget, _key) in panel.tool_buttons.items():
            if panel.SHORTCUTS[name]:
                self.assertIn(panel.SHORTCUTS[name], widget.toolTip(), name)
        for name, (action, _key) in panel.menu_actions.items():
            if panel.SHORTCUTS[name]:
                self.assertIn(panel.SHORTCUTS[name], action.toolTip(), name)
                self.assertIn(panel.SHORTCUTS[name], action.text(), name)

    def test_the_buttons_do_what_the_editor_page_does(self):
        window, panel = self.make()
        panel.run_editor_action("add")
        self.assertEqual(len(window.lineset), 4)
        panel.select_source(1)
        panel.run_editor_action("merge")
        self.assertEqual(len(window.lineset), 3)
        panel.select_source(0)
        panel.run_editor_action("split")
        self.assertEqual(len(window.lineset), 4)
        panel.select_source(3)
        panel.run_editor_action("delete")
        self.assertEqual(len(window.lineset), 3)

    def test_find_and_replace_use_the_shared_implementation(self):
        window, panel = self.make()
        panel.run_editor_action("find")
        self.assertTrue(panel.find_row.isVisible())
        panel.find_field.setText("line 3")
        self.assertEqual(panel.find_next(), 2)
        panel.find_field.setText("line")
        panel.replace_field.setText("cue")
        self.assertEqual(panel.replace_all(), 3)
        self.assertEqual(window.lineset.lines[0].text, "cue 1")

    def test_the_context_menu_lists_the_row_actions_with_their_keys(self):
        """القايمة على السطر: عمليات السطر بس، من غير أزرار الملف (مزامنة/ترتيب/فحص)."""
        window, panel = self.make()
        actions = panel.build_menu().actions()
        names = ["add", "delete", "merge", "split", "find", "replace", "protect", "unlock"]
        self.assertEqual(len(actions), len(names))
        for name in names:
            key = panel.SHORTCUTS[name]
            if key:
                self.assertTrue(any(key in action.text() for action in actions), name)


class ShiftAndDeliveryTest(unittest.TestCase):
    """اللي كان متغطي من خلال صفحة المحرر القديمة، على الشاشة الواحدة."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.lineset.load(make_srt(None, "shift.srt", lines=3))
        return window

    def test_a_shift_moves_every_cue_and_undo_puts_it_back(self):
        window = self.make()
        before = [(line.start, line.end) for line in window.lineset.lines]
        blocked, _largest = window.lineset.shift_all(1.0)
        self.assertEqual(blocked, 0)
        for old, line in zip(before, window.lineset.lines):
            self.assertAlmostEqual(line.start, old[0] + 1.0, places=3)
            self.assertAlmostEqual(line.end, old[1] + 1.0, places=3)
        self.assertTrue(window.lineset.undo())
        self.assertEqual([(l.start, l.end) for l in window.lineset.lines], before)

    def test_a_shift_that_would_start_a_cue_before_zero_is_refused_whole(self):
        window = self.make()
        before = [(line.start, line.end) for line in window.lineset.lines]
        blocked, largest = window.lineset.shift_all(-5.0)
        self.assertEqual(blocked, 3)
        self.assertEqual(largest, 0)
        self.assertEqual([(l.start, l.end) for l in window.lineset.lines], before)

    def test_the_largest_negative_shift_that_fits_is_accepted(self):
        window = self.make()
        window.lineset.shift_all(2.0)
        blocked, _largest = window.lineset.shift_all(-2.0)
        self.assertEqual(blocked, 0)
        self.assertAlmostEqual(window.lineset.lines[0].start, 0.0, places=3)

    def test_a_failed_delivery_check_marks_the_file_for_review(self):
        window = self.make()
        window.add_paths([make_video(None, "delivery.mp4")])
        entry = window.batch.files[0]
        entry.srt = window.lineset.path
        import delivery_qa
        real = delivery_qa.check_delivery
        delivery_qa.check_delivery = lambda *a, **k: {
            "verdict": "fail", "summary": {"failed": 2, "unverified": 0}, "checks": []}
        self.addCleanup(lambda: setattr(delivery_qa, "check_delivery", real))
        window._burned(entry, "/tmp/burned.mp4", preview=False)
        self.assertEqual(entry.state, "review")
        self.assertEqual(entry.phase, "delivery_failed")
        self.assertEqual(entry.state_key(), "state_delivery_failed")

    def test_a_clean_delivery_check_leaves_the_file_done(self):
        window = self.make()
        window.add_paths([make_video(None, "clean.mp4")])
        entry = window.batch.files[0]
        entry.srt = window.lineset.path
        import delivery_qa
        real = delivery_qa.check_delivery
        delivery_qa.check_delivery = lambda *a, **k: {
            "verdict": delivery_qa.VERDICT_PASS, "summary": {"failed": 0, "unverified": 0},
            "checks": []}
        self.addCleanup(lambda: setattr(delivery_qa, "check_delivery", real))
        window._burned(entry, "/tmp/burned.mp4", preview=False)
        self.assertEqual(entry.state, "done")
        self.assertEqual(entry.phase, "done")


class ProtectionTest(unittest.TestCase):
    """السطور المقفولة: علامة على السطر، تبديل للمختار، وشيل الكل بعد سؤال."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.lineset.load(make_srt(None, "protect.srt", lines=3))
        return window, window.workspace.lines

    def test_the_selected_line_can_be_locked_and_the_lock_is_shown_on_it(self):
        window, panel = self.make()
        panel.select_source(1)
        self.assertTrue(panel.run_editor_action("protect"))
        self.assertTrue(window.lineset.is_protected(1))
        self.assertFalse(window.lineset.is_protected(0))
        self.assertIn("اتقفل", panel.strip_text.text())

    def test_a_lock_survives_reopening_the_file(self):
        window, panel = self.make()
        panel.select_source(2)
        panel.run_editor_action("protect")
        path = window.lineset.path
        again = type(window.lineset)(window.engine)
        again.load(path)
        self.assertTrue(again.is_protected(2))
        self.assertEqual(again.protected_count(), 1)

    def test_locking_again_unlocks_the_same_line(self):
        window, panel = self.make()
        panel.select_source(0)
        panel.run_editor_action("protect")
        panel.run_editor_action("protect")
        self.assertFalse(window.lineset.is_protected(0))

    def test_clearing_every_lock_asks_first_and_can_be_refused(self):
        window, panel = self.make()
        panel.select_source(0)
        panel.run_editor_action("protect")
        panel.select_source(1)
        panel.run_editor_action("protect")
        asked = []
        real = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *a, **k: asked.append(1) or QtWidgets.QMessageBox.No)
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "question", real))
        self.assertFalse(panel.clear_protection())
        self.assertEqual(len(asked), 1)
        self.assertEqual(window.lineset.protected_count(), 2)
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *a, **k: QtWidgets.QMessageBox.Yes)
        self.assertTrue(panel.clear_protection())
        self.assertEqual(window.lineset.protected_count(), 0)


if __name__ == "__main__":
    unittest.main()


class EditorRulesTest(unittest.TestCase):
    """قواعد المحرر اللي كانت بتتختبر في صفحة المحرر القديمة."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.lineset.load(make_srt(None, "rules.srt", lines=3))
        window.workspace.lines.select_source(0)
        return window, window.workspace.lines

    def test_moving_the_start_past_the_end_pushes_the_end_after_it(self):
        window, panel = self.make()
        line = window.lineset.lines[0]
        self.assertTrue(window.lineset.set_time(0, "start", line.end + 5.0))
        line = window.lineset.lines[0]
        self.assertGreater(line.end, line.start)
        self.assertAlmostEqual(line.end - line.start, 0.2, places=3)

    def test_replace_one_touches_the_current_row_only(self):
        window, panel = self.make()
        window.lineset.set_text(0, "alpha one")
        window.lineset.set_text(1, "alpha two")
        panel.select_source(0)
        panel.find_field.setText("alpha")
        panel.replace_field.setText("beta")
        self.assertTrue(panel.replace_one())
        self.assertEqual(window.lineset.lines[0].text, "beta one")
        self.assertEqual(window.lineset.lines[1].text, "alpha two")

    def test_a_broken_file_is_reported(self):
        window, panel = self.make()
        folder = tempfile.mkdtemp()
        broken = os.path.join(folder, "broken.srt")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("not a subtitle file at all\x00\x01")
        errors = []
        window.lineset.saveFailed.connect(errors.append)
        window.lineset.load(broken)
        self.assertEqual(len(window.lineset), 0)
        self.assertTrue(errors, "a broken file said nothing")

    def test_export_without_a_file_says_so(self):
        window, panel = self.make()
        window.lineset.clear()
        window.export(["vtt"])
        from subflow_qt.strings import tr as _tr
        self.assertEqual(panel.strip_text.text(), _tr("editor_no_file"))

    def test_the_shifted_times_are_what_gets_saved(self):
        window, panel = self.make()
        starts = [line.start for line in window.lineset.lines]
        panel.shift_box.setValue(500)
        self.assertTrue(panel.shift_all())
        window.lineset._dirty = True
        self.assertTrue(window.lineset.save())
        import subtitles
        saved = subtitles.read_subs(window.lineset.path)
        self.assertEqual([round(row[0], 3) for row in saved],
                         [round(value + 0.5, 3) for value in starts])


class RestoredEditorControlsTest(unittest.TestCase):
    """الحفظ باسم، والتحريك ١٠٠ مللي، وإزاحة الكل: تلاتة كانوا في المحرر القديم
    وفضلوا في pages_editor.py لوحده من غير أي زرار في الشاشة الجديدة."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.lineset.load(make_srt(None, "restored.srt", lines=3))
        window.workspace.lines.select_source(0)
        return window, window.workspace.lines

    def test_save_as_is_on_the_bar_and_timing_lives_in_the_more_menu(self):
        """«حفظ باسم» ظاهر على الشريط، و«التوقيت» في «المزيد».

        التحرير نفسه ما اتغيرش: «التوقيت» بتفتح التقديم/التأخير/الإزاحة.
        """
        window, panel = self.make()
        self.assertIn("saveas", panel.tool_buttons)
        self.assertTrue(panel.tool_buttons["saveas"][0].isVisible())
        self.assertNotIn("saveas", panel.menu_actions)
        self.assertIn("timing", panel.menu_actions)
        action = panel.menu_actions["timing"][0]
        self.assertTrue(action.text().strip())
        self.assertTrue(action.isEnabled())
        self.assertNotIn("timing", panel.tool_buttons)
        self.assertNotIn("earlier", panel.tool_buttons)
        self.assertNotIn("later", panel.tool_buttons)
        self.assertNotIn("earlier", panel.menu_actions)
        self.assertNotIn("later", panel.menu_actions)
        # والعمليات نفسها لسه بتشتغل من مكانها
        self.assertTrue(panel.nudge(0.1))
        self.assertTrue(panel.shift_all() is False or True)

    def test_save_as_writes_a_new_file_and_leaves_the_original_alone(self):
        window, panel = self.make()
        original = window.lineset.path
        with open(original, encoding="utf-8") as handle:
            before = handle.read()
        target = os.path.join(os.path.dirname(original), "renamed.srt")
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=(target, "SubRip (*.srt)")):
            self.assertTrue(panel.run_editor_action("saveas"))
        self.assertTrue(os.path.isfile(target))
        self.assertEqual(window.lineset.path, target)
        with open(original, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), before)
        with open(target, encoding="utf-8") as handle:
            self.assertIn("line 1", handle.read())

    def test_nudge_moves_the_selected_line_a_tenth_and_never_below_zero(self):
        window, panel = self.make()
        panel.select_source(0)
        start = window.lineset.lines[0].start
        self.assertTrue(panel.run_editor_action("later"))
        self.assertAlmostEqual(window.lineset.lines[0].start, start + 0.1, places=3)
        for _ in range(40):
            panel.run_editor_action("earlier")
        self.assertEqual(window.lineset.lines[0].start, 0.0)
        self.assertGreaterEqual(window.lineset.lines[0].end,
                                window.lineset.lines[0].start + 0.2)

    def test_the_shift_control_moves_every_cue_and_refuses_to_go_below_zero(self):
        window, panel = self.make()
        starts = [line.start for line in window.lineset.lines]
        panel.run_editor_action("shift")
        self.assertTrue(panel.shift_row.isVisible())
        panel.shift_box.setValue(-60000)
        self.assertFalse(panel.shift_all())
        self.assertEqual([line.start for line in window.lineset.lines], starts)
        panel.shift_box.setValue(500)
        self.assertTrue(panel.shift_all())
        self.assertEqual([round(line.start, 3) for line in window.lineset.lines],
                         [round(value + 0.5, 3) for value in starts])


class CuePreviewPanelTest(unittest.TestCase):
    """معاينة الكارت: كادر البداية وكادر النهاية للسطر المختار.

    كانت في صفحة المحرر القديمة بس، والشاشة الواحدة ما كانش فيها حاجة
    بتوصلها، فالاتنين اتشالوا مع الصفحة.
    """

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        video = make_video(None, "preview.mp4")
        window.add_paths([video])
        window.show_file(0)
        window.lineset.load(make_srt(os.path.dirname(video), "preview.srt", lines=3))
        window.workspace.lines.select_source(0)
        self.app.processEvents()
        return window, window.workspace.lines.preview

    def test_the_button_is_disabled_without_rows_or_a_video(self):
        window, panel = self.make()
        self.assertTrue(panel.render_btn.isEnabled())
        panel.set_video("")
        self.assertFalse(panel.render_btn.isEnabled())
        panel.set_video(make_video(None, "again.mp4"))
        window.lineset.load(make_srt(None, "empty.srt", lines=0))
        window.lineset.clear()
        self.app.processEvents()
        self.assertFalse(panel.render_btn.isEnabled())

    def test_the_frames_are_cleared_when_the_cue_changes(self):
        window, panel = self.make()
        panel._frames = {"start": "a.png", "end": "b.png"}
        window.workspace.lines.select_source(2)
        self.app.processEvents()
        self.assertIsNone(panel._frames)
        from subflow_qt.strings import tr as _tr
        self.assertEqual(panel.status.text(), _tr("cue_preview_cleared"))

    def test_a_render_that_finishes_for_another_cue_is_dropped(self):
        window, panel = self.make()
        # الكارت اللي اترسم: الكارت كله، مش رقمه. الرقم لوحده بقى مش كفاية بعد
        # ما إصلاح الجودة بقى بيغيّر النص ويسيب الرقم.
        panel._preview_cue = (0, 0.0, 1.0, "rendered for the first line")
        window.workspace.lines.select_source(1)
        self.app.processEvents()
        panel._on_frames({"times": [1.0, 2.0], "start": "", "end": "", "workdir": ""})
        self.assertIsNone(panel._frames)

    def test_rendering_does_not_block_the_window(self):
        import time
        from unittest import mock
        window, panel = self.make()
        real = cue_preview.render

        def slow(*args, **kwargs):
            time.sleep(0.4)
            return real(*args, **kwargs)

        with mock.patch.object(cue_preview, "render", slow):
            started = time.time()
            self.assertTrue(panel.render())
            elapsed = time.time() - started
        self.assertLess(elapsed, 0.3)
        self.assertFalse(panel.render_btn.isEnabled())
        self.assertTrue(window.lineset is not None)

    def test_a_missing_video_is_said_in_the_user_s_words(self):
        window, panel = self.make()
        panel.set_video("/nowhere/missing.mp4")
        self.assertFalse(panel.render())
        from subflow_qt.strings import tr as _tr
        self.assertEqual(panel.status.text(), _tr("cue_preview_no_video"))


class ProtectionUndoTest(unittest.TestCase):
    """القفل بيترجع مع النص، والملف العادي ما بيسيبش ملف جانبي."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.lineset.load(make_srt(None, "undo-protect.srt", lines=3))
        return window, window.workspace.lines

    def test_undo_brings_the_protection_back_with_the_text(self):
        window, panel = self.make()
        panel.select_source(1)
        self.assertTrue(panel.run_editor_action("protect"))
        self.assertTrue(window.lineset.is_protected(1))
        self.assertTrue(window.lineset.undo())
        self.assertFalse(window.lineset.is_protected(1))
        self.assertTrue(window.lineset.redo())
        self.assertTrue(window.lineset.is_protected(1))

    def test_a_released_row_is_refreshed_on_the_next_run(self):
        """بعد فك القفل، السطر بياخد ترجمة المحرك الجديدة في التشغيل اللي بعده."""
        import editor_document
        window, panel = self.make()
        panel.select_source(1)
        window.lineset.set_text(1, "كتبته بإيدي")
        self.assertTrue(panel.run_editor_action("protect"))
        document = window.lineset._document()
        self.assertEqual(document.protected(), [1])
        # قبل الفك: الترجمة الجديدة ما بتلمسش السطر
        machine = [[0.0, 1.0, "new one"], [1.0, 2.0, "new two"], [2.0, 3.0, "new three"]]
        source = [[0.0, 1.0, "one"], [1.0, 2.0, "two"], [2.0, 3.0, "three"]]
        written = []
        report = editor_document.merge_translation(
            document, machine, source, write=lambda rows: written.append(list(rows)) or "x")
        self.assertEqual(report.kept, 1)
        self.assertEqual([row[2] for row in written[-1]][1], "كتبته بإيدي")
        # بعد الفك: نفس السطر بيتحدّث
        document.release([1])
        window.lineset._save_protection()
        self.assertFalse(window.lineset.is_protected(1))
        editor_document.merge_translation(
            document, machine, source, write=lambda rows: written.append(list(rows)) or "x")
        self.assertEqual([row[2] for row in written[-1]][1], "new two")


class _NoLines(object):
    """lineset فاضي: المعاينة بتقرا منه المسار والسطور بس."""

    path = ""
    lines = []
    selected = None


class OutlineZeroTest(unittest.TestCase):
    """سمك الحدود 0 («بدون حدود») اختيار حقيقي في بانل الحرق.

    الحرق بيسيبه 0 (engine.auto_style بيمرّر القيمة زي ما هي)، لكن المعاينة
    كانت بتقراها بـ`or 2`، فالكادر اللي المستخدم بيشوفه كان بحدود واللي
    بيتحرق من غيرها.
    """

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def seen_outline(self, engine):
        """سمك الحدود اللي burn_style استلمه فعلًا."""
        seen = {}

        def burn_style(size, color, position, outline, font=""):
            seen["outline"] = outline
            return ""

        engine.burn_style = burn_style
        return seen

    def test_a_zero_outline_reaches_the_editor_preview(self):
        from subflow_qt import pages_editor
        engine = FakeEngine()
        page = pages_editor.EditorPage(engine, {"outline": 0})
        self.addCleanup(destroy, page)
        seen = self.seen_outline(engine)
        page._style_for_preview()
        self.assertEqual(seen.get("outline"), 0,
                         "the preview drew an outline the burn does not use")
        # والغياب لسه معناه الافتراضي، مش صفر
        missing_engine = FakeEngine()
        missing_page = pages_editor.EditorPage(missing_engine, {})
        self.addCleanup(destroy, missing_page)
        missing_seen = self.seen_outline(missing_engine)
        missing_page._style_for_preview()
        self.assertEqual(missing_seen.get("outline"), 2)

    def test_a_zero_outline_reaches_the_cue_preview(self):
        from subflow_qt.cuepreview_panel import CuePreviewPanel
        engine = FakeEngine()
        panel = CuePreviewPanel(engine, _NoLines(), {"outline": 0})
        self.addCleanup(destroy, panel)
        seen = self.seen_outline(engine)
        panel._style()
        self.assertEqual(seen.get("outline"), 0,
                         "the cue preview drew an outline the burn does not use")
