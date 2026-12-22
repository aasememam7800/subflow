# -*- coding: utf-8 -*-
"""قفل النسخة الواحدة: نسخة حية → مفيش تشغيل، قفل ميت → بيتاخد.

كل حالة بتشتغل على ملف جلسة وبورتات مؤقتة في مجلد مؤقت، عشان ما نلمسش جلسة حقيقية.
"""
import os
import subprocess
import sys
import tempfile
import threading
import textwrap
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "stubs"))

import video_clean

HOLDER = """
import sys, time, os
sys.path.insert(0, %r)
import video_clean
video_clean.LOCK_FILE = os.environ["LOCK_FILE"]
video_clean.LOCK_PORTS = tuple(int(p) for p in os.environ["LOCK_PORTS"].split(","))
video_clean.LOCK_SOCKET = None
print("CLAIM", video_clean.acquire_single_instance(), flush=True)
time.sleep(float(os.environ.get("HOLD", "10")))
"""

EXITING = """
# نفس مسار خروج تاب Tk بالظبط: shutdown() وبعدها os._exit(0)
import sys, os
sys.path.insert(0, %r)
import video_clean
video_clean.LOCK_FILE = os.environ["LOCK_FILE"]
video_clean.LOCK_PORTS = tuple(int(p) for p in os.environ["LOCK_PORTS"].split(","))
video_clean.LOCK_SOCKET = None
print("CLAIM", video_clean.acquire_single_instance(), flush=True)
video_clean.shutdown()
os._exit(0)
"""

HOLDER_BEAT = """
# صاحب الجلسة وبيبعت نبض بسرعة الاختبار
import sys, os, time
sys.path.insert(0, %r)
import video_clean
video_clean.LOCK_FILE = os.environ["LOCK_FILE"]
video_clean.LOCK_PORTS = tuple(int(p) for p in os.environ["LOCK_PORTS"].split(","))
video_clean.LOCK_SOCKET = None
video_clean.SESSION_HEARTBEAT = float(os.environ.get("BEAT", "0.1"))
print("CLAIM", video_clean.acquire_single_instance(), flush=True)
time.sleep(float(os.environ.get("HOLD", "10")))
"""

SLEEPER = """
import time
print("UP", flush=True)
time.sleep(float(__import__("os").environ.get("HOLD", "10")))
"""


class LockTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.old = (video_clean.LOCK_FILE, video_clean.LOCK_PORTS, video_clean.LOCK_SOCKET)
        video_clean.LOCK_FILE = os.path.join(self.home, "session.lock")
        base = 52100 + (os.getpid() % 40) * 10
        video_clean.LOCK_PORTS = (base, base + 1, base + 2)
        video_clean.LOCK_SOCKET = None
        video_clean._SESSION_LOST[0] = False
        self._old_beat = (video_clean.SESSION_HEARTBEAT, video_clean.SESSION_STALE_SECONDS)
        self.addCleanup(self._restore)

    def _restore(self):
        sock = video_clean.LOCK_SOCKET
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        video_clean.LOCK_FILE, video_clean.LOCK_PORTS, video_clean.LOCK_SOCKET = self.old

    def _run(self, source, hold="10"):
        script = os.path.join(tempfile.mkdtemp(), "child.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(source % ROOT if "%r" in source else source)
        env = dict(os.environ)
        env.update({"LOCK_FILE": video_clean.LOCK_FILE,
                    "LOCK_PORTS": ",".join(str(p) for p in video_clean.LOCK_PORTS),
                    "HOLD": hold,
                    "BEAT": os.environ.get("BEAT", "0.1")})
        child = subprocess.Popen([sys.executable, script], env=env,
                                 stdout=subprocess.PIPE, text=True)
        first = child.stdout.readline().strip()
        def cleanup():
            child.kill()
            child.wait(timeout=10)
            child.stdout.close()
        self.addCleanup(cleanup)
        return child, first

    def _age_the_file(self, seconds):
        """بيرجّع وقت تعديل ملف الجلسة لورا، عشان يبقى «بايت من زمان»."""
        stamp = time.time() - seconds
        os.utime(video_clean.LOCK_FILE, (stamp, stamp))

    def _holder(self, hold="10"):
        child, line = self._run(HOLDER, hold)
        self.assertEqual(line, "CLAIM True", "the helper could not take the session")
        return child

    def _sleeping_pid(self, hold="10"):
        child, line = self._run(SLEEPER, hold)
        self.assertEqual(line, "UP")
        return child

    def test_free_session_is_taken(self):
        self.assertTrue(video_clean.acquire_single_instance())
        with open(video_clean.LOCK_FILE, encoding="utf-8") as handle:
            self.assertEqual(int(handle.read().split()[0]), os.getpid())

    def test_a_live_copy_blocks_the_new_one(self):
        self._holder()
        self.assertFalse(video_clean.acquire_single_instance())

    def test_a_stale_file_with_a_dead_pid_is_taken(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(dead.pid))
        self.assertTrue(video_clean.acquire_single_instance())
        with open(video_clean.LOCK_FILE, encoding="utf-8") as handle:
            self.assertEqual(int(handle.read().split()[0]), os.getpid())

    def test_a_file_with_nonsense_inside_is_taken(self):
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("not a pid")
        self._age_the_file(200)
        self.assertTrue(video_clean.acquire_single_instance())

    def test_a_bare_pid_with_nobody_answering_is_taken(self):
        """ملف قديم فيه pid لوحده (من غير بصمة) والـpid بقى لعملية تانية: قفل ميت.

        كل البورتات اتسألت ومحدش رد، يعني اللي شايل الرقم ده مش SubFlow. قبل كده
        البرنامج كان بيرفض يفتح ويقول «النسخة التانية مفتوحة» وهي مش مفتوحة.
        """
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(sleeper.pid))
        self._age_the_file(200)          # ملف بايت من زمان: قفل ميت
        self.assertTrue(video_clean.acquire_single_instance())
        with open(video_clean.LOCK_FILE, encoding="utf-8") as handle:
            self.assertEqual(int(handle.read().split()[0]), os.getpid())

    def test_the_session_is_taken_again_after_the_holder_exits(self):
        holder = self._holder(hold="1")
        holder.wait(timeout=10)
        time.sleep(0.2)
        self.assertTrue(video_clean.acquire_single_instance())

    def test_a_reused_pid_does_not_lock_him_out(self):
        """نفس الرقم، عملية تانية (ويندوز بيعيد استخدام الـpid): بناخد الجلسة."""
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            # بصمة وقت بدء غلط: العملية اللي شايلة الرقم دي مش اللي كتبت الملف
            handle.write("%d 123456789" % sleeper.pid)
        self.assertTrue(video_clean.acquire_single_instance())
        with open(video_clean.LOCK_FILE, encoding="utf-8") as handle:
            self.assertEqual(int(handle.read().split()[0]), os.getpid())

    def test_an_old_empty_file_is_not_a_lock(self):
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("")
        self._age_the_file(200)          # فاضي وبايت من زمان: قفل ميت
        self.assertTrue(video_clean.acquire_single_instance())

    def test_a_fresh_empty_file_blocks_us(self):
        """ملف لسه بيتكتب دلوقتي: ممكن يكون نسخة بتكتبه، فبنستنى بدل ما ناخده."""
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("")
        self.assertFalse(video_clean.acquire_single_instance())

    def test_a_clean_exit_releases_the_session(self):
        child, line = self._run(EXITING, "1")
        self.assertEqual(line, "CLAIM True")
        child.wait(timeout=15)
        self.assertFalse(os.path.exists(video_clean.LOCK_FILE),
                         "the lock file survived a clean exit")

    def test_a_marker_that_cannot_be_read_keeps_a_fresh_lock(self):
        """بصمة مش مقروءة وملف طازج: بنرفض، لأن الرفض أرحم من نافذتين."""
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("%d 999999" % sleeper.pid)      # بصمة مخزّنة، ومش هتتقرا
        real = video_clean._process_start_marker
        video_clean._process_start_marker = lambda pid: ""
        self.addCleanup(lambda: setattr(video_clean, "_process_start_marker", real))
        self.assertFalse(video_clean.acquire_single_instance())

    def test_a_marker_that_cannot_be_read_and_is_old_is_taken(self):
        """نفس الحالة بس الملف بايت من زمان ومحدش بيرد على البورتات: قفل ميت."""
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("%d 999999" % sleeper.pid)
        self._age_the_file(200)
        real = video_clean._process_start_marker
        video_clean._process_start_marker = lambda pid: ""
        self.addCleanup(lambda: setattr(video_clean, "_process_start_marker", real))
        self.assertTrue(video_clean.acquire_single_instance())

    def test_a_session_taken_by_another_copy_is_refused(self):
        """بعد الحجز بنقرا الملف تاني: لو بقى مش بتاعنا، بننسحب."""
        real = video_clean._take_session_file

        def thief():
            real()
            with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
                handle.write("424242 999")          # نسخة تانية كتبت اسمها
            return True

        video_clean._take_session_file = thief
        self.addCleanup(lambda: setattr(video_clean, "_take_session_file", real))
        self.assertFalse(video_clean.acquire_single_instance())

    # ---------- نبض الجلسة ----------
    def test_a_fresh_bare_pid_file_is_not_taken(self):
        """ملف لسه بيتكتب حالًا (pid لوحده) مش دليل على قفل ميت: بنرفض نفتح."""
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(sleeper.pid))
        self.assertFalse(video_clean.acquire_single_instance())

    def test_a_file_with_a_future_time_counts_as_fresh(self):
        """تغيير ساعة أو توقيت صيفي ممكن يخلي الوقت في المستقبل: بنعتبره طازج."""
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(sleeper.pid))
        ahead = time.time() + 300
        os.utime(video_clean.LOCK_FILE, (ahead, ahead))
        self.assertFalse(video_clean.acquire_single_instance())

    def test_an_old_bare_pid_file_is_taken(self):
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(sleeper.pid))
        self._age_the_file(200)
        self.assertTrue(video_clean.acquire_single_instance())

    def test_a_copy_that_answers_the_second_probe_blocks_us(self):
        """سؤال البورتات بيتكرر بعد نص ثانية: نسخة صحيت من النوم بترد في التاني."""
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(sleeper.pid))       # من غير بصمة
        self._age_the_file(200)                  # ولا حتى طازج
        real = video_clean._live_subflow_pid
        answers = [0, sleeper.pid]
        video_clean._live_subflow_pid = lambda: answers.pop(0) if answers else 0
        self.addCleanup(lambda: setattr(video_clean, "_live_subflow_pid", real))
        self.assertFalse(video_clean.acquire_single_instance())

    def _fast_beat(self, beat=0.05, stale=60.0):
        video_clean.SESSION_HEARTBEAT = beat
        video_clean.SESSION_STALE_SECONDS = stale
        self.addCleanup(self._restore_beat)
        return beat

    def _restore_beat(self):
        video_clean.SESSION_HEARTBEAT, video_clean.SESSION_STALE_SECONDS = self._old_beat

    def test_taking_the_session_twice_in_one_process_keeps_one_heartbeat(self):
        """جلسة بتتاخد وتتفك وتتاخد تاني في نفس العملية: نبض واحد، مش اتنين."""
        self._fast_beat()
        video_clean._stop_heartbeat()
        self.addCleanup(video_clean._stop_heartbeat)
        self.assertTrue(video_clean.acquire_single_instance())
        video_clean._release_session()          # زي ما التطبيق بيفك الجلسة وهو بيقفل
        self.assertTrue(video_clean.acquire_single_instance())
        beats = [thread for thread in threading.enumerate()
                 if thread.name == "subflow-session-heartbeat" and thread.is_alive()]
        self.assertEqual(len(beats), 1,
                         "a second claim in the same process must reuse the running heartbeat")

    def test_releasing_the_session_stops_the_heartbeat(self):
        """الفك بيمشي قبل الخروج: مفيش نبض بيفضل شغال بعد ما الجلسة تتقفل."""
        self._fast_beat()
        video_clean._stop_heartbeat()
        self.addCleanup(video_clean._stop_heartbeat)
        self.assertTrue(video_clean.acquire_single_instance())
        video_clean._release_session()
        beats = [thread for thread in threading.enumerate()
                 if thread.name == "subflow-session-heartbeat" and thread.is_alive()]
        self.assertEqual(beats, [],
                         "releasing the session must stop the heartbeat, not leave it running")

    def test_a_beat_waiting_on_a_slow_interval_picks_up_a_fast_one(self):
        """نبض مستني على 30 ثانية ما يمنعش الالتقاط السريع لما المدة تبقى 0.05.

        ده الشكل اللي سقّط الشارد التاني على ويندوز: الاختبار بيقصّر المدة،
        والخيط كان لسه نايم على المدة القديمة، فما لاحظش إن الجلسة بقت باسم
        pid تاني داخل الوقت اللي الاختبار مستنيه.
        """
        video_clean._stop_heartbeat()
        self.addCleanup(video_clean._stop_heartbeat)
        self._fast_beat(0.05)
        self.assertTrue(video_clean.acquire_single_instance())
        # المدة ترجع لـ30 (زي ما cleanup بيعمل بين الاختبارات) والخيط بيدخل يستنى
        # عليها، وبعدين ترجع 0.05 تاني: الخيط لسه نايم على 30 والمدة المسجّلة 0.05.
        video_clean.SESSION_HEARTBEAT = 30.0
        time.sleep(0.15)
        video_clean.SESSION_HEARTBEAT = 0.05
        video_clean._start_heartbeat()          # الطالب بقى مستعجل تاني
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("424242 999")
        deadline = time.time() + 3
        while time.time() < deadline and not video_clean.session_lost():
            time.sleep(0.02)
        self.assertTrue(video_clean.session_lost(),
                        "a beat left waiting on the old interval never noticed the new owner")

    def test_the_heartbeat_keeps_touching_the_file(self):
        self._fast_beat()
        self.assertTrue(video_clean.acquire_single_instance())
        first = os.path.getmtime(video_clean.LOCK_FILE)
        time.sleep(0.35)
        second = os.path.getmtime(video_clean.LOCK_FILE)
        self.assertGreater(second, first, "the heartbeat never touched the file")
        self.assertFalse(video_clean.session_lost())

    def test_the_holder_stands_down_when_the_file_names_another_pid(self):
        self._fast_beat()
        self.assertTrue(video_clean.acquire_single_instance())
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("424242 999")           # نسخة تانية خدت الجلسة
        deadline = time.time() + 5
        while time.time() < deadline and not video_clean.session_lost():
            time.sleep(0.05)
        self.assertTrue(video_clean.session_lost(), "the holder never stood down")

    def test_an_unreadable_file_is_not_evidence_of_another_copy(self):
        """قفل أنتي فيرس لحظي بيخلي الملف مش مقروء: بنفتكر إنه بتاعنا ونكمل."""
        self._fast_beat()
        self.assertTrue(video_clean.acquire_single_instance())
        os.remove(video_clean.LOCK_FILE)
        os.mkdir(video_clean.LOCK_FILE)          # القراءة بترمي استثناء
        time.sleep(0.35)
        self.assertFalse(video_clean.session_lost())

    def test_a_file_that_cannot_be_touched_keeps_the_holder_running(self):
        self._fast_beat()
        self.assertTrue(video_clean.acquire_single_instance())
        real = os.utime

        def refuse(path, times=None, **kwargs):
            raise OSError("locked")

        os.utime = refuse
        self.addCleanup(lambda: setattr(os, "utime", real))
        time.sleep(0.35)
        self.assertFalse(video_clean.session_lost(),
                         "a file we cannot touch is not proof of another copy")

    def test_a_beating_holder_blocks_a_new_copy_even_with_a_bare_pid(self):
        """صاحب الجلسة بيبعت نبض والبورتات بترد: النسخة التانية ما تفتحش."""
        child, line = self._run(HOLDER_BEAT, hold="12")
        self.assertEqual(line, "CLAIM True")
        first = os.path.getmtime(video_clean.LOCK_FILE)
        time.sleep(0.4)
        self.assertGreater(os.path.getmtime(video_clean.LOCK_FILE), first,
                           "the helper was not heartbeating")
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(sleeper.pid))       # ملف من غير بصمة، وصاحبه لسه شغال
        self.assertFalse(video_clean.acquire_single_instance())
        self.assertTrue(child.poll() is None, "the holder exited on its own")

    def test_no_termination_path_is_left(self):
        """مفيش مسار بيقفل نسخة تانية: الدالة القديمة اتشالت خلاص."""
        self.assertFalse(hasattr(video_clean, "_kill_pid"))

    # ---------------------------------------------------------------- الخروج
    def test_release_lock_removes_our_own_file(self):
        """الخروج بيفك القفل بنفسه: atexit مش بيشتغل على os._exit."""
        self.assertTrue(video_clean.acquire_single_instance())
        self.assertTrue(video_clean.release_lock())
        self.assertFalse(os.path.exists(video_clean.LOCK_FILE),
                         "the lock file survived a release")

    def test_release_lock_leaves_another_copys_file_alone(self):
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(sleeper.pid))
        self.assertFalse(video_clean.release_lock())
        self.assertTrue(os.path.exists(video_clean.LOCK_FILE),
                        "a copy removed a lock that was not its own")

    def test_stop_child_cuts_the_running_command(self):
        """قطع الأمر الجاري: ده اللي بيخلي الخروج ما يستناش خطوة طويلة."""
        stopped = []

        class Proc(object):
            def terminate(self):
                stopped.append("terminate")

        self.assertTrue(video_clean.stop_child({"cancel": None, "proc": Proc()}))
        self.assertEqual(["terminate"], stopped)
        self.assertFalse(video_clean.stop_child({"cancel": None, "proc": None}))

    def test_a_wedged_holder_does_not_lock_him_out(self):
        """نسخة عايشة ومتجمّدة: ملفها ما اتلمسش من SESSION_STALE_SECONDS ومحدش بيرد.

        ده الشكل اللي المستخدم بيسميه «نسخة شبح»: العملية موجودة، النافذة مش
        موجودة، والقفل بيمنع الفتح للأبد. صاحب الجلسة بيمسح الملف كل نبضة،
        فالعمر هو الدليل إن النبض وقف.
        """
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("%d %s" % (sleeper.pid,
                                    video_clean._process_start_marker(sleeper.pid)))
        self._age_the_file(200)
        self.assertTrue(video_clean.acquire_single_instance())

    def test_a_live_holder_with_a_fresh_file_still_blocks(self):
        """نفس الحالة بس الملف لسه طازج: النبض شغال، فالنسخة شغالة - بنرفض."""
        sleeper = self._sleeping_pid()
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("%d %s" % (sleeper.pid,
                                    video_clean._process_start_marker(sleeper.pid)))
        self.assertFalse(video_clean.acquire_single_instance())


if __name__ == "__main__":
    unittest.main()


class OneHeartbeatTest(unittest.TestCase):
    """نبض واحد للعملية، ومفيش نبض بيفضل شغال بعد ما الجلسة تتقفل.

    العيب اللي الاختبارات دي بتحرسه: كل نداء حجز كان بيفتح خيط نبض جديد وما
    بيقفلوش. الشارد اللي بيشغّل كذا ملف بيحرق فيديو في نفس العملية كان بيخلص
    بستة خيوط نايمة بتشتغل وهي بتتقفل، والعملية بتقع على ويندوز بفساد في
    الـheap (0xc0000374) من غير أي استثناء - الشارد التاني مات كده مرتين.
    """

    NAME = "subflow-session-heartbeat"

    def setUp(self):
        video_clean._stop_heartbeat()
        self.addCleanup(video_clean._stop_heartbeat)

    def beats(self):
        return [t for t in threading.enumerate()
                if t.name == self.NAME and t.is_alive()]

    def test_two_burns_in_one_process_keep_exactly_one_heartbeat(self):
        video_clean._start_heartbeat()
        video_clean._start_heartbeat()
        self.assertEqual(len(self.beats()), 1,
                         "a second claim must reuse the running heartbeat, not start another")

    def test_teardown_stops_the_heartbeat_and_waits_for_it(self):
        video_clean._start_heartbeat()
        self.assertTrue(video_clean._stop_heartbeat(),
                        "the heartbeat has to be gone before the process exits")
        self.assertEqual(self.beats(), [],
                         "no heartbeat thread may survive the session teardown")
