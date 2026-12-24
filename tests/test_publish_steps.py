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
import tempfile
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

    # The cases that run the publish step's own bash script with fake gh and git ahead
    # of PATH. Windows resolves its own git.exe first, so they skip there; the ubuntu
    # job in this workflow runs them.
    WINDOWS_SKIPS = (
        "test_a_401_is_not_read_as_gone",
        "test_a_404_is_read_as_gone_and_the_run_passes",
        "test_a_branch_that_is_still_there_fails_the_step",
        "test_a_broken_credential_on_the_branch_is_not_read_as_absent",
        "test_a_missing_branch_is_read_as_nothing_to_delete",
        "test_a_missing_tag_is_read_as_nothing_to_delete",
        "test_a_rate_limited_read_is_not_read_as_gone",
        "test_a_read_back_that_cannot_check_is_not_read_as_gone",
        "test_a_refused_branch_delete_is_not_read_as_nothing_to_delete",
        "test_a_refused_tag_delete_is_not_read_as_nothing_to_delete",
        "test_a_release_that_is_still_there_fails_the_step",
    )

    def test_every_declared_skip_is_one_that_still_happens(self):
        """The runner permits a declared skip; this says the permission is still true.

        An entry that no longer skips is a stale permission, and stale permissions are
        how a registry becomes the place skips go to be forgotten. On Windows each of
        these must still skip; anywhere else each must run.
        """
        tools_dir = os.path.join(HERE, "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import run_tests
        self.assertEqual(11, len(self.WINDOWS_SKIPS),
                         "the list is %d, so the loop below checks that many"
                         % len(self.WINDOWS_SKIPS))
        for name in self.WINDOWS_SKIPS:
            entry = "tests/test_publish_steps.py::RehearsalWorkflowTest." + name
            self.assertIn(entry, run_tests.EXPLICIT_SKIPS,
                          "%s skips without being declared, so the shard refuses the "
                          "run" % name)
        for name in self.WINDOWS_SKIPS:
            result = unittest.TestResult()
            RehearsalWorkflowTest(name).run(result)
            if os.name == "nt":
                self.assertTrue(result.skipped,
                                "%s no longer skips on Windows, so its EXPLICIT_SKIPS "
                                "entry is stale and should be removed" % name)
            else:
                self.assertEqual([], result.skipped,
                                 "%s skipped where it is supposed to run" % name)
                self.assertEqual([], result.failures + result.errors,
                                 "%s failed when run here" % name)

    def test_the_executed_cases_have_a_job_that_runs_them(self):
        """They skip on Windows, so something has to run them where bash is the shell.

        Without this, deleting the job would leave every executed case skipping and the
        suite green - the proof gone with no sound.
        """
        jobs = self.document().get("jobs") or {}
        runners = [name for name, job in jobs.items()
                   if "ubuntu" in str(job.get("runs-on", ""))
                   and any("test_publish_steps.py" in (step.get("run") or "")
                           for step in (job.get("steps") or []))]
        self.assertTrue(runners,
                        "no ubuntu job runs tests/test_publish_steps.py, so the cleanup "
                        "cases that skip on Windows are proved nowhere")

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
        self.assertIn("jq -r '.id", body)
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
        # Four "could not" paths: the lookup, the tag delete, the branch delete, and
        # the shared read (used for both the release and the tag). Each is a way for
        # the step to say it does not know, rather than calling an unchecked target
        # gone.
        self.assertEqual(3, body.count("could not"),
                         "the cleanup has %d could-not paths, and every operation that "
                         "can fail without saying the target is absent needs its own"
                         % body.count("could not"))
        self.assertGreaterEqual(body.count("exit 1"), 5,
                                "the cleanup has %d failure exits" % body.count("exit 1"))

    def test_only_a_404_counts_as_gone(self):
        """A failed read is not an absent target.

        `if gh api ...` treats a 401, a rate limit and a dropped connection like a
        404, and 2>&1 throws the difference away - so the run where nothing was
        deleted and nothing was checked would report success. Only a 404 is gone.
        """
        body = self.step_named("Delete the rehearsal targets").get("run") or ""
        # The rule lives in tools/publish_rehearsal.py, where it is exercised on every
        # platform; the step obeys its exit status rather than grepping a message.
        self.assertIn("--read-result", body,
                      "the step decides for itself which failures mean gone")
        self.assertIn("publish_rehearsal.py", body)
        # The branch: the exit status is read before the output, because ls-remote
        # exits 0 with empty output when the branch is absent and non-zero when the
        # credential is broken, and piping it into grep cannot tell those apart.
        self.assertIn("status=$?", body)
        self.assertLess(body.index("ls-remote --heads"), body.index("branch is still there"),
                        "the branch listing is judged before its exit status is read, so a "
                        "broken credential reads as an absent branch")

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

    def cleanup_script(self):
        """The cleanup step's own shell, with the runner's substitutions applied."""
        import yaml
        with open(REHEARSAL, encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
        step = [one for one in document["jobs"]["rehearse"]["steps"]
                if (one.get("name") or "").startswith("Delete the rehearsal targets")][0]
        body = step["run"]
        body = body.replace("${{ github.repository }}", "owner/repo")
        body = body.replace("${{ github.server_url }}", "https://github.com")
        return body

    def run_cleanup(self, get_status=1, get_says="gh: Not Found (HTTP 404)",
                    delete_status=0, delete_says="",
                    branch_delete_status=0, branch_delete_says="",
                    ls_status=0, ls_output="",
                    readback_status=1, readback_says="gh: Not Found (HTTP 404)"):
        """Run the cleanup with fake gh and git, and nothing else called git or gh.

        The fakes live in a directory that is the whole of PATH apart from symlinks to
        every other command, so there is no real gh or git to fall back to: a case
        either reaches the fake or fails with "command not found". Shadowing by
        prepending to PATH is what failed on Windows - git.exe kept winning and the
        real git answered "remote: Repository not found" from inside a test that never
        meant to touch the network.
        """
        shell, tried = usable_shell()
        if not shell:
            self.skipTest("no bash on this machine can run the cleanup: " + "; ".join(tried))
        if os.name == "nt":
            self.skipTest("this case runs a bash script, and Windows resolves its own "
                          "git.exe ahead of any shim; the step under test is executed by "
                          "the tests-on-linux job instead")
        folder = tempfile.mkdtemp(prefix="cleanup-")
        self.addCleanup(shutil.rmtree, folder, True)
        bindir = os.path.join(folder, "bin")
        os.makedirs(bindir)
        gh = """#!/bin/sh
case "$*" in
  *"-X DELETE"*) echo "%s" >&2; exit %d ;;
  *)
    # The first read is the lookup that resolves the release to an id; the ones after
    # it are the read-backs. Counted so a test can make the lookup work and the
    # read-back fail, which is the only way to reach the read-back's own guards.
    seen=$(cat "$RUNNER_TEMP/gh-reads" 2>/dev/null || echo 0)
    seen=$((seen + 1))
    echo "$seen" > "$RUNNER_TEMP/gh-reads"
    if [ "$seen" -eq 1 ] && [ %d -eq 0 ]; then echo '{"id": 42}'; exit 0; fi
    if [ "$seen" -eq 1 ]; then echo "%s" >&2; exit %d; fi
    if [ %d -eq 0 ]; then echo '{"id": 42}'; exit 0; fi
    echo "%s" >&2; exit %d ;;
esac
""" % (delete_says, delete_status, get_status, get_says, get_status,
       readback_status, readback_says, readback_status)
        git = """#!/bin/sh
case "$*" in
  *--delete*) echo "%s" >&2; exit %d ;;
  *ls-remote*) printf '%%s\\n' "%s"; exit %d ;;
  *) exit 0 ;;
esac
""" % (branch_delete_says, branch_delete_status, ls_output, ls_status)
        for name, body in (("gh", gh), ("git", git)):
            path = os.path.join(bindir, name)
            with open(path, "w") as handle:
                handle.write(body)
            os.chmod(path, 0o755)
        # Everything else the step needs, by symlink, so PATH is this directory alone
        # and there is no second git or gh anywhere on it.
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            if not entry or not os.path.isdir(entry):
                continue
            for name in os.listdir(entry):
                if name in ("gh", "git"):
                    continue
                source = os.path.join(entry, name)
                target = os.path.join(bindir, name)
                if os.path.exists(target) or not os.path.isfile(source):
                    continue
                try:
                    os.symlink(source, target)
                except OSError:
                    continue
        # The fixture asserts itself: the only gh and git on this PATH are the fakes.
        for name in ("gh", "git"):
            found = subprocess.run([shell, "-c", "command -v " + name],
                                   env={"PATH": bindir}, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, timeout=60)
            self.assertEqual(os.path.join(bindir, name), found.stdout.strip(),
                             "the fixture is not in force: `%s` resolves to %r"
                             % (name, found.stdout.strip()))
        script = os.path.join(folder, "cleanup.sh")
        with open(script, "w") as handle:
            handle.write(self.cleanup_script())
        environ = dict(os.environ)
        environ["PATH"] = bindir
        environ["GH_TOKEN"] = "not-a-real-token"
        environ["RUNNER_TEMP"] = folder
        # From the repository root: the step calls tools/publish_rehearsal.py by a
        # path relative to it, exactly as the workflow does.
        done = subprocess.run([shell, script], env=environ, cwd=HERE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=120)
        return done.returncode, done.stdout

    def guard_script(self):
        """The step that resolves or creates the rehearsal release, as the runner runs it."""
        import yaml
        with open(REHEARSAL, encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
        step = [one for one in document["jobs"]["rehearse"]["steps"]
                if (one.get("name") or "").startswith("The guard allows the rehearsal")][0]
        body = step["run"]
        body = body.replace("${{ github.repository }}", "owner/repo")
        return body

    def run_guard(self, get_status, get_says):
        shell, tried = usable_shell()
        if not shell:
            self.skipTest("no bash on this machine can run the guard: " + "; ".join(tried))
        folder = tempfile.mkdtemp(prefix="guard-")
        self.addCleanup(shutil.rmtree, folder, True)
        bindir = os.path.join(folder, "bin")
        os.makedirs(bindir)
        gh = """#!/bin/sh
case "$*" in
  *"-X POST"*) echo '{"tag_name": "rehearsal-v0.0.0", "draft": false, "prerelease": true}'; exit 0 ;;
  *) echo "%s" >&2; exit %d ;;
esac
""" % (get_says, get_status)
        path = os.path.join(bindir, "gh")
        with open(path, "w") as handle:
            handle.write(gh)
        os.chmod(path, 0o755)
        script = os.path.join(folder, "guard.sh")
        with open(script, "w") as handle:
            handle.write(self.guard_script())
        environ = dict(os.environ)
        environ["PATH"] = bindir + os.pathsep + environ.get("PATH", "")
        environ["GH_TOKEN"] = "not-a-real-token"
        environ["RUNNER_TEMP"] = folder
        done = subprocess.run([shell, script], env=environ, cwd=HERE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=120)
        return done.returncode, done.stdout

    def test_a_failed_read_before_creating_a_release_is_not_read_as_absent(self):
        """A 404 means make one. A 401 means ask again, not make a second."""
        code, out = self.run_guard(1, "gh: Bad credentials (HTTP 401)")
        self.assertNotEqual(0, code, "a failed read fell through to creating a release: " + out)
        self.assertIn("Only a 404 means there is nothing there", out)

    def test_a_missing_release_is_created_and_the_guard_accepts_it(self):
        code, out = self.run_guard(1, "gh: Not Found (HTTP 404)")
        self.assertEqual(0, code, out)

    def test_the_parts_listing_is_read_before_it_is_counted(self):
        """A listing that failed is not a branch with no parts.

        Read as text, which is a proxy: the step runs a real git push and a fake
        remote cannot be put in front of it without faking the push too. What this can
        catch is the shape coming back - ls-tree piped into grep, where a failed
        listing leaves an empty count that passes a "fewer than two parts" check.
        """
        import yaml
        with open(REHEARSAL, encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
        step = [one for one in document["jobs"]["rehearse"]["steps"]
                if (one.get("name") or "").startswith("The parts push runs")][0]
        body = step["run"]
        self.assertIn("ls-tree.err", body, "the listing's stderr is thrown away")
        self.assertIn("listing_status", body)
        self.assertIn("could not list the pushed branch", body,
                      "a failed listing is not reported, so it falls through to a count "
                      "of nothing")
        self.assertLess(body.index("listing_status=$?"), body.index("grep -c '^builds/part_'"),
                        "the listing is counted before its exit status is read")

    def test_a_404_is_read_as_gone_and_the_run_passes(self):
        code, out = self.run_cleanup()
        self.assertEqual(0, code, out)
        self.assertIn("all three rehearsal targets are gone", out)

    def test_a_401_is_not_read_as_gone(self):
        """The run where nothing was deleted and nothing was checked.

        gh exits non-zero for a 404 and for a bad credential alike; only the message
        tells them apart. Reading the exit alone calls a target it never checked gone.
        """
        code, out = self.run_cleanup(get_status=1, get_says="gh: Bad credentials (HTTP 401)")
        self.assertNotEqual(0, code, "a 401 was read as an absent release: " + out)
        self.assertIn("Only a 404 means there is nothing to delete", out)
        self.assertNotIn("all three rehearsal targets are gone", out)

    def test_a_release_that_is_still_there_fails_the_step(self):
        """A delete that quietly did nothing leaves the file on the releases page."""
        code, out = self.run_cleanup(readback_status=0)
        self.assertNotEqual(0, code, out)
        self.assertIn("is still there", out)
        self.assertNotIn("all three rehearsal targets are gone", out)

    def test_a_read_back_that_cannot_check_is_not_read_as_gone(self):
        """The lookup and the deletes work; the read-back is the thing that fails.

        This is the case the whole guard exists for: everything before it succeeded,
        so without it the step would print that all three targets are gone having
        checked none of them.
        """
        code, out = self.run_cleanup(readback_status=1,
                                     readback_says="gh: Bad credentials (HTTP 401)")
        self.assertNotEqual(0, code, "a failed read-back was read as a gone target: " + out)
        self.assertIn("could not check", out)
        self.assertNotIn("all three rehearsal targets are gone", out)

    def test_a_rate_limited_read_is_not_read_as_gone(self):
        code, out = self.run_cleanup(get_status=1, get_says="gh: API rate limit exceeded (HTTP 403)")
        self.assertNotEqual(0, code, out)
        self.assertNotIn("all three rehearsal targets are gone", out)

    def test_a_refused_tag_delete_is_not_read_as_nothing_to_delete(self):
        code, out = self.run_cleanup(delete_status=1, delete_says="gh: Resource not accessible (HTTP 403)")
        self.assertNotEqual(0, code, out)
        self.assertIn("could not delete the tag", out)

    def test_a_missing_tag_is_read_as_nothing_to_delete(self):
        code, out = self.run_cleanup(delete_status=1, delete_says="Reference does not exist")
        self.assertEqual(0, code, out)
        self.assertIn("no rehearsal tag to delete", out)

    def test_a_refused_branch_delete_is_not_read_as_nothing_to_delete(self):
        code, out = self.run_cleanup(branch_delete_status=1,
                                     branch_delete_says="fatal: could not read Username")
        self.assertNotEqual(0, code, out)
        self.assertIn("could not delete the branch", out)

    def test_a_missing_branch_is_read_as_nothing_to_delete(self):
        code, out = self.run_cleanup(branch_delete_status=1,
                                     branch_delete_says="error: unable to delete 'builds-rehearsal': remote ref does not exist")
        self.assertEqual(0, code, out)
        self.assertIn("no rehearsal branch to delete", out)

    def test_a_broken_credential_on_the_branch_is_not_read_as_absent(self):
        code, out = self.run_cleanup(ls_status=128)
        self.assertNotEqual(0, code, "a failed ls-remote was read as an absent branch: " + out)
        self.assertIn("could not check branch", out)

    def test_a_branch_that_is_still_there_fails_the_step(self):
        code, out = self.run_cleanup(ls_output="abc123\trefs/heads/builds-rehearsal")
        self.assertNotEqual(0, code, out)
        self.assertIn("branch is still there", out)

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
