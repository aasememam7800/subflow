"""حساب الجولة: العدّادات اللي الكود بيكتبها لازم تفضل صح.

كل واحد هنا بيثبت رقم واحد في اللوج: عدد مرات فشل الاستيراد، عدّاد المهلة
في TOTAL، والاختبارات المكتشفة لملف اتقتل. الحاجة اللي بتخليهم يستحقوا
وجودهم إن كل واحد منهم بيتحقق منه بالعكس: لو رجّعت السلوك القديم في نسخة،
الاختبار لازم يحمر.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parent.parent / "tools" / "run_tests.py"

HEALTHY = """import unittest


class Healthy(unittest.TestCase):
    def test_one(self):
        self.assertTrue(True)
"""

# استيراد بيفشل: الملف بيتنفذ، الاستيراد بيرمي، والعدّاد لازم يبقى 1.
IMPORT_FAILS = """import unittest
import a_module_that_is_not_installed  # noqa: F401


class Never(unittest.TestCase):
    def test_never_runs(self):
        self.assertTrue(True)
"""

# ملف بيتعلّق: اختبارين، الأول بيعدّي بسرعة والتاني بينام.
HANGS = """import time
import unittest


class Hangs(unittest.TestCase):
    def test_one_passes(self):
        self.assertTrue(True)

    def test_two_hangs(self):
        time.sleep(120)
"""

# مشكلة في الاكتشاف: طريقة async مش متجمّعة، فالملف بيتشكى منها.
DISCOVERY_ISSUE = """import unittest


class Async(unittest.TestCase):
    async def test_async_one(self):
        self.assertTrue(True)
"""


def read_text(value, name="stdout"):
    """نص للرسالة، أو جملة تقول إن التيار ما اتقراش.

    قارئ الـsubprocess بيموت على بايت مش ماب لترميز اللغة المحلية (cp1252 على
    ويندوز)، والـstdout بيرجع None. الرسالة لازم تقول كده بدل ما ترمي TypeError
    تاني على None وتحجب اللي حصل.
    """
    if value is None:
        return "<%s unreadable: the child's reader thread failed>" % name
    return value


def output(result):
    """stdout + stderr للرسالة، الاتنين بأمان."""
    return read_text(result.stdout) + read_text(result.stderr, "stderr")


def git(root, *args):
    # UTF-8 صريح: من غير كده ويندوز بيقرا مخرجات الطفل بترميز اللغة المحلية.
    return subprocess.run(["git"] + list(args), cwd=str(root),
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


class AccountingGuards(unittest.TestCase):
    """العدّادات اللي بتظهر في اللوج، كل واحد بتجربة بتفشل لو رجع القديم."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "tools").mkdir()
        (self.root / "tests").mkdir()
        shutil.copyfile(RUNNER, self.root / "tools" / "run_tests.py")
        (self.root / "tests" / "test_alpha.py").write_text(HEALTHY, encoding="utf-8")
        git(self.root, "init")
        git(self.root, "config", "user.email", "accounting-guards@example.invalid")
        git(self.root, "config", "user.name", "accounting guards")
        git(self.root, "config", "commit.gpgsign", "false")
        git(self.root, "add", "-A")
        first = git(self.root, "commit", "-m", "the tree the run starts from")
        self.assertEqual(first.returncode, 0, output(first))
        with open(self.root / "tests" / "test_alpha.py", "a", encoding="utf-8") as h:
            h.write("\n\n# a change on top of the base\n")
        git(self.root, "add", "-A")
        second = git(self.root, "commit", "-m", "a change on top of the base")
        self.assertEqual(second.returncode, 0, output(second))

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, text):
        (self.root / "tests" / name).write_text(text, encoding="utf-8")

    def run_runner(self, *args):
        # UTF-8 صريح، زي git() فوق: مفيش ترميز لغة محلية يقرر مصير القراءة.
        return subprocess.run(
            [sys.executable, str(self.root / "tools" / "run_tests.py")] + list(args),
            cwd=str(self.root), capture_output=True, text=True, timeout=180,
            encoding="utf-8", errors="replace")

    def summary(self, stdout, prefix):
        for line in read_text(stdout).splitlines():
            if line.startswith(prefix):
                return line
        return ""

    def test_one_failed_import_is_counted_once(self):
        self.write("test_import_fails.py", IMPORT_FAILS)
        result = self.run_runner("tests/test_import_fails.py")
        self.assertNotEqual(result.returncode, 0,
                            "a file whose import fails passed:\n"
                            + read_text(result.stdout))
        files = self.summary(result.stdout, "FILES ")
        self.assertIn("import_failed=1", files,
                      "one file failed its import and the count is not 1: %r\n%s"
                      % (files, read_text(result.stdout)))

    def test_total_reports_the_timeout_count(self):
        self.write("test_hangs.py", HANGS)
        result = self.run_runner("--file-timeout", "2", "tests/test_hangs.py")
        total = self.summary(result.stdout, "TOTAL ")
        self.assertIn("timeout=1", total,
                      "TOTAL does not carry the timeout count: %r\n%s"
                      % (total, read_text(result.stdout)))

    def test_a_timed_out_file_keeps_its_discovered_tests(self):
        self.write("test_hangs.py", HANGS)
        result = self.run_runner("--file-timeout", "2", "tests/test_hangs.py")
        tests = self.summary(result.stdout, "TESTS ")
        self.assertIn("discovered=2", tests,
                      "the timed-out file's discovered tests were dropped: %r\n%s"
                      % (tests, read_text(result.stdout)))
        self.assertIn("executed=0", tests,
                      "a killed child reported executed tests: %r" % tests)

    def test_a_discovery_issue_is_reported_once(self):
        self.write("test_async.py", DISCOVERY_ISSUE)
        result = self.run_runner("tests/test_async.py")
        lines = [line for line in read_text(result.stdout).splitlines()
                 if "async" in line.lower() and line.startswith("- ")]
        self.assertTrue(lines,
                        "no discovery issue was reported:\n" + read_text(result.stdout))
        self.assertEqual(len(lines), 1,
                         "the same discovery issue was reported %d times:\n%s"
                         % (len(lines), "\n".join(lines)))


if __name__ == "__main__":
    unittest.main()
