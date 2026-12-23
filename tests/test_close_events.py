# -*- coding: utf-8 -*-
"""سطور الإغلاق: خمس حقائق، كل واحدة سطر، ومفيش سطر من غير جلسة مفتوحة."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import events  # noqa: E402
from subflow_qt import closelog  # noqa: E402

from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402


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
        self.saved_caps = (events.PART_BYTES, events.SESSION_BYTES)
        events.stop_session()

    def tearDown(self):
        events.stop_session()
        events.PART_BYTES, events.SESSION_BYTES = self.saved_caps
        shutil.rmtree(self.root, ignore_errors=True)

    def start(self, session_bytes=None):
        path = events.start_session(self.folder, version="4.0.0", source="tests",
                                    watchdog=False, session_bytes=session_bytes)
        self.assertTrue(path, "the session did not open")

    def test_the_five_facts_are_five_lines_with_their_fields(self):
        self.start()
        closelog.requested("window_control", "LogDialog")
        closelog.modal(True, "Yes,No")
        closelog.answer(False)
        answered_at = time.time()
        closelog.worker_stop(int(answered_at * 1000), stop_at=answered_at + 0.25)
        closelog.state_after_loop(3)
        lines = [line for line in records(events.session_dir())
                 if line["ev"].startswith("close.")]
        self.assertEqual([line["ev"] for line in lines],
                         ["close.requested", "close.modal", "close.answer",
                          "close.worker_stop", "close.state_after_loop"])
        self.assertEqual(lines[0]["data"], {"origin": "window_control", "control": "LogDialog"})
        self.assertEqual(lines[1]["data"], {"shown": True, "buttons": "Yes,No"})
        self.assertEqual(lines[2]["data"], {"yes": False})
        worker = lines[3]["data"]
        self.assertEqual(sorted(worker), ["clock_backwards", "requested_at_ms",
                                          "since_answer_ms", "stopped_at_ms",
                                          "waited_ms"])
        self.assertEqual(worker["waited_ms"], 250,
                         "waited_ms is the time between the request and the stop")
        self.assertEqual(worker["stopped_at_ms"] - worker["requested_at_ms"],
                         worker["waited_ms"],
                         "the two times and the one duration have to agree")
        self.assertFalse(worker["clock_backwards"], "this clock did not move backwards")
        self.assertGreaterEqual(worker["since_answer_ms"], 0,
                                "since_answer_ms counts from the same answer as ms_since_answer")
        self.assertLessEqual(worker["since_answer_ms"], 250 + 50)
        state = lines[4]["data"]
        self.assertEqual(sorted(state), ["exit_code", "ms_since_answer"])
        self.assertEqual(state["exit_code"], 3)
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

    def test_a_dialog_close_is_not_an_app_close(self):
        self.start()
        closelog.dialog_closed("LogDialog")
        names = [line["ev"] for line in records(events.session_dir())]
        self.assertIn("close.dialog", names)
        self.assertNotIn("close.requested", names)

    def test_the_next_launch_says_the_previous_session_never_closed(self):
        """العملية مش بتشهد على موتها: الجلسة اللي بعدها بتقرا اللي قبلها."""
        self.start()
        events.emit("log.line", {"chars": 1, "lines": 1})
        events.stop_session()          # اتقطعت من غير close.state_after_loop
        first = os.path.basename(events.session_dir())
        self.start()                   # جلسة تانية، هي اللي بتقرا
        logs_root = os.path.dirname(events.session_dir())
        wrote = closelog.report_previous(logs_root, os.path.basename(events.session_dir()))
        self.assertTrue(wrote, "the previous session was not reported at all")
        lines = [line for line in records(events.session_dir())
                 if line["ev"] == "close.previous_unclean"]
        self.assertEqual(lines[0]["data"]["session"], first)
        self.assertEqual(lines[0]["data"]["last_ev"], "log.line")

    def test_a_previous_session_that_closed_cleanly_is_not_reported(self):
        self.start()
        closelog.state_after_loop(0)
        events.stop_session()
        self.start()
        self.assertFalse(closelog.report_previous(os.path.dirname(events.session_dir()),
                                                  os.path.basename(events.session_dir())))

    def test_a_session_that_ended_without_the_close_line_is_not_called_dead(self):
        """النسخة الشغالة مالهاش session.end، فغيابه لوحده مش دليل موت.

        والنسخة التانية في الإنتاج مابتقراش أصلًا: subflow_qt_main بيرجع من
        مسار «فيه نسخة مفتوحة» (سطور 68 و71 و75) قبل النداء ده، فالسطر ما
        بيتكتبش إلا لنسخة مبتدئة وحدها.
        """
        self.start()
        events.emit("log.line", {"chars": 1, "lines": 1})
        folder = events.session_dir()
        logs_root = os.path.dirname(folder)
        events.end_session(0)          # خلصت، من غير سطر القفل
        self.start()
        self.assertFalse(closelog.report_previous(logs_root, os.path.basename(events.session_dir())),
                         "a session that ended was called dead")

    def test_a_rotated_session_that_closed_is_not_reported(self):
        """سطر القفل ممكن يكون في جزء تاني بعد التدوير."""
        self.start()
        events.emit("log.line", {"chars": 1, "lines": 1})
        closelog.state_after_loop(0)
        folder = events.session_dir()
        events.stop_session()
        # نعمل جزء تاني ونحط القفل فيه
        with open(os.path.join(folder, "events.1.jsonl"), "w", encoding="utf-8") as handle:
            handle.write('{"ev": "close.state_after_loop", "data": {}}\n')
        with open(os.path.join(folder, "events.jsonl"), "w", encoding="utf-8") as handle:
            handle.write('{"ev": "log.line", "data": {}}\n')
        self.start()
        self.assertFalse(closelog.report_previous(os.path.dirname(folder),
                                                  os.path.basename(events.session_dir())))

    def test_a_clock_that_went_backwards_is_written_as_it_is(self):
        """الساعة رجعت: السالب بيتكتب زي ما هو، ومعاه سطر بيقول إنها رجعت.

        تصفيره كان هيخلي قفل طويل يبان سريع، والرقم الغلط المخفي أسوأ من
        السالب الظاهر.
        """
        self.start()
        now = time.time()
        closelog.worker_stop(int((now + 2.0) * 1000), stop_at=now)
        line = [item for item in records(events.session_dir())
                if item["ev"] == "close.worker_stop"][-1]
        self.assertEqual(line["data"]["waited_ms"], -2000)
        self.assertTrue(line["data"]["clock_backwards"],
                        "a negative wait has to say the clock moved, not look like an error")
        self.assertEqual(line["data"]["stopped_at_ms"] - line["data"]["requested_at_ms"],
                         line["data"]["waited_ms"])

    def test_a_forced_close_written_before_the_cap_survives_it(self):
        """السقف بيوقف الكتابة، مش بيمسح اللي اتكتب: سطر القفل الاضطراري بيفضل."""
        self.start(session_bytes=700)
        closelog.forced("user", int(time.time() * 1000))
        for _ in range(40):
            events.emit("log.line", {"chars": 200, "lines": 2})
        names = [line["ev"] for line in records(events.session_dir())]
        self.assertIn("log.trimmed", names, "the cap was never crossed")
        forced = [line for line in records(events.session_dir())
                  if line["ev"] == "close.forced"]
        self.assertEqual(len(forced), 1,
                         "the cap took the forced-close line with it")
        self.assertEqual(forced[0]["data"]["reason"], "user")

    def test_a_forced_close_written_after_the_cap_still_lands(self):
        """بعد السقف السطر بيتكتب من ميزانية تانية، والميزانية دي هي اللي بتوقفه."""
        self.start(session_bytes=700)
        for _ in range(40):
            events.emit("log.line", {"chars": 200, "lines": 2})
        state = events._state()
        self.assertTrue(state["trimmed"], "the cap was never crossed")
        self.assertFalse(state["stopped"], "the exempt budget was already spent")
        self.assertTrue(closelog.forced("no_answer", int(time.time() * 1000)))
        forced = [line for line in records(events.session_dir())
                  if line["ev"] == "close.forced"]
        self.assertEqual([line["data"]["reason"] for line in forced], ["no_answer"])

    def test_nothing_is_written_when_no_session_is_open(self):
        # البرنامج شغال عادي من غير جلسة: السطور دي مايظهرش منها حاجة
        self.assertFalse(closelog.requested("window_control"))
        self.assertFalse(closelog.answer(True))
        self.assertFalse(closelog.worker_stop(0))
        self.assertFalse(closelog.forced("user", 0))
        self.assertEqual(records(events.session_dir()), [])

    def test_a_close_line_never_raises_on_a_broken_session(self):
        # ملف جلسة اتقفل في نص الكتابة مايخلّيش القفل يفشل
        self.start()
        events.stop_session()
        self.assertFalse(closelog.state_after_loop(0))


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class CloseWiringTests(WorkspaceFixture, unittest.TestCase):
    """الحوارات بيسجّلوا نفسهم بنفسهم، مش بالكود اللي بيفتحهم."""

    def setUp(self):
        super().setUp()
        events.stop_session()
        self.root = tempfile.mkdtemp()
        self.folder = os.path.join(self.root, "logs")
        os.makedirs(self.folder)
        events.start_session(self.folder, version="4.0.0", source="tests", watchdog=False)

    def tearDown(self):
        events.stop_session()
        shutil.rmtree(self.root, ignore_errors=True)
        super().tearDown()

    def test_every_dialog_that_can_close_has_the_hook(self):
        """حوار جديد من غير السطر بيفشل هنا بدل ما يعدي."""
        from subflow_qt import logview, preflight, setup_panel
        for module, name in ((logview, "LogDialog"), (preflight, "PreflightDialog"),
                             (setup_panel, "SetupPanel")):
            cls = getattr(module, name)
            self.assertIn("closeEvent", cls.__dict__,
                          "%s closes without recording that it closed" % name)

    def test_closing_the_log_dialog_records_its_own_control(self):
        from subflow_qt.logview import LogDialog
        engine, _window = self.make()
        dialog = LogDialog(engine, "")
        self.addCleanup(dialog.deleteLater)
        dialog.close()
        self.app.processEvents()
        lines = [line for line in records(events.session_dir())
                 if line["ev"] == "close.dialog"]
        self.assertEqual([line["data"]["control"] for line in lines], ["LogDialog"])


    def _grace_expired(self, answer="unpatched", asked_by_a_person=True):
        """المهلة خلصت والشغل لسه شغال: بنمشي على المسار الحقيقي، مش على الدالة.

        السؤال نفسه مستبدل، لأنه حوار - والباقي هو الكود اللي بيشتغل في البرنامج.
        """
        engine, window = self.make()
        window._request_quit = lambda: None
        window.busy = True
        window._close_pending = True
        window._close_asked_by_a_person = asked_by_a_person
        window._close_wait_started = time.time()
        self.asked = []
        if answer == "unpatched":
            window.ask_force_close = lambda: self.asked.append(True)
        else:
            window.ask_force_close = lambda: (self.asked.append(True), answer)[1]
        return engine, window

    def _forced_lines(self):
        return [item for item in records(events.session_dir())
                if item["ev"] == "close.forced"]

    def _assert_forced(self, reason, engine):
        lines = self._forced_lines()
        self.assertEqual([line["data"]["reason"] for line in lines], [reason],
                         "the forced close did not say why it happened")
        self.assertEqual(engine.exited, 0, "a forced close still ends the process")
        stops = [item for item in records(events.session_dir())
                 if item["ev"] == "close.worker_stop"]
        self.assertEqual(stops, [],
                         "a forced close is not a close that waited for the workers")

    def test_the_forced_close_after_the_user_chose_it_says_user(self):
        engine, window = self._grace_expired(answer=True)
        window._close_wait_expired()
        self.assertEqual(self.asked, [True], "the user was not asked")
        self._assert_forced("user", engine)

    def test_the_forced_close_after_a_silent_question_says_no_answer(self):
        engine, window = self._grace_expired(answer=None)
        window._close_wait_expired()
        self.assertEqual(self.asked, [True], "the question was not asked")
        self._assert_forced("no_answer", engine)

    def test_the_forced_close_with_nobody_to_ask_says_so_and_asks_nobody(self):
        engine, window = self._grace_expired(asked_by_a_person=False)
        window._close_wait_expired()
        self.assertEqual(self.asked, [],
                         "a close with nobody to answer it asked anyway")
        self._assert_forced("nobody_to_ask", engine)

    def test_a_second_forced_close_writes_no_second_line(self):
        """قفل اضطراري واحد، سطر واحد: التاني كان هيقول إن فيه قفلين."""
        _engine, window = self.make()
        window._request_quit = lambda: None
        window._force_close("user")
        window._force_close("user")
        self.assertEqual(len(self._forced_lines()), 1)


if __name__ == "__main__":
    unittest.main()
