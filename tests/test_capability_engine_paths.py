# -*- coding: utf-8 -*-
"""عائلة paths: البرنامج بيكتب جوه مجلداته، وسجله بيتلاقى.

الفحص بيمشي على كل عضو (8 أعضاء). المجلدات بتتقرا من المحرك الحقيقي، والسجل
بيتكتب ويتقرا من الملف نفسه - يعني «السجل بيتلاقى» بتتقاس بملف على القرص فيه
السطر اللي اتكتب، مش بمتغير في الذاكرة.
"""
import os
import shutil
import tempfile
import unittest

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.paths"]


class PathsFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.app = os.path.join(self.home, "SubFlow")
        self._real = (video_clean.APP_DATA, video_clean.OUT_DIR, video_clean.WORK_DIR,
                      video_clean.LOGS_DIR, video_clean.RUN_LOG)
        video_clean.APP_DATA = self.app
        video_clean.OUT_DIR = os.path.join(self.app, "output")
        video_clean.WORK_DIR = os.path.join(self.app, "work")
        video_clean.LOGS_DIR = os.path.join(self.app, "logs")
        video_clean.RUN_LOG = ""
        self.addCleanup(self._restore)

    def _restore(self):
        (video_clean.APP_DATA, video_clean.OUT_DIR, video_clean.WORK_DIR,
         video_clean.LOGS_DIR, video_clean.RUN_LOG) = self._real

    # ---- الأعضاء ----

    def data_dir(self):
        self.assertEqual(os.path.abspath(engine.data_dir()), os.path.abspath(self.app))

    def work_dir(self):
        work = os.path.abspath(engine.work_dir())
        self.assertEqual(work, os.path.abspath(os.path.join(self.app, "work")))
        self.assertTrue(work.startswith(os.path.abspath(self.app)),
                        "the working folder is outside the app's own folder")

    def output_dir(self):
        out = os.path.abspath(engine.output_dir())
        self.assertEqual(out, os.path.abspath(os.path.join(self.app, "output")))
        self.assertTrue(out.startswith(os.path.abspath(self.app)),
                        "the output folder is outside the app's own folder")

    def logs_dir(self):
        logs = os.path.abspath(engine.logs_dir())
        self.assertEqual(logs, os.path.abspath(os.path.join(self.app, "logs")))
        self.assertTrue(logs.startswith(os.path.abspath(self.app)),
                        "the log folder is outside the app's own folder")

    def run_log_path(self):
        self.assertEqual(engine.run_log_path(), "", "a log path before any run started")
        engine.start_log()
        path = engine.run_log_path()
        self.assertTrue(path, "the run started and there is no log path")
        self.assertTrue(os.path.exists(path), "the log path names no file")
        self.assertEqual(os.path.dirname(os.path.abspath(path)),
                         os.path.abspath(engine.logs_dir()))
        with open(path, encoding="utf-8") as handle:
            self.assertIn("App started", handle.read())

    def log(self):
        engine.start_log()
        engine.log("first line")
        engine.log("سطر عربي")
        with open(engine.run_log_path(), encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("first line", body)
        self.assertIn("سطر عربي", body)

    def log_exception(self):
        engine.start_log()
        try:
            raise ValueError("boom in a run")
        except ValueError:
            engine.log_exception("a note")
        with open(engine.run_log_path(), encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("a note", body)
        self.assertIn("ValueError", body)
        self.assertIn("boom in a run", body)
        # من غير استثناء شغّال: بيسجّل الملاحظة، ومش بيرمي
        engine.log_exception("outside an exception")
        with open(engine.run_log_path(), encoding="utf-8") as handle:
            self.assertIn("outside an exception", handle.read())

    def last_run_action(self):
        one = os.path.join(self.home, "one.mp4")
        two = os.path.join(self.home, "two.mp4")
        self.assertEqual(engine.last_run_action([]), ("none", None))
        self.assertEqual(engine.last_run_action([one]), ("open", one))
        self.assertEqual(engine.last_run_action([one, two]), ("folder", None))

    # ---- الفحص ----

    def test_engine_data_dir(self):
        check_member('family.paths', 'engine:data_dir', self.data_dir)

    def test_engine_work_dir(self):
        check_member('family.paths', 'engine:work_dir', self.work_dir)

    def test_engine_output_dir(self):
        check_member('family.paths', 'engine:output_dir', self.output_dir)

    def test_engine_logs_dir(self):
        check_member('family.paths', 'engine:logs_dir', self.logs_dir)

    def test_engine_run_log_path(self):
        check_member('family.paths', 'engine:run_log_path', self.run_log_path)

    def test_engine_log(self):
        check_member('family.paths', 'engine:log', self.log)

    def test_engine_log_exception(self):
        check_member('family.paths', 'engine:log_exception', self.log_exception)

    def test_engine_last_run_action(self):
        check_member('family.paths', 'engine:last_run_action', self.last_run_action)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        self.assertEqual(sorted(['engine:data_dir', 'engine:last_run_action', 'engine:log', 'engine:log_exception', 'engine:logs_dir', 'engine:output_dir', 'engine:run_log_path', 'engine:work_dir']), sorted(members('family.paths')))

if __name__ == "__main__":
    unittest.main()
