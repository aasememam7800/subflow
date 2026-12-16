# -*- coding: utf-8 -*-
"""مشروع المحرر: جديد، فتح، حفظ، وحارس التعديلات — من غير شاشة.

الحارس هو المهم هنا: أي حاجة بتستبدل المستند (مشروع جديد أو مشروع تاني) لازم
تسأل الأول لو فيه تعديلات، والقرار «إلغاء» لازم يسيب السطور زي ما هي.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

try:
    from PySide6 import QtWidgets
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False

from test_qt import FakeEngine

ROWS = [[0.0, 1.0, "first"], [1.0, 2.5, "second"]]


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class EditorProjectTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        from subflow_qt.pages_editor import EditorPage
        self.tmp = tempfile.mkdtemp()
        self.engine = FakeEngine()
        self.page = EditorPage(self.engine, {})
        self.page.path = os.path.join(self.tmp, "a.srt")
        self.page.video_path = os.path.join(self.tmp, "a.mp4")
        with open(self.page.path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nfirst\n")
        self.page.rows = [list(row) for row in ROWS]
        self.page.dirty = False

    def tearDown(self):
        self.page.deleteLater()

    def test_saving_writes_the_video_the_subtitle_and_the_lines(self):
        target = os.path.join(self.tmp, "one.subflow")
        self.assertTrue(self.page._write_project(target))
        self.assertEqual(self.page.project_path, target)
        data, reason = self.engine.project_open(target)
        self.assertEqual(reason, "")
        entry = data["files"][0]
        self.assertEqual(entry["video"], self.page.video_path)
        self.assertEqual(entry["srt"], self.page.path)
        self.assertEqual(entry["lines"], ROWS)

    def test_saving_a_project_does_not_clear_the_edits_flag(self):
        self.page.dirty = True
        self.assertTrue(self.page._write_project(os.path.join(self.tmp, "two.subflow")))
        self.assertTrue(self.page.dirty)

    def test_opening_restores_the_rows_and_the_paths(self):
        target = os.path.join(self.tmp, "three.subflow")
        self.page._write_project(target)
        self.page.rows = []
        self.page.path = ""
        self.page.video_path = ""
        self.assertTrue(self.page.project_open(target))
        self.assertEqual(self.page.rows, ROWS)
        self.assertEqual(self.page.path, os.path.join(self.tmp, "a.srt"))
        self.assertEqual(self.page.video_path, os.path.join(self.tmp, "a.mp4"))
        self.assertEqual(self.page.project_path, target)
        self.assertFalse(self.page.dirty)

    def test_a_broken_project_file_is_a_message_not_a_crash(self):
        broken = os.path.join(self.tmp, "broken.subflow")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.assertFalse(self.page.project_open(broken))
        # رسالة في الشريط، والمستند زي ما هو (نص الرسالة بلغة الواجهة)
        self.assertTrue(self.page.status.text().strip())
        self.assertEqual(self.page.project_path, "")
        self.assertEqual(self.page.rows, ROWS)

    def test_the_guard_asks_and_a_cancel_answer_stops_everything(self):
        self.page.dirty = True
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Cancel) as asked:
            self.assertFalse(self.page.project_new())
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(self.page.rows, ROWS)

    def test_the_guard_discards_the_edits_when_that_is_the_answer(self):
        self.page.dirty = True
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Discard):
            self.assertTrue(self.page.project_new())
        self.assertEqual(self.page.rows, [])
        self.assertFalse(self.page.dirty)

    def test_the_guard_saves_first_when_that_is_the_answer(self):
        saved = []
        self.page.dirty = True
        self.page.save = lambda: saved.append(True) or True
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Save):
            self.assertTrue(self.page.project_new())
        self.assertEqual(saved, [True])
        self.assertEqual(self.page.rows, [])

    def test_the_guard_does_not_ask_when_there_is_nothing_to_lose(self):
        self.page.dirty = False
        with mock.patch.object(QtWidgets.QMessageBox, "question") as asked:
            self.assertTrue(self.page.project_new())
        self.assertEqual(asked.call_count, 0)

    def test_cancel_on_the_guard_keeps_the_document(self):
        self.page.dirty = True
        self.page._confirm_discard = lambda: False
        self.assertFalse(self.page.project_new())
        self.assertFalse(self.page.project_open(os.path.join(self.tmp, "missing.subflow")))
        self.assertEqual(self.page.rows, ROWS)

    def test_the_guard_saves_before_starting_a_new_project(self):
        calls = []
        self.page.dirty = True
        self.page._confirm_discard = lambda: calls.append(True) or True
        self.assertTrue(self.page.project_new())
        self.assertEqual(calls, [True])
        self.assertEqual(self.page.rows, [])
        self.assertEqual(self.page.path, "")
        self.assertEqual(self.page.project_path, "")

    def test_no_guard_question_when_nothing_was_edited(self):
        asked = []
        self.page.dirty = False
        original = self.page._confirm_discard
        self.page._confirm_discard = lambda: asked.append(True) or original()
        self.assertTrue(self.page.project_new())
        self.assertEqual(asked, [True])
        self.assertEqual(self.page.rows, [])

    def test_autosave_writes_next_to_the_project_only_when_there_are_edits(self):
        target = os.path.join(self.tmp, "auto.subflow")
        self.page._write_project(target)
        self.page.dirty = False
        self.assertFalse(self.page.autosave_now())
        self.assertFalse(os.path.isfile(target + ".autosave"))
        self.page.rows = [[0.0, 1.0, "changed"]]
        self.page.dirty = True
        self.assertTrue(self.page.autosave_now())
        self.assertTrue(os.path.isfile(target + ".autosave"))
        data, reason = self.engine.project_open(target + ".autosave")
        self.assertEqual(reason, "")
        self.assertEqual(data["files"][0]["lines"], [[0.0, 1.0, "changed"]])

    def test_autosave_does_nothing_without_a_project_file(self):
        self.page.dirty = True
        self.assertFalse(self.page.autosave_now())
        self.assertEqual(self.engine.autosaves, [])

    def test_a_failed_autosave_is_a_message_and_keeps_the_edits(self):
        self.page.project_path = os.path.join(self.tmp, "nowhere", "x.subflow")
        self.page.dirty = True
        self.engine.project_save_autosave = lambda data, path: ("", "disk is full")
        self.assertFalse(self.page.autosave_now())
        self.assertIn("disk is full", self.page.status.text())
        self.assertTrue(self.page.dirty)
        self.assertEqual(self.page.rows, ROWS)

    def test_saving_the_project_clears_the_autosave_copy(self):
        target = os.path.join(self.tmp, "clean.subflow")
        self.page._write_project(target)
        self.page.dirty = True
        self.page.autosave_now()
        self.assertTrue(os.path.isfile(target + ".autosave"))
        self.page._write_project(target)
        self.assertFalse(os.path.isfile(target + ".autosave"))

    def test_the_autosave_timer_runs_and_is_not_too_eager(self):
        self.assertTrue(self.page.autosave_timer.isActive())
        self.assertGreaterEqual(self.page.autosave_timer.interval(), 10000)

    def _project_with_newer_autosave(self, name="recover"):
        target = os.path.join(self.tmp, name + ".subflow")
        self.page._write_project(target)
        self.page.rows = [[0.0, 1.0, "work after the crash"]]
        self.page.dirty = True
        self.assertTrue(self.page.autosave_now())
        os.utime(target, (0, 0))          # المشروع نفسه بقى أقدم من نسخة الحفظ التلقائي
        self.page.settings["last_project"] = target
        return target

    def test_recovery_offered_and_accepted_restores_the_autosave(self):
        target = self._project_with_newer_autosave()
        self.page.rows = []
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Yes):
            self.assertTrue(self.page.offer_recovery())
        self.assertEqual(self.page.rows, [[0.0, 1.0, "work after the crash"]])
        self.assertEqual(self.page.project_path, target)
        # المسترجع لسه مش مكتوب في المشروع، فلازم يفضل «فيه تعديلات»
        self.assertTrue(self.page.dirty)
        self.assertTrue(os.path.isfile(target + ".autosave"))

    def test_recovery_declined_discards_the_autosave_and_keeps_the_document(self):
        target = self._project_with_newer_autosave("declined")
        self.page.rows = [list(row) for row in ROWS]      # المستند زي ما كان قبل السؤال
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.No):
            self.assertFalse(self.page.offer_recovery())
        self.assertEqual(self.page.rows, ROWS)
        self.assertFalse(os.path.isfile(target + ".autosave"))

    def test_no_recovery_question_without_a_newer_autosave(self):
        target = os.path.join(self.tmp, "plain.subflow")
        self.page._write_project(target)
        self.page.settings["last_project"] = target
        with mock.patch.object(QtWidgets.QMessageBox, "question") as asked:
            self.assertFalse(self.page.offer_recovery())
        self.assertEqual(asked.call_count, 0)

    def test_a_corrupt_autosave_is_dropped_without_a_question(self):
        target = self._project_with_newer_autosave("corrupt")
        with open(target + ".autosave", "w", encoding="utf-8") as handle:
            handle.write("{not json")
        with mock.patch.object(QtWidgets.QMessageBox, "question") as asked:
            self.assertFalse(self.page.offer_recovery())
        self.assertEqual(asked.call_count, 0)
        self.assertFalse(os.path.isfile(target + ".autosave"))
        self.assertTrue(self.page.status.text().strip())

    def test_saving_remembers_the_project_for_recovery(self):
        target = os.path.join(self.tmp, "remember.subflow")
        self.page._write_project(target)
        self.assertEqual(self.page.settings["last_project"], target)
        self.assertTrue(self.engine.saved)

    def test_has_unsaved_follows_the_dirty_flag(self):
        self.assertFalse(self.page.has_unsaved())
        self.page.dirty = True
        self.assertTrue(self.page.has_unsaved())
