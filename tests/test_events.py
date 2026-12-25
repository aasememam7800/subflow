# -*- coding: utf-8 -*-
"""سجل الأحداث: العمود الفقري، والتوكن، والتدوير، والسقف، والشاهد.

كل اختبار هنا بيقيس حاجة لو اتشالت من الكود بيسيب عيب حقيقي: مسار بيتكتب،
أو حدث بيتوه، أو تعليق بيعدّي من غير ما حد يعرف مين كان واقف فين.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import events  # noqa: E402

try:
    import PySide6  # noqa: F401
    HAS_QT = True
except Exception:
    HAS_QT = False


def records(folder):
    """كل السطور اللي اتكتبت في الجلسة، من أول جزء لآخره."""
    found = []
    if not os.path.isdir(folder):
        return found
    names = sorted(name for name in os.listdir(folder)
                   if name == "events.jsonl" or (name.startswith("events.") and name.endswith(".jsonl")))
    for name in names:
        with open(os.path.join(folder, name), encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    found.append(json.loads(line))
    return found


class EventLogTests(unittest.TestCase):

    def test_the_key_lives_in_the_logs_folder_the_uninstall_deletes(self):
        """المفتاح جوه مجلد السجلات نفسه، مش فوقه ومش جوه مجلد الجلسة.

        الإزالة بتمسح %LOCALAPPDATA%\\SubFlow\\logs لما المستخدم يقول امسح
        بياناتي، والمفتاح بيتشال معاها. لو اتنقل يوم، الاختبار ده بيفشل.
        """
        folder = tempfile.mkdtemp(prefix="keyplace-")
        self.addCleanup(shutil.rmtree, folder, True)
        events.start_session(folder)
        self.addCleanup(events.stop_session)
        events.token("/some/where/a video.mp4")
        self.assertTrue(os.path.isfile(os.path.join(folder, "events.key")),
                        "the key is not in the logs folder, so an uninstall misses it")
        self.assertFalse(os.path.isfile(os.path.join(os.path.dirname(folder), "events.key")))
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.folder = os.path.join(self.root, "logs")
        os.makedirs(self.folder)
        self.saved = (events.PART_BYTES, events.SESSION_BYTES)
        events.stop_session()

    def tearDown(self):
        events.stop_session()
        events.PART_BYTES, events.SESSION_BYTES = self.saved
        shutil.rmtree(self.root, ignore_errors=True)

    def start(self, **kwargs):
        kwargs.setdefault("watchdog", False)
        path = events.start_session(self.folder, version="4.0.0", source="tests", **kwargs)
        self.assertTrue(path, "the session did not open")
        return path

    # ---- العمود الفقري

    def test_every_record_carries_the_spine(self):
        self.start()
        events.emit("log.line", {"chars": 3, "lines": 1})
        line = records(events.session_dir())[-1]
        for field in ("ts", "seq", "ev", "lvl", "session", "thread", "role", "code"):
            self.assertIn(field, line)
        self.assertEqual(line["ev"], "log.line")
        self.assertEqual(line["role"], "main")
        # موضع الكود هو اللي كتب الحدث فعلًا، مش events.py
        self.assertIn("test_events.py", line["code"])

    def test_sequence_numbers_increase_without_a_gap(self):
        self.start()
        for index in range(20):
            events.emit("log.line", {"chars": index, "lines": 1})
        seqs = [line["seq"] for line in records(events.session_dir())]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))

    def test_an_undeclared_field_is_dropped_and_counted(self):
        self.start()
        events.emit("log.line", {"chars": 1, "lines": 1, "caption": "نص المستخدم"})
        lines = records(events.session_dir())
        self.assertEqual(lines[-2]["ev"], "log.line")
        self.assertNotIn("caption", lines[-2].get("data", {}))
        dropped = [line for line in lines if line["ev"] == "log.field_dropped"]
        self.assertTrue(dropped, "the dropped field was not counted")
        self.assertEqual(dropped[-1]["data"]["keys"], ["caption"])

    def test_an_unknown_event_is_refused(self):
        self.start()
        self.assertIsNone(events.emit("something.new", {"anything": 1}))
        names = [line["ev"] for line in records(events.session_dir())]
        self.assertNotIn("something.new", names)
        self.assertIn("log.unknown_event", names)

    # ---- الخصوصية

    def test_a_path_never_reaches_the_log(self):
        self.start()
        secret_path = os.path.join(self.root, "فيلم العائلة.mp4")
        data = events.path_data(secret_path, "input")
        events.emit("log.line", {"chars": 1, "lines": 1})
        with open(os.path.join(events.session_dir(), "events.jsonl"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertNotIn("فيلم العائلة", text)
        self.assertNotIn(self.root, text)
        self.assertEqual(len(data["ref"]), 8)
        self.assertEqual(data["ext"], ".mp4")
        self.assertNotIn("name", data)

    def test_the_same_path_gets_the_same_token_and_another_install_does_not(self):
        self.start()
        path = os.path.join(self.root, "a.mp4")
        first = events.token(path)
        self.assertEqual(first, events.token(path))
        self.assertNotEqual(first, events.token(path + ".other"))
        # تنصيب تاني = مفتاح تاني: التوكنز مش قابلة للربط بين جهازين
        events.stop_session()
        other = os.path.join(self.root, "other-logs")
        os.makedirs(other)
        events.start_session(other, watchdog=False)
        self.assertNotEqual(first, events.token(path))

    # ---- الحجم والتدوير

    def test_a_part_rotates_and_says_so(self):
        self.start(part_bytes=600)
        for index in range(20):
            events.emit("log.line", {"chars": index, "lines": 1})
        names = sorted(os.listdir(events.session_dir()))
        self.assertIn("events.1.jsonl", names)
        rotated = [line for line in records(events.session_dir()) if line["ev"] == "log.rotated"]
        self.assertTrue(rotated, "the rotation was not recorded")
        self.assertEqual(rotated[0]["data"]["part"], 1)

    def test_the_cap_drops_info_and_keeps_errors(self):
        self.start(session_bytes=700)
        for index in range(20):
            events.emit("log.line", {"chars": index, "lines": 1})
        events.emit("app.crash", {"kind": "RuntimeError", "frames": 1, "where": "x.py:1"},
                    lvl="error")
        lines = records(events.session_dir())
        self.assertIn("log.trimmed", [line["ev"] for line in lines])
        self.assertIn("app.crash", [line["ev"] for line in lines])
        # بعد السقف: الأخبار بتتوقف، والأخطاء بتفضل
        names = [line["ev"] for line in lines]
        after = lines[names.index("log.trimmed"):]
        self.assertNotIn("log.line", [line["ev"] for line in after[1:]],
                         "an info line was written after the cap")
        self.assertIn("app.crash", [line["ev"] for line in after],
                      "the error after the cap was dropped")

    # ---- الاحتفاظ

    def test_pruning_keeps_the_recent_and_any_failed_session(self):
        made = []
        for index in range(12):
            name = "session-202601%02d-000000-aaaa" % (index + 1)
            path = os.path.join(self.folder, name)
            os.makedirs(os.path.join(path, "stacks"))
            open(os.path.join(path, "stacks", "dump.txt"), "w").close()
            os.utime(path, (time.time() - index * 60, time.time() - index * 60))
            made.append(name)
        # فاشلة قريبة: بتفضل. وفاشلة قديمة بره المدة: بتتمسح زي أي قديمة،
        # لأن الاستثناء بقى محدود بالمدة وبعدد، مش مفتوح للأبد
        recent_failed = os.path.join(self.folder, "session-20260120-000000-bbbb")
        os.makedirs(os.path.join(recent_failed, "stacks"))
        open(os.path.join(recent_failed, "failed"), "w").close()
        os.utime(recent_failed, (time.time() - 2 * 24 * 3600, time.time() - 2 * 24 * 3600))
        old_failed = os.path.join(self.folder, "session-20250101-000000-cccc")
        os.makedirs(old_failed)
        open(os.path.join(old_failed, "failed"), "w").close()
        os.utime(old_failed, (time.time() - 40 * 24 * 3600, time.time() - 40 * 24 * 3600))
        removed = events._prune(self.folder)
        left = sorted(name for name in os.listdir(self.folder) if name.startswith("session-"))
        self.assertIn("session-20260120-000000-bbbb", left, "a recent failed session was deleted")
        self.assertNotIn("session-20250101-000000-cccc", left,
                         "a failed session outside the window was kept forever")
        self.assertEqual(len(left), 11, "pruning removed %d sessions, left %d" % (len(removed), len(left)))
        self.assertIn(made[0], left)
        self.assertNotIn(made[-1], left)

    # ---- الشاهد

    def test_the_watchdog_names_the_blocking_frame(self):
        saved = events.STALL_SECONDS
        events.STALL_SECONDS = (1, 30, 120)
        # الـdump بيتعمّد يكون بطيء جوّه التست. من غيره الترتيب (عيّنة عند
        # القرار قبل الـdump) محمي بالبناء بس: رجّع العيّنة بعد الـdump على
        # مشغّل عادي، والهامش كفاية، والتست يفضل أخضر والضمان مش متحرس.
        real_dump = events._dump_stacks

        def slow_dump(state, moment):
            time.sleep(1.5)
            return real_dump(state, moment)

        try:
            with patch.object(events, "_dump_stacks", slow_dump):
                self.start(watchdog=True)
                events.beat()
                # 3.0 ثانية: النوم بيخلص بعد القرار (حوالي 2.0) وقبل ما
                # الـdump البطيء يخلص، فالخيط الرئيسي بيدخل join بتاع الشاهد
                # - وده المكان اللي العيّنة المتأخرة بتقع فيه.
                time.sleep(3.0)
        finally:
            events.STALL_SECONDS = saved
            events.stop_session()
        stalled = [line for line in records(events.session_dir()) if line["ev"] == "ui.stalled"]
        self.assertTrue(stalled, "a stalled main thread was not recorded")
        self.assertIn("test_events.py", stalled[0]["data"]["top_frame"])
        # بالدالة مش بالسطر: السطر بيتزحزح مع أي تعديل، والدالة لأ. الاسم
        # هنا بيقول إن العيّنة اتاخدت والتست واقف في السطر اللي واقف فيه.
        self.assertIn("in test_the_watchdog_names_the_blocking_frame",
                      stalled[0]["data"]["top_frame"],
                      "the watchdog sampled a frame this test never blocked in")
        self.assertEqual(stalled[0]["lvl"], "error")
        stacks = os.path.join(events.session_dir(), stalled[0]["data"]["stacks"])
        self.assertTrue(os.path.exists(stacks), "no stack dump was written")
        with open(stacks, encoding="utf-8") as handle:
            self.assertIn("Thread", handle.read())

    def test_a_stall_names_the_worker_the_main_thread_waits_on(self):
        # الشغل هنا على عمّال، فالخيط الرئيسي بيقضي الوقفة في join. السطر
        # اللي بيقول `threading.py ... join` مش بيقول لحد مين اللي واقف،
        # والتشخيص موجود عشان يقول.
        saved = events.STALL_SECONDS
        events.STALL_SECONDS = (1, 30, 120)
        started = threading.Event()

        def worker():
            started.set()
            time.sleep(3.0)

        try:
            self.start(watchdog=True)
            thread = threading.Thread(target=worker, name="subflow-worker")
            thread.start()
            started.wait(2.0)
            thread.join()
        finally:
            events.STALL_SECONDS = saved
            events.stop_session()
        stalled = [line for line in records(events.session_dir()) if line["ev"] == "ui.stalled"]
        self.assertTrue(stalled, "a stalled main thread was not recorded")
        data = stalled[0]["data"]
        self.assertEqual(data.get("top_thread"), "subflow-worker",
                         "the record names the join, not the thread being waited on")
        self.assertIn("in worker", data["top_frame"],
                      "the record does not point at the worker's frame")
        self.assertEqual(data.get("frame_rule"), "waiting-on-thread")

    def test_a_wait_on_a_queue_names_the_worker_and_the_rule_it_used(self):
        # الرئيسي مستني على Queue.get: الإطار في queue.py ومفيهوش خيط نستني
        # عليه، فالقاعدة التانية بتختار أول خيط شغال في كود المنتج - والسجل
        # بيقول إن دي القاعدة اللي اتخدمت.
        import queue as queue_module
        saved = events.STALL_SECONDS
        events.STALL_SECONDS = (1, 30, 120)
        started = threading.Event()
        box = queue_module.Queue()

        def worker():
            started.set()
            time.sleep(3.0)
            box.put("done")

        try:
            self.start(watchdog=True)
            thread = threading.Thread(target=worker, name="subflow-queue-worker")
            thread.start()
            started.wait(2.0)
            try:
                box.get(timeout=6.0)
            except queue_module.Empty:
                pass
            thread.join()
        finally:
            events.STALL_SECONDS = saved
            events.stop_session()
        stalled = [line for line in records(events.session_dir()) if line["ev"] == "ui.stalled"]
        self.assertTrue(stalled, "a stalled main thread was not recorded")
        data = stalled[0]["data"]
        self.assertEqual(data.get("top_thread"), "subflow-queue-worker")
        self.assertIn("in worker", data["top_frame"])
        self.assertEqual(data.get("frame_rule"), "first-product-thread",
                         "the record does not say which rule named the thread")

    def test_a_beating_main_thread_is_not_reported_as_stalled(self):
        saved = events.STALL_SECONDS
        events.STALL_SECONDS = (1, 30, 120)
        try:
            self.start(watchdog=True)
            for _ in range(4):
                events.beat()
                time.sleep(0.4)
        finally:
            events.STALL_SECONDS = saved
            events.stop_session()
        self.assertEqual([line["ev"] for line in records(events.session_dir())
                          if line["ev"] == "ui.stalled"], [])

    # ---- الانهيار والترابط

    def test_a_session_with_no_beat_source_never_accuses_the_app_of_hanging(self):
        """مسار Tk: start_log من غير Qt، والجلسة بتفضل ساكتة مش بتقول إنها علّقت."""
        import video_clean
        saved = (video_clean.LOGS_DIR, video_clean.RUN_LOG)
        video_clean.LOGS_DIR = self.folder
        video_clean.RUN_LOG = ""
        saved_stall = events.STALL_SECONDS
        events.STALL_SECONDS = (1, 30, 120)      # أرضية قابلة للوصول: 5 ثواني مش هتوصلها
        try:
            video_clean.start_log()
            time.sleep(2.4)
            folder = events.session_dir()
            names = [line["ev"] for line in records(folder)]
            self.assertNotIn("ui.stalled", names, "a session with no beat source accused the app")
            self.assertNotIn("watchdog.on", names)
            events.end_session(0)
            names = [line["ev"] for line in records(folder)]
            self.assertEqual(names.count("watchdog.absent"), 1,
                             "the missing beat source must be one line, at the end")
        finally:
            events.STALL_SECONDS = saved_stall
            video_clean.LOGS_DIR, video_clean.RUN_LOG = saved

    def test_a_session_holding_a_crash_is_kept_and_marked(self):
        self.start()
        saved = sys.excepthook
        sys.excepthook = events._hook_excepthook(None)
        try:
            try:
                raise RuntimeError("boom")
            except RuntimeError:
                sys.excepthook(*sys.exc_info())
        finally:
            sys.excepthook = saved
        folder = events.end_session(0)
        self.assertTrue(os.path.exists(os.path.join(folder, "failed")),
                        "the session that explains the crash was left unmarked")

    def test_the_failed_marker_exists_before_any_end_session(self):
        """مسار الانهيار: مفيش end_session، فالعلامة لازم تكون على القرص من الأول."""
        self.start()
        folder = events.session_dir()
        self.assertTrue(os.path.exists(os.path.join(folder, "failed")),
                        "the marker is written only at the end, so a crash leaves none")
        events.emit("app.crash", {"kind": "Aborted", "frames": 0, "where": "?"}, lvl="error")
        self.assertTrue(os.path.exists(os.path.join(folder, "failed")))

    def test_a_clean_end_removes_the_marker(self):
        self.start()
        folder = events.end_session(0)
        self.assertFalse(os.path.exists(os.path.join(folder, "failed")),
                         "a clean session kept the crash marker")

    def test_the_exempt_budget_keeps_starts_and_ends_together(self):
        saved = events.EXEMPT_BYTES
        events.EXEMPT_BYTES = 600
        try:
            self.start(session_bytes=500)
            for index in range(30):
                events.emit("log.line", {"chars": index, "lines": 1})
                with events.span("step%d" % index):
                    pass
        finally:
            events.EXEMPT_BYTES = saved
        lines = records(events.session_dir())
        names = [line["ev"] for line in lines]
        self.assertIn("log.stopped", names, "the exempt budget ran out without saying so")
        # الثابت نفسه: كل span.start مكتوب لازم يكون له span.end، مهما وقع
        # التقليم فين. الأعداد المتساوية مش دليل، لأنها بتتغيّر بمكان السطر
        open_ids = set()
        for line in lines:
            if line["ev"] == "span.start":
                open_ids.add(line["data"]["name"])
            elif line["ev"] == "span.end":
                open_ids.discard(line["data"]["name"])
        self.assertEqual(open_ids, set(), "these spans opened and never closed: %s" % sorted(open_ids))
        self.assertLessEqual(names.count("span.start"), 4, "the budget did not bound the exempt stream")

    def test_the_held_bytes_are_what_refuses_the_next_event(self):
        """الحجز بيشتغل: وسبان مفتوح، الحد الأقصى للحدث الجاي هو اللي فاضل بعد الحجز.

        من غير الحجز (held = 0) الحدث المعفي بيتكتب، والملف بيكبر فوق الميزانية
        بدل ما يقول إنها خلصت - والاختبار ده بيبقى أحمر.
        """
        saved = events.EXEMPT_BYTES
        events.EXEMPT_BYTES = 600
        try:
            self.start(session_bytes=500)
            for index in range(2):
                events.emit("log.line", {"chars": index, "lines": 1})
            self.assertEqual(events._state()["exempt"], 200, "the trim did not spend its own line")
            with events.span("work"):
                self.assertEqual(events._state()["open"], 1, "the open span was not counted")
                events.emit("watchdog.on", {"reason": "spend"})
                self.assertEqual(events._state()["open"], 1,
                                 "the refused event changed the open count")
        finally:
            events.EXEMPT_BYTES = saved
        lines = records(events.session_dir())
        names = [line["ev"] for line in lines]
        self.assertNotIn("watchdog.on", names,
                         "the held bytes were spent on another event: %s" % names)
        self.assertIn("log.stopped", names)
        ends = [line for line in lines
                if line["ev"] == "span.end" and line["data"]["name"] == "work"]
        self.assertEqual(len(ends), 1, "the span end was lost after the stop: %s" % names)

    def test_a_span_that_began_before_the_cap_still_keeps_its_end(self):
        """العد لكل بداية في الجلسة، مش للبدايات اللي بعد السقف بس."""
        saved = events.EXEMPT_BYTES
        events.EXEMPT_BYTES = 600
        try:
            # سقف كبير عشان سطر session.start لوحده ما يعدّيهوش: البداية لازم
            # تتكتب قبل ما الجلسة تعدّي السقف، وإلا الاختبار مش بيقيس الحالة
            self.start(session_bytes=4000)
            with events.span("early"):
                self.assertFalse(events._state()["trimmed"],
                                 "the cap was already crossed before the span opened")
                # البداية اتكتبت قبل السقف، فحجزها لازم يتحسب
                self.assertEqual(events._state()["open"], 1)
                for index in range(60):
                    events.emit("log.line", {"chars": index, "lines": 1})
                self.assertTrue(events._state()["trimmed"], "the cap was never crossed")
                events.emit("watchdog.on", {"reason": "spend"})
        finally:
            events.EXEMPT_BYTES = saved
        lines = records(events.session_dir())
        starts = [line for line in lines
                  if line["ev"] == "span.start" and line["data"]["name"] == "early"]
        ends = [line for line in lines
                if line["ev"] == "span.end" and line["data"]["name"] == "early"]
        self.assertEqual(len(starts), 1, "the span did not open; the test proves nothing")
        self.assertEqual(len(ends), 1, "a span that began before the cap lost its end: %d/%d"
                         % (len(starts), len(ends)))

    def test_a_stopped_session_still_says_how_it_ended(self):
        """بعد ما الميزانية تقف، الجلسة لازم تقول إنها خلصت.

        من غير كده الجلسة اللي بتشرح العطل بتبان مقطوعة، وده أسوأ من إنها
        تبقى طويلة: اللي بيقرا مش عارف إذا البرنامج وقع ولا لسه شغال.
        """
        saved = events.EXEMPT_BYTES
        events.EXEMPT_BYTES = 600
        try:
            self.start(session_bytes=500)
            for index in range(2):
                events.emit("log.line", {"chars": index, "lines": 1})
            with events.span("work"):
                events.emit("ui.stalled", {"for_s": 5, "stacks": "s.txt",
                                           "top_frame": "x.py:1 in f"}, lvl="error")
                events.emit("watchdog.absent", {"reason": "no beat source"})
            # بداية كمان لحد ما الميزانية تقف: ده اللي بيخلي الجلسة "متوقفة"
            with events.span("over"):
                pass
            self.assertTrue(events._state()["stopped"], "the budget never stopped the session")
            events.end_session(exit_code=3)
        finally:
            events.EXEMPT_BYTES = saved
        lines = records(events.session_dir())
        names = [line["ev"] for line in lines]
        self.assertIn("session.end", names, "a stopped session never said how it ended")
        self.assertEqual(names.count("log.stopped"), 1,
                         "the log said it stopped %d times: %s"
                         % (names.count("log.stopped"), names))

    def test_a_stall_while_a_span_is_open_does_not_eat_its_end(self):
        """الحجز محجوز ضد أي حدث معفي، مش ضد البداية اللي بعده بس.

        ui.stalled بيوصل من خيط تاني والسبان مفتوح، وده وقت ما بيوصل فعلاً.
        """
        saved = events.EXEMPT_BYTES
        events.EXEMPT_BYTES = 600
        try:
            self.start(session_bytes=500)
            for index in range(2):
                events.emit("log.line", {"chars": index, "lines": 1})
            self.assertEqual(events._state()["exempt"], 200, "the trim did not spend its own line")
            with events.span("work"):
                # الخطأ بيتكتب مهما كانت الميزانية، وبياكل اللي فاضل
                events.emit("ui.stalled", {"for_s": 5, "stacks": "s.txt",
                                           "top_frame": "x.py:1 in f"}, lvl="error")
        finally:
            events.EXEMPT_BYTES = saved
        lines = records(events.session_dir())
        starts = [line for line in lines
                  if line["ev"] == "span.start" and line["data"]["name"] == "work"]
        ends = [line for line in lines
                if line["ev"] == "span.end" and line["data"]["name"] == "work"]
        self.assertEqual(len(starts), 1, "the span did not open at all; the test proves nothing")
        self.assertEqual(len(ends), 1, "the stall ate the span's end: %d starts, %d ends"
                         % (len(starts), len(ends)))

    def test_a_start_at_the_edge_of_the_budget_is_refused_whole_not_half(self):
        """الحد بالظبط: مكان فيه 400 بايت، والبداية محتاجة 400 لنفسها ولنهايتها.

        من غير الحجز، البداية بتتكتب (200) وتفضل 200، والنهاية بتترفض - خطوة
        مفتوحة للأبد في السجل اللي موجود أصلًا عشان يمنع ده.
        """
        saved = events.EXEMPT_BYTES
        events.EXEMPT_BYTES = 600
        try:
            self.start(session_bytes=500)
            for index in range(12):
                events.emit("log.line", {"chars": index, "lines": 1})
            # log.trimmed نفسه بيكلّف 200، فنصرف 200 كمان ونوصل 400 بالظبط
            self.assertEqual(events._state()["exempt"], 200, "the trim did not spend its own line")
            events.emit("watchdog.on", {"reason": "spend"})
            self.assertEqual(events._state()["exempt"], 400, "the budget did not reach the edge")
            with events.span("edge"):
                pass
        finally:
            events.EXEMPT_BYTES = saved
        lines = records(events.session_dir())
        names = [line["ev"] for line in lines]
        self.assertIn("log.stopped", names, "the budget ran out without saying so")
        starts = [line for line in lines
                  if line["ev"] == "span.start" and line["data"]["name"] == "edge"]
        ends = [line for line in lines
                if line["ev"] == "span.end" and line["data"]["name"] == "edge"]
        # إما الاتنين مع بعض أو مفيش ولا واحد منهم
        self.assertEqual(len(starts), len(ends),
                         "the edge span was written half: %d starts, %d ends"
                         % (len(starts), len(ends)))
        open_ids = set()
        for line in lines:
            if line["ev"] == "span.start":
                open_ids.add(line["data"]["name"])
            elif line["ev"] == "span.end":
                open_ids.discard(line["data"]["name"])
        self.assertEqual(open_ids, set(),
                         "these spans opened and never closed: %s" % sorted(open_ids))

    def test_an_upper_case_home_is_scrubbed_without_any_users_pattern(self):
        """جهاز مساره مش تحت Users خالص: استبدال البادئة هو الطريق الوحيد.

        الحروف اللي الكود بيولّدها صغيرة (normcase)، فبادئة بحروف كبيرة لازم
        تتشال هي كمان - وإلا الاسم بيفضل في النص.
        """
        with patch("events.os.path.expanduser",
                   lambda path: "/home/SandboxUser" if path == "~" else path):
            cleaned = events._scrub_text("frame: /home/sandboxuser/Desktop/a.mp4 end")
        self.assertEqual(cleaned, "frame: <home>/Desktop/a.mp4 end")

    def test_a_span_that_closed_is_visible_even_after_the_cap(self):
        self.start(session_bytes=500)
        for index in range(12):
            events.emit("log.line", {"chars": index, "lines": 1})
        with events.span("task"):
            pass
        names = [line["ev"] for line in records(events.session_dir())]
        self.assertIn("log.trimmed", names)
        self.assertIn("span.end", names, "a span that closed read as still open after the cap")

    def test_the_scrub_removes_every_shape_of_a_user_path(self):
        """التنضيف بيتقاس على مسارات محقونة، مش على غياب مسار مش موجود أصلًا.

        الشكل اللي الكود نفسه بيولّده هو حروف صغيرة (normcase)، فده اللي لازم
        يتشال زي بالظبط زي الحروف العادية.
        """
        home = os.path.expanduser("~")
        cases = [
            home + os.sep + "Desktop" + os.sep + "a.mp4",
            home + "/Desktop/a.mp4",
            "C:\\Users\\aasem\\Desktop\\a.mp4",
            "c:\\users\\aasem\\Desktop\\a.mp4",
            "c:/users/aasem emam/Desktop/a.mp4",
            "C:\\Users\\Aasem Emam\\Desktop\\a.mp4",
            "c:\\users\\aasem emam\\appdata\\local\\SubFlow\\logs\\x.txt",
        ]
        for case in cases:
            cleaned = events._scrub_text("frame: " + case + " end")
            # الاسم كله، مش كلمة منه: «aasem emam» لازم تختفي بالمسافة
            self.assertNotIn("aasem", cleaned.lower(), "path survived the scrub: %s" % case)
            self.assertNotIn("emam", cleaned.lower(), "the second word of the name survived: %s" % case)
            self.assertIn("<home>", cleaned)
        self.assertEqual(events._scrub_text("no paths here"), "no paths here")

    def test_the_stack_dump_on_disk_is_scrubbed(self):
        saved = events.STALL_SECONDS
        events.STALL_SECONDS = (1, 30, 120)
        try:
            self.start(watchdog=True)
            time.sleep(2.2)
        finally:
            events.STALL_SECONDS = saved
        stalled = [line for line in records(events.session_dir()) if line["ev"] == "ui.stalled"]
        self.assertTrue(stalled)
        path = os.path.join(events.session_dir(), stalled[0]["data"]["stacks"])
        home = os.path.expanduser("~")
        # مسار محقون في الملف اللي بنقراه: من غيره الاختبار بيقيس غياب حاجة
        # مش موجودة، وبيفضل أخضر على جهاز الشجرة فيه مش تحت home
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("Thread: " + home + "/Desktop/a.mp4\n")
        events._scrub_file(path)
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertNotIn(home, text, "the planted home path survived the scrub")
        # مسارات المشروع مسموحة بالتصميم: اللي ممنوع مسار المستخدم

    def test_the_absence_line_says_what_was_observed_not_what_was_guessed(self):
        """مصدر نبض موجود وشاهد مش اشتغل: السطر لازم يقول كده، مش «مفيش مصدر»."""
        self.start()
        events.beat()
        folder = events.end_session(0)
        absent = [line for line in records(folder) if line["ev"] == "watchdog.absent"]
        self.assertEqual(len(absent), 1)
        self.assertIn("a beat was recorded", absent[0]["data"]["reason"])
        self.assertNotIn("no beat", absent[0]["data"]["reason"])

    def test_six_contiguous_failures_still_lose_the_oldest(self):
        """الخمسة حد، حتى لو الفشلات ورا بعض وفي أول القايمة."""
        for index in range(6):
            path = os.path.join(self.folder, "session-2026020%d-000000-fail" % (index + 1))
            os.makedirs(path)
            open(os.path.join(path, "failed"), "w").close()
            os.utime(path, (time.time() - index * 60, time.time() - index * 60))
        events._prune(self.folder)
        left = sorted(name for name in os.listdir(self.folder) if name.startswith("session-"))
        self.assertEqual(len(left), events.KEEP_FAILED,
                         "the bound let %d failures survive" % len(left))
        self.assertIn("session-20260201-000000-fail", left)
        self.assertNotIn("session-20260206-000000-fail", left)

    def test_the_next_start_scrubs_a_dump_left_on_disk(self):
        """بعد انهيار، الجلسة اللي بعدها بتنضّف اللي اتساب: الطريق الوحيد للخروج نضيف."""
        old = os.path.join(self.folder, "session-20260101-000000-dead")
        os.makedirs(os.path.join(old, "stacks"))
        home = os.path.expanduser("~")
        with open(os.path.join(old, "fault.txt"), "w", encoding="utf-8") as handle:
            handle.write("Thread: " + home + "/Desktop/a.mp4\n")
        self.start()
        with open(os.path.join(old, "fault.txt"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertNotIn(home, text, "an old dump kept the user's path")
        self.assertIn("<home>", text)

    def test_a_crash_is_recorded_with_its_type(self):
        self.start()
        saved = sys.excepthook
        sys.excepthook = events._hook_excepthook(None)
        try:
            try:
                raise RuntimeError("boom")
            except RuntimeError:
                sys.excepthook(*sys.exc_info())
        finally:
            sys.excepthook = saved
        crashes = [line for line in records(events.session_dir()) if line["ev"] == "app.crash"]
        self.assertTrue(crashes)
        self.assertEqual(crashes[0]["data"]["kind"], "RuntimeError")
        self.assertEqual(crashes[0]["lvl"], "error")

    def test_correlation_ids_cross_the_thread_boundary(self):
        self.start()
        before = events.bind(action="a1")
        try:
            events.emit("action.start", {"kind": "batch"})
            carried = events.context()
        finally:
            events.unbind(before)

        def work():
            events.adopt(carried)
            events.emit("run.start", {"kind": "batch"})

        thread = threading.Thread(target=work, name="subflow-batch")
        thread.start()
        thread.join()
        lines = records(events.session_dir())
        mine = [line for line in lines if line["ev"] == "run.start"][-1]
        self.assertEqual(mine["action"], "a1")
        self.assertEqual(mine["role"], "batch")
        self.assertNotEqual(mine["thread"], "MainThread")

    def test_starting_the_log_opens_a_session_and_says_so(self):
        """الوصل الحقيقي: start_log بتاعة المحرك بتفتح جلسة أحداث في نفس المجلد."""
        import video_clean
        saved = (video_clean.LOGS_DIR, video_clean.RUN_LOG)
        video_clean.LOGS_DIR = self.folder
        video_clean.RUN_LOG = ""
        try:
            video_clean.start_log()
            session = events.session_dir()
            self.assertTrue(os.path.isdir(session), "start_log opened no session")
            self.assertTrue(os.path.dirname(session) == self.folder)
            names = [line["ev"] for line in records(session)]
            self.assertIn("session.start", names)
            self.assertIn("log.line", names, "the app-started line wrote no event")
            self.assertTrue(os.path.exists(video_clean.RUN_LOG), "the text log was not opened")
        finally:
            events.end_session(0)
            video_clean.LOGS_DIR, video_clean.RUN_LOG = saved

    @unittest.skipUnless(HAS_QT, "PySide6 is not installed")
    def test_a_failing_event_never_strands_the_runner(self):
        """لو كتابة الحدث وقعت، finished_all لازم يوصل برضه: خيط بيقفل ساكت بيسيب الـrunner معلّق."""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtCore
        from subflow_qt import worker
        self.start()
        app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
        runner = worker.TaskRunner()
        done = []
        runner.finished.connect(lambda: done.append(True))
        real = events.emit
        events.emit = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("log down"))
        try:
            runner.start(lambda ctx: "ok")
            for _ in range(300):
                app.processEvents()
                if done:
                    break
                time.sleep(0.02)
        finally:
            events.emit = real
        runner.wait(3000)
        self.assertTrue(done, "a failing emit stranded the runner")

    @unittest.skipUnless(HAS_QT, "PySide6 is not installed")
    def test_the_task_runner_binds_the_run_and_closes_the_action(self):
        """الوصل الحقيقي في worker.py: run id بيتحط، واللفتة بتتقفل بـaction.end."""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtCore
        from subflow_qt import worker
        self.start()
        app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
        runner = worker.TaskRunner()
        done = []
        runner.finished.connect(lambda: done.append(True))
        runner.start(lambda ctx: "ok", run_id="a41f")
        for _ in range(300):
            app.processEvents()
            if done:
                break
            time.sleep(0.02)
        runner.wait(3000)
        for _ in range(50):
            app.processEvents()
            time.sleep(0.01)
        lines = records(events.session_dir())
        runs = [line for line in lines if line["ev"] == "run.start"]
        ends = [line for line in lines if line["ev"] == "action.end"]
        self.assertTrue(runs, "the runner emitted no run.start")
        self.assertEqual(runs[-1].get("run"), "a41f", "the run id never reached the event")
        self.assertTrue(ends, "the gesture never closed: action.end has no emitter")
        self.assertEqual(ends[-1]["data"]["kind"], "<lambda>")
        spans = [line for line in lines if line["ev"] == "span.start"]
        self.assertTrue(spans, "the task opened no span")
        self.assertEqual(spans[-1]["data"]["name"], "<lambda>",
                         "every span is called task instead of what it measures")

    def test_the_text_log_and_the_event_log_come_from_one_call(self):
        import video_clean
        self.start()
        run_log = os.path.join(self.root, "run-test.txt")
        saved = video_clean.RUN_LOG
        video_clean.RUN_LOG = run_log
        try:
            video_clean.log("Transcribing")
        finally:
            video_clean.RUN_LOG = saved
        with open(run_log, encoding="utf-8") as handle:
            self.assertIn("Transcribing", handle.read())
        # النداء الواحد يا بيكتب الاتنين يا بيقول إنه كتب واحد
        video_clean.RUN_LOG = ""
        try:
            video_clean.log("no text file")
        finally:
            video_clean.RUN_LOG = saved
        names = [line["ev"] for line in records(events.session_dir())]
        self.assertIn("log.no_text_log", names,
                      "an event claimed a text line that was never written")
        events_written = [line for line in records(events.session_dir()) if line["ev"] == "log.line"]
        self.assertTrue(events_written, "the same call wrote no event")
        self.assertEqual(events_written[-1]["data"]["chars"], len("Transcribing"))
        self.assertNotIn("Transcribing", json.dumps(events_written[-1], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
