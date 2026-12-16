# -*- coding: utf-8 -*-
"""واجهة المشروع في المحرك: الواجهة ما بتناديش project.py مباشرة.

المحرك بيلفّ project.py في دوال بترجع (قيمة, سبب) بدل ما ترمي استثناء،
فأي ملف مشروع تالف بيوصل للواجهة كجملة مفهومة.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine
import project


class ProjectFacadeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_the_facade_carries_the_project_extension(self):
        self.assertEqual(engine.PROJECT_EXTENSION, project.EXTENSION)

    def test_new_and_add_file_round_trip(self):
        data = engine.project_new()
        engine.project_add_file(data, "a.mp4", "a.srt", [[0.0, 1.0, "hello"]])
        self.assertEqual(engine.project_summary(data), "1 file(s), 1 line(s)")

    def test_save_then_open_returns_the_same_lines(self):
        data = engine.project_new()
        engine.project_add_file(data, "a.mp4", "a.srt", [[0.0, 1.0, "hello"]])
        target = os.path.join(self.tmp, "one.subflow")
        path, reason = engine.project_save(data, target)
        self.assertEqual(reason, "")
        self.assertEqual(path, target)
        loaded, reason = engine.project_open(target)
        self.assertEqual(reason, "")
        self.assertEqual(loaded["files"][0]["lines"], [[0.0, 1.0, "hello"]])

    def test_opening_something_that_is_not_a_project_returns_a_reason(self):
        broken = os.path.join(self.tmp, "broken.subflow")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        data, reason = engine.project_open(broken)
        self.assertIsNone(data)
        self.assertIn("not valid JSON", reason)

    def test_opening_a_missing_file_returns_a_reason_instead_of_raising(self):
        data, reason = engine.project_open(os.path.join(self.tmp, "gone.subflow"))
        self.assertIsNone(data)
        self.assertIn("not there", reason)

    def test_saving_without_a_path_returns_a_reason(self):
        path, reason = engine.project_save(engine.project_new(), "")
        self.assertEqual(path, "")
        self.assertIn("no path", reason)

    def test_autosave_helpers_go_through_the_facade(self):
        target = os.path.join(self.tmp, "two.subflow")
        data = engine.project_new()
        engine.project_add_file(data, "a.mp4", "a.srt", [[0.0, 1.0, "x"]])
        engine.project_save(data, target)
        saved, reason = engine.project_save_autosave(data, target)
        self.assertEqual(reason, "")
        self.assertEqual(saved, engine.project_autosave_path(target))
        self.assertTrue(os.path.isfile(saved))
        os.utime(target, (0, 0))      # الحفظ التلقائي بقى أحدث من المشروع نفسه
        self.assertEqual(engine.project_newer_autosave(target), saved)
        self.assertTrue(engine.project_discard_autosave(target))
        self.assertEqual(engine.project_newer_autosave(target), "")
