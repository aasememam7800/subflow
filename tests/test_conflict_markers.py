# -*- coding: utf-8 -*-
"""علامات التعارض المتعهّد بها: الفحص بيدخل من نفس باب الوظيفة.

The job runs `python tools/conflict_markers.py` on a checkout and fails when it
exits 1. So the tests here build a real git repository, commit a marker, and run
the tool as a subprocess - not the functions in-process - because a tool that
works when imported and not when run is the failure this cannot see.

The tree itself is checked too: the gate's green means nothing unless it is
green on the tree it runs in, and a marker committed here would be the same
defect one level up.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "conflict_markers.py")


def run_tool(*args, cwd=None):
    command = [sys.executable, TOOL] + list(args)
    if cwd:
        command += ["--root", cwd]
    return subprocess.run(command, cwd=cwd or ROOT,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)


class ConflictMarkersTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
        self.git("init", "-q", ".")
        self.git("config", "user.email", "t@e")
        self.git("config", "user.name", "t")

    def git(self, *args):
        done = subprocess.run(["git"] + list(args), cwd=self.directory,
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=self.env)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done

    def write(self, name, text):
        with open(os.path.join(self.directory, name), "w", encoding="utf-8") as handle:
            handle.write(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def test_a_committed_marker_fails_the_check_and_names_the_line(self):
        self.write("torn.txt", "ours\n<<<<<<< HEAD\nours\n=======\ntheirs\n"
                               ">>>>>>> fix/branch\n")
        self.commit("a resolution that stopped after the first region")
        result = run_tool(cwd=self.directory)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("torn.txt:2: <<<<<<< HEAD", result.stdout)
        self.assertIn("3 conflict marker(s)", result.stdout)

    def test_a_clean_tree_passes(self):
        self.write("clean.txt", "seven equals signs alone are not a marker\n")
        self.commit("nothing torn")
        result = run_tool(cwd=self.directory)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("no conflict marker", result.stdout)

    def test_a_marker_in_a_tracked_file_is_seen_before_it_is_committed(self):
        """الملف المتعهّد بيه بيتقرا زي ما هو على القرص: العلامة بتتشاف فورًا.

        In the job the checkout is clean, so this is the committed tree byte for
        byte. Locally it is stricter on purpose: a resolution left half-finished
        is caught before anyone commits it.
        """
        self.write("clean.txt", "fine\n")
        self.commit("clean")
        self.write("clean.txt", "<<<<<<< HEAD\n")
        result = run_tool(cwd=self.directory)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("clean.txt:1: <<<<<<< HEAD", result.stdout)

    def test_an_untracked_file_is_not_scanned(self):
        """ملف مش متعهّد بيه مش هيدخل الشجرة، فمش من شغل الفحص."""
        self.write("clean.txt", "fine\n")
        self.commit("clean")
        self.write("scratch.txt", "<<<<<<< HEAD\n")
        result = run_tool(cwd=self.directory)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_a_marker_mid_line_is_not_a_marker(self):
        self.write("notes.md", "see <<<<<<< for the syntax\n")
        self.commit("prose about the syntax")
        result = run_tool(cwd=self.directory)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_the_self_test_passes(self):
        result = run_tool("--self-test")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_this_tree_has_no_marker(self):
        """الشجرة اللي الفحص بيشتغل عليها: لازم تعدّي، وإلا الأخضر بتاعها مش معنى."""
        result = run_tool()
        self.assertEqual(0, result.returncode,
                         "this tree carries a conflict marker:\n" + result.stdout)


if __name__ == "__main__":
    unittest.main()
