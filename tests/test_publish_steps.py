# -*- coding: utf-8 -*-
"""Publishing runs scripts, and the scripts make the comparisons.

Door: .github/workflows/publish-installer.yml, which is the file whose syntax
error stops publishing entirely, and the scripts it calls, which are the code a
rehearsal executes.

Two things are checked here, and they are different:
- the workflow parses, every step calls its named script, and every script
  exists and parses as shell. A real parse proves the YAML is valid; it does not
  prove the steps point at scripts that exist, which is what a bad extraction
  actually produces.
- the four comparisons the release record says were unguarded live in the script
  the step calls, so removing one reddens a test rather than leaving a step that
  reports success for something it did not check.
"""
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import version_stamp  # noqa: E402

WORKFLOW = os.path.join(HERE, ".github", "workflows", "publish-installer.yml")
STEP_DIR = os.path.join(HERE, "tools", "publish_steps")
# Which step owns which comparison. Written out rather than inferred: a
# comparison that moved to another step should be a visible edit here.
COMPARISONS = {
    "the digest compared to this build's checksum":
        ("Read the release back and refuse if it is not the pair this build made",
         '[ "$got_digest" != "sha256:$want_hash" ]'),
    "releases/latest compared to this tag":
        ("Read the release back and refuse if it is not the pair this build made",
         '[ "$latest_tag" != "$tag" ]'),
    "the exact asset set compared to this build's names":
        ("Read the release back and refuse if it is not the pair this build made",
         '[ "${on_release[*]:-}" != "${wanted[*]:-}" ]'),
    "both names uploaded, not the new one only":
        ("Put both installers on the release for this version",
         'for name in "$INSTALLER_NAME" "$INSTALLER_LEGACY_NAME"; do'),
}


def workflow_text():
    with open(WORKFLOW, encoding="utf-8") as handle:
        return handle.read()


def step_call(workflow, name):
    return version_stamp.step_call(workflow, name)


class WorkflowShapeTest(unittest.TestCase):
    def test_the_workflow_parses_as_yaml(self):
        """A syntax error here stops publishing, and nothing else would say so."""
        import yaml
        with open(WORKFLOW, encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
        self.assertIsInstance(document, dict)
        self.assertIn("jobs", document)

    def test_every_publish_step_calls_a_named_script(self):
        workflow = workflow_text()
        missing = [name for name in version_stamp.PUBLISH_STEPS
                   if not step_call(workflow, name)]
        self.assertEqual([], missing,
                         "these steps still carry their body, so a rehearsal can only "
                         "copy them: " + ", ".join(missing))

    def test_every_named_script_exists_and_parses_as_shell(self):
        workflow = workflow_text()
        for name in version_stamp.PUBLISH_STEPS:
            script = step_call(workflow, name)
            self.assertTrue(script, name)
            path = os.path.join(HERE, script)
            self.assertTrue(os.path.isfile(path), "missing " + script)
            done = subprocess.run(["bash", "-n", path], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, timeout=60)
            self.assertEqual(0, done.returncode, script + ": " + done.stdout)

    def test_the_gate_accepts_the_workflow_as_it_stands(self):
        self.assertEqual([], version_stamp.publish_problems(workflow_text()))


class ComparisonsLiveInTheScriptTest(unittest.TestCase):
    def test_each_of_the_four_comparisons_is_in_the_script_its_step_calls(self):
        workflow = workflow_text()
        for label, (step, needle) in COMPARISONS.items():
            text = version_stamp.step_text(workflow, step)
            self.assertIn(needle, text,
                          "%s is not in the script %r calls, so removing it would leave "
                          "a step that reports success for something it did not check"
                          % (label, step))

    def test_a_step_that_keeps_its_body_is_reported(self):
        """The guard fires on the shape a bad extraction actually leaves behind."""
        workflow = workflow_text()
        inline = workflow.replace("run: bash tools/publish_steps/read-back.sh",
                                  "run: |\n          echo hi")
        problems = version_stamp.inline_step_problems(inline)
        self.assertTrue(problems, "an inline body was not reported")
        self.assertIn("does not call a script", problems[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
