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
        with open(os.path.join(self.root, "walks.md"), "w", encoding="utf-8") as handle:
            handle.write("# walks\n\n## one\nخطوة. **نجاح:** الحاجة بتحصل. **فشل:** مابتحصلش.\n"
                         "\n## two\nخطوة. **نجاح:** بتحصل. **فشل:** مابتحصلش.\n"
                         "\n## opens\nخطوة. **نجاح:** بتحصل. **فشل:** مابتحصلش.\n"
                         "\n## export\nخطوة. **نجاح:** بتحصل. **فشل:** مابتحصلش.\n")
        self.manifest = os.path.join(self.root, "manifest.toml")
        self.saved_floor = selfcheck.MIN_MEASURED
        selfcheck.MIN_MEASURED = 0      # الأرضية بتتقاس في اختبارها هي

    def tearDown(self):
        selfcheck.MIN_MEASURED = self.saved_floor
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, body):
        """بيكمل الصف لحد ما يبقى صف كامل، إلا لو الاختبار بيقصد ينقصه حاجة."""
        if 'check = "person"' in body:
            if "person = " not in body:
                body = body.replace('check = "person"',
                                    'check = "person"\nperson = "walks.md#one"')
        elif ("proven = " not in body and "covers = " not in body
              and "check = \"auto\"" in body):
            body = body.replace('check = "auto"',
                                'check = "auto"\n'
                                'proven = { "ui-control:one" = "tests/test_mod.py::ModTests::test_work" }\n'
                                'covers = ["ui-control:one"]')
        with open(self.manifest, "w", encoding="utf-8") as handle:
            handle.write(body)

    def report(self, ids=()):
        # المعرّف اللي الصف بيغطيه جزء من السطح في كل اختبار، وإلا الصف يبقى «قديم»
        return selfcheck.run(root=self.root, manifest=self.manifest,
                             ids=sorted(set(list(ids) + ["ui-control:one"])))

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

    def test_two_ids_on_one_runner_is_a_failure(self):
        row = BASE_ROW.replace('since = "2026-12-19"',
            'covers = ["ui-control:start_btn", "ui-control:clear_btn"]\n'
            'proven = { "ui-control:start_btn" = "tests/test_mod.py::ModTests::test_work",'
            ' "ui-control:clear_btn" = "tests/test_mod.py::ModTests::test_work" }\n'
            'since = "2026-12-19"')
        self.write(row)
        report = self.report(ids=["ui-control:start_btn", "ui-control:clear_btn"])
        # العدد بيعدّ الاستشهادات، وده مسموح بس لو كل معرّف وراه فحص مختلف.
        # نفس الفحص لاتنين معناه إن واحد منهم مش متقاس
        problems = [item["problem"] for item in report["problems"]]
        self.assertTrue(any("one runner cited for 2 capabilities" in item for item in problems), problems)
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)

    def test_a_passing_check_reports_pass_with_its_citation(self):
        open(os.path.join(self.root, "ok.py"), "w").write("print('done')\n")
        body = BASE_ROW.replace('covers = []', 'covers = []')
        body = BASE_ROW.replace('since = "2026-12-19"',
            'covers = ["ui-control:start_btn"]\nproven = { "ui-control:start_btn" = "script:ok.py::done" }\nsince = "2026-12-19"')
        self.write(body)
        report = selfcheck.run_rows(selfcheck.load(self.manifest), self.root)
        case = [item for item in report["cases"] if item["capability"] == "ui-control:start_btn"][0]
        self.assertEqual(case["verdict"], "pass")
        for field in ("where", "on", "expected", "observed", "verdict", "when"):
            self.assertIn(field, case)
        self.assertEqual(report["exit"], selfcheck.EXIT_CLEAN)

    def test_a_failing_check_reports_fail_not_unknown(self):
        open(os.path.join(self.root, "bad.py"), "w").write("raise SystemExit(1)\n")
        body = BASE_ROW.replace('since = "2026-12-19"',
            'covers = ["ui-control:start_btn"]\nproven = { "ui-control:start_btn" = "script:bad.py::done" }\nsince = "2026-12-19"')
        self.write(body)
        report = selfcheck.run_rows(selfcheck.load(self.manifest), self.root)
        self.assertEqual(report["counts"].get("fail"), 1)
        self.assertEqual(report["exit"], selfcheck.EXIT_PROBLEM)

    def test_a_check_that_never_names_its_test_is_unknown_not_pass(self):
        # ملف اختبار حقيقي فيه الاختبار، والـrunner بيخرج صفر من غير ما يطبع اسمه:
        # اشتغل، بس مش اتقاس — وده unknown مش pass
        os.makedirs(os.path.join(self.root, "tools"), exist_ok=True)
        with open(os.path.join(self.root, "tools", "run_tests.py"), "w", encoding="utf-8") as handle:
            handle.write("print('files discovered=1 executed=1')\n")
        with open(os.path.join(self.root, "tests", "test_quiet.py"), "w", encoding="utf-8") as handle:
            handle.write("class Quiet(object):\n    def test_hidden(self):\n        return True\n")
        body = BASE_ROW.replace('since = "2026-12-19"',
            'covers = ["ui-control:start_btn"]\nproven = { "ui-control:start_btn" = "tests/test_quiet.py::Quiet::test_hidden" }\nsince = "2026-12-19"')
        self.write(body)
        report = selfcheck.run_rows(selfcheck.load(self.manifest), self.root)
        self.assertEqual(report["counts"].get("unknown"), 1, report["cases"])
        self.assertEqual(report["exit"], selfcheck.EXIT_UNPROVEN)

    def test_a_person_row_is_unknown_never_pass(self):
        self.write(BASE_ROW.replace('check = "auto"', 'check = "person"').replace(
            'since = "2026-12-19"', 'person = "docs_steps.md"\nsince = "2026-12-19"'))
        open(os.path.join(self.root, "docs_steps.md"), "w").write("steps")
        report = selfcheck.run_rows(selfcheck.load(self.manifest), self.root)
        self.assertEqual(report["cases"][0]["verdict"], "unknown")
        self.assertIn("person-only", report["cases"][0]["observed"])
        self.assertEqual(report["exit"], selfcheck.EXIT_UNPROVEN)


    def test_run_fails_when_the_static_report_has_gaps(self):
        """--run من غير التقرير الساكن كان بيطلع أخضر و198 قدرة من غير سطر."""
        self.write(BASE_ROW.replace('check = "auto"',
                                    'check = "auto"\nproven = { "ui-control:one" = "tests/test_mod.py::ModTests::test_work" }\ncovers = ["ui-control:one"]'))
        static = selfcheck.run(root=self.root, manifest=self.manifest, ids=["ui-control:one", "ui-control:two"])
        self.assertEqual(static["exit"], selfcheck.EXIT_UNPROVEN, "the static report did not see the gap")
        verdicts = selfcheck.run_rows(selfcheck.load(self.manifest), self.root,
                                      ids=["ui-control:one", "ui-control:two"], static=static,
                                      only="ui-control:two")   # مفيش حاجة بتتشاف: التقرير الساكن لوحده
        self.assertEqual(verdicts["exit"], selfcheck.EXIT_UNPROVEN,
                         "the run mode ignored the gap in the static report")

    def test_a_row_claiming_an_automatic_check_with_nothing_it_proves_fails(self):
        """خمسة صفوف كانت كده بالظبط، وهي الأولى في المانيفست."""
        self.write(BASE_ROW.replace('check = "auto"', 'check = "auto"\ncovers = []'))
        report = selfcheck.run(root=self.root, manifest=self.manifest, ids=["mod.py:work"])
        problems = [item["problem"] for item in report["problems"]]
        self.assertIn("an automatic check with no member it actually proves", problems)

    def test_a_person_anchor_that_does_not_exist_fails(self):
        doc = os.path.join(self.root, "walks.md")
        with open(doc, "w", encoding="utf-8") as handle:
            handle.write("# walks\n\n## opens\nخطوات\n")
        self.write(BASE_ROW.replace('check = "auto"',
                                    'check = "person"\nperson = "walks.md#export"'))
        report = selfcheck.run(root=self.root, manifest=self.manifest, ids=["mod.py:work"])
        problems = [item["problem"] for item in report["problems"]]
        self.assertIn("no usable section #export in walks.md", problems)
        self.write(BASE_ROW.replace('check = "auto"',
                                    'check = "person"\nperson = "walks.md#opens"'))
        report = selfcheck.run(root=self.root, manifest=self.manifest, ids=["mod.py:work"])
        self.assertEqual([item for item in report["problems"] if "no section" in item["problem"]], [])

    def test_two_capabilities_on_one_runner_fail(self):
        self.write(BASE_ROW.replace('check = "auto"',
                                    'check = "both"\nproven = { "ui-control:one" = "tests/test_mod.py::ModTests::test_work", "ui-control:two" = "tests/test_mod.py::ModTests::test_work" }\ncovers = ["ui-control:one", "ui-control:two"]'))
        report = selfcheck.run(root=self.root, manifest=self.manifest,
                               ids=["ui-control:one", "ui-control:two"])
        problems = [item["problem"] for item in report["problems"]]
        self.assertTrue(any("one runner cited for 2 capabilities" in item for item in problems),
                        problems)

    def test_measured_below_the_floor_fails(self):
        self.write(BASE_ROW)
        saved = selfcheck.MIN_MEASURED
        selfcheck.MIN_MEASURED = 1
        try:
            report = selfcheck.run(root=self.root, manifest=self.manifest, ids=["mod.py:work"])
        finally:
            selfcheck.MIN_MEASURED = saved
        problems = [item["problem"] for item in report["problems"]]
        self.assertTrue(any("below the floor" in item for item in problems), problems)

    def test_a_skipped_runner_is_not_a_pass(self):
        script = os.path.join(self.root, "skip.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write("print('TOTAL pass=0 fail=0 error=0 skip=1')\nprint('skipped: no media')\n")
        verdict, observed = selfcheck.run_target(self.root, "script:skip.py::skipped")
        self.assertEqual(verdict, "skipped", observed)

    def test_the_manifest_in_this_tree_has_no_problems(self):
        report = selfcheck.run(root=ROOT, manifest=os.path.join(ROOT, "capabilities", "manifest.toml"))
        self.assertEqual(report["problems"], [])
        # 33 = 26 صف عائلة + 6 صفوف يدوية + update.notice، والرقم مقصود:
        # زرار التحديث كان في family.queue وهو في updater، فله صفّه.
        self.assertEqual(report["rows"], 33)
        self.assertEqual(report["exit"], selfcheck.EXIT_CLEAN)
        self.assertEqual(report["gaps"], [])
        self.assertEqual(report["claimed"], report["surface"])
        # 196 مكتوب عليهم، وعدد اللي وراه فحص آلي أقل بكتير، والرقمين لازم يفضلوا مختلفين
        self.assertLess(len(report["measured"]), report["surface"])


if __name__ == "__main__":
    unittest.main()
