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
            name = [n for n in bundle.namelist() if n.endswith("fault.txt")
                    and n.startswith("root/")][0]
            payload = bundle.read(name).decode("utf-8")
        self.assertNotIn("Aasem", payload)
        self.assertIn("<home>", payload)

    def test_a_path_with_a_space_is_scrubbed_to_its_end(self):
        """D:\Work\my file\a.mp4 كان بيتحوّل لـ<path> وبيفضل " file\a.mp4" بعده."""
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)][0]
        with open(os.path.join(session, "run-3.txt"), "w", encoding="utf-8") as handle:
            handle.write("a: D:\\Work\\my file\\a.mp4\nb: /var/lib/My Dir/secret.srt\n")
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            name = [n for n in bundle.namelist() if n.endswith("run-3.txt")][0]
            payload = bundle.read(name).decode("utf-8")
        for tail in ("file", "a.mp4", "Dir", "secret.srt"):
            self.assertNotIn(tail, payload, "the tail of a path shipped: %r in %r" % (tail, payload))

    def test_a_free_text_file_is_refused_rather_than_shipped(self):
        """السجل بيحوّل النص لأعداد؛ الحزمة مش هتحمّل نص حر بدل السجل."""
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)][0]
        with open(os.path.join(session, "notes.txt"), "w", encoding="utf-8") as handle:
            handle.write("the file I was working on was called holiday-final.mp4\n")
        out = os.path.join(self.root, "bundle.zip")
        with self.assertRaises(session_bundle.BundleRefused) as caught:
            session_bundle.build(folder, out)
        self.assertIn("notes.txt", str(caught.exception))

    def test_the_text_log_beside_the_sessions_is_collected_once(self):
        """run-*.txt بيكتب جنب مجلدات الجلسات، مش جواها."""
        folder = self.session()
        with open(os.path.join(folder, "run-20261219.txt"), "w", encoding="utf-8") as handle:
            handle.write("started at /var/lib/subflow/x.srt\n")
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            names = bundle.namelist()
            manifest = json.loads(bundle.read("manifest.json"))
        self.assertIn("root/run-20261219.txt", names)
        listed = [entry["name"] for entry in manifest["files"]]
        self.assertEqual(len(listed), len(set(listed)), "the manifest lists a file twice: %s" % listed)

    def test_the_install_key_never_enters_a_bundle(self):
        """المفتاح بيخلي كل توكن قابل للعكس: لو دخل الحزمة، كل التنضيف بلا معنى."""
        folder = self.session()
        events.token(os.path.join(folder, "probe.txt"))   # بيكتب events.key جنب مجلدات الجلسات
        key_path = os.path.join(folder, "events.key")
        self.assertTrue(os.path.isfile(key_path), "the key was not written where expected")
        with open(key_path, "rb") as handle:
            key = handle.read().strip()
        self.assertTrue(key, "the key file is empty; the test would prove nothing")
        out = os.path.join(self.root, "bundle.zip")
        result = session_bundle.build(folder, out)
        self.assertGreater(result["files"], 0)
        with zipfile.ZipFile(out) as bundle:
            for name in bundle.namelist():
                payload = bundle.read(name)
                self.assertNotIn(key, payload,
                                 "the install key is inside %s" % name)

    def test_the_key_exclusion_is_one_place_and_it_holds(self):
        """الاستثناء في دالة واحدة، والاختبار على المكان ده نفسه.

        المسارين - مجلد الجلسة والمجلد اللي فوقه - بيمشوا على نفس الدالة، فلو
        الاستثناء اتحرك من هنا، الاتنين بيسيبوا المفتاح مع بعض.
        """
        folder = os.path.join(self.root, "one")
        os.makedirs(folder)
        with open(os.path.join(folder, "events.key"), "wb") as handle:
            handle.write(b"secret-key-bytes")
        with open(os.path.join(folder, "run-1.txt"), "w", encoding="utf-8") as handle:
            handle.write("started\n")
        found = session_bundle._collect(folder, "x/", [])
        names = [name for name, _path in found]
        self.assertEqual(names, ["x/run-1.txt"],
                         "the key joined the bundle, or a file went missing: %s" % names)

    def test_a_key_inside_a_session_folder_never_enters_the_bundle(self):
        """المفتاح جوا مجلد الجلسة نفسه، مش جنبه: المسار التاني من الاتنين."""
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)
                   if os.path.isdir(os.path.join(folder, name))][0]
        key = b"a-key-written-inside-the-session"
        with open(os.path.join(session, "events.key"), "wb") as handle:
            handle.write(key)
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            names = bundle.namelist()
            for name in names:
                self.assertNotIn(key, bundle.read(name),
                                 "the key inside the session folder is in %s" % name)
        self.assertFalse(any(name.endswith("events.key") for name in names),
                         "the key is a member of the bundle: %s" % names)

    def test_a_stacks_folder_beside_the_sessions_is_not_collected(self):
        """السجل بيكتب stacks جوا مجلد الجلسة، مش جنبه.

        المسار اللي فوق بينده نفس الدالة اللي بتقرا الجلسة، فلو الفرق ده مش
        مذكور في النداء، مجلد stacks جنب الجلسات بيتضمّن من غير ما حد يقرر.
        """
        folder = self.session()
        outside = os.path.join(folder, "stacks")
        os.makedirs(outside)
        with open(os.path.join(outside, "outside.txt"), "w", encoding="utf-8") as handle:
            handle.write("not written by the logger\n")
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            names = bundle.namelist()
        self.assertFalse(any("stacks/outside.txt" in name for name in names),
                         "a stacks folder beside the sessions joined the bundle: %s" % names)

    def test_a_stacks_folder_inside_a_session_is_collected(self):
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)
                   if os.path.isdir(os.path.join(folder, name))][0]
        inner = os.path.join(session, "stacks")
        os.makedirs(inner)
        with open(os.path.join(inner, "inside.txt"), "w", encoding="utf-8") as handle:
            handle.write("frame at /var/lib/subflow/x.py:1\n")
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            names = bundle.namelist()
        self.assertTrue(any(name.endswith("stacks/inside.txt") for name in names),
                        "a stacks file inside the session is missing: %s" % names)

    def test_the_manifest_says_how_many_lines_lost_more_than_a_path(self):
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)][0]
        with open(os.path.join(session, "run-4.txt"), "w", encoding="utf-8") as handle:
            handle.write("clean line with no path\n")
            handle.write("frame: D:\\Work\\my file\\a.mp4 at main\n")
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            manifest = json.loads(bundle.read("manifest.json"))
        entry = next(item for item in manifest["files"] if item["name"].endswith("run-4.txt"))
        self.assertEqual(entry["truncated_lines"], 1)
        self.assertEqual(manifest["truncated_lines"], 1)

    def test_the_cli_says_refused_and_exits_three(self):
        folder = self.session()
        with open(os.path.join(folder, "fault.txt"), "wb") as handle:
            handle.write(b"\xff\xfe\x00binary")
        out = os.path.join(self.root, "bundle.zip")
        code = session_bundle.main(["--session", folder, "--out", out])
        self.assertEqual(code, 3)
        self.assertFalse(os.path.exists(out))


    def test_an_absolute_path_outside_home_never_ships(self):
        """مسار مش تحت البيت ومش فيه Users: كان بيعدّي التنضيف والرفض ويدخل الحزمة."""
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)][0]
        with open(os.path.join(session, "run-1.txt"), "w", encoding="utf-8") as handle:
            handle.write("frame: /var/lib/subflow/secret.srt\n")
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out)
        with zipfile.ZipFile(out) as bundle:
            name = [n for n in bundle.namelist() if n.endswith("run-1.txt")][0]
            payload = bundle.read(name).decode("utf-8")
        self.assertNotIn("/var/lib", payload, "an absolute path shipped in the bundle")
        self.assertIn("<path>", payload)

    def test_a_file_the_bundle_cannot_classify_refuses_it(self):
        """allowlist بتتخطى اللي مش عارفاه = مفتوحة. لازم ترفض وتقول اسمه."""
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)][0]
        with open(os.path.join(session, "notes.bin"), "wb") as handle:
            handle.write(b"\x00unknown")
        out = os.path.join(self.root, "bundle.zip")
        with self.assertRaises(session_bundle.BundleRefused) as caught:
            session_bundle.build(folder, out)
        self.assertIn("notes.bin", str(caught.exception))
        self.assertFalse(os.path.exists(out), "a refused bundle was still written")

    def test_a_path_in_the_verdicts_is_scrubbed_too(self):
        folder = self.session()
        out = os.path.join(self.root, "bundle.zip")
        session_bundle.build(folder, out, {"row": {"where": "/opt/secret/file.py:12"}})
        with zipfile.ZipFile(out) as bundle:
            payload = bundle.read("verdicts.json").decode("utf-8")
        self.assertNotIn("/opt/secret", payload, "a path shipped inside the verdicts")
        self.assertIn("<path>", payload)

    def test_a_path_that_survives_the_scrub_refuses_the_bundle(self):
        """حزام تاني: لو التنضيف نفسه فشل، اللي فاضل بيوقف الحزمة."""
        from unittest.mock import patch
        folder = self.session()
        session = [os.path.join(folder, name) for name in os.listdir(folder)][0]
        with open(os.path.join(session, "run-2.txt"), "w", encoding="utf-8") as handle:
            handle.write("frame: /etc/secret.conf\n")
        out = os.path.join(self.root, "bundle.zip")
        with patch.object(session_bundle, "scrub_for_bundle", lambda text: text):
            with self.assertRaises(session_bundle.BundleRefused) as caught:
                session_bundle.build(folder, out)
        self.assertIn("run-2.txt", str(caught.exception))
        self.assertFalse(os.path.exists(out))

if __name__ == "__main__":
    unittest.main()
