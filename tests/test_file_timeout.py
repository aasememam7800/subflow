# -*- coding: utf-8 -*-
"""A file that hangs becomes a named failure, not a silent stall.

On 2026-12-19 shard 2 of the Windows build sat on one test file for the rest of
its hour: the log stopped at "RUN <file>" and the shard reported nothing else
until the job was cancelled. These tests pin down the per-file deadline that
turns that stall into a visible result - the file is killed, recorded as a
timeout (its own field, not a skip and not a plain failure), and the shard
carries on with the files after it.

The two hanging fixtures are deliberately not named test_*.py, so a normal run
never collects them; only these tests point the runner at them by name.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "tools", "run_tests.py")
HANG_A = "tests/fixtures_timeout/hang_a.py"
HANG_B = "tests/fixtures_timeout/hang_b.py"
HANG_C = "tests/fixtures_timeout/hang_c.py"
# ملف حقيقي سليم من الشجرة، عشان «بعد التعليق الشارد بيكمّل» يبان على ملف
# حقيقي مش على fixture: لو الشارد كمّل، الملف ده بيتنفّذ بالكامل.
HEALTHY = "tests/test_bidi.py"


def read_text(value, name="stdout"):
    """نص للرسالة، أو جملة تقول إن التيار ما اتقراش.

    قارئ الـsubprocess بيموت على بايت مش ماب لترميز اللغة المحلية، والـstdout
    بيرجع None. الرسالة لازم تقول كده بدل ما ترمي TypeError تاني على None.
    """
    if value is None:
        return "<%s unreadable: the child's reader thread failed>" % name
    return value


def output(result):
    """stdout + stderr للرسالة، الاتنين بأمان."""
    return read_text(result.stdout) + read_text(result.stderr, "stderr")


def healthy_counts(stdout):
    """(discovered, executed) from the runner's own line for the healthy file.

    The point of the assertion is that the healthy file ran and that everything
    it discovered also executed. The number itself belongs to that file, not to
    this one, so it is read from the run rather than typed here: a test added to
    the healthy file must not fail this file with a message about a count.
    """
    prefix = "%s: tests discovered=" % HEALTHY
    for line in read_text(stdout).splitlines():
        if line.startswith(prefix):
            rest = line[len(prefix):].split()
            discovered = int(rest[0])
            executed = int(rest[1].split("=")[1])
            return discovered, executed
    return None


def healthy_expected():
    """How many tests the healthy file holds, read from the file itself.

    The assertion below must not take the runner's word for both sides of the
    comparison: a run that reported 1 discovered and 1 executed would agree with
    itself while the file holds ten. The expected number comes from the file's
    own AST, so an undercount fails.
    """
    tree = ast.parse(Path(HEALTHY).read_text(encoding="utf-8"))
    return sum(1 for node in ast.walk(tree)
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and node.name.startswith("test_"))


def run_runner(files, timeout, marker=None, timings=None):
    """Runs the real runner on the named files, with a per-file deadline."""
    command = [sys.executable, "-X", "faulthandler", RUNNER,
               "--file-timeout", str(timeout)]
    if marker:
        command += ["--marker", marker]
    if timings:
        command += ["--timings", timings]
    command += list(files)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    # UTF-8 صريح: من غير كده ويندوز بيقرا مخرجات الطفل بترميز اللغة المحلية
    # (cp1252)، وقارئ الـsubprocess بيموت على بايت مش ماب فيها.
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                          timeout=300, env=env, encoding="utf-8", errors="replace")


class FileTimeoutTests(unittest.TestCase):

    def test_a_hanging_file_is_killed_and_named(self):
        result = run_runner([HANG_A], 2)
        self.assertNotEqual(result.returncode, 0,
                            "a timeout must never look green:\n%s"
                            % output(result))
        self.assertIn("TIMEOUT %s after" % HANG_A, read_text(result.stdout))
        self.assertIn("TIMEOUT FILE %s after" % HANG_A, read_text(result.stdout))
        self.assertIn("timed_out=1", read_text(result.stdout))
        # فشل صريح مش skip: الفرق بينهم هو اللي السجل لازم يقوله
        self.assertNotIn("SKIP %s" % HANG_A, read_text(result.stdout))

    def test_a_hanging_file_does_not_stop_the_files_after_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            shard_marker = os.path.join(tmp, "shard.json")
            result = run_runner([HANG_A, HEALTHY], 2, marker=shard_marker)
            self.assertIn("TIMEOUT %s after" % HANG_A, read_text(result.stdout))
            self.assertIn("RUN %s" % HEALTHY, read_text(result.stdout))
            counts = healthy_counts(result.stdout)
            self.assertIsNotNone(
                counts,
                "the file after the hang never ran to the end:\n%s"
                % read_text(result.stdout))
            self.assertGreater(counts[0], 0,
                               "the healthy file reported no tests at all")
            self.assertEqual(
                counts[0], healthy_expected(),
                "the healthy file holds %d test(s) and the run reported %d, "
                "so the count is not the file's"
                % (healthy_expected(), counts[0]))
            self.assertEqual(
                counts[0], counts[1],
                "the healthy file discovered %d test(s) and ran %d, so work "
                "inside a healthy file was skipped" % counts)
            self.assertNotEqual(result.returncode, 0,
                                "a shard with a timeout must fail")
            self.assertFalse(
                os.path.exists(shard_marker),
                "the completion marker was written even though a file timed "
                "out; a timeout must never green a shard")

    def test_two_hanging_files_are_both_recorded(self):
        result = run_runner([HANG_A, HEALTHY, HANG_C], 2)
        self.assertIn("TIMEOUT %s after" % HANG_A, read_text(result.stdout))
        self.assertIn("TIMEOUT %s after" % HANG_C, read_text(result.stdout))
        self.assertIn("timed_out=2", read_text(result.stdout))
        counts = healthy_counts(result.stdout)
        self.assertIsNotNone(
            counts, "the healthy file between the two hangs never ran:\n%s"
            % read_text(result.stdout))
        self.assertGreater(counts[0], 0,
                           "the healthy file reported no tests at all")
        self.assertEqual(
            counts[0], healthy_expected(),
            "the healthy file holds %d test(s) and the run reported %d, "
            "so the count is not the file's"
            % (healthy_expected(), counts[0]))
        self.assertEqual(
            counts[0], counts[1],
            "the healthy file discovered %d test(s) and ran %d, so work "
            "inside a healthy file was skipped" % counts)

    def test_a_hang_in_a_test_case_method_names_that_method(self):
        """التعليق بيقول اسم الاختبار اللي كان شغال، مش اسم الملف وبس.

        ده اللي اتحرق ليلة 2026-12-25: الشارد قتل الطفل عند 160 ثانية والسطر
        قال «كتب 4392 حرف» ومقالش أي اختبار. الأب بقى بيقرا آخر سطر كتبه الطفل
        قبل القتل.
        """
        result = run_runner([HANG_B], 3)
        stdout = read_text(result.stdout)
        self.assertIn("TIMEOUT %s after" % HANG_B, stdout)
        self.assertIn("test_this_one_never_returns", stdout,
                      "the timeout names the file but not the test it hung "
                      "in:\n%s" % stdout)

    def test_a_hang_in_a_plain_function_names_that_function(self):
        result = run_runner([HANG_A], 3)
        stdout = read_text(result.stdout)
        self.assertIn("TIMEOUT %s after" % HANG_A, stdout)
        self.assertIn("test_never_returns", stdout,
                      "the timeout names the file but not the plain function "
                      "it hung in:\n%s" % stdout)

    def test_the_timeout_is_its_own_field_in_the_timings_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            timings = os.path.join(tmp, "timings.json")
            run_runner([HANG_A], 2, timings=timings)
            self.assertTrue(os.path.exists(timings),
                            "the runner wrote no timings file")
            with open(timings, encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertIn("timeouts", data,
                          "the timeout is not its own field in the timings")
            self.assertIn(HANG_A, data["timeouts"])
            self.assertGreaterEqual(data["timeouts"][HANG_A], 2)
            self.assertFalse([k for k in data["tests"] if k.startswith(HANG_A)],
                             "a timed-out file has no per-test timings")

    def test_a_healthy_file_still_passes_under_the_deadline(self):
        result = run_runner([HEALTHY], 60)
        self.assertEqual(result.returncode, 0,
                         "a healthy file must still pass:\n%s"
                         % output(result))
        self.assertIn("timed_out=0", read_text(result.stdout))


if __name__ == "__main__":
    unittest.main()
