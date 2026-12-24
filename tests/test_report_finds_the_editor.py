# -*- coding: utf-8 -*-
"""The setup report and the feature give one answer about Subtitle Edit.

Door: bootstrap.py's report line. The report kept its own two paths while
video_clean.find_subtitle_edit searched three roots and two folder names, so a
machine with Subtitle Edit under LOCALAPPDATA was told "not installed" by a report
and then had the app find it and open it a minute later.

The machines below are built by pointing the same environment variables a real
Windows machine has at temporary folders, so the test runs anywhere.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import bootstrap
import subtitle_edit_path

ROOTS = ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")


class TheReportFindsWhatTheFeatureFinds(unittest.TestCase):
    def setUp(self):
        self.saved = dict((name, os.environ.get(name)) for name in ROOTS)
        self.folder = tempfile.mkdtemp(prefix="machine-")
        self.addCleanup(self.restore)
        # Every root empty to start with: a machine with no editor anywhere.
        for name in ROOTS:
            empty = os.path.join(self.folder, "empty", name)
            os.makedirs(empty)
            os.environ[name] = empty

    def restore(self):
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(self.folder, True)

    def editor_at(self, root, folder="Subtitle Edit"):
        """Put an editor under one root and return its path."""
        where = os.path.join(self.folder, root, folder)
        os.makedirs(where)
        exe = os.path.join(where, "SubtitleEdit.exe")
        with open(exe, "wb") as handle:
            handle.write(b"not a real exe")
        os.environ[root] = os.path.join(self.folder, root)
        return exe

    def test_an_editor_under_local_app_data_is_reported_installed(self):
        """The place only the feature's search knows. Red on the report's own list."""
        exe = self.editor_at("LOCALAPPDATA")
        self.assertEqual(exe, bootstrap.subtitle_edit())
        self.assertIn("OK", bootstrap.subtitle_edit_line(),
                      "the report says Subtitle Edit is not installed on a machine "
                      "where it is, in the place the feature looks")

    def test_an_editor_under_program_files_is_still_reported_installed(self):
        exe = self.editor_at("ProgramFiles")
        self.assertEqual(exe, bootstrap.subtitle_edit())
        self.assertIn("OK", bootstrap.subtitle_edit_line())

    def test_the_other_folder_name_is_found_too(self):
        """A portable copy unpacks to SubtitleEdit, without the space."""
        exe = self.editor_at("ProgramFiles", folder="SubtitleEdit")
        self.assertEqual(exe, bootstrap.subtitle_edit())

    def test_a_machine_without_one_says_so(self):
        self.assertEqual("", bootstrap.subtitle_edit())
        self.assertIn("--", bootstrap.subtitle_edit_line())

    def test_no_other_module_keeps_its_own_list_of_those_paths(self):
        """One list means one list: a second copy anywhere is the same defect again.

        Read as source text, which is a proxy for behaviour - what it can catch is the
        copy being written, which is how this went wrong: bootstrap had two paths of
        its own and the feature had a sweep.
        """
        import glob
        holders = []
        for path in (glob.glob(os.path.join(ROOT, "*.py"))
                     + glob.glob(os.path.join(ROOT, "tools", "*.py"))):
            if os.path.basename(path) == "subtitle_edit_path.py":
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                if "SubtitleEdit.exe" in handle.read():
                    holders.append(os.path.basename(path))
        self.assertEqual([], holders,
                         "these modules keep their own search for Subtitle Edit: "
                         + ", ".join(holders))

    def test_the_module_imports_with_nothing_else_present(self):
        """The one file the report can rely on before anything is installed.

        Copied alone into an empty folder and imported there in isolated mode, so an
        import of any other app module - tkinter, ui, video_clean - would fail this.
        That is the whole reason the search does not live in video_clean: this module
        has to work on a machine where the app's files are not there yet.
        """
        alone = tempfile.mkdtemp(prefix="alone-")
        self.addCleanup(shutil.rmtree, alone, True)
        shutil.copy(os.path.join(ROOT, "subtitle_edit_path.py"), alone)
        # No PYTHONPATH and the empty folder as the working directory, so the only
        # module on the path is the copy: anything this file imported from the app
        # would not be found.
        environ = dict(os.environ)
        environ.pop("PYTHONPATH", None)
        done = subprocess.run(
            [sys.executable, "-c",
             "import subtitle_edit_path; print(subtitle_edit_path.find())"],
            cwd=alone, env=environ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stdout)
        self.assertNotIn("Traceback", done.stdout)

    def test_the_report_and_the_feature_run_one_search(self):
        """Not the same result on this machine: the same function.

        Two functions that agree today are two lists waiting to drift, which is what
        this whole file is about.
        """
        try:
            import video_clean
        except BaseException as error:  # SystemExit included: it exits on a bad install
            self.skipTest("video_clean cannot be imported here (%s: %s), so the identity "
                          "of its search cannot be checked on this machine"
                          % (type(error).__name__, error))
        self.assertIs(video_clean.find_subtitle_edit, subtitle_edit_path.find)


if __name__ == "__main__":
    unittest.main(verbosity=2)
