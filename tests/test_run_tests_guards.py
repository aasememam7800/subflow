# -*- coding: utf-8 -*-
"""حراس مشغّل الاختبارات نفسه، خصوصًا في وضع الشظايا.

الشظايا بتشغّل `run_tests.py` بقايمة ملفات مختارة، وكانت المقارنة مع خط
الأساس متجاهَلة تمامًا في الوضع ده (`elif not selected`)، يعني طريقة اتشالت
من ملف لسه موجود بتعدّي، والشجرة كلها ما بتتقارنش. الاختبارات دي بتشغّل
المشغّل كعملية على شجرة مؤقتة وبتتأكد إن الحراس بتمسك الحالات دي فعلًا:

1. تشغيل مختار (زي الشظية) بعدد طرق مختلف عن خط الأساس = فشل.
2. ملف كامل من خط الأساس اتشال = --check-baseline بيفشل.
3. شجرة مطابقة = --check-baseline بينجح.
4. ملف باسم *_test.py (مش بيتجمع) = فشل، حتى في تشغيل مختار.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parent.parent / "tools" / "run_tests.py"

ALPHA = """import unittest


def test_one():
    assert True


def test_two():
    assert True


class AlphaCase(unittest.TestCase):
    def test_three(self):
        assert True
"""

BETA = """def test_beta_only():
    assert True
"""


class RunnerGuards(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "tools").mkdir()
        (self.root / "tests").mkdir()
        shutil.copyfile(RUNNER, self.root / "tools" / "run_tests.py")
        (self.root / "tests" / "test_alpha.py").write_text(ALPHA, encoding="utf-8")
        (self.root / "tests" / "test_beta.py").write_text(BETA, encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def write_baseline(self, data):
        (self.root / "tools" / "test_baseline.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8")

    def run_runner(self, *args):
        return subprocess.run([sys.executable, str(self.root / "tools" / "run_tests.py")]
                              + list(args),
                              cwd=str(self.root), capture_output=True,
                              text=True, timeout=180)

    def correct_baseline(self):
        return {"tests/test_alpha.py": {"methods": 1, "plain": 2},
                "tests/test_beta.py": {"methods": 0, "plain": 1}}

    def test_a_selected_run_still_enforces_the_baseline(self):
        """الشظية بتشغّل ملفات مختارة: لازم تتقارن بخط الأساس برضه."""
        baseline = self.correct_baseline()
        baseline["tests/test_alpha.py"] = {"methods": 2, "plain": 2}
        self.write_baseline(baseline)
        result = self.run_runner("tests/test_alpha.py")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("BASELINE MISMATCH tests/test_alpha.py", result.stdout)

    def test_deleting_a_baselined_file_fails_the_full_check(self):
        """ملف اتشال من الشجرة وهو في خط الأساس: --check-baseline يفشل."""
        self.write_baseline(self.correct_baseline())
        (self.root / "tests" / "test_beta.py").unlink()
        result = self.run_runner("--check-baseline")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/test_beta.py", result.stdout)
        self.assertIn("BASELINE MISMATCH", result.stdout)

    def test_the_full_check_passes_when_the_tree_matches(self):
        self.write_baseline(self.correct_baseline())
        result = self.run_runner("--check-baseline")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("matches the committed baseline", result.stdout)

    def test_a_stray_test_suffix_file_is_reported_even_for_a_selected_run(self):
        """*_test.py مش بيتجمع؛ التشغيل المختار كان بيتخطى الحارس ده."""
        self.write_baseline(self.correct_baseline())
        (self.root / "tests" / "extra_test.py").write_text(BETA, encoding="utf-8")
        result = self.run_runner("tests/test_alpha.py")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/extra_test.py", result.stdout)
        self.assertIn("never collected", result.stdout)
