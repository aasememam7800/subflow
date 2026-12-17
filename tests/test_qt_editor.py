# -*- coding: utf-8 -*-
"""اختبارات محرر الترجمة: تحميل، تحرير، تحقق من التوقيت، ترتيب، فحص، حفظ، تراجع."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from PySide6 import QtWidgets

import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine, wait_until


def make_srt():
    path = os.path.join(tempfile.mkdtemp(), "edit.srt")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("1\n00:00:01,000 --> 00:00:02,500\nfirst line\n\n"
                     "2\n00:00:03,000 --> 00:00:04,500\nsecond line\n")
    return path


class EditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, behavior=None):
        engine = FakeEngine(behavior or {})
        window = MainWindow(engine, engine.load_settings())
        window.show()
        window.show_page(window.editor)
        self.app.processEvents()
        return engine, window.editor

    def load(self, page, path=None):
        page.picker.set_path(path or make_srt())
        self.app.processEvents()

    def test_loading_fills_the_table(self):
        engine, page = self.make()
        self.load(page)
        self.assertEqual(page.table.rowCount(), 2)
        self.assertEqual(page.rows[1][2], "second line")
        self.assertEqual(page.table.item(0, 1).text(), "00:00:01,000")
        self.assertIn("2", page.status.text())

    def test_editing_the_text_updates_the_rows_and_marks_dirty(self):
        engine, page = self.make()
        self.load(page)
        page.table.item(0, 3).setText("changed")
        self.assertEqual(page.rows[0][2], "changed")
        self.assertTrue(page.has_unsaved())

    def test_a_time_is_validated_when_it_is_committed(self):
        engine, page = self.make()
        self.load(page)
        page.table.item(0, 1).setText("00:00:00,200")
        self.assertAlmostEqual(page.rows[0][0], 0.2, places=3)
        page.table.item(0, 1).setText("not a time")
        self.assertAlmostEqual(page.rows[0][0], 0.2, places=3)
        self.assertEqual(page.table.item(0, 1).text(), "00:00:00,200")
        self.assertIn("not a time", page.status.text())

    def test_end_before_start_is_pushed_after_the_start(self):
        engine, page = self.make()
        self.load(page)
        page.table.item(0, 2).setText("00:00:00,000")
        self.assertGreater(page.rows[0][1], page.rows[0][0])

    def test_row_operations(self):
        engine, page = self.make()
        self.load(page)
        page.table.selectRow(0)
        page.merge_next()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertIn("first line", page.rows[0][2])
        self.assertIn("second line", page.rows[0][2])
        page.split_row()
        self.assertEqual(page.table.rowCount(), 2)
        page.table.selectRow(0)
        page.delete_rows()
        self.assertEqual(page.table.rowCount(), 1)
        page.add_row()
        self.assertEqual(page.table.rowCount(), 2)

    def test_nudge_moves_the_selected_line(self):
        engine, page = self.make()
        self.load(page)
        page.table.selectRow(0)
        page.nudge(0.1)
        self.assertAlmostEqual(page.rows[0][0], 1.1, places=3)
        page.nudge(-0.2)
        self.assertAlmostEqual(page.rows[0][0], 0.9, places=3)

    def test_tidy_goes_through_the_engine(self):
        engine, page = self.make()
        self.load(page)
        page.confirm_tidy = lambda plan: True
        page.tidy()
        self.assertEqual(engine.tidy_calls, 1)
        self.assertTrue(page.rows[0][2].startswith("tidy "))

    def test_tidy_declares_the_change_and_waits_for_a_yes(self):
        """«رتّب السطور» مش ترتيب: بيلم ويغيّر توقيتات، فلازم يعلن ويستأذن."""
        engine, page = self.make()
        self.load(page)
        before = [list(row) for row in page.rows]
        asked = []

        def refuse(plan):
            asked.append(plan)
            return False

        page.confirm_tidy = refuse
        page.tidy()
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0]["before"], 2)
        self.assertEqual(page.rows, before)          # مفيش تغيير من غير موافقة
        self.assertIn("not changed", page.status.text())

    def test_tidy_with_nothing_to_change_does_not_ask(self):
        engine, page = self.make({"tidy": "same"})
        self.load(page)
        asked = []
        page.confirm_tidy = lambda plan: asked.append(plan) or True
        page.tidy()
        self.assertEqual(asked, [])
        self.assertEqual(page.rows[0][2], "first line")
        self.assertIn("already tidy", page.status.text())

    def test_save_as_changes_the_name_on_screen(self):
        engine, page = self.make()
        self.load(page)
        target = os.path.join(tempfile.mkdtemp(), "renamed.srt")
        real = QtWidgets.QFileDialog.getSaveFileName
        QtWidgets.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (target, "SRT (*.srt)"))
        try:
            page.save_as()
        finally:
            QtWidgets.QFileDialog.getSaveFileName = real
        self.assertEqual(page.path, target)
        self.assertEqual(page.picker.path(), target)
        self.assertIn("renamed.srt", page.picker.text._full)
        self.assertEqual(engine.save_calls[-1], target)

    def test_check_reports_counts(self):
        engine, page = self.make()
        self.load(page)
        page.check()
        self.assertIn("too long 1", page.status.text())

    def test_save_writes_through_the_engine_and_clears_dirty(self):
        engine, page = self.make()
        self.load(page)
        self.assertFalse(page.save_btn.isEnabled())
        page.table.item(0, 3).setText("changed")
        self.assertTrue(page.save_btn.isEnabled())
        self.assertTrue(page.save())
        self.assertEqual(engine.save_calls, [page.path])
        self.assertEqual(engine.saved_rows[0][2], "changed")
        self.assertFalse(page.has_unsaved())
        self.assertIn("Saved", page.status.text())

    def test_save_failure_is_shown(self):
        engine, page = self.make({"save": "fail"})
        self.load(page)
        page.table.item(0, 3).setText("changed")
        self.assertFalse(page.save())
        self.assertIn("no room on the disk", page.status.text())
        self.assertTrue(page.has_unsaved())

    def test_undo_and_redo(self):
        engine, page = self.make()
        self.load(page)
        page.table.item(0, 3).setText("changed")
        page.undo()
        self.assertEqual(page.rows[0][2], "first line")
        page.redo()
        self.assertEqual(page.rows[0][2], "changed")

    def test_a_broken_file_is_reported(self):
        engine, page = self.make({"edit.srt": "bad"})
        self.load(page)
        self.assertEqual(page.rows, [])
        self.assertIn("broken file", page.status.text())

    def test_find_and_replace_all(self):
        engine, page = self.make()
        self.load(page)
        page.find_edit.setText("line")
        page.replace_edit.setText("card")
        page.replace_all()
        self.assertEqual(page.rows[0][2], "first card")
        self.assertEqual(page.rows[1][2], "second card")
        self.assertIn("2", page.status.text())
        self.assertTrue(page.has_unsaved())

    def test_find_next_moves_the_selection(self):
        engine, page = self.make()
        self.load(page)
        page.find_edit.setText("second")
        page.find_next()
        self.assertEqual(page.current, 1)
        page.find_edit.setText("nothing here")
        page.find_next()
        self.assertIn("Nothing found", page.status.text())

    def test_replace_one_replaces_in_the_current_row_only(self):
        engine, page = self.make()
        self.load(page)
        page.find_edit.setText("line")
        page.replace_edit.setText("card")
        page.replace_one()
        self.assertEqual(page.rows[0][2], "first card")
        self.assertEqual(page.rows[1][2], "second line")

    def test_shift_all_moves_every_row(self):
        engine, page = self.make()
        self.load(page)
        page.shift_box.setValue(-500)
        page.shift_all()
        self.assertAlmostEqual(page.rows[0][0], 0.5, places=3)
        self.assertAlmostEqual(page.rows[1][0], 2.5, places=3)
        self.assertAlmostEqual(page.rows[1][1], 4.0, places=3)

    def test_export_saves_first_then_exports(self):
        engine, page = self.make()
        self.load(page)
        page.table.item(0, 3).setText("changed")
        page.export("vtt")
        self.assertEqual(engine.save_calls, [page.path])
        self.assertEqual(engine.export_calls, [(page.path, "vtt")])
        self.assertIn("out.vtt", page.status.text())

    def test_export_without_a_file_says_so(self):
        engine, page = self.make()
        page.export("pdf")
        self.assertIn("no lines", page.status.text().lower())

    def test_export_failure_is_reported(self):
        engine, page = self.make({"edit.srt": "fail"})
        self.load(page)
        page.export("docx")
        self.assertIn("no room on the disk", page.status.text())


if __name__ == "__main__":
    unittest.main()


class SyncTest(unittest.TestCase):
    """زر المزامنة مع الصوت: مقفول من غير ffsubsync، وبيحمّل الناتج في المحرر لما يشتغل."""

    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, behavior=None):
        engine = FakeEngine(behavior or {})
        window = MainWindow(engine, engine.load_settings())
        window.show()
        window.show_page(window.editor)
        self.app.processEvents()
        return engine, window.editor

    def srt(self):
        path = os.path.join(tempfile.mkdtemp(), "edit.srt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
        return path

    def test_button_is_disabled_with_the_reason_when_ffsubsync_is_missing(self):
        engine, page = self.make()
        page.load_file(self.srt())
        self.assertFalse(page.sync_btn.isEnabled())
        self.assertIn("ffsubsync", page.sync_btn.toolTip())

    def test_button_is_enabled_when_ffsubsync_is_there(self):
        engine, page = self.make({"sync": True})
        page.load_file(self.srt())
        self.assertTrue(page.sync_btn.isEnabled())

    def test_sync_runs_and_opens_the_synced_file(self):
        engine, page = self.make({"sync": True})
        path = self.srt()
        page.load_file(path)
        video = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"\0")
        real = QtWidgets.QFileDialog.getOpenFileName
        QtWidgets.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (video, ""))
        try:
            page.sync_with_video()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        finally:
            QtWidgets.QFileDialog.getOpenFileName = real
        self.assertEqual(engine.sync_calls, [(path, video)])
        self.assertTrue(page.path.endswith("synced.srt"))
        self.assertEqual(len(page.rows), 1)
        self.assertIn("Synced", page.status.text())

    def test_sync_failure_is_reported(self):
        engine, page = self.make({"sync": "fail"})
        page.load_file(self.srt())
        video = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"\0")
        real = QtWidgets.QFileDialog.getOpenFileName
        QtWidgets.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (video, ""))
        try:
            page.sync_with_video()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        finally:
            QtWidgets.QFileDialog.getOpenFileName = real
        self.assertIn("Sync failed", page.status.text())


class ShiftTimingTest(unittest.TestCase):
    """«إزاحة كل التوقيتات (مللي)»: إيه اللي بتعمله فعلًا، وإيه اللي بترفضه.

    الاختبارات دي بتثبّت السلوك بند بند: البداية والنهاية بيتزحزحوا مع بعض لكل
    سطر، والتراجع بيرجّع التوقيتات بالظبط، والحفظ بيثبتهم على القرص، والإزاحة
    اللي هتطلع سطر قبل الصفر بتترفض كلها من غير ما تتغيّر أي حاجة — ومعاها
    أكبر إزاحة سالبة تنفع، عشان المستخدم يختار رقم أصغر بنفسه.
    """

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, engine=None):
        engine = engine or FakeEngine({})
        window = MainWindow(engine, engine.load_settings())
        window.show()
        window.show_page(window.editor)
        self.app.processEvents()
        return engine, window.editor

    def load(self, page, rows=None):
        path = os.path.join(tempfile.mkdtemp(), "shift.srt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:01,000 --> 00:00:02,500\nfirst line\n\n"
                         "2\n00:00:03,000 --> 00:00:04,500\nsecond line\n")
        if rows is not None:
            page.rows = [list(row) for row in rows]
            page._fill_table()
        else:
            page.picker.set_path(path)
        self.app.processEvents()
        return path

    def test_the_shift_moves_the_start_and_the_end_of_every_cue(self):
        engine, page = self.make()
        self.load(page)
        page.shift_box.setValue(250)
        page.shift_all()
        self.assertAlmostEqual(page.rows[0][0], 1.25, places=3)
        self.assertAlmostEqual(page.rows[0][1], 2.75, places=3)
        self.assertAlmostEqual(page.rows[1][0], 3.25, places=3)
        self.assertAlmostEqual(page.rows[1][1], 4.75, places=3)
        # المدة ما اتغيرتش
        self.assertAlmostEqual(page.rows[0][1] - page.rows[0][0], 1.5, places=3)

    def test_undo_puts_every_time_back(self):
        engine, page = self.make()
        self.load(page)
        before = [list(row) for row in page.rows]
        page.shift_box.setValue(-500)
        page.shift_all()
        page.undo()
        self.assertEqual(page.rows, before)

    def test_the_shifted_times_are_what_gets_saved(self):
        class WritingEngine(FakeEngine):
            """زي المحرك الحقيقي: بيكتب الملف فعلًا، فالاختبار بيقرا اللي اتكتب."""

            def save_subs(self, path, rows):
                self.save_calls = getattr(self, "save_calls", []) + [path]
                import subtitles
                subtitles.write_srt(path, rows)
                return path

        engine, page = self.make(WritingEngine({}))
        path = self.load(page)
        page.shift_box.setValue(1000)
        page.shift_all()
        self.assertTrue(page.save())
        with open(path, encoding="utf-8") as handle:
            saved = handle.read()
        self.assertIn("00:00:02,000 --> 00:00:03,500", saved)
        self.assertIn("00:00:04,000 --> 00:00:05,500", saved)

    def test_a_shift_that_would_start_a_cue_before_zero_is_refused(self):
        engine, page = self.make()
        self.load(page)
        page.rows = [[0.1, 0.4, "early"], [3.0, 4.0, "late"]]
        page._fill_table()
        before = [list(row) for row in page.rows]
        page.shift_box.setValue(-500)
        page.shift_all()
        # ما اتغيّرش أي سطر: لا اللي كان هيتزح ولا اللي كان هيفضل
        self.assertEqual(page.rows, before)
        self.assertFalse(page.has_unsaved())
        self.assertFalse(page.undo_btn.isEnabled())
        # والرسالة بتقول كام سطر بيمنع، وأكبر إزاحة سالبة تنفع (-100 مللي)
        text = page.status.text()
        self.assertIn("1 of 2", text)
        self.assertIn("-100", text)
        self.assertNotIn("Shifted", text)

    def test_the_largest_negative_shift_the_message_names_is_accepted(self):
        engine, page = self.make()
        self.load(page)
        page.rows = [[0.1, 0.4, "early"], [3.0, 4.0, "late"]]
        page._fill_table()
        page.shift_box.setValue(-100)
        page.shift_all()
        self.assertAlmostEqual(page.rows[0][0], 0.0, places=3)
        self.assertAlmostEqual(page.rows[1][0], 2.9, places=3)
        self.assertIn("Shifted 2", page.status.text())

    def test_a_uniform_shift_survives_the_translation_fixups(self):
        """الترجمة بتعيد قراءة الملف، وبتصلّح التوقيتات — إزاحة نظيفة ما بتتلمسش."""
        import subtitles
        rows = [[1.25, 2.75, "one"], [3.25, 4.75, "two"], [5.25, 6.75, "three"]]
        self.assertEqual(subtitles.fix_timings([list(row) for row in rows]), rows)
