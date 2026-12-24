# -*- coding: utf-8 -*-
"""A rehearsal writes only where nothing installed can see it.

Door: tools/publish_rehearsal.py --check-target, which is the one call the
rehearsal workflow makes before it force-pushes the parts branch or attaches
assets to a release. The rules are here, as values, so a removal reddens a test
rather than leaving a step that reports success for something it did not check.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import publish_rehearsal as rehearsal  # noqa: E402


def release(**fields):
    base = {"tag_name": rehearsal.REHEARSAL_TAG, "draft": False, "prerelease": True}
    base.update(fields)
    return base


class TargetTest(unittest.TestCase):
    def test_the_real_branch_is_refused(self):
        self.assertTrue(rehearsal.branch_problems(rehearsal.REAL_BRANCH),
                        "a rehearsal may not push to the branch installs download from")

    def test_the_rehearsal_branch_is_allowed(self):
        self.assertEqual([], rehearsal.branch_problems(rehearsal.REHEARSAL_BRANCH))

    def test_an_unnamed_branch_is_refused(self):
        self.assertTrue(rehearsal.branch_problems(""),
                        "an unnamed branch defaults to the real one somewhere")

    def test_a_real_version_tag_is_refused(self):
        self.assertTrue(rehearsal.release_problems(release(tag_name="v4.0.0")),
                        "releases/latest returns a real tag, so its assets are visible")

    def test_a_release_that_is_neither_draft_nor_prerelease_is_refused(self):
        self.assertTrue(rehearsal.release_problems(release(draft=False, prerelease=False)),
                        "a published release is what releases/latest returns")

    def test_a_draft_is_allowed(self):
        self.assertEqual([], rehearsal.release_problems(release(draft=True, prerelease=False)))

    def test_a_prerelease_on_the_rehearsal_tag_is_allowed(self):
        self.assertEqual([], rehearsal.release_problems(release()))

    def test_an_unreadable_release_is_refused(self):
        self.assertTrue(rehearsal.release_problems(None))
        self.assertTrue(rehearsal.release_problems({}))

    def test_a_release_on_some_other_tag_is_refused(self):
        self.assertTrue(rehearsal.release_problems(release(tag_name="nightly")))


class ArtifactTest(unittest.TestCase):
    def test_both_names_for_the_version_are_required(self):
        names = rehearsal.pair_names("4.0.0")
        self.assertEqual(2, len(names))
        self.assertTrue(rehearsal.artifact_problems("4.0.0", names[:1], True),
                        "one name is not the pair")

    def test_a_complete_pair_passes(self):
        names = rehearsal.pair_names("4.0.0")
        self.assertEqual([], rehearsal.artifact_problems("4.0.0", names, True))

    def test_names_for_another_version_are_refused(self):
        names = rehearsal.pair_names("4.0.1")
        self.assertTrue(rehearsal.artifact_problems("4.0.0", names, True))

    def test_the_pair_must_be_the_same_bytes(self):
        names = rehearsal.pair_names("4.0.0")
        self.assertTrue(rehearsal.artifact_problems("4.0.0", names, False))


class CommandTest(unittest.TestCase):
    """The mode the workflow actually calls, through the command line."""

    def run_it(self, *args):
        return subprocess.run([sys.executable, os.path.join(HERE, "tools",
                                                            "publish_rehearsal.py")] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=60)

    def write_release(self, payload):
        handle, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream)
        self.addCleanup(os.remove, path)
        return path

    def test_check_target_passes_for_a_rehearsal_prerelease(self):
        path = self.write_release(release())
        done = self.run_it("--check-target", "--branch", rehearsal.REHEARSAL_BRANCH,
                           "--release", path)
        self.assertEqual(0, done.returncode, done.stdout)

    def test_check_target_refuses_the_real_branch(self):
        path = self.write_release(release())
        done = self.run_it("--check-target", "--branch", rehearsal.REAL_BRANCH,
                           "--release", path)
        self.assertNotEqual(0, done.returncode, done.stdout)
        self.assertIn("installed copies download", done.stdout)

    def test_check_target_refuses_a_published_release(self):
        path = self.write_release(release(prerelease=False, draft=False))
        done = self.run_it("--check-target", "--branch", rehearsal.REHEARSAL_BRANCH,
                           "--release", path)
        self.assertNotEqual(0, done.returncode, done.stdout)

    def test_check_artifact_refuses_a_single_name(self):
        done = self.run_it("--check-artifact", "--version", "4.0.0",
                           "--present", rehearsal.pair_names("4.0.0")[0], "--same-bytes")
        self.assertNotEqual(0, done.returncode, done.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
