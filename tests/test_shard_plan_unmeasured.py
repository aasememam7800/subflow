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


if __name__ == "__main__":
    unittest.main()
