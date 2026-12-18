# -*- coding: utf-8 -*-
"""الجدول اللي بوابة التكافؤ بتقراه: الأعمدة، والقرارات، والإثبات إنها بتفشل.

القاعدة اللي البوابة موجودة عشانها: كل قدرة جاية من main لازم يكون لها صف.
صف gap قرار مكتوب ومش فشل. صف reached لازم يسمّي تحكّم موجود في الشل واختبار
موجود بيذكر التحكم ده - وإلا التغطية بتبقى مكتوبة من اختبار اتشال أو اتغيّر اسمه.
"""
import io
import json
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

    def test_a_reached_row_is_checked_even_when_nothing_was_lost(self):
        # The table is validated on its own, not only where a diff shows a loss:
        # a row that names a test which has since been deleted must fail on a run
        # that compares nothing, which is the case the short-circuit used to hide.
        rows, _ = self.parse(["| `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn "
                              "| tests/test_lines.py::test_that_was_deleted |"])
        problems = parity.check_mapping(rows, [], self.root, ["ui-control:save_btn"])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("test_that_was_deleted", problems[0])

    def test_a_stale_row_is_reported_not_validated(self):
        # A row for a capability this main never had cannot be checked against
        # the tree - there is nothing to check it against - so it is reported as
        # stale and stays out of the problems.
        rows, _ = self.parse(["| `ui-control:invented` | reached | gone.py:gone | tests/nope.py::x |"])
        self.assertEqual(parity.check_mapping(rows, [], self.root, ["ui-control:save_btn"]), [])
        self.assertEqual(parity.stale_mapping_rows(rows, ["ui-control:save_btn"]),
                         ["ui-control:invented"])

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
        # The base to compare against. CI resolves it and exports it, because a
        # push to main has no origin/main that is a different surface: on a push
        # origin/main IS the commit under test, so the gate would compare a tree
        # with itself and this test could only ever skip. build-windows.yml
        # exports the previous main for a push and the pull request's base for a
        # PR, which is what the parity workflow itself compares against.
        head = subprocess.run(["git", "rev-parse", "HEAD"],
                              cwd=ROOT, capture_output=True, text=True).stdout.strip()
        exported = os.environ.get("PARITY_BASE_SHA", "").strip()
        if exported:
            probe = subprocess.run(["git", "rev-parse", "--verify", exported],
                                   cwd=ROOT, capture_output=True, text=True)
            if probe.returncode != 0:
                self.skipTest("PARITY_BASE_SHA=%s is not in this checkout, so the "
                              "gate has no base to compare against" % exported)
            main_ref = exported
        else:
            probe = subprocess.run(["git", "rev-parse", "--verify", "origin/main"],
                                   cwd=ROOT, capture_output=True, text=True)
            if probe.returncode != 0:
                # CI checks out the pull request's merge ref shallowly and has no
                # origin/main. The rule itself is covered by the unit tests above;
                # this one runs wherever a main ref exists.
                self.skipTest("no origin/main in this checkout and PARITY_BASE_SHA "
                              "is not set (CI checks out the merge ref only); the "
                              "unit tests cover the missing-row rule")
            main_ref = "origin/main"
            if head and probe.stdout.strip() == head:
                self.skipTest("origin/main is the commit under test (%s): the gate "
                              "compares a tree with itself, so no capability is "
                              "lost and no row can be missing; the unit tests cover "
                              "the missing-row rule" % head[:12])
        gate = os.path.join(ROOT, "tools", "capability_parity.py")
        clean = subprocess.run([sys.executable, gate, "--repo", ROOT,
                                "--main-ref", main_ref, "--json"],
                               capture_output=True, text=True, cwd=ROOT)
        report = json.loads(clean.stdout) if clean.stdout.strip() else {}
        # Which row to remove: one the gate reports as an open decision, meaning a
        # capability main has that this tree does not reach, kept out of the
        # failure column by its row alone. This used to hard-code
        # `ui-control:slider`, which stopped meaning anything once the shell grew
        # a slider: the capability is reached now, so deleting its row removed
        # nothing the gate was relying on, and the test failed on a premise the
        # tree had outgrown rather than on a defect.
        candidates = [item["id"] for item in report.get("decided_open") or []]
        if not candidates:
            self.skipTest("this tree loses no capability against %s, so no row is "
                          "holding a loss open and a missing row cannot fail; the "
                          "rule is covered by "
                          "test_a_capability_with_no_row_fails_and_is_named"
                          % str(main_ref)[:12])
        capability = candidates[0]
        source = os.path.join(ROOT, "docs", "parity-mapping.md")
        with open(source, encoding="utf-8") as handle:
            body = handle.read()
        lines = [line for line in body.splitlines()
                 if not line.startswith("| `%s` |" % capability)]
        self.assertNotEqual(len(lines), len(body.splitlines()),
                            "the table no longer has the row for %s" % capability)
        folder = tempfile.mkdtemp()
        broken = os.path.join(folder, "parity-mapping.md")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        result = subprocess.run([sys.executable, gate, "--repo", ROOT,
                                 "--mapping", broken, "--main-ref", main_ref],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(capability, result.stdout)
        self.assertIn("no row", result.stdout)


class TheGateWithNoDiff(unittest.TestCase):
    """A run that compares nothing must say so, and must not read as a pass."""

    def test_nothing_compared_is_its_own_result_and_not_a_pass(self):
        # A tree compared with itself cannot demonstrate anything, so the result
        # line must not be the word PASS: it says NOTHING WAS COMPARED. This is
        # the case a docs-only pull request hits.
        result = subprocess.run(
            # --target-ref, not the working tree: both sides are extracted from
            # the same commit, so the bytes are identical whatever is uncommitted
            # in the checkout running the test.
            [sys.executable, os.path.join(ROOT, "tools", "capability_parity.py"),
             "--repo", ROOT, "--main-ref", "HEAD", "--target-ref", "HEAD"],
            capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("NOTHING WAS COMPARED", result.stdout)
        self.assertNotIn("result: PASS", result.stdout)


    def test_identical_inputs_do_not_swallow_a_broken_table(self):
        # The short-circuit on identical inputs returned before the mapping was
        # checked, so a branch that changed only tests got NOTHING WAS COMPARED
        # and exit 0 without the table being looked at once. The table is a
        # record of decisions, not a subject of the diff: a table the gate cannot
        # read has to fail even when both sides hand it the same bytes.
        source = os.path.join(ROOT, "docs", "parity-mapping.md")
        with open(source, encoding="utf-8") as handle:
            body = handle.read()
        # Inside the table, not appended: the parser reads the rows under the
        # gate's heading and stops at the next section, so a row added after the
        # closing prose is not part of the table at all.
        lines = body.splitlines()
        heading = next(i for i, line in enumerate(lines)
                       if line.strip().startswith("## The mapping the gate reads"))
        separator = next(i for i, line in enumerate(lines[heading:], heading)
                         if line.startswith("|---"))
        lines.insert(separator + 1,
                     "| `engine:a_row_with_no_decision` | probably | - | - |")
        broken_body = "\n".join(lines) + "\n"
        folder = tempfile.mkdtemp()
        broken = os.path.join(folder, "parity-mapping.md")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write(broken_body)
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "capability_parity.py"),
             "--repo", ROOT, "--main-ref", "HEAD", "--target-ref", "HEAD",
             "--mapping", broken, "--json"],
            capture_output=True, text=True, cwd=ROOT)
        # The machine-readable report, not the printed one. The first version of
        # this test asserted on stdout and went red on Windows with an empty
        # stdout, which says the process died rather than what it decided. The
        # JSON either parses or it does not, and the message carries stderr.
        self.assertTrue(result.stdout.strip(),
                        "the gate printed nothing: %r" % (result.stderr,))
        report = json.loads(result.stdout)
        self.assertEqual(report["outcome"], "losses",
                         "identical inputs swallowed the broken row: %r" % (report,))
        self.assertFalse(report["ok"])
        self.assertIn("engine:a_row_with_no_decision",
                      " ".join(report["mapping"]["problems"]))
        self.assertEqual(result.returncode, 1, result.stderr)


    def test_a_path_on_another_drive_is_printed_not_fatal(self):
        # Windows: the test's temp folder is on C: and the checkout on D:, and
        # os.path.relpath raises ValueError for a path on another drive. The gate
        # died building its own report - exit 1, nothing on stdout - which from
        # the outside is a check that failed for no stated reason.
        real = os.path.relpath

        def refuse(path, start=None):
            raise ValueError("path is on mount 'C:', start on mount 'D:'")

        os.path.relpath = refuse
        try:
            shown = parity.display_path("C:\\temp\\parity-mapping.md", "D:\\a\\subflow")
        finally:
            os.path.relpath = real
        self.assertEqual(shown, "C:\\temp\\parity-mapping.md")

    def test_a_relative_path_stays_relative(self):
        here = os.path.join(ROOT, "docs", "parity-mapping.md")
        self.assertEqual(parity.display_path(here, ROOT),
                         os.path.join("docs", "parity-mapping.md"))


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
