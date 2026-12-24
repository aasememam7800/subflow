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
import shutil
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


def usable_shell():
    """(a bash that really runs, or "", and what each candidate did).

    `bash` on PATH is not evidence of a bash. The Windows runner has the WSL
    launcher in System32 first, which answers "Windows Subsystem for Linux has no
    installed distributions" and returns 1 - it is on PATH and it can parse
    nothing. So each candidate is asked to run a command whose output is known,
    and the answer, not the path, decides. Git Bash ships with the Windows image
    and is tried second.
    """
    candidates = []
    found = shutil.which("bash")
    if found:
        candidates.append(found)
    if os.name == "nt":
        candidates += [r"C:\Program Files\Git\bin\bash.exe",
                       r"C:\Program Files (x86)\Git\bin\bash.exe"]
    tried = []
    for path in candidates:
        if not path or not os.path.exists(path):
            tried.append("%s: not present" % (path,))
            continue
        try:
            probe = subprocess.run([path, "-c", "echo ok"], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, timeout=60)
        except OSError as error:
            tried.append("%s: %s" % (path, error))
            continue
        if probe.returncode == 0 and probe.stdout.strip() == b"ok":
            return path, tried
        tried.append("%s: exit %d, said %r"
                     % (path, probe.returncode, probe.stdout[:120]))
    return "", tried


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
        # العدد نفسه: قايمة فاضية بتخلّي الحلقة اللي تحت تعدّي من غير ما تفحص.
        self.assertEqual(6, len(version_stamp.PUBLISH_STEPS),
                         "the publish steps are %d, so the loop below checks that many "
                         "and no more" % len(version_stamp.PUBLISH_STEPS))
        shell, tried = usable_shell()
        if not shell:
            self.skipTest("no bash on this machine can parse a script; each candidate "
                          "was asked to run `echo ok` and this is what each answered: "
                          + "; ".join(tried))
        checked = 0
        for name in version_stamp.PUBLISH_STEPS:
            script = step_call(workflow, name)
            self.assertTrue(script, name)
            path = os.path.join(HERE, script)
            self.assertTrue(os.path.isfile(path), "missing " + script)
            done = subprocess.run([shell, "-n", path], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, timeout=60)
            self.assertEqual(0, done.returncode, script + ": " + done.stdout)
            checked += 1
        self.assertEqual(6, checked, "the loop parsed %d scripts" % checked)

    def test_no_step_script_carries_a_workflow_expression(self):
        """An expression is substituted inside the YAML and nowhere else.

        These bodies used to be YAML, where `${{ ... }}` is replaced before the
        shell sees it. In a script the same text reaches the command as itself, so
        a call built from it is wrong in a way no parse and no run of the step in a
        test would notice.
        """
        workflow = workflow_text()
        scripts = [step_call(workflow, name) for name in version_stamp.PUBLISH_STEPS]
        present = [script for script in scripts if script]
        self.assertEqual(6, len(present), "only %d steps call a script, so this test "
                         "would check fewer than it says" % len(present))
        for script in present:
            with open(os.path.join(HERE, script), encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("${{", text, "%s carries a workflow expression, which is "
                             "substituted in YAML only" % script)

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


REHEARSAL = os.path.join(HERE, ".github", "workflows", "publish-rehearsal.yml")
# Every call that writes state anyone could reach. The two targets the rehearsal
# owns are in here as well as the two it must never touch: a delete is public state
# too, and a step that removes a target without the dispatch gate is a step that can
# remove it on a pull request run.
PUBLIC = ("gh release upload",
          "refs/heads/builds:refs/heads/builds-rehearsal",
          "releases/tags/rehearsal-v0.0.0")


class RehearsalWorkflowTest(unittest.TestCase):
    """The rehearsal may only touch what nothing installed can see.

    Door: .github/workflows/publish-rehearsal.yml. A step that writes public state
    and is not gated on the dispatch input is a rehearsal that could push where
    installed copies read, which is the dead update path in a new place.
    """

    def document(self):
        import yaml
        with open(REHEARSAL, encoding="utf-8") as handle:
            return yaml.safe_load(handle)

    def test_the_rehearsal_workflow_parses(self):
        self.assertIn("jobs", self.document())

    def test_every_public_step_is_gated_on_the_dispatch_input(self):
        steps = self.document()["jobs"]["rehearse"]["steps"]
        self.assertGreaterEqual(len(steps), 8,
                                "the rehearsal has %d steps, so nothing below is checked"
                                % len(steps))
        ungated = []
        for step in steps:
            body = step.get("run") or ""
            if any(needle in body for needle in PUBLIC):
                gate = str(step.get("if") or "")
                if "workflow_dispatch" not in gate or "public_targets" not in gate:
                    ungated.append(step.get("name"))
        self.assertEqual([], ungated,
                         "these steps write public state without the dispatch gate: "
                         + ", ".join(str(name) for name in ungated))

    def steps(self):
        return self.document()["jobs"]["rehearse"]["steps"]

    def step_named(self, needle):
        found = [step for step in self.steps()
                 if needle in (step.get("name") or "")]
        self.assertEqual(1, len(found),
                         "the rehearsal has %d steps named %r, so this check is "
                         "reading the wrong thing" % (len(found), needle))
        return found[0]

    def test_a_green_rehearsal_deletes_what_it_created_and_proves_it(self):
        """What it created, it removes - and then looks, rather than trusting the delete.

        Read as text, which is a proxy: it cannot prove the delete ran. What it can
        do is fail if the delete is removed, if the read-back is removed, or if the
        step stops being gated on success. The run is what proves the behaviour.
        """
        step = self.step_named("Delete the rehearsal targets")
        gate = str(step.get("if") or "")
        self.assertIn("success()", gate,
                      "cleanup runs on a failed rehearsal, which throws away the thing "
                      "a failure is for: what the run actually produced")
        self.assertIn("public_targets", gate)
        self.assertIn("workflow_dispatch", gate)
        body = step.get("run") or ""
        # Delete by id: there is no delete-by-tag endpoint, and DELETE on
        # /releases/tags/<tag> answers 404 - which the read-back below then reports
        # as a release that survived, so the run fails on a cleanup that never ran.
        self.assertIn("--jq '.id'", body)
        self.assertIn("releases/$release_id", body)
        self.assertIn("-X DELETE", body)
        self.assertIn("releases/tags/rehearsal-v0.0.0", body)
        self.assertIn("--delete builds-rehearsal", body)
        # The tag goes too, and as a ref: it carries no file, but it is a name that
        # anything listing tags to find "the latest thing" will find.
        self.assertIn("git/refs/tags/rehearsal-v0.0.0", body)
        # The read-back is the half that matters: a delete that quietly does nothing
        # leaves a file wearing the installer's name on the releases page.
        self.assertIn('ls-remote --heads "$remote" builds-rehearsal', body)
        self.assertIn("git/ref/tags/rehearsal-v0.0.0", body)
        self.assertIn("still exists after deletion", body)
        self.assertEqual(3, body.count("exit 1"),
                         "the cleanup has %d failure exits, and all three targets "
                         "have to be able to fail it" % body.count("exit 1"))

    def test_the_release_goes_before_the_tag(self):
        """Order is not interchangeable: a tag deleted under a live release leaves
        a release with no name to resolve it by, so the cleanup could not find the
        thing it still has to delete."""
        body = self.step_named("Delete the rehearsal targets").get("run") or ""
        release = body.index("releases/$release_id")
        tag = body.index("git/refs/tags/rehearsal-v0.0.0")
        branch = body.index("--delete builds-rehearsal")
        self.assertLess(release, tag,
                        "the tag is deleted before the release, which orphans it")
        self.assertLess(tag, branch,
                        "the branch is deleted before the tag")

    def test_a_failed_rehearsal_leaves_its_targets_and_names_them(self):
        """A failed run keeps what it made, and says where to look."""
        step = self.step_named("Say which targets a failed run left behind")
        gate = str(step.get("if") or "")
        self.assertIn("failure()", gate)
        self.assertIn("public_targets", gate)
        body = step.get("run") or ""
        self.assertIn("builds-rehearsal", body)
        self.assertIn("rehearsal-v0.0.0", body)
        self.assertNotIn("-X DELETE", body,
                         "a failed rehearsal deletes its targets, so the thing a "
                         "failure is for is gone")

    def test_the_rehearsal_push_is_given_a_credential(self):
        """A push to an https remote has no credential of its own.

        This one is read as text, which is a proxy: it cannot prove git used the
        header. What it can do is fail when the header is removed, and the run that
        showed the need is 51574257228 - the first dispatch, which died on
        "could not read Username for 'https://github.com'" with Contents: write.
        """
        with open(REHEARSAL, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("http.extraheader=AUTHORIZATION", text,
                      "the rehearsal pushes to an https remote with no credential, so "
                      "git asks for a username and the step dies before it pushes")
        self.assertIn("x-access-token:%s", text)
        self.assertIn('"$GH_TOKEN"', text)

    def test_no_push_names_the_real_branch_as_its_destination(self):
        """A push whose destination is builds writes the branch installs read.

        The reads from the throwaway remote name refs/heads/builds too, and those
        are not pushes, so the rule is about the push lines rather than the word.
        """
        with open(REHEARSAL, encoding="utf-8") as handle:
            text = handle.read()
        # A command can span lines with a trailing backslash; join it back up so
        # the destination is read with the push that names it.
        commands = [part.replace("\n", " ") for part in text.replace("\\\n", " ").splitlines()]
        # " push" with a space in front, so a variable called pushed= is not a push.
        pushes = [line for line in commands
                  if not line.strip().startswith("#") and re.search(r"\bgit\b.*\spush\b", line)]
        self.assertTrue(pushes, "the rehearsal does not push at all")
        wrong = [line.strip() for line in pushes if "builds-rehearsal" not in line]
        self.assertEqual([], wrong,
                         "a rehearsal push does not name builds-rehearsal: "
                         + " | ".join(wrong))


if __name__ == "__main__":
    unittest.main(verbosity=2)
