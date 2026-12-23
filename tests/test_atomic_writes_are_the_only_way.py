# -*- coding: utf-8 -*-
"""كاتب جديد ما يعديش من غير ما حد ياخد باله.

The rule is only as good as its coverage: a writer added next month that opens
its destination with "w" would be exactly the defect this branch removes, and
nothing in the suite would go red. So the tree is read here, not the writers:
every direct text write in a shipped module must be in the allowlist below with
a reason, and an allowlist entry that no longer matches anything fails too, so
the list cannot rot into decoration.
"""
import json
import os
import re
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import project  # noqa: E402

# `open(...)` as a call, not `set_open(...)` or `os.fdopen(...)`.
DIRECT_WRITE = re.compile(r"(?<![.\w])open\s*\([^)]*[\"'][^\"']*w[^\"']*[\"']")

# file -> [(snippet, why it is allowed to write its destination directly)]
ALLOWED = {
    "e2e_smoke.py": [
        ("with open(path, \"w\", encoding=\"utf-8\")", "the smoke run's own scratch subtitle"),
        ("with open(text_path, \"w\", encoding=\"utf-8\")", "the smoke run's own scratch text"),
    ],
    "events.py": [
        ("with open(path, \"w\", encoding=\"utf-8\")", "the app's own event log, not a person's file"),
    ],
    "hymt3.py": [
        ("with open(tmp, \"w\", encoding=\"utf-8\")", "the model manifest, staged beside itself"),
    ],
    "musicpack.py": [
        ("with wave.open(path, \"wb\")", "a generated audio pack, binary"),
    ],
    "project.py": [
        ("with open(path, \"w\", encoding=\"utf-8\", newline=\"\\n\")",
         "save(atomic=False), the explicit non-atomic escape hatch; no caller in the tree"),
    ],
    "project_session.py": [
        ("with open(tmp, \"w\", encoding=\"utf-8\")", "a temp beside the session file"),
    ],
    "resume_marker.py": [
        ("with open(temp, \"w\", encoding=\"utf-8\")", "the resume marker, regenerable by design"),
    ],
    "selftest.py": [
        ("open(srt, \"w\", encoding=\"utf-8\")", "the self-test's own scratch subtitle"),
    ],
    "subflow_qt/cue_preview.py": [
        ("open(log_path, \"w\", encoding=\"utf-8\"", "the preview log"),
    ],
    "subflow_qt/session_store.py": [
        ("os.fdopen(handle, \"w\", encoding=\"utf-8\")", "a tempfile handle the store made itself"),
    ],
    "subflow_qt/theme.py": [
        ("with open(path, \"w\", encoding=\"utf-8\")", "the theme settings file"),
    ],
    "translate.py": [
        ("with open(path, \"w\", encoding=\"utf-8\")",
         "the download sidecar, which a broken write already degrades from by design"),
    ],
    "updates.py": [
        ("with open(temp, \"wb\")", "a binary temp for the updater"),
    ],
    "video_clean.py": [
        ("with open(temp_path, \"w\", encoding=\"utf-8\")", "a temp the function made itself"),
        ("with open(cache_path, \"w\", encoding=\"utf-8\")", "the audio cache, regenerable"),
        ("os.fdopen(handle, \"w\", encoding=\"utf-8\")", "a tempfile handle the writer made itself"),
    ],
}


def shipped_modules():
    names = [name for name in os.listdir(ROOT)
             if name.endswith(".py") and os.path.isfile(os.path.join(ROOT, name))]
    package = os.path.join(ROOT, "subflow_qt")
    names += [os.path.join("subflow_qt", name) for name in os.listdir(package)
              if name.endswith(".py")]
    # The allowlist is keyed with forward slashes; Windows reports backslashes.
    return sorted(name.replace(os.sep, "/") for name in names)


class DirectWriteInventoryTest(unittest.TestCase):
    def test_every_direct_write_is_allowed_with_a_reason(self):
        unexplained = []
        for name in shipped_modules():
            if name == "atomic_write.py":
                continue          # the rule itself writes the temp file
            allowed = ALLOWED.get(name, [])
            with open(os.path.join(ROOT, name.replace("/", os.sep)), encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    if not DIRECT_WRITE.search(line):
                        continue
                    if any(snippet in line for snippet, _why in allowed):
                        continue
                    unexplained.append("%s:%d %s" % (name, number, line.strip()))
        self.assertEqual(unexplained, [],
                         "a direct write to a destination outside atomic_write: %s"
                         % "\n".join(unexplained))

    def test_every_allowlist_entry_still_matches_something(self):
        stale = []
        for name, entries in ALLOWED.items():
            path = os.path.join(ROOT, name.replace("/", os.sep))
            if not os.path.isfile(path):
                stale.append("%s (file is gone)" % name)
                continue
            with open(path, encoding="utf-8") as handle:
                lines = handle.readlines()
            for snippet, why in entries:
                if not any(snippet in line for line in lines):
                    stale.append("%s: %r (%s)" % (name, snippet, why))
        self.assertEqual(stale, [], "allowlist entries that match nothing: %s" % stale)

    def test_every_allowlist_entry_says_why(self):
        for name, entries in ALLOWED.items():
            for snippet, why in entries:
                self.assertTrue(why.strip(), "%s: %r has no reason" % (name, snippet))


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
