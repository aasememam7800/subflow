# -*- coding: utf-8 -*-
import json
import os
import shutil
import tempfile
import unittest

import check_release

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LicenseGateTests(unittest.TestCase):
    def test_repo_passes_license_gate(self):
        self.assertEqual(check_release.license_problems(ROOT), [])

    def test_ffmpeg_manifest_pinned(self):
        with open(os.path.join(ROOT, "ffmpeg.json"), encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertEqual(manifest["version"], "9.1")
        self.assertEqual(len(manifest["sha256"]), 64)
        self.assertIn("LICENSE", manifest["ship_files"])

    def test_missing_license_text_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            for rel in ("ffmpeg.json", "THIRD_PARTY_LICENSES.md", "subflow.spec",
                        "subflow_qt.spec", "build_exe.bat",
                        os.path.join(".github", "workflows", "build-windows.yml"),
                        os.path.join("licenses", "README.md"),
                        os.path.join("licenses", "LGPL-3.0.txt"),
                        os.path.join("licenses", "Apache-2.0.txt")):
                dst = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy(os.path.join(ROOT, rel), dst)
            problems = check_release.license_problems(tmp)
            self.assertTrue(any("GPL-3.0" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
