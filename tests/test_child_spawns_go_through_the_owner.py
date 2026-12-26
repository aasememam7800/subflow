# -*- coding: utf-8 -*-
"""مافيش عملية بتتولد بره المالك من غير ما حد ياخد باله.

الإصلاح في childproc بيشتغل على أي طفل بيعدي من `spawn`: المجموعة بتتسجل وقت
الولادة، والقتل بيمشي على المجموعة المسجلة. طفل بيتولد بـPopen على طول بره
childproc بيعدي من الإصلاح كله ويرجع نفس العيب بعد شهر، ومفيش حاجة في التستات
هتحمر. فالشجرة بتتقري هنا بـast، وكل spawn بيتربط بالدالة اللي هو جواها وبعدد:
دالة مسموحة بتطلع spawn تاني بيتغير عددها والتست بيفشل - وده حاجة البحث عن نص
مش بيشوفها.

الرفض في الاتجاهين: spawn مش في القائمة بيفشل ويقول file:line، وسطر في القائمة
مالوش spawn بقى بيفشل برضه - عشان القائمة تفضل وصف الشجرة، مش أرشيف.
"""
import ast
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SPAWN_NAMES = {"Popen", "run", "call", "check_output", "check_call"}

# (file, function) -> (how many spawns it has, why that is allowed)
ALLOWED = {
    # المالك نفسه: المكان الوحيد اللي الطفل بيتولد فيه للتطبيق.
    ("childproc.py", "spawn"): (1, "the owner itself: the one place an app child is created"),
    # أوامر بتتنفذ وتستنى نتيجتها، ومفيش إلغاء بيمشي عليها وهي شغالة.
    ("bootstrap.py", "run"): (1, "the bootstrap's single command, awaited with its output captured"),
    ("check_release.py", "rule_selftest"): (1, "a release check running one script and waiting for its exit"),
    ("delivery_qa.py", "probe_burned"): (1, "a probe of the produced file, awaited"),
    ("delivery_qa.py", "_render_batch"): (1, "the QA render batch, awaited with a timeout"),
    ("e2e_smoke.py", "_run"): (1, "the smoke run's own command, awaited"),
    ("firstrun.py", "_pip_install"): (1, "the optional pack's pip install, read line by line; no run cancels it"),
    ("hymt3.py", "_port_owner_pid"): (1, "a netstat read to find who holds the port, awaited"),
    ("musicpack.py", "_quick"): (1, "the pack's quick version probe, awaited with a timeout"),
    ("qc.py", "speech_seconds"): (1, "a duration probe, awaited with a 120s timeout"),
    ("qc.py", "slice_audio"): (1, "an ffmpeg slice, awaited with a 120s timeout"),
    ("selftest.py", "run"): (1, "the app self-test running one command and waiting"),
    ("video_clean.py", "probe_audio_offset"): (1, "an ffprobe probe, awaited"),
    ("video_clean.py", "video_track"): (1, "an ffprobe probe, awaited"),
    ("video_clean.py", "audio_codecs"): (1, "an ffprobe probe, awaited"),
    ("video_clean.py", "chosen_audio_track"): (1, "an ffprobe probe, awaited"),
    ("video_clean.py", "probe_video"): (1, "an ffmpeg probe, awaited"),
    ("video_clean.py", "run_selftest"): (1, "a tool version probe, awaited"),
    # قاتلات: بتنادي على قتل، مش بتولّد شغل.
    ("video_clean.py", "_end_process"): (1, "the Windows kill path itself, on the process it was handed"),
    # قاذفات: بتسلّم الملف لبرنامج تاني وتخرج، ومش شغل التطبيق بيلغيه.
    ("video_clean.py", "open_folder"): (1, "a launcher: hands the folder to the desktop and exits"),
    ("video_clean.py", "open_folder_path"): (1, "a launcher: hands the folder to the desktop and exits"),
    ("video_clean.py", "worker"): (1, "a launcher: hands the output folder to the desktop and exits"),
    ("video_clean.py", "open_in_subtitle_edit"): (1, "a launcher: hands the file to Subtitle Edit and exits"),
    ("video_clean.py", "open_video_in_subtitle_edit"): (1, "a launcher: hands the file to Subtitle Edit and exits"),
    ("video_clean.py", "open_path_in_subtitle_edit"): (1, "a launcher: hands the file to Subtitle Edit and exits"),
    ("video_clean.py", "open_both_in_subtitle_edit"): (2, "a launcher: hands the pair to Subtitle Edit and exits"),
    ("video_clean.py", "open_both"): (2, "a launcher: hands the pair to Subtitle Edit and exits"),
    ("video_clean.py", "install_tools_window"): (1, "the tool installer console, which runs to completion on its own"),
    # المسار القديم: بيولّد بنفسه وبيقتل بنفسه، ولسه بيحل المجموعة وقت القتل.
    ("video_clean.py", "_run_cmd"): (1, "the pre-owner runner: it sets its own group and _end_process kills it, still resolving the group at kill time; moving it onto the owner is its own change"),
    # أدوات مطوّرين: بتشتغل على الجهاز وقت التطوير، مش جوه التطبيق.
    ("tools/capability_parity.py", "git"): (1, "a git read for the parity gate, awaited"),
    ("tools/capability_parity.py", "extract_ref"): (1, "a git archive read, awaited"),
    ("tools/check_upgrade.py", "shortcut_target"): (1, "a PowerShell read of a shortcut's target, awaited with a 60s timeout; the upgrade check is a build tool, not the app"),
    ("tools/ci_identity.py", "git"): (1, "a git read for the CI gate, awaited"),
    ("tools/ci_scope.py", "_git"): (1, "a git read for the CI gate, awaited"),
    ("tools/coverage_audit.py", "media_duration"): (1, "an ffprobe duration read, awaited"),
    ("tools/docs_truth.py", "commit_exists"): (1, "a git read for the docs gate, awaited"),
    ("tools/docs_truth.py", "commit_message"): (1, "a git read for the docs gate, awaited"),
    ("tools/docs_truth.py", "is_ancestor"): (3, "git reads for the docs gate, awaited"),
    ("tools/merge_symbols.py", "git"): (1, "a git read for the merge gate, awaited"),
    ("tools/merge_symbols.py", "blob"): (1, "a git read for the merge gate, awaited"),
    ("tools/merge_symbols.py", "merge_base"): (1, "a git read for the merge gate, awaited"),
    ("tools/merge_symbols.py", "is_ancestor"): (1, "a git read for the merge gate, awaited"),
    ("tools/merge_symbols.py", "main"): (1, "a git read for the merge gate, awaited"),
    ("tools/merge_tree_gate.py", "git"): (1, "a git read for the merge gate, awaited"),
    ("tools/preview_e2e.py", "make_fixtures"): (2, "the preview harness building its own fixtures, awaited"),
    ("tools/preview_e2e.py", "main"): (1, "the preview harness recording the screen, which it stops itself"),
    ("tools/run_tests.py", "_git"): (1, "a git read for the test runner, awaited"),
    ("tools/run_tests.py", "kill_tree"): (1, "the test runner's own Windows kill, on the child it spawned"),
    ("tools/run_tests.py", "run_one_in_child"): (1, "the test runner's child, which its own kill_tree owns"),
    ("tools/verdict_gate.py", "_run_git"): (1, "a git read for the verdict gate, awaited"),
    ("tools/version_ahead.py", "base_version"): (1, "a git read for the version gate, awaited: the base's number"),
    ("tools/version_stamp.py", "tags_at_head"): (1, "a git read for the version stamp, awaited"),
}


def _from_subprocess_names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "subprocess":
            for alias in node.names:
                names.add(alias.asname or alias.name)
    return names


def _is_spawn(call, from_subprocess):
    function = call.func
    if isinstance(function, ast.Attribute) and function.attr in SPAWN_NAMES \
            and isinstance(function.value, ast.Name) and function.value.id == "subprocess":
        return True
    return isinstance(function, ast.Name) and function.id in SPAWN_NAMES \
        and function.id in from_subprocess


def spawns(source):
    """[(function name, line number)] for every child this module creates."""
    tree = ast.parse(source)
    from_subprocess = _from_subprocess_names(tree)
    found = []

    def walk(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk(child, child.name)
            else:
                if isinstance(child, ast.Call) and _is_spawn(child, from_subprocess):
                    found.append((scope, child.lineno))
                walk(child, scope)

    walk(tree, "<module>")
    return found


def walked_modules(root):
    """كل ملف بايثون في الشجرة: الجذر، والحزمة، وأدوات المطوّرين."""
    names = [name for name in os.listdir(root)
             if name.endswith(".py") and os.path.isfile(os.path.join(root, name))]
    for folder in ("subflow_qt", "tools"):
        path = os.path.join(root, folder)
        if os.path.isdir(path):
            names += [os.path.join(folder, name) for name in os.listdir(path)
                      if name.endswith(".py")]
    return sorted(name.replace(os.sep, "/") for name in names)


def census(root, allowed):
    """كل spawn مش في القائمة، وكل سطر في القائمة مالهوش spawn."""
    problems = []
    seen = set()
    for name in walked_modules(root):
        with io.open(os.path.join(root, name.replace("/", os.sep)), encoding="utf-8") as handle:
            source = handle.read()
        counts = {}
        for scope, line in spawns(source):
            counts[scope] = counts.get(scope, 0) + 1
            key = (name, scope)
            if key not in allowed:
                problems.append("%s:%d starts a child inside %s(), which is not in the allowlist"
                                % (name, line, scope))
        for (file_name, scope), (expected, _why) in allowed.items():
            if file_name != name:
                continue
            seen.add((file_name, scope))
            actual = counts.get(scope, 0)
            if actual != expected:
                problems.append("%s: %s() has %d child spawn(s), the allowlist says %d"
                                % (name, scope, actual, expected))
    present = set(walked_modules(root))
    for file_name, scope in sorted(set(allowed) - seen):
        if file_name in present:
            problems.append("%s: %s() is allowlisted but no longer exists"
                            % (file_name, scope))
        else:
            problems.append("%s: %s() is allowlisted but the file is gone"
                            % (file_name, scope))
    return problems


class CensusTest(unittest.TestCase):
    def test_the_tree_has_no_child_outside_the_owner_that_nobody_explained(self):
        self.assertEqual(census(ROOT, ALLOWED), [])

    def test_a_new_spawn_is_caught_and_named_by_file_and_line(self):
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        shutil.copyfile(os.path.join(ROOT, "events.py"), os.path.join(scratch, "events.py"))
        with io.open(os.path.join(scratch, "events.py"), "a", encoding="utf-8") as handle:
            handle.write("\n\ndef _extra_child(cmd):\n"
                         "    return subprocess.Popen(cmd)\n")
        problems = census(scratch, ALLOWED)
        self.assertTrue(any("events.py:" in problem and "_extra_child()" in problem
                            for problem in problems),
                        "the census missed a new spawn: %r" % (problems,))

    def test_a_second_spawn_in_an_allowed_function_is_caught(self):
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        path = os.path.join(scratch, "qc.py")
        shutil.copyfile(os.path.join(ROOT, "qc.py"), path)
        with io.open(path, encoding="utf-8") as handle:
            lines = handle.readlines()
        for index, line in enumerate(lines):
            if line.startswith("def speech_seconds("):
                lines.insert(index + 1, "    subprocess.run(['ffprobe'])\n")
                break
        else:
            self.fail("qc.py no longer has speech_seconds, so this test proves nothing")
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.writelines(lines)
        problems = census(scratch, ALLOWED)
        self.assertTrue(
            any("speech_seconds() has 2 child spawn(s), the allowlist says 1" in problem
                for problem in problems),
            "the count did not catch a second spawn in an allowed function: %r" % (problems,))

    def test_an_allowlist_row_whose_spawn_is_gone_is_caught(self):
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        path = os.path.join(scratch, "qc.py")
        shutil.copyfile(os.path.join(ROOT, "qc.py"), path)
        with io.open(path, encoding="utf-8") as handle:
            lines = handle.readlines()
        # remove the probe in speech_seconds by name, so the row is what goes stale
        text = "".join(lines)
        start = text.index("def speech_seconds(")
        end = text.index("\ndef ", start + 1)
        body = text[start:end]
        probe = [line for line in body.splitlines(True) if "subprocess.run(" in line]
        self.assertTrue(probe, "speech_seconds no longer spawns, so this test proves nothing")
        text = text[:start] + body.replace("subprocess.run(", "_no_spawn(", 1) + text[end:]
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        problems = census(scratch, ALLOWED)
        self.assertTrue(
            any("speech_seconds() has 0 child spawn(s)" in problem
                or "speech_seconds() is allowlisted but no longer" in problem
                for problem in problems),
            "a stale allowlist row was not caught: %r" % (problems,))

    def test_an_allowlist_row_for_a_file_that_is_gone_is_caught(self):
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        shutil.copyfile(os.path.join(ROOT, "qc.py"), os.path.join(scratch, "qc.py"))
        problems = census(scratch, {("gone_module.py", "run"): (1, "a row for a file that is gone")})
        self.assertTrue(any("gone_module.py: run() is allowlisted but the file is gone" in problem
                            for problem in problems),
                        "a row for a missing file was not caught: %r" % (problems,))

    def test_every_allowlist_entry_says_why(self):
        for key, (count, why) in ALLOWED.items():
            self.assertTrue(why.strip(), "%r has no reason" % (key,))
            self.assertIsInstance(count, int)
            self.assertGreaterEqual(count, 1)
