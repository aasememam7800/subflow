# -*- coding: utf-8 -*-
"""قفل النسخة الواحدة: نسخة حية → مفيش تشغيل، قفل ميت → بيتاخد.

كل حالة بتشتغل على ملف جلسة وبورتات مؤقتة في مجلد مؤقت، عشان ما نلمسش جلسة حقيقية.
"""
import json
import os
import socket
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
print("CLAIM", video_clean.acquire_single_instance(), video_clean.LOCK_PORTS[0],
      flush=True)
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
print("CLAIM", video_clean.acquire_single_instance(), video_clean.LOCK_PORTS[0],
      flush=True)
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
print("CLAIM", video_clean.acquire_single_instance(), video_clean.LOCK_PORTS[0],
      flush=True)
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
        # صفر: النظام هو اللي يختار البورت. مدى ثابت كان بيخلي تشغيلين متوازيين
        # يتخانقوا على نفس الرقم، واللي بيخسر بيبان كأنه عيب في القفل.
        video_clean.LOCK_PORTS = (0,)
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
                    "LOCK_PORTS": "0",
                    "HOLD": hold,
                    "BEAT": os.environ.get("BEAT", "0.1")})
        child = subprocess.Popen([sys.executable, script], env=env,
                                 stdout=subprocess.PIPE, text=True)
        first = child.stdout.readline().strip()
        # الابن بيقول البورت اللي النظام اداهوله، والأب بيتبناه: من غير كده
        # الأب بيسأل بورت مش بتاع حد ويقرا «مفيش نسخة» وهو فيه.
        parts = first.split()
        if len(parts) == 3 and parts[2].isdigit() and int(parts[2]):
            video_clean.LOCK_PORTS = (int(parts[2]),)
            first = " ".join(parts[:2])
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

    def test_the_port_the_system_chose_is_the_one_that_gets_asked(self):
        """بورت صفر معناه «سيب النظام يختار»: السؤال بعد كده لازم يروح للبورت
        اللي اتاخد فعلًا، مش لصفر اللي محدش بيرد عليه."""
        self.assertTrue(video_clean.acquire_single_instance())
        self.assertNotEqual(0, video_clean.LOCK_PORTS[0],
                            "the port the system chose was never recorded")
        self.assertEqual(os.getpid(), video_clean._live_subflow_pid(),
                         "nobody answered on the port we actually own")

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


class ListenerAuthenticationTests(unittest.TestCase):
    """بورت القفل بيثبت مين بيتكلم: توكن الجلسة هو الباب.

    العيب اللي المجموعة دي بتمسكه: البورت كان بياخد «subflow open [...]» من أي
    عملية محلية ويدفع لحد 32 مسار للطابور، وأي عملية ماسكة البورت كانت ترد
    «subflow <pid>» وتخلي النسخة الجديدة تفتح. الاختبارات هنا بتشتغل على
    مستمع حقيقي في نفس العملية وعلى بورت عشوائي، وبتتكلم معاه بسوكيت زي أي
    عملية تانية - نفس الباب اللي العملية الغريبة بتدخل منه.
    """

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.saved = (video_clean.LOCK_FILE, video_clean.LOCK_PORTS)
        video_clean.LOCK_FILE = os.path.join(self.folder, "session.lock")
        video_clean.take_open_paths()
        self.addCleanup(self._restore)
        self._write_session()
        self.sock = video_clean._bind_lock(0)
        video_clean._answer_probes(self.sock)
        self.port = self.sock.getsockname()[1]
        video_clean.LOCK_PORTS = (self.port,)

    def _restore(self):
        try:
            self.sock.close()
        except Exception:
            pass
        video_clean.take_open_paths()
        (video_clean.LOCK_FILE, video_clean.LOCK_PORTS) = self.saved

    def _write_session(self, pid=None, token=None):
        with open(video_clean.LOCK_FILE, "w", encoding="utf-8") as handle:
            handle.write("%d %s %s" % (os.getpid() if pid is None else pid, "1",
                                       video_clean.session_token() if token is None
                                       else token))

    def _say(self, line, expect=128):
        probe = socket.create_connection(("127.0.0.1", self.port), timeout=2)
        try:
            probe.settimeout(2)
            probe.sendall(line)
            return probe.recv(expect).decode("ascii", "ignore").strip()
        finally:
            probe.close()

    def _signed_open(self, paths, token=None):
        payload = json.dumps(paths)
        nonce = "n0nce"
        mac = video_clean._mac("open %s %s" % (nonce, payload),
                               video_clean.session_token() if token is None else token)
        return ("subflow open %s %s %s\n" % (nonce, mac, payload)).encode("utf-8")

    def test_an_open_without_the_token_never_reaches_the_queue(self):
        """الطلب القديم، من عملية محلية: مرفوض، والطابور فاضي."""
        reply = self._say(b'subflow open ["C:\\\\x\\\\evil.mp4"]\n')
        self.assertIn("ignored unauthenticated", reply)
        self.assertNotIn("took", reply)
        self.assertEqual([], video_clean.take_open_paths(),
                         "an unauthenticated request put paths in the queue")

    def test_an_open_signed_with_the_session_token_is_taken(self):
        """النسخة اللي معاها التوكن (من ملف الجلسة) لسه بتسلّم عادي."""
        paths = [r"C:\x\a.mp4", r"C:\x\b.srt"]
        reply = self._say(self._signed_open(paths))
        self.assertIn("took 2", reply)
        self.assertEqual(paths, video_clean.take_open_paths(),
                         "a signed request did not reach the queue")

    def test_a_session_file_from_an_earlier_session_does_not_work(self):
        """التوكن بيموت مع الجلسة: ملف جلسة قديم ما بيسلّمش لحاجة جديدة.

        المستمع شغال بتوكن الجلسة دي، والملف اللي بيروح للنسخة اللي بعدها
        بيحمل توكن الجلسة اللي كتبته. ملف قديم بتوكن جلسة سابقة بيتبعت
        ويتترفض - فالملف القديم مش مفتاح.
        """
        self._write_session(token="token-from-an-earlier-session")
        self.assertFalse(video_clean.open_in_running_copy([r"C:\x\a.mp4"], wait=0),
                         "a request signed with an old session's token was accepted")
        self.assertEqual([], video_clean.take_open_paths())

    def test_a_probe_does_not_leak_the_token(self):
        """سؤال عادي بيرد بالـpid وبإثبات، والتوكن نفسه ما بيمشيش على السلك."""
        reply = self._say(b"subflow? n0nce\n")
        token = video_clean.session_token()
        self.assertTrue(reply.startswith("subflow "), reply)
        self.assertNotIn(token, reply, "the session token went over the socket")
        self.assertIn(video_clean._mac("probe n0nce", token), reply)

    def test_a_foreign_process_on_the_port_is_not_a_live_copy(self):
        """عملية تانية ماسكة البورت وبترد «subflow <pid>»: مش دليل حياة."""
        self._write_session(pid=os.getpid())
        fake = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        fake.bind(("127.0.0.1", 0))
        fake.listen(2)
        port = fake.getsockname()[1]
        video_clean.LOCK_PORTS = (port,)
        self.addCleanup(fake.close)

        def answer():
            try:
                connection, _ = fake.accept()
                connection.settimeout(1.0)
                connection.recv(128)
                connection.sendall(b"subflow 4242 took 1 deadbeef\n")
                connection.close()
            except Exception:
                pass

        threading.Thread(target=answer, daemon=True).start()
        self.assertFalse(video_clean._probe_lock(port).get("alive"),
                         "a reply with no matching MAC was accepted as a live copy")
        self.assertEqual(0, video_clean._live_subflow_pid())

    def test_a_foreign_took_does_not_take_the_files(self):
        """«took» من عملية تانية ما بتاخدش الملفات: الحارس على جهة العميل.

        `_try_open_ports` بيرفض «took» الـMAC بتاعه مش مطابق للـnonce اللي
        بعتناه، ومحدش كان بيقيس الحارس ده: الاختبار اللي فوق بيقيس `_probe_lock`،
        وده مسار تاني. من غيره، أي عملية محلية ترد «took» كانت بتخلي النسخة دي
        تقفل وتسيب الملف في الطابور بتاعها.
        """
        self._write_session(pid=os.getpid())
        fake = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        fake.bind(("127.0.0.1", 0))
        fake.listen(4)
        port = fake.getsockname()[1]
        video_clean.LOCK_PORTS = (port,)
        self.addCleanup(fake.close)

        def answer():
            while True:
                try:
                    connection, _ = fake.accept()
                except Exception:
                    return
                try:
                    connection.settimeout(1.0)
                    connection.recv(128)
                    connection.sendall(b"subflow 4242 took 1 deadbeef\n")
                except Exception:
                    pass
                finally:
                    try:
                        connection.close()
                    except Exception:
                        pass

        threading.Thread(target=answer, daemon=True).start()
        while video_clean.take_open_paths():
            pass
        handed = video_clean.open_in_running_copy(["clip.srt"], timeout=0.5, wait=0.0)
        self.assertFalse(handed,
                         "a 'took' with no matching MAC was accepted as a handoff")
        self.assertEqual([], video_clean.take_open_paths(),
                         "the files were handed to a process that did not prove it "
                         "was the running copy")

    def test_a_session_file_whose_process_is_gone_is_not_probed(self):
        """ملف باسم عملية ميتة مش جلسة: مفيش سؤال بورت أصلًا."""
        self._write_session(pid=999999)
        fake = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        fake.bind(("127.0.0.1", 0))
        fake.listen(2)
        port = fake.getsockname()[1]
        video_clean.LOCK_PORTS = (port,)
        self.addCleanup(fake.close)
        accepted = []

        def answer():
            try:
                connection, _ = fake.accept()
                accepted.append(True)
                connection.close()
            except Exception:
                pass

        threading.Thread(target=answer, daemon=True).start()
        self.assertEqual(0, video_clean._live_subflow_pid())
        time.sleep(0.2)
        self.assertEqual([], accepted,
                         "a session file naming a dead process was still probed")
