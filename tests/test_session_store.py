# -*- coding: utf-8 -*-
"""جلسة الشاشة: كتابة ذرّية، ملف تالف يفضل مكانه، واسترجاع ما بيبدأش شغل."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from subflow_qt import session_store


class Entry(object):
    def __init__(self, path, state="waiting", live=None):
        self.path = path
        self.state = state
        self.srt = self.txt = self.translated = self.burned = ""
        self.language = "ar"
        self.rows = 0
        self.phase = ""
        self.live = list(live or [])


class SessionStoreTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.path = session_store.session_path(self.home)

    def video(self, name):
        """ملف حقيقي: الاسترجاع بيسأل القرص، فالمسار الوهمي بيتحسب ناقص."""
        full = os.path.join(self.home, name)
        with open(full, "wb") as handle:
            handle.write(b"x")
        return full

    def test_a_queue_round_trips_with_its_live_rows(self):
        files = [Entry(self.video("a.mp4"), "done"), Entry(self.video("b.mp4"), "running",
                                                      [(0.0, 1.0, "one")])]
        data = session_store.snapshot(files, "transcribe", {"src": "auto"}, 1)
        self.assertTrue(session_store.save(self.path, data))
        loaded, why = session_store.load(self.path)
        self.assertEqual("", why)
        entries, index, missing = session_store.restore(loaded)
        self.assertEqual(1, index)
        self.assertEqual(0, missing)
        self.assertEqual([self.video("a.mp4"), self.video("b.mp4")],
                         [item["path"] for item in entries])
        self.assertEqual([(0.0, 1.0, "one")], entries[1]["live"])

    def test_a_file_that_was_running_comes_back_waiting(self):
        data = session_store.snapshot([Entry(self.video("b.mp4"), "running", [(0.0, 1.0, "one")])])
        entries, _index, _missing = session_store.restore(data)
        self.assertEqual("waiting", entries[0]["state"],
                         "restore must never bring a file back in the running state")

    def test_a_corrupt_file_loads_empty_and_stays_on_disk(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write('{"version": 1, "files": [')
        loaded, why = session_store.load(self.path)
        self.assertIsNone(loaded)
        self.assertEqual("unreadable", why)
        self.assertTrue(os.path.exists(self.path), "the unreadable file was deleted")

    def test_a_failed_write_leaves_the_previous_file_intact(self):
        good = session_store.snapshot([Entry(self.video("a.mp4"))])
        self.assertTrue(session_store.save(self.path, good))
        with open(self.path, encoding="utf-8") as handle:
            before = handle.read()

        # set مش بيتحوّل لـJSON: الكتابة بتفشل في النص، والملف القديم يفضل
        self.assertFalse(session_store.save(self.path, {"version": 1, "files": {1, 2}}))
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(before, handle.read())

    def test_a_different_version_is_not_restored(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"version": 99, "files": []}, handle)
        loaded, why = session_store.load(self.path)
        self.assertIsNone(loaded)
        self.assertEqual("version", why)

    def test_a_missing_file_is_counted_and_not_invented(self):
        data = session_store.snapshot([Entry(os.path.join(self.home, "gone.mp4")),
                                       Entry(self.video("keep.mp4"))])
        entries, _index, missing = session_store.restore(data)
        self.assertEqual(1, missing)
        self.assertEqual([self.video("keep.mp4")], [item["path"] for item in entries])

    def test_no_file_is_not_an_error(self):
        loaded, why = session_store.load(os.path.join(self.home, "nope.json"))
        self.assertIsNone(loaded)
        self.assertEqual("missing", why)


if __name__ == "__main__":
    unittest.main()
