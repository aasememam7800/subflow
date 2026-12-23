# -*- coding: utf-8 -*-
"""البوابة نفسها: قاعدة بتقع لازم تبقى قاعدة فاشلة مسمّاة، مش traceback.

`check_release.py` بيقرا ملفات الشجرة مباشرة، فملف ناقص كان بيوقف السكربت
بـFileNotFoundError قبل ما يوصل لسطر «NOT READY TO SHIP». اللي بيقرا آخر
سطور المخرجات كان بيلاقي استثناء بدل قرار، والقرار نفسه ماكانش بيتطبع أصلًا.
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import check_release  # noqa: E402


class ARuleThatCrashes(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="release-empty-")
        self.here = check_release.HERE
        check_release.HERE = self.folder
        check_release.FAILS[:] = []
        check_release.CHECKS[0] = 0
        self.argv = sys.argv[:]
        sys.argv = [self.argv[0]]

    def tearDown(self):
        check_release.HERE = self.here
        check_release.FAILS[:] = []
        check_release.CHECKS[0] = 0
        sys.argv = self.argv
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_a_missing_file_is_a_named_failure_not_a_traceback(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = check_release.main()
        text = out.getvalue()
        self.assertEqual(code, 1, "an empty tree was reported ready")
        self.assertIn("NOT READY TO SHIP", text,
                      "the run ended without a decision line")
        self.assertIn("rule crashed", text,
                      "a rule crashed and nothing named it")
        self.assertTrue(check_release.FAILS, "no named failure was recorded")

    def test_the_crash_names_the_kind_of_failure(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            check_release.main()
        text = out.getvalue()
        self.assertRegex(text, r"rule crashed\s+\w*Error",
                         "the crash does not say what kind of failure it was")
