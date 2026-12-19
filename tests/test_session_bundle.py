# -*- coding: utf-8 -*-
"""الحزمة: ملف واحد، ولا ملف خام مش مضمون إنه اتنضّف بيدخلها."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import events  # noqa: E402
import session_bundle  # noqa: E402


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.folder = os.path.join(self.root, "logs")
        os.makedirs(self.folder)
        events.stop_session()

    def tearDown(self):
        events.stop_session()
        shutil.rmtree(self.root, ignore_errors=True)

    def session(self, error=True):
        events.start_session(self.folder, version="4.0.0", source="tests", watchdog=False)
        with events.span("work"):
            if error:
                events.emit("ui.stalled", {"for_s": 5, "stacks": "stacks/x.txt",
                                           "top_frame": "probe.py:27 in block"}, lvl="error")
        events.end_session(0)
        return self.folder

    def test_a_bundle_carries_the_events_the_verdicts_and_the_failure_context(self):
        folder = self.session()
        out = os.path.join(self.root, "bundle.zip")
        result = session_bundle.build(folder, out, {"window.close": {"verdict": "unknown"}})
        self.assertEqual(result["failures"], 1)
        with zipfile.ZipFile(out) as bundle:
            names = bundle.namelist()
            self.assertTrue(any(name.endswith("events.jsonl") for name in names),
                            "no events file in the bundle: %s" % names)
            self.assertIn("manifest.json", names)
            self.assertIn("verdicts.json", names)
            self.assertIn("failure-1.md", names)
            manifest = json.loads(bundle.read("manifest.json"))
            self.assertTrue(all(entry["scrubbed"] for entry in manifest["files"]))
            self.assertEqual(json.loads(bundle.read("verdicts.json")),
                             {"window.close": {"verdict": "unknown"}})
            body = bundle.read("failure-1.md").decode("utf-8")
            self.assertIn("probe.py:27 in block", body)

    def test_a_dump_that_is_not_text_refuses_the_whole_bundle(self):
        """مفيش طريقة نضمن إن بايتات مش نص اتنضّفت، فالحزمة كلها بتترفض."""
        folder = self.session()
        with open(os.path.join(folder, "fault.txt"), "wb") as handle:
            handle.write(b"\x00\xff\xfe not text at all")
        out = os.path.join(self.root, "bundle.zip")
        with self.assertRaises(session_bundle.BundleRefused) as caught:
            session_bundle.build(folder, out)
        self.assertIn("fault.txt", str(caught.exception))
        self.assertIn("not UTF-8", str(caught.exception))
        self.assertFalse(os.path.exists(out), "a refused bundle was still written")

    def test_a_dump_whose_path_survives_the_scrub_refuses_the_bundle(self):
        folder = self.session()
        with open(os.path.join(folder, "fault.txt"), "w", encoding="utf-8") as handle:
            # مسار على شكل مستخدم ويندوز: لو التنضيف ما شالهوش، الملف مش آمن
            handle.write("frame: C:\\Users\\Aasem Emam\\Desktop\\a.mp4\n")
        out = os.path.join(self.root, "bundle.zip")
        # التنضيف بيعرف الشكل ده، فالحزمة بتتبني والمسار مش جواها
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            self.assertNotIn("Aasem", bundle.read("fault.txt").decode("utf-8"))
            self.assertIn("<home>", bundle.read("fault.txt").decode("utf-8"))

    def test_the_cli_says_refused_and_exits_three(self):
        folder = self.session()
        with open(os.path.join(folder, "fault.txt"), "wb") as handle:
            handle.write(b"\xff\xfe\x00binary")
        out = os.path.join(self.root, "bundle.zip")
        code = session_bundle.main(["--session", folder, "--out", out])
        self.assertEqual(code, 3)
        self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
