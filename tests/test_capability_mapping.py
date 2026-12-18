# -*- coding: utf-8 -*-
"""الجدول اللي بوابة التكافؤ بتقراه: الأعمدة، والقرارات، والإثبات إنها بتفشل.

القاعدة اللي البوابة موجودة عشانها: كل قدرة جاية من main لازم يكون لها صف.
صف gap قرار مكتوب ومش فشل. صف reached لازم يسمّي تحكّم موجود في الشل واختبار
موجود بيذكر التحكم ده - وإلا التغطية بتبقى مكتوبة من اختبار اتشال أو اتغيّر اسمه.
"""
import io
import os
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
        rows, problems = self.parse(["| `ui-control:save_btn` | gap | - | - |"])
        self.assertEqual(problems, [])
        problems = parity.check_mapping(rows, self.lost("ui-control:save_btn",
                                                        "ui-control:slider"), self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ui-control:slider", problems[0])
        self.assertIn("no row", problems[0])

    def test_a_row_whose_test_does_not_exist_fails(self):
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn "
                              "| tests/test_lines.py::test_that_was_deleted |"])
        problems = parity.check_mapping(rows, self.lost("ui-control:save_btn"), self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("test_that_was_deleted", problems[0])
        self.assertIn("not defined", problems[0])

    def test_a_row_whose_test_does_not_mention_the_control_fails(self):
        write(os.path.join(self.root, "tests", "test_other.py"),
              "def test_something_else():\n    assert 1\n")
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn "
                              "| tests/test_other.py::test_something_else |"])
        problems = parity.check_mapping(rows, self.lost("ui-control:save_btn"), self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("does not mention save_btn", problems[0])

    def test_a_row_naming_a_control_the_shell_does_not_have_fails(self):
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:gone_btn "
                              "| tests/test_lines.py::test_saving_writes_the_lines |"])
        problems = parity.check_mapping(rows, self.lost("ui-control:save_btn"), self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("does not appear", problems[0])

    def test_a_gap_row_is_a_decision_not_a_failure(self):
        rows, problems = self.parse(["| `ui-control:slider` | gap | - | - |"])
        self.assertEqual(problems, [])
        self.assertEqual(parity.check_mapping(rows, self.lost("ui-control:slider"), self.root), [])

    def test_a_reached_row_that_checks_out_passes(self):
        rows, problems = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn "
                                     "| tests/test_lines.py::test_saving_writes_the_lines |"])
        self.assertEqual(problems, [])
        self.assertEqual(parity.check_mapping(rows, self.lost("ui-control:save_btn"), self.root), [])

    def test_a_row_for_a_capability_main_never_had_fails(self):
        rows, _ = self.parse(["| `ui-control:invented` | gap | - | - |"])
        problems = parity.check_mapping(rows, [], self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ui-control:invented", problems[0])

    def test_a_status_the_gate_does_not_understand_fails(self):
        rows, problems = self.parse(["| `ui-control:save_btn` | maybe | - | - |"])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("use reached or gap", problems[0])

    def test_the_rows_outside_the_gate_section_are_ignored(self):
        rows, problems = self.parse(["| `ui-control:save_btn` | gap | - | - |"])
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

    def test_the_gate_fails_and_names_the_capability_with_no_row(self):
        source = os.path.join(ROOT, "docs", "parity-mapping.md")
        with open(source, encoding="utf-8") as handle:
            body = handle.read()
        lines = [line for line in body.splitlines()
                 if not line.startswith("| `ui-control:slider` |")]
        self.assertNotEqual(len(lines), len(body.splitlines()),
                            "the table no longer has the row this test removes")
        probe = subprocess.run(["git", "rev-parse", "--verify", "origin/main"],
                               cwd=ROOT, capture_output=True, text=True)
        if probe.returncode != 0:
            # CI checks out the pull request's merge ref shallowly and has no
            # origin/main. The rule itself is covered by the unit tests above;
            # this one runs wherever a main ref exists.
            self.skipTest("no origin/main in this checkout (CI checks out the "
                          "merge ref only); the unit tests cover the missing-row rule")
        head = subprocess.run(["git", "rev-parse", "HEAD"],
                              cwd=ROOT, capture_output=True, text=True).stdout.strip()
        if head and probe.stdout.strip() == head:
            # On a push to main the gate compares this commit with itself. There
            # is no older surface there, so nothing can be lost and no row can be
            # missing from a surface that does not exist: the gate says so and
            # passes. This test's setup - remove a row, expect the gate to name
            # it - only means something against a main that is a different
            # surface. The missing-row rule itself is covered by the unit tests
            # above, which build a synthetic surface and need no ref.
            self.skipTest("origin/main is the commit under test (%s): the gate "
                          "compares a tree with itself, so no capability is lost "
                          "and no row can be missing; the unit tests cover the "
                          "missing-row rule" % head[:12])
        folder = tempfile.mkdtemp()
        broken = os.path.join(folder, "parity-mapping.md")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "capability_parity.py"),
             "--repo", ROOT, "--mapping", broken],
            capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("ui-control:slider", result.stdout)
        self.assertIn("no row", result.stdout)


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
