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

    def test_a_person_row_needs_its_steps_written_down(self):
        body = BASE_ROW.replace('check = "auto"', 'check = "person"').replace(
            'since = "2026-12-19"', 'person = "docs/none.md"\nsince = "2026-12-19"')
        self.write(body)
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("no such person-check document", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_waiver_past_its_expiry_is_a_problem(self):
        body = BASE_ROW.replace('check = "auto"', 'check = "none"').replace(
            'since = "2026-12-19"',
            'waived = { reason = "مش وقته", by = "أشرف", expires = "2020-01-01" }\nsince = "2026-12-19"')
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

    def test_a_row_that_covers_ids_must_name_which_one_its_check_proves(self):
        body = BASE_ROW.replace('since = "2026-12-19"',
                                'covers = ["ui-control:start_btn"]\nsince = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("no member it actually proves", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_proven_member_must_be_one_the_row_actually_covers(self):
        body = BASE_ROW.replace('since = "2026-12-19"',
                                'covers = ["ui-control:start_btn"]\nproven = { "ui-control:other_btn" = "tests/test_mod.py::ModTests::test_work" }\nsince = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn", "ui-control:other_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("which the row does not cover", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_proven_runner_that_does_not_exist_is_a_problem(self):
        body = BASE_ROW.replace('since = "2026-12-19"',
                                'covers = ["ui-control:start_btn"]\nproven = { "ui-control:start_btn" = "tests/test_mod.py::ModTests::test_gone" }\nsince = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("does not define test_gone", json.dumps(report["problems"], ensure_ascii=False))

    def test_the_row_level_auto_field_is_gone(self):
        body = BASE_ROW.replace('check = "auto"', 'check = "auto"\nauto = "tests/test_mod.py::ModTests::test_work"')
        self.write(body)
        report = self.report()
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("auto is gone", json.dumps(report["problems"], ensure_ascii=False))

    def test_a_person_row_cannot_claim_an_automatically_proven_member(self):
        body = BASE_ROW.replace('check = "auto"', 'check = "person"').replace(
            'since = "2026-12-19"',
            'person = "docs/steps.md"\nproven = { "ui-control:start_btn" = "tests/test_mod.py::ModTests::test_work" }\nsince = "2026-12-19"')
        with open(os.path.join(self.root, "docs_steps.md"), "w") as handle:
            handle.write("x")
        body = body.replace('"docs/steps.md"', '"docs_steps.md"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("person-only row cannot claim", json.dumps(report["problems"], ensure_ascii=False))

    def test_the_measured_count_is_keys_not_rows(self):
        row = BASE_ROW.replace('since = "2026-12-19"',
            'covers = ["ui-control:start_btn", "ui-control:clear_btn"]\n'
            'proven = { "ui-control:start_btn" = "tests/test_mod.py::ModTests::test_work",'
            ' "ui-control:clear_btn" = "tests/test_mod.py::ModTests::test_work" }\n'
            'since = "2026-12-19"')
        self.write(row)
        report = self.report(ids=["ui-control:start_btn", "ui-control:clear_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_CLEAN)
        self.assertEqual(len(report["measured"]), 2, "one row with two checks must count two")

    def test_a_member_with_no_proven_key_and_no_person_steps_is_a_problem(self):
        """القدرة اللي صف بيغطيها ومحدش بيسأل عن نتيجتها: مفيش فحص خالص."""
        body = BASE_ROW.replace('since = "2026-12-19"',
                                'covers = ["ui-control:start_btn", "ui-control:clear_btn"]\n'
                                'proven = { "ui-control:start_btn" = "tests/test_mod.py::ModTests::test_work" }\n'
                                'since = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn", "ui-control:clear_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("no check at all for ui-control:clear_btn",
                      json.dumps(report["problems"], ensure_ascii=False))
        self.assertEqual(report["measured"], ["ui-control:start_btn"])

    def test_person_steps_that_name_their_ids_close_the_gap(self):
        """نفس الحالة، بس الصف بقى both والمستند بيسمّي اللي خطوات الشخص بتعدّي عليه."""
        with open(os.path.join(self.root, "docs_steps.md"), "w", encoding="utf-8") as handle:
            handle.write("# خطوات\n\n## queue\nids: ui-control:clear_btn\n\nافتح الطابور.\n")
        body = BASE_ROW.replace('check = "auto"', 'check = "both"').replace(
            'since = "2026-12-19"',
            'covers = ["ui-control:start_btn", "ui-control:clear_btn"]\n'
            'proven = { "ui-control:start_btn" = "tests/test_mod.py::ModTests::test_work" }\n'
            'person = "docs_steps.md#queue"\n'
            'since = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn", "ui-control:clear_btn"])
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["exit"], selfcheck.EXIT_CLEAN)
        self.assertEqual(report["measured"], ["ui-control:start_btn"])
        self.assertEqual(report["walked"], ["ui-control:clear_btn"])

    def test_person_steps_that_name_no_ids_are_a_problem(self):
        with open(os.path.join(self.root, "docs_steps.md"), "w", encoding="utf-8") as handle:
            handle.write("# خطوات\n\n## queue\n\nافتح الطابور.\n")
        body = BASE_ROW.replace('check = "auto"', 'check = "person"').replace(
            'since = "2026-12-19"',
            'covers = ["ui-control:start_btn"]\nperson = "docs_steps.md#queue"\nsince = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        self.assertIn("names no ids", json.dumps(report["problems"], ensure_ascii=False))

    def test_person_steps_that_walk_an_id_the_row_does_not_cover_are_a_problem(self):
        with open(os.path.join(self.root, "docs_steps.md"), "w", encoding="utf-8") as handle:
            handle.write("## queue\nids: ui-control:other_btn\n")
        body = BASE_ROW.replace('check = "auto"', 'check = "person"').replace(
            'since = "2026-12-19"',
            'covers = ["ui-control:start_btn"]\nperson = "docs_steps.md#queue"\nsince = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn", "ui-control:other_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        said = json.dumps(report["problems"], ensure_ascii=False)
        self.assertIn("which the row does not cover", said)

    def test_person_steps_that_walk_an_id_the_code_lacks_are_a_problem(self):
        with open(os.path.join(self.root, "docs_steps.md"), "w", encoding="utf-8") as handle:
            handle.write("## queue\nids: ui-control:gone_btn\n")
        body = BASE_ROW.replace('check = "auto"', 'check = "person"').replace(
            'since = "2026-12-19"',
            'covers = ["ui-control:gone_btn"]\nperson = "docs_steps.md#queue"\nsince = "2026-12-19"')
        self.write(body)
        report = self.report(ids=["ui-control:start_btn"])
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)
        said = json.dumps(report["problems"], ensure_ascii=False)
        self.assertIn("the code does not have", said)

    def test_the_manifest_in_this_tree_has_no_problems(self):
        report = selfcheck.run(root=ROOT, manifest=os.path.join(ROOT, "capabilities", "manifest.toml"))
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["rows"], 32)
        self.assertEqual(report["exit"], selfcheck.EXIT_CLEAN)
        self.assertEqual(report["gaps"], [])
        self.assertEqual(report["claimed"], report["surface"])
        # 196 مكتوب عليهم، وعدد اللي وراه فحص آلي أقل بكتير، والرقمين لازم يفضلوا مختلفين
        self.assertLess(len(report["measured"]), report["surface"])


if __name__ == "__main__":
    unittest.main()
