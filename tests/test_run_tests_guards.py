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


class CompletionMarker(unittest.TestCase):
    """علامة الإتمام: جولة بتعدّي بلا علامة ما ينفعش تعدّي كخضراء.

    الثلاثة دول بيقيسوا اللي الحراس التانية ما بتقيسهوش: العلامة بتتكتب في آخر
    الجولة بس، وبالعدد الصح، وما بتتكتبش لا في جولة فشلت ولا في خروج مبكر بـ0.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "tools").mkdir()
        (self.root / "tests").mkdir()
        shutil.copyfile(RUNNER, self.root / "tools" / "run_tests.py")
        (self.root / "tests" / "test_alpha.py").write_text(ALPHA, encoding="utf-8")
        (self.root / "tests" / "test_beta.py").write_text(BETA, encoding="utf-8")
        (self.root / "tools" / "test_baseline.json").write_text(
            json.dumps({"tests/test_alpha.py": {"methods": 1, "plain": 2},
                        "tests/test_beta.py": {"methods": 0, "plain": 1}},
                       indent=1), encoding="utf-8")
        self.marker = self.root / "done.json"

    def tearDown(self):
        self._tmp.cleanup()

    def run_runner(self, *args):
        return subprocess.run(
            [sys.executable, str(self.root / "tools" / "run_tests.py")]
            + list(args),
            cwd=str(self.root), capture_output=True, text=True, timeout=180)

    def test_a_full_run_writes_the_marker_with_the_counts(self):
        result = self.run_runner("--marker", str(self.marker))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.marker.read_text(encoding="utf-8"))
        self.assertEqual(data["scheduled"], 2)
        self.assertEqual(data["finished"], 2)
        self.assertEqual(sorted(data["files"]),
                         ["tests/test_alpha.py", "tests/test_beta.py"])

    def test_a_failed_run_writes_no_marker(self):
        (self.root / "tests" / "test_alpha.py").write_text(
            "import unittest\n\n\nclass A(unittest.TestCase):\n"
            "    def test_boom(self):\n        self.assertTrue(False)\n",
            encoding="utf-8")
        (self.root / "tools" / "test_baseline.json").write_text(
            json.dumps({"tests/test_alpha.py": {"methods": 1, "plain": 0},
                        "tests/test_beta.py": {"methods": 0, "plain": 1}},
                       indent=1), encoding="utf-8")
        result = self.run_runner("--marker", str(self.marker))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse(self.marker.exists(),
                         "a failed run wrote a completion marker")

    def test_a_run_that_exits_zero_from_inside_the_loop_writes_no_marker(self):
        """خروج بـ0 من جوّه اللفة: العملية مشيت والشغل ما خلصش.

        ده الشكل اللي حصل فعلًا: مش خروج قبل ما الاختبارات تبدأ، ولا فشل،
        لكن عملية اختفت في النص بكود 0. لو العلامة اتكتبت هنا، الـworkflow
        كان هيقبل شظية ما خلصتش.
        """
        (self.root / "tests" / "test_alpha.py").write_text(
            "import os\n\n\ndef test_goes_away():\n    os._exit(0)\n",
            encoding="utf-8")
        (self.root / "tools" / "test_baseline.json").write_text(
            json.dumps({"tests/test_alpha.py": {"methods": 0, "plain": 1},
                        "tests/test_beta.py": {"methods": 0, "plain": 1}},
                       indent=1), encoding="utf-8")
        result = self.run_runner("--marker", str(self.marker))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(
            self.marker.exists(),
            "a run that exited 0 from inside the loop wrote a marker, so the "
            "workflow would have accepted a shard that never finished")

    def test_an_early_exit_with_code_zero_writes_no_marker(self):
        result = self.run_runner("--check-baseline", "--marker", str(self.marker))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.marker.exists(),
                         "an early exit with code 0 wrote a completion marker")


class PythonVersionGuard(unittest.TestCase):
    """حارس نسخة بايثون: 3.11 زي Windows CI، وبيرفض لما الفحص نفسه يفشل.

    الفحص اتحط عشان تشغيل محلي على 3.10 كان بيفشل في `TestCase.enterContext`
    قبل ما أي اختبار يشتغل، فالنتيجة كانت «ملف مش بيتحمّل» مش «نسخة غلط».
    """

    def runner(self):
        sys.path.insert(0, str(RUNNER.parent))
        import run_tests
        return run_tests

    def test_the_windows_version_passes(self):
        module = self.runner()
        self.assertIsNone(module.python_version_problem((3, 11, 8)))
        self.assertIsNone(module.python_version_problem((3, 11, 0, "final", 0)))

    def test_another_minor_version_is_refused_and_named(self):
        module = self.runner()
        older = module.python_version_problem((3, 10, 12))
        newer = module.python_version_problem((3, 12, 1))
        self.assertIn("3.10.12", older)
        self.assertIn("3.12.1", newer)
        self.assertIn("3.11", older)

    def test_an_unreadable_version_is_refused(self):
        """الفحص نفسه لو وقع، ما نسمحش بتشغيل اختبارات على نسخة مش معروفة."""
        module = self.runner()

        class Broken(object):
            def __getitem__(self, item):
                raise RuntimeError("no version here")

        self.assertEqual(module.python_version_problem(Broken()),
                         "the Python version could not be read")
        self.assertEqual(module.python_version_text(Broken()), "an unreadable version")

    def test_the_runner_exits_two_and_runs_nothing_off_version(self):
        """من غير ما نعتمد على نسخة المفسّر اللي بنشغّل بيها الاختبار نفسه."""
        script = ("import runpy, sys\n"
                  "sys.version_info = (3, 10, 12, 'final', 0)\n"
                  "runpy.run_path(%r, run_name='__main__')\n" % str(RUNNER))
        done = subprocess.run([sys.executable, "-c", script],
                              capture_output=True, text=True, timeout=180)
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("No tests were run", done.stderr)
        self.assertIn("3.10.12", done.stderr)
        self.assertEqual(done.stdout.strip(), "", "a refused run must not report tests")

    def test_the_same_script_does_not_refuse_the_windows_version(self):
        """الضابط السالب: نفس الطريقة بترجع غير 2 لما النسخة تكون 3.11."""
        script = ("import runpy, sys\n"
                  "sys.version_info = (3, 11, 0, 'final', 0)\n"
                  "runpy.run_path(%r, run_name='__main__')\n" % str(RUNNER))
        done = subprocess.run([sys.executable, "-c", script, "--check-baseline"],
                              capture_output=True, text=True, timeout=180)
        self.assertNotEqual(done.returncode, 2, done.stdout + done.stderr)
