# -*- coding: utf-8 -*-
"""كليك يمين: تسليم الملف لنسخة شغالة، والانتظار لنسخة لسه بتفتح، ورفع نافذتها.

العيب اللي الاختبارات دي بتمسكه: ملف الجلسة بيتكتب قبل خدمة القفل، فالتسليم في
أول ثانية من عمر النسخة بيرجع False، والملف يضيع، والنسخة الجديدة تفتح رسالة
«فيه نسخة مفتوحة» بدل ما ترفع النافذة. وكمان مفيش سطر في السجل بيقول الملف
وصل ولا لأ، ولا الـargv اللي الإقلاع استلمه.

كل حالة بتشتغل على ملف جلسة وبورتات مؤقتة في مجلد مؤقت، زي tests/test_lock.py.
"""
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine
import video_clean


class FakeOwner(threading.Thread):
    """نسخة شغالة بتستقبل طلب كليك يمين على أول بورت وترد زي المحرك.

    delay بيحاكي النسخة اللي لسه بتفتح: النافذة وخدمة القفل لسه ما بدأوش.
    """

    def __init__(self, port, delay=0.0, pid=None):
        super(FakeOwner, self).__init__()
        self.daemon = True
        self.port = int(port)
        self.delay = float(delay)
        self.pid = int(pid or (os.getpid() + 1))
        self.received = []
        self._done = threading.Event()

    def run(self):
        time.sleep(self.delay)
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", self.port))
        except OSError:
            return
        sock.listen(4)
        sock.settimeout(0.2)
        while not self._done.is_set():
            try:
                conn, _address = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(0.5)
                request = conn.recv(4096)
                self.received.append(request)
                # الرد بيتثبت زي ما المحرك بيعمل: HMAC على الـnonce اللي في الطلب
                # بالتوكن اللي في ملف الجلسة. رد من غير إثبات مش قبول.
                nonce = video_clean._request_nonce(request)
                mac = video_clean._mac("took %s 1" % nonce,
                                       video_clean._session_file_token())
                conn.sendall(("subflow %d took 1 %s\n" % (self.pid, mac)).encode("ascii"))
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
        sock.close()

    def stop(self):
        self._done.set()
        self.join(2.0)


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.log = os.path.join(self.home, "run.txt")
        self.saved = (video_clean.LOCK_FILE, video_clean.LOCK_PORTS,
                      video_clean.LOCK_SOCKET, video_clean.RUN_LOG)
        video_clean.LOCK_FILE = os.path.join(self.home, "session.lock")
        base = 53200 + (os.getpid() % 40) * 10
        # بورت لكل اختبار: خادم اختبار سايب مفتوح ما يخدش طلب الاختبار اللي بعده
        HandoffTest.port_offset = getattr(HandoffTest, "port_offset", 0) + 3
        base += HandoffTest.port_offset
        video_clean.LOCK_PORTS = (base, base + 1, base + 2)
        video_clean.LOCK_SOCKET = None
        video_clean.RUN_LOG = self.log
        self.port = video_clean.LOCK_PORTS[0]
        self.video = r"E:\episodes\Ben 10\1.mp4"
        self.addCleanup(self._restore)

    def _restore(self):
        (video_clean.LOCK_FILE, video_clean.LOCK_PORTS,
         video_clean.LOCK_SOCKET, video_clean.RUN_LOG) = self.saved

    def _watch(self):
        """عداد للمحاولات ونوم مسجّل: القرار اللي بنقيسه مش الزمن.

        بنستبدل video_clean.sleep (مرجع الموديول) مش time.sleep: استبدال
        time.sleep بيلمس العملية كلها، ونبض الجلسة بينام عليه في خيط تاني،
        فالقايمة كانت بتتعبى بـ30.0 من النبض مش من الكود اللي بنقيسه.
        """
        attempts = {"count": 0}
        sleeps = []
        real_try = video_clean._try_open_ports
        real_sleep = video_clean.sleep

        def counting(line, nonce, timeout):
            attempts["count"] += 1
            return real_try(line, nonce, timeout)

        def recording(seconds):
            sleeps.append(seconds)

        video_clean._try_open_ports = counting
        video_clean.sleep = recording
        self.addCleanup(lambda: setattr(video_clean, "_try_open_ports", real_try))
        self.addCleanup(lambda: setattr(video_clean, "sleep", real_sleep))
        return attempts, sleeps

    def _live_session_file(self):
        """ملف جلسة باسم عملية عايشة: النسخة التانية موجودة بس لسه بتفتح.

        الملف بيحمل توكن الجلسة زي ما صاحب الجلسة بيكتبه، ومن غيره مفيش
        تسليم أصلًا - ده اللي بيمنع أي عملية محلية من دفع مسارات للطابور.
        """
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("%d %s %s" % (os.getpid(), "1", video_clean.session_token()))

    def _log_text(self):
        try:
            with open(self.log, encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return ""

    # ---------------------------------------------------------------- التسليم
    def test_a_copy_that_is_still_starting_still_takes_the_file(self):
        """نسخة لسه بتفتح: التسليم بيستنى لحد ما خدمة القفل ترد."""
        self._live_session_file()
        owner = FakeOwner(self.port, delay=0.6)
        owner.start()
        self.addCleanup(owner.stop)

        started = time.time()
        handed = video_clean.open_in_running_copy([self.video])
        elapsed = time.time() - started

        self.assertTrue(handed, "the file was not handed to the starting copy")
        self.assertGreaterEqual(elapsed, 0.4, "it did not wait for the starting copy")
        self.assertTrue(owner.received, "the running copy never received a request")

    def test_no_running_copy_means_no_waiting(self):
        """مفيش نسخة أصلًا: محاولة واحدة، ومن غير أي نوم.

        القرار هو اللي بيتقاس، مش الساعة: اختبار بيقيس الزمن بيفشل على أبطأ
        runner حتى لو الكود صح، وده بيعاقب الجهاز مش الكود.
        """
        attempts, sleeps = self._watch()

        handed = video_clean.open_in_running_copy([self.video])

        self.assertFalse(handed)
        self.assertEqual(1, attempts["count"], "a plain launch retried for a copy that is not there")
        self.assertEqual([], sleeps, "a plain launch slept waiting for nobody")

    def test_a_dead_session_file_is_not_waited_for(self):
        """قفل ميت (pid مش عايش): القرار إن مفيش نسخة، فمفيش نوم ولا محاولة تانية."""
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("999999 1")
        attempts, sleeps = self._watch()

        handed = video_clean.open_in_running_copy([self.video])

        self.assertFalse(handed)
        self.assertEqual(0, video_clean._starting_copy_pid(), "a dead pid was treated as a live copy")
        self.assertEqual(1, attempts["count"], "a dead session file was retried")
        self.assertEqual([], sleeps, "a dead session file was waited for")

    # ---------------------------------------------------------------- السجل
    def test_the_log_names_the_files_and_whether_they_were_handed(self):
        self._live_session_file()
        owner = FakeOwner(self.port, delay=0.0)
        owner.start()
        self.addCleanup(owner.stop)

        video_clean.open_in_running_copy([self.video])
        text = self._log_text()

        self.assertIn("1.mp4", text, "the log does not say which file arrived")
        self.assertIn("handed", text, "the log does not say whether the file was handed over")
        self.assertNotIn("Ben 10", text, "the log carries the user's folder path")

    def test_a_launch_with_no_copy_logs_that_nothing_took_the_file(self):
        self._live_session_file()
        video_clean.open_in_running_copy([self.video])
        text = self._log_text()

        self.assertIn("1.mp4", text)
        self.assertIn("no running copy", text)

    def test_the_argv_line_keeps_options_and_shortens_paths(self):
        text = video_clean.describe_argv(["--open-paths", self.video, "%*"])

        self.assertIn("--open-paths", text)
        self.assertIn("1.mp4", text)
        self.assertNotIn("Ben 10", text)
        self.assertEqual(video_clean.describe_argv([]), "(no arguments)")


class RaiseTest(unittest.TestCase):
    """رفع نافذة النسخة التانية: بيستنى لحد ما النافذة تظهر، وبيقول النتيجة."""

    def setUp(self):
        self.saved = (engine.other_window_pid, video_clean._find_window_for_pid,
                      video_clean._raise_window, video_clean._allow_foreground,
                      video_clean.WINDOWS)
        video_clean.WINDOWS = True
        video_clean._allow_foreground = lambda pid: True
        engine.other_window_pid = lambda: 4242
        self.addCleanup(self._restore)

    def _restore(self):
        (engine.other_window_pid, video_clean._find_window_for_pid,
         video_clean._raise_window, video_clean._allow_foreground,
         video_clean.WINDOWS) = self.saved

    def test_a_window_that_is_not_up_yet_is_waited_for(self):
        calls = {"find": 0}

        def find(_pid):
            calls["find"] += 1
            return 0 if calls["find"] < 3 else 77

        video_clean._find_window_for_pid = find
        video_clean._raise_window = lambda hwnd: hwnd == 77

        self.assertTrue(engine.raise_other_window())
        self.assertGreaterEqual(calls["find"], 3, "it gave up before the window appeared")

    def test_raising_gives_up_when_no_window_ever_appears(self):
        video_clean._find_window_for_pid = lambda _pid: 0
        video_clean._raise_window = lambda _hwnd: False

        started = time.time()
        raised = engine.raise_other_window(wait=0.3)
        elapsed = time.time() - started

        self.assertFalse(raised)
        self.assertLess(elapsed, 3.0, "the wait is not bounded")

    def test_no_other_copy_means_no_raise(self):
        engine.other_window_pid = lambda: 0
        video_clean._find_window_for_pid = lambda _pid: self.fail("searched for a window")
        self.assertFalse(engine.raise_other_window(wait=0))


if __name__ == "__main__":
    unittest.main()
