# -*- coding: utf-8 -*-
"""قايمة «مش مقاس» في جدول التوقيتات لازم تطابق الشجرة.

الجدول كان بيحمل قايمة كتبها حد بإيد مرة، والمخطِّط ما كانش بيقراها أصلًا:
ملف جديد بيدخل بوزن افتراضي ومحدش بيعرف، وملف اتقاس بيفضل في القايمة. الفحص
ده بيخلي القايمة تطابق الشجرة، والاختبارات هنا بتكسرها في الاتجاهين.
"""
import importlib.util
import os
import sys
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


class ZeroCostIsNotAFreeFile(unittest.TestCase):
    """ملف مسجّل بصفر ثانية: مش بلاش، هو ملف مش معروف الوزن.

    `docs/test-harness-notes.md` says a 0.0 s measurement "cannot be told apart
    from a file that ran nothing, so it is weighted at `_default_seconds` like an
    unmeasured one". The planner did not do that: it took the 0.0 at face value,
    so the file landed in a shard as if it cost nothing - the same shape as the
    table that priced a 22-minute file at 3.56 s and hung a shard for 34 minutes.

    Door: `tools/shard_plan.py`'s own functions, with the table as the shards
    read it from `tools/test_timings.json`.
    """

    def setUp(self):
        self.planner = load_planner()

    def path(self, name="tests/test_a.py"):
        return self.planner.TESTS_DIR / os.path.basename(name)

    def test_a_file_committed_at_zero_is_priced_at_the_default(self):
        weights, unmeasured = self.planner.weights(
            [self.path()], {"tests/test_a.py": 0.0}, 7.0)
        self.assertEqual([7.0], [weight for _path, weight in weights],
                         "a file committed at 0 s was planned as free")
        self.assertEqual(["tests/test_a.py"], unmeasured)

    def test_a_zero_cost_the_declared_list_forgets_is_a_problem(self):
        problems = self.planner.unmeasured_problems(
            ["tests/test_a.py"], [], {"tests/test_a.py": 0.0})
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("tests/test_a.py", problems[0])

    def test_a_zero_cost_listed_as_unmeasured_is_consistent(self):
        # صفر مش وزن: الملف اللي مسجّل بصفر ومذكور في القايمة ما يتقالش عليه
        # «الجدول بيديه وزن»، ولا يتطلب إنه يتشال من القايمة.
        problems = self.planner.unmeasured_problems(
            ["tests/test_a.py"], ["tests/test_a.py"], {"tests/test_a.py": 0.0})
        self.assertEqual(problems, [], problems)

    def test_a_listed_file_with_a_zero_cost_is_not_called_weighted(self):
        # صفر مش وزن: القايمة بتقول إن الملف مش مقاس، والجدول مسجّل له 0.0 -
        # الاتنين متسقين. الناقص إن الملف مش في الشجرة أصلًا، فالتقرير لازم
        # يقول كده، بدل ما يدّعي إن الجدول بيديه وزن.
        problems = self.planner.unmeasured_problems(
            [], ["tests/test_gone.py"], {"tests/test_gone.py": 0.0})
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("discovers", problems[0])
        self.assertNotIn("gives it a weight", problems[0],
                         "a zero in the table was reported as a weight: " + problems[0])

    def test_a_plan_gives_a_zero_priced_file_the_default_weight(self):
        shards, load, unmeasured = self.planner.plan(
            [self.path()], {"tests/test_a.py": 0.0}, 9.0, 1)
        self.assertEqual([9.0], load, "a zero-priced file made its shard look free")
        self.assertEqual(1, len(shards[0]))
        self.assertEqual(["tests/test_a.py"], unmeasured)


if __name__ == "__main__":
    unittest.main()
