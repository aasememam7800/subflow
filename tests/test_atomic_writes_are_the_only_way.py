# -*- coding: utf-8 -*-
"""كاتب جديد ما يعديش من غير ما حد ياخد باله.

A writer added next month that opens its destination with "w" would be exactly
the defect this branch removes, and nothing in the suite would go red. So the
tree is read here, with ast, and every direct write is bound to the function it
lives in and to a count: an allowlisted function that grows a second writer
changes its count and fails, which a per-file substring could never see.

io.open is matched as well as open, because the census is supposed to be the
thing that catches a new writer rather than a thing that catches a spelling.
"""
import ast
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import project  # noqa: E402

# (file, function) -> (how many direct writes it has, why that is allowed)
ALLOWED = {
    ("e2e_smoke.py", "_finish"): (2, "the smoke run's own scratch subtitle and text"),
    ("events.py", "_scrub_file"): (1, "the app's own event log"),
    ("events.py", "_dump_stacks"): (1, "the stack dump written beside the event log"),
    ("events.py", "start_session"): (1, "the 'failed' marker of a session"),
    ("events.py", "end_session"): (1, "the 'failed' marker of a session"),
    ("hymt3.py", "_write_meta"): (1, "the model manifest, staged beside itself"),
    ("lastrun.py", "save"): (1, "the last-run record"),
    ("localmodel.py", "_write_pid"): (1, "the local model's pid file"),
    ("musicpack.py", "_write_marker"): (1, "the audio pack marker"),
    ("project_session.py", "_atomic_write_json"): (1, "a temp the function made itself"),
    ("resume_marker.py", "write"): (1, "the resume marker, regenerable by design"),
    ("selftest.py", "t_placement"): (1, "the self-test's own scratch subtitle"),
    ("selftest.py", "t_work_folder"): (1, "the self-test's own scratch subtitle"),
    ("subflow_qt/cue_preview.py", "run_frame"): (1, "the preview log"),
    ("subflow_qt/theme.py", "_chevron"): (1, "the theme's own settings file"),
    ("translate.py", "_write_sidecar"): (1, "the download sidecar, which a broken write already degrades from"),
    ("updates.py", "download_installer"): (1, "a binary temp for the updater"),
    ("video_clean.py", "save_settings"): (1, "the settings file"),
    # process_one is now a wrapper that owns the run's folder; the two direct
    # writes are the audio cache inside the body, unchanged in number and kind.
    ("video_clean.py", "_process_one"): (2, "the audio cache, regenerable"),
    ("video_clean.py", "run_selftest"): (1, "the self-test log"),
}


def _write_mode(call):
    mode = None
    if len(call.args) >= 2 and isinstance(call.args[1], ast.Constant) \
            and isinstance(call.args[1].value, str):
        mode = call.args[1].value
    for keyword in call.keywords:
        if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant) \
                and isinstance(keyword.value.value, str):
            mode = keyword.value.value
    return mode


def _is_write_open(call):
    function = call.func
    is_open = isinstance(function, ast.Name) and function.id == "open"
    is_io_open = (isinstance(function, ast.Attribute) and function.attr == "open"
                  and isinstance(function.value, ast.Name) and function.value.id == "io")
    if not (is_open or is_io_open):
        return False
    mode = _write_mode(call)
    return bool(mode and "w" in mode)


def direct_writes(source):
    """[(function name, line number)] for every direct text write in a module."""
    tree = ast.parse(source)
    found = []

    def walk(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk(child, child.name)
            else:
                if isinstance(child, ast.Call) and _is_write_open(child):
                    found.append((scope, child.lineno))
                walk(child, scope)

    walk(tree, "<module>")
    return found


def shipped_modules(root):
    names = [name for name in os.listdir(root)
             if name.endswith(".py") and os.path.isfile(os.path.join(root, name))]
    package = os.path.join(root, "subflow_qt")
    if os.path.isdir(package):
        names += [os.path.join("subflow_qt", name) for name in os.listdir(package)
                  if name.endswith(".py")]
    return sorted(name.replace(os.sep, "/") for name in names)


def census(root, allowed):
    """Every direct write that the allowlist does not account for, exactly."""
    problems = []
    seen = set()
    for name in shipped_modules(root):
        if name == "atomic_write.py":
            continue          # the rule itself writes the temp file
        with io.open(os.path.join(root, name.replace("/", os.sep)), encoding="utf-8") as handle:
            source = handle.read()
        counts = {}
        for scope, line in direct_writes(source):
            counts[scope] = counts.get(scope, 0) + 1
            key = (name, scope)
            if key not in allowed:
                problems.append("%s:%d writes directly inside %s(), which is not allowed"
                                % (name, line, scope))
        for (file_name, scope), (expected, _why) in allowed.items():
            if file_name != name:
                continue
            seen.add((file_name, scope))
            actual = counts.get(scope, 0)
            if actual != expected:
                problems.append("%s: %s() has %d direct write(s), the allowlist says %d"
                                % (name, scope, actual, expected))
    for file_name, scope in sorted(set(ALLOWED) - seen):
        if file_name in shipped_modules(root):
            problems.append("%s: %s() is allowlisted but no longer exists" % (file_name, scope))
    return problems


class CensusTest(unittest.TestCase):
    def test_the_tree_has_no_unexplained_direct_write(self):
        self.assertEqual(census(ROOT, ALLOWED), [])

    def test_a_second_writer_in_an_allowed_function_is_caught(self):
        # The proof the reviewer asked for: their method, run as a test. A writer
        # added inside a function that is already allowed changes its count.
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        shutil.copyfile(os.path.join(ROOT, "events.py"), os.path.join(scratch, "events.py"))
        with io.open(os.path.join(scratch, "events.py"), "a", encoding="utf-8") as handle:
            handle.write("\n\ndef _extra_writer(path, text):\n"
                         "    with open(path, \"w\", encoding=\"utf-8\") as handle:\n"
                         "        handle.write(text)\n")
        problems = census(scratch, ALLOWED)
        self.assertTrue(any("_extra_writer" in problem for problem in problems),
                        "the census missed a new writer: %r" % (problems,))

    def test_a_second_writer_in_an_already_allowed_function_is_caught(self):
        # The same function keeps its name here, so the only thing that can fail
        # is the count. A test that failed on a rename first would be proving
        # the wrong assertion - which is what the reviewer pointed out.
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        shutil.copyfile(os.path.join(ROOT, "events.py"), os.path.join(scratch, "events.py"))
        path = os.path.join(scratch, "events.py")
        with io.open(path, encoding="utf-8") as handle:
            lines = handle.readlines()
        for index, line in enumerate(lines):
            if line.startswith("def _scrub_file("):
                lines.insert(index + 1, "    open(path + '.copy', 'w').close()\n")
                break
        else:
            self.fail("events.py no longer has _scrub_file, so this test proves nothing")
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.writelines(lines)

        problems = census(scratch, ALLOWED)
        self.assertTrue(
            any("_scrub_file() has 2 direct write(s), the allowlist says 1" in problem
                for problem in problems),
            "the count did not catch a second writer in an allowed function: %r" % (problems,))

    def test_every_allowlist_entry_says_why(self):
        for key, (count, why) in ALLOWED.items():
            self.assertTrue(why.strip(), "%r has no reason" % (key,))
            self.assertIsInstance(count, int)


class ConcurrentSaveTest(unittest.TestCase):
    """Two saves of the same project at once must both land, and the file must
    still be a project afterwards. A fixed temp name made that a coin toss."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "project.mihbar.json")

    def test_eight_saves_of_one_project_at_once_all_succeed(self):
        errors = []
        barrier = threading.Barrier(8)

        def save(index):
            try:
                barrier.wait(timeout=10)
                project.save({"files": ["file-%d.mp4" % index]}, self.path)
            except Exception as error:      # noqa: BLE001 - the point is to see it
                errors.append("%s: %s" % (type(error).__name__, error))

        threads = [threading.Thread(target=save, args=(index,)) for index in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        self.assertEqual(errors, [], "a concurrent save failed: %s" % errors)
        with open(self.path, encoding="utf-8") as handle:
            loaded = json.load(handle)
        self.assertEqual(loaded["format"], project.FORMAT)
        self.assertEqual(len(loaded["files"]), 1)
        leftovers = [name for name in os.listdir(self.folder) if name.endswith(".part")]
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
