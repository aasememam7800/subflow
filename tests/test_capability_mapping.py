# -*- coding: utf-8 -*-
"""الجدول اللي بوابة التكافؤ بتقراه: الأعمدة، والقرارات، والإثبات إنها بتفشل.

القاعدة اللي البوابة موجودة عشانها: كل قدرة جاية من main لازم يكون لها صف.
صف gap قرار مكتوب ومش فشل. صف reached لازم يسمّي تحكّم موجود في الشل واختبار
موجود بيذكر التحكم ده - وإلا التغطية بتبقى مكتوبة من اختبار اتشال أو اتغيّر اسمه.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import capability_parity as parity  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(textwrap.dedent(text))
    return path


class MappingTable(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.table = os.path.join(self.root, "docs", "parity-mapping.md")
        write(os.path.join(self.root, "subflow_qt", "lines.py"),
              "class LinesPanel:\n    save_btn = 1\n")
        write(os.path.join(self.root, "tests", "test_lines.py"),
              "def test_saving_writes_the_lines():\n    assert panel.save_btn\n")

    def parse(self, rows):
        body = "\n".join(rows)
        write(self.table, """\
            # mapping

            ## The mapping the gate reads

            | capability | status | where it lives | test |
            |---|---|---|---|
            %s

            ## Something else
            | `ui-control:ignored` | gap | - | - |
            """ % body)
        return parity.parse_mapping(self.table)

    def lost(self, *ids):
        return [{"id": cap} for cap in ids]

    def test_a_capability_with_no_row_fails_and_is_named(self):
        rows, problems = self.parse(["| `ui-control:save_btn` | gap | - | no built screen carries this control yet |"])
        self.assertEqual(problems, [])
        problems = parity.check_mapping(rows, self.lost("ui-control:save_btn",
                                                        "ui-control:slider"), self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ui-control:slider", problems[0])
        self.assertIn("no row", problems[0])

    def test_a_row_whose_test_does_not_exist_fails(self):
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn "
                              "| tests/test_lines.py::test_that_was_deleted |"])
        # The row's own claim is validate_rows' job since the split: check_mapping
        # now answers only "is there a row at all". The assertion stays the same.
        problems = parity.validate_rows(rows, self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("test_that_was_deleted", problems[0])
        self.assertIn("not defined", problems[0])

    def test_a_row_whose_test_does_not_mention_the_control_fails(self):
        write(os.path.join(self.root, "tests", "test_other.py"),
              "def test_something_else():\n    assert 1\n")
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn "
                              "| tests/test_other.py::test_something_else |"])
        problems = parity.validate_rows(rows, self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("does not mention save_btn", problems[0])

    def test_a_row_naming_a_control_the_shell_does_not_have_fails(self):
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:gone_btn "
                              "| tests/test_lines.py::test_saving_writes_the_lines |"])
        problems = parity.validate_rows(rows, self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("does not appear", problems[0])

    def test_check_mapping_keeps_only_the_no_row_question(self):
        # The split, pinned so it cannot drift back: check_mapping answers
        # "is there a row at all" and nothing else, and validate_rows owns the
        # row's own claim. The tool calls both, which is what keeps the row
        # validation on a path that runs on a real tree.
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:gone_btn "
                              "| tests/test_lines.py::test_saving_writes_the_lines |"])
        lost = self.lost("ui-control:save_btn")
        self.assertEqual(parity.check_mapping(rows, lost, self.root), [])
        self.assertEqual(len(parity.validate_rows(rows, self.root)), 1)

    def test_a_gap_row_is_a_decision_not_a_failure(self):
        rows, problems = self.parse(["| `ui-control:slider` | gap | - | removed by "
                                     "decision: no built screen has a slider |"])
        self.assertEqual(problems, [])
        self.assertEqual(parity.check_mapping(rows, self.lost("ui-control:slider"), self.root), [])

    def test_a_gap_row_with_no_reason_is_not_a_decision(self):
        # الفقدان المسجّل قرار، والفقدان اللي محدش كتبه هو اللي بيفشل. صف gap
        # من غير سبب بيخلّي الكلمة نفسها بلا معنى، فأي شرطة أو placeholder بيفشل.
        for cell in ("-", "", "?", "TODO", "tbd", "none"):
            rows, problems = self.parse(["| `ui-control:slider` | gap | - | %s |" % cell])
            self.assertEqual(len(problems), 1, (cell, problems))
            self.assertIn("ui-control:slider", problems[0])
            self.assertIn("no reason", problems[0])

    def test_every_gap_row_in_the_real_table_carries_its_reason(self):
        rows, problems = parity.parse_mapping(os.path.join(ROOT, "docs/parity-mapping.md"))
        self.assertEqual(problems, [])
        gaps = [cap for cap, row in rows.items() if row["status"] == "gap"]
        self.assertTrue(gaps, "the table has no gap rows, so this test proves nothing")
        for cap in gaps:
            self.assertFalse(parity._blank_reason(rows[cap]["test"]),
                             "gap row %s carries no reason" % cap)

    def test_a_reached_row_that_checks_out_passes(self):
        rows, problems = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn "
                                     "| tests/test_lines.py::test_saving_writes_the_lines |"])
        self.assertEqual(problems, [])
        self.assertEqual(parity.check_mapping(rows, self.lost("ui-control:save_btn"), self.root), [])

    def test_a_row_for_a_capability_main_never_had_is_stale_not_a_failure(self):
        # Changed on purpose: this used to assert a failure. A row that names a
        # capability the current main never had describes a surface main no
        # longer has, which is the table being written against an older main, not
        # a defect in the branch under test. It is reported by
        # stale_mapping_rows and named in the log, and it does not fail.
        rows, _ = self.parse(["| `ui-control:invented` | gap | - | - |"])
        self.assertEqual(parity.check_mapping(rows, [], self.root), [])
        self.assertEqual(parity.stale_mapping_rows(rows, ["ui-control:save_btn"]),
                         ["ui-control:invented"])

    def test_a_missing_row_still_fails_when_the_table_also_has_stale_rows(self):
        # The teeth: a capability main has, the branch drops, and no row covers
        # is still a failure, even when the table is full of stale rows.
        rows, _ = self.parse(["| `ui-control:invented` | gap | - | - |"])
        problems = parity.check_mapping(rows, self.lost("ui-control:slider"), self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ui-control:slider", problems[0])
        self.assertIn("no row", problems[0])
        self.assertEqual(parity.stale_mapping_rows(rows, ["ui-control:slider"]),
                         ["ui-control:invented"])

    def test_a_live_row_is_not_stale(self):
        rows, _ = self.parse(["| `ui-control:save_btn` | gap | - | - |"])
        self.assertEqual(parity.stale_mapping_rows(rows, ["ui-control:save_btn"]), [])

    def test_a_status_the_gate_does_not_understand_fails(self):
        rows, problems = self.parse(["| `ui-control:save_btn` | maybe | - | - |"])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("use reached or gap", problems[0])

    def test_the_rows_outside_the_gate_section_are_ignored(self):
        rows, problems = self.parse(["| `ui-control:save_btn` | gap | - | no built screen carries this control yet |"])
        self.assertEqual(problems, [])
        self.assertNotIn("ui-control:ignored", rows)


class TheRealGate(unittest.TestCase):
    """The gate itself, on the real tree, with a table that is missing a row."""

    def test_the_real_tree_has_a_mapping_table(self):
        # The gate treats a repository with no table as one that does not use
        # one, so the table's own presence needs a check that lives in the tree:
        # deleting the file to hide its rows turns this red.
        self.assertTrue(os.path.exists(os.path.join(ROOT, "docs", "parity-mapping.md")),
                        "the parity mapping table is gone from the tree")

    def test_the_gate_names_a_capability_the_branch_lost_with_no_row(self):
        """البوّابة بتسمّي القدرة اللي main كان بيوصّلها والفرع ضيّعها وبلا صف.

        القاعدة اللي البوّابة بتنفّذها: القدرة اللي main كان بيوصّلها والفرع
        ضيّعها لازم يكون لها صف في جدول التخطيط يقول «وصلناها» أو «فجوة»؛ ولو
        مفيش صف خالص، البوّابة بتفشل وتسمّيها. الصفوف بتتقري من الـmain نفسه،
        فمفيش حاجة هنا بتعتمد على وجود origin/main ولا على شكل الجدول.

        (النسخة القديمة كانت بتشيل صف من الجدول وتستنى البوّابة تسمّيه. دي
        قاعدة اتقفلت: الجدول بقى بيتقري من الـmain، والقدرة اللي مش ضايعة مش
        مسؤولة عن صف. الاختبار ده بقى بيشيل قدرة، وهي الحالة اللي البوّابة
        بتشتغل عليها فعلًا.)
        """
        folder = tempfile.mkdtemp()
        copy = os.path.join(folder, "tree")
        os.makedirs(copy)
        shutil.copytree(os.path.join(ROOT, "subflow_qt"), os.path.join(copy, "subflow_qt"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        for single in ("engine.py", "subflow_qt_main.py"):
            shutil.copy2(os.path.join(ROOT, single), os.path.join(copy, single))
        # statusstrip.py فيه زر واحد (fix_btn) مالوش صف في الجدول: شيله بيخلي
        # البوّابة تسمّي قدرة ضايعة بلا صف، وهي الحالة اللي الاختبار بيقيسها.
        os.remove(os.path.join(copy, "subflow_qt", "statusstrip.py"))
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "capability_parity.py"),
             "--repo", ROOT, "--main-ref", "HEAD", "--target", copy],
            capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("ui-control:fix_btn", result.stdout)
        self.assertIn("has no row in the mapping table", result.stdout)


class TheGateOnAChangedSurface(unittest.TestCase):
    """The gate on a main whose surface moved: stale decisions do not block."""

    def test_a_stale_allowlist_entry_does_not_fail_the_run(self):
        # The allowlist is keyed to the surface it was written against, the same
        # way the mapping table is. After a surface change its entries name
        # capabilities the new main never had. That is reported, and it does not
        # fail the branch under test. The target here is the tree minus one UI
        # module, so the comparison really runs rather than short-circuiting on
        # identical inputs.
        folder = tempfile.mkdtemp()
        copy = os.path.join(folder, "tree")
        os.makedirs(copy)
        shutil.copytree(os.path.join(ROOT, "subflow_qt"), os.path.join(copy, "subflow_qt"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        for single in ("engine.py", "subflow_qt_main.py"):
            shutil.copy2(os.path.join(ROOT, single), os.path.join(copy, single))
        os.remove(os.path.join(copy, "subflow_qt", "pages_tools.py"))
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "capability_parity.py"),
             "--repo", ROOT, "--main-ref", "HEAD", "--target", copy],
            capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("stale, not a failure", result.stdout)


class TheGateOutput(unittest.TestCase):
    """The gate must print its report even where the console cannot encode it."""

    def test_a_label_the_console_cannot_encode_does_not_kill_the_report(self):
        # The report quotes labels from the UI source, and one of them is an
        # arrow that cp1252 cannot encode. Printing raised, so the process exited
        # 1 with no output at all: from the outside a check that died looked
        # exactly like a check that failed for a reason, and a test asserting on
        # the message saw only ''. The gate now writes utf-8, which never raises.
        original = sys.stdout
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
        sys.stdout = stream
        try:
            parity.use_utf8_output()
            print("label(s): \u21c4")
            stream.flush()
            written = raw.getvalue()
        finally:
            sys.stdout = original
            stream.detach()
        self.assertIn("label(s):", written.decode("utf-8"),
                      "the report did not survive a console that cannot encode "
                      "its labels")


if __name__ == "__main__":
    unittest.main()
