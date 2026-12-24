# -*- coding: utf-8 -*-
"""قايمة «مش مقاس» في جدول التوقيتات لازم تطابق الشجرة.

الجدول كان بيحمل قايمة كتبها حد بإيد مرة، والمخطِّط ما كانش بيقراها أصلًا:
ملف جديد بيدخل بوزن افتراضي ومحدش بيعرف، وملف اتقاس بيفضل في القايمة. الفحص
ده بيخلي القايمة تطابق الشجرة، والاختبارات هنا بتكسرها في الاتجاهين.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def load_planner():
    path = os.path.join(ROOT, "tools", "shard_plan.py")
    spec = importlib.util.spec_from_file_location("shard_plan", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UnmeasuredListTest(unittest.TestCase):
    def setUp(self):
        self.planner = load_planner()

    def problems(self, unmeasured, declared, table):
        return self.planner.unmeasured_problems(unmeasured, declared, table)

    def test_a_matching_list_has_no_problems(self):
        self.assertEqual(self.problems(["tests/test_a.py"], ["tests/test_a.py"], {}), [])

    def test_a_weightless_file_the_list_forgets_is_a_problem(self):
        problems = self.problems(["tests/test_a.py", "tests/test_b.py"],
                                 ["tests/test_a.py"], {})
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("tests/test_b.py", problems[0])

    def test_a_listed_file_that_now_has_a_weight_is_a_problem(self):
        problems = self.problems(["tests/test_a.py"], ["tests/test_a.py", "tests/test_b.py"],
                                 {"tests/test_b.py": 12.0})
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("tests/test_b.py", problems[0])
        self.assertIn("weight", problems[0])

    def test_a_listed_file_that_no_longer_exists_is_a_problem(self):
        problems = self.problems([], ["tests/test_gone.py"], {})
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("discovers", problems[0])

    def test_a_table_with_no_list_at_all_is_a_problem(self):
        problems = self.problems(["tests/test_a.py"], None, {})
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("_unmeasured", problems[0])


class RegisterATestWeight(unittest.TestCase):
    """الأمر اللي بيسجّل وزن ملف جديد، والباب اللي الشخص بيدخل منه.

    A new test file with no weight fails `tools/shard_plan.py --check`, and the
    only way out used to be hand-editing `tools/test_timings.json`. This is the
    command that replaces that, so the test runs the command the way a person
    does - a table on disk, `python tools/test_timings.py --add <file>` - and
    then asks the planner's own check whether the table it produced is accepted.
    """

    def setUp(self):
        self.planner = load_planner()
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)
        self.table = os.path.join(self.directory, "test_timings.json")
        shutil.copyfile(os.path.join(ROOT, "tools", "test_timings.json"), self.table)

    def read(self):
        with open(self.table, encoding="utf-8") as handle:
            return json.load(handle)

    def write(self, data):
        with open(self.table, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=1)

    def run_tool(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "test_timings.py")]
            + list(args), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=120)

    def check_accepts(self, data):
        """The planner's own answer for this table, not a second opinion."""
        files = self.planner.discovered()   # the tree, as `--check` sees it
        _weights, unmeasured = self.planner.weights(
            files, data["files"], float(data.get("_default_seconds", 5.0)))
        return self.planner.unmeasured_problems(
            unmeasured, data.get("_unmeasured"), data["files"])

    def test_a_new_file_is_registered_and_the_planner_accepts_the_table(self):
        data = self.read()
        name = sorted(data["files"])[0]
        del data["files"][name]          # the state a new test file arrives in
        self.write(data)
        problems = self.check_accepts(self.read())
        self.assertTrue(problems,
                        "the fixture is not the failure the command exists for")
        self.assertIn("python tools/test_timings.py --add %s" % name,
                      " ".join(problems),
                      "the refusal does not say which command registers a weight, "
                      "so the way out is hand-editing the JSON")

        result = self.run_tool("--add", name, "--table", self.table)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("registered %s" % name, result.stdout)
        self.assertIn("declared default", result.stdout,
                      "the message does not say the weight is a default: "
                      + result.stdout)
        self.assertEqual([], self.check_accepts(self.read()),
                         "the planner still refuses the table the command wrote")

    def test_an_existing_weight_is_not_replaced_without_force(self):
        name = sorted(self.read()["files"])[0]
        result = self.run_tool("--add", name, "--table", self.table)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("already has a weight", result.stderr)

        forced = self.run_tool("--add", name, "--seconds", "12.5",
                               "--table", self.table, "--force")
        self.assertEqual(0, forced.returncode, forced.stdout + forced.stderr)
        self.assertEqual(12.5, self.read()["files"][name])

    def test_a_file_the_runner_does_not_discover_is_refused(self):
        result = self.run_tool("--add", "tools/shard_plan.py", "--table", self.table)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("not a tests/**/*.py file", result.stderr)


if __name__ == "__main__":
    unittest.main()
