# -*- coding: utf-8 -*-
"""تقرير الانهيار: على استثناء غير متوقع بنكتب الحزمة جنب اللوج، وبنعرض مسارها.

الاختبار بيتأكد إن الحزمة بتتكتب، وإن مفاتيح الـAPI مش موجودة فيها.
"""

import os
import shutil
import tempfile
import unittest

import report


class CrashBundle(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.log_path = os.path.join(self.folder, "subflow.log")
        with open(self.log_path, "w", encoding="utf-8") as handle:
            handle.write("line one\nline two\n")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def info(self):
        return {"version": "4.0.1", "engine": "3.4.36",
                "logs": self.folder, "run_log": self.log_path,
                "settings": {"ui_language": "ar", "deepl_key": "sk-deep-secret",
                             "google_cloud_key": "AIza-not-a-real-key",
                             "libretranslate_url": "http://127.0.0.1:5000",
                             "auto_check_updates": False}}

    def test_bundle_is_written_next_to_the_log(self):
        path = report.write_crash("Traceback (most recent call last):\n  boom\n",
                                  info=self.info())
        self.assertTrue(os.path.exists(path))
        self.assertEqual(os.path.dirname(os.path.abspath(path)),
                         os.path.dirname(os.path.abspath(self.log_path)))
        text = open(path, encoding="utf-8").read()
        self.assertIn("Traceback", text)
        self.assertIn("line two", text)
        self.assertIn("4.0.1", text)

    def test_api_keys_never_reach_the_bundle(self):
        path = report.write_crash("Traceback: boom\n", info=self.info())
        text = open(path, encoding="utf-8").read()
        self.assertNotIn("sk-deep-secret", text)
        self.assertNotIn("AIza-not-a-real-key", text)
        self.assertIn("deepl_key", text)
        self.assertIn("***", text)

    def test_non_secret_settings_are_kept(self):
        path = report.write_crash("Traceback: boom\n", info=self.info())
        text = open(path, encoding="utf-8").read()
        self.assertIn("http://127.0.0.1:5000", text)

    def test_crash_without_a_log_still_writes(self):
        info = self.info()
        info["run_log"] = os.path.join(self.folder, "missing.log")
        path = report.write_crash("Traceback: boom\n", info=info)
        self.assertTrue(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
