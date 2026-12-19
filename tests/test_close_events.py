# -*- coding: utf-8 -*-
"""سطور الإغلاق: خمس حقائق، كل واحدة سطر، ومفيش سطر من غير جلسة مفتوحة."""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import events  # noqa: E402
from subflow_qt import closelog  # noqa: E402


def records(folder):
    found = []
    if not os.path.isdir(folder):
        return found
    for name in sorted(os.listdir(folder)):
        if name == "events.jsonl" or (name.startswith("events.") and name.endswith(".jsonl")):
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if line:
                        found.append(json.loads(line))
    return found


class CloseLogTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.folder = os.path.join(self.root, "logs")
        os.makedirs(self.folder)
        events.stop_session()

    def tearDown(self):
        events.stop_session()
        shutil.rmtree(self.root, ignore_errors=True)

    def start(self):
        path = events.start_session(self.folder, version="4.0.0", source="tests",
                                    watchdog=False)
        self.assertTrue(path, "the session did not open")

    def test_the_five_facts_are_five_lines_with_their_fields(self):
        self.start()
        closelog.requested("window_control", "LogDialog")
        closelog.modal(True, "Yes,No")
        closelog.answer(False)
        closelog.worker_stop(True, 120)
        closelog.state_after_loop(None, True)
        lines = [line for line in records(events.session_dir())
                 if line["ev"].startswith("close.")]
        self.assertEqual([line["ev"] for line in lines],
                         ["close.requested", "close.modal", "close.answer",
                          "close.worker_stop", "close.state_after_loop"])
        self.assertEqual(lines[0]["data"], {"origin": "window_control", "control": "LogDialog"})
        self.assertEqual(lines[1]["data"], {"shown": True, "buttons": "Yes,No"})
        self.assertEqual(lines[2]["data"], {"yes": False})
        self.assertEqual(lines[3]["data"], {"asked": True, "at_ms": 120})
        state = lines[4]["data"]
        self.assertEqual(sorted(state), ["ms_since_answer", "process_alive", "window_visible"])
        self.assertTrue(state["process_alive"])
        self.assertGreaterEqual(state["ms_since_answer"], 0,
                                "the state line was written before the answer")

    def test_each_close_control_names_itself(self):
        """تلات أزرار قفل حقيقية + النافذة الرئيسية، وكل واحد بيقول اسمه."""
        self.start()
        for control in ("LogDialog", "PreflightDialog", "SetupPanel", "MainWindow"):
            closelog.requested("window_control", control)
        lines = [line for line in records(events.session_dir())
                 if line["ev"] == "close.requested"]
        self.assertEqual([line["data"]["control"] for line in lines],
                         ["LogDialog", "PreflightDialog", "SetupPanel", "MainWindow"])

    def test_nothing_is_written_when_no_session_is_open(self):
        # البرنامج شغال عادي من غير جلسة: السطور دي مايظهرش منها حاجة
        self.assertFalse(closelog.requested("window_control"))
        self.assertFalse(closelog.answer(True))
        self.assertEqual(records(events.session_dir()), [])

    def test_a_close_line_never_raises_on_a_broken_session(self):
        # ملف جلسة اتقفل في نص الكتابة مايخلّيش القفل يفشل
        self.start()
        events.stop_session()
        self.assertFalse(closelog.state_after_loop(None, True))


if __name__ == "__main__":
    unittest.main()
