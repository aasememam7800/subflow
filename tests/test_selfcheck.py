# -*- coding: utf-8 -*-
"""بوابة المانيفست: كل قاعدة هنا لو اتشالت، بند بيعدّي من غير ما حد ياخد باله.

القواعد اللي بتتقيس: صف بلا نتيجة متوقعة، مسار كود مش موجود، اختبار مش موجود،
تنازل انتهت صلاحيته، صف بيغطي قدرة الكود مش عنده، معرّف مكرر، وقدرة في الكود
من غير صف (فراغ = 3، مش 1).
"""
import json
import os
import shutil
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import selfcheck  # noqa: E402

BASE_ROW = """
[[capability]]
id = "row.one"
title = "قدرة واحدة"
expected = "الشخص بيشوف حاجة، والملاحظة اللي بتقيسها اسمها كذا"
code = ["mod.py:work"]
check = "auto"
auto = "tests/test_mod.py::ModTests::test_work"
since = "2026-12-19"
"""


class SelfCheckTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, "tests"))
        with open(os.path.join(self.root, "mod.py"), "w", encoding="utf-8") as handle:
            handle.write(textwrap.dedent("""
                def work():
                    return 1

                class Thing(object):
                    def method(self):
                        return 2
            """))
        with open(os.path.join(self.root, "tests", "test_mod.py"), "w", encoding="utf-8") as handle:
            handle.write(textwrap.dedent("""
                class ModTests(object):
                    def test_work(self):
                        return True
            """))
        self.manifest = os.path.join(self.root, "manifest.toml")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, body):
        with open(self.manifest, "w", encoding="utf-8") as handle:
            handle.write(body)

    def report(self, ids=()):
        return selfcheck.run(root=self.root, manifest=self.manifest, ids=list(ids))

    def test_a_complete_row_and_no_gaps_is_clean(self):
        self.write(BASE_ROW)
        report = self.report()
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["exit"], selfcheck.EXIT_CLEAN)
        self.assertEqual(report["rows"], 1)

    def test_a_row_with_no_expected_outcome_is_a_problem(self):
        self.write(BASE_ROW.replace('expected = "الشخص بيشوف حاجة، والملاحظة اللي بتقيسها اسمها كذا"', 'expected = ""'))
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("no written expected outcome", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_code_path_that_does_not_resolve_is_a_problem(self):
        self.write(BASE_ROW.replace('code = ["mod.py:work"]', 'code = ["mod.py:missing"]'))
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("does not define", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_runner_target_that_does_not_exist_is_a_problem(self):
        self.write(BASE_ROW.replace("::test_work", "::test_gone"))
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("does not define test_gone", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_person_row_needs_its_steps_written_down(self):
        body = BASE_ROW.replace('check = "auto"', 'check = "person"').replace(
            'auto = "tests/test_mod.py::ModTests::test_work"', 'person = "docs/none.md"')
        self.write(body)
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("no such person-check document", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_waiver_past_its_expiry_is_a_problem(self):
        body = BASE_ROW.replace('check = "auto"', 'check = "none"').replace(
            'auto = "tests/test_mod.py::ModTests::test_work"',
            'waived = { reason = "مش وقته", by = "أشرف", expires = "2020-01-01" }')
        self.write(body)
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("waiver expired", json.dumps(report["problems"], ensure_ascii=False))

    def test_two_rows_with_the_same_id_is_a_problem(self):
        self.write(BASE_ROW + BASE_ROW)
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("share this id", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_capability_with_no_row_is_a_gap_and_exits_three(self):
        self.write(BASE_ROW)
        report = self.report(ids=["ui-control:start_btn", "engine:burn"])
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["exit"], selfcheck.EXIT_UNPROVEN)
        self.assertEqual(report["gaps"], ["engine:burn", "ui-control:start_btn"])

    def test_a_row_covering_a_capability_the_code_lacks_is_a_problem(self):
        self.write(BASE_ROW.replace('since = "2026-12-19"',
                                    'covers = ["ui-control:gone"]\nsince = "2026-12-19"'))
        report = self.report(ids=["ui-control:start_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("the code does not have", json.dumps(report["problems"], ensure_ascii=False))

    def test_the_manifest_in_this_tree_has_no_problems(self):
        report = selfcheck.run(root=ROOT, manifest=os.path.join(ROOT, "capabilities", "manifest.toml"))
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["rows"], 6)
        # السطح الحقيقي لسه من غير صفوف، فالخروج 3 مش 0 ومش 1
        self.assertEqual(report["exit"], selfcheck.EXIT_UNPROVEN)
        self.assertGreater(len(report["gaps"]), 0)


if __name__ == "__main__":
    unittest.main()
