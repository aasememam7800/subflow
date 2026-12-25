# -*- coding: utf-8 -*-
"""الشغل القديم بيموت هو وكل اللي طلّعه، والإلغاء بيوصله وهو شغال.

مسار فصل الموسيقى بيعمل مفسّر تاني تحت الأمر، وقتل الأب لوحده بيسيب الابن
بيحرق المعالج بعد ما الشاشة قالت إن الشغل اتلغى. التست ده بيقيس الضمان نفسه:
الابن التاني بيتولد، الإلغاء بييجي، والابن التاني لازم يكون خلص.

كل استناه هنا محدود بمهلة وبيفشل برسالة بدل ما يعلّق: تست بيعلّق على جهاز
عادي أسوأ من تست بيفشل، واللي بيقرا الرسالة بيعرف هو مستني إيه.
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import childproc  # noqa: E402
import musicpack  # noqa: E402

WINDOWS = os.name == "nt"
STILL_ACTIVE = 259


def _windows_running(pid):
    """على ويندوز: العملية موجودة ولسه شغالة (مش خرجت)."""
    import ctypes
    query_limited = 0x1000
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(query_limited, False, int(pid))
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _posix_running(pid):
    """على POSIX: /proc بيقول شغالة ولا زومبي.

    os.kill(pid, 0) بينجح مع الزومبي كمان، فاللي بيفرق هو الحالة: Z يعني خلصت
    ومستنية اللي يجمعها.
    """
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8") as handle:
            fields = handle.read().rsplit(") ", 1)[1].split(" ", 1)
    except OSError:
        return False
    return fields[0] != "Z"


def _running(pid):
    return _windows_running(pid) if WINDOWS else _posix_running(pid)


def _wait_until(predicate, timeout, message):
    """بيستنى لحد المهلة، وبعدها بيرجّع False - النداء اللي فوق بيفشل بالرسالة."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


class Owner(object):
    """نفس شكل اللي stream_run بياخده: proc للطفل وcancel للإلغاء."""

    def __init__(self):
        self.proc = None
        self.cancel = threading.Event()


class TheTreeDiesTogether(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.pidfile = os.path.join(self.folder, "grandchild.pid")
        self.grandchild = 0
        self.addCleanup(self._kill_grandchild)

    def _kill_grandchild(self):
        """تنضيف: الابن التاني ما يفضلش شغال لو التست وقع في النص."""
        if not self.grandchild or not _running(self.grandchild):
            return
        try:
            if WINDOWS:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.grandchild)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=15)
            else:
                os.kill(self.grandchild, 9)
        except Exception:
            pass

    def test_cancelling_a_stream_run_kills_the_child_and_its_child(self):
        script = (
            "import subprocess, sys, time\n"
            "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'],\n"
            "                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,\n"
            "                       stderr=subprocess.DEVNULL)\n"
            "open(sys.argv[1], 'w').write(str(kid.pid))\n"
            "while True:\n"
            "    print('working', flush=True)\n"
            "    time.sleep(0.1)\n")
        owner = Owner()
        finished = threading.Event()

        def run():
            try:
                musicpack.stream_run([sys.executable, "-c", script, self.pidfile],
                                     timeout=120, owner=owner)
            finally:
                finished.set()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()

        def grandchild_pid():
            try:
                with open(self.pidfile, encoding="utf-8") as handle:
                    text = handle.read().strip()
            except OSError:
                return 0
            self.grandchild = int(text) if text else 0
            return self.grandchild

        self.assertTrue(_wait_until(lambda: bool(grandchild_pid()), 20,
                                    "the grandchild never started"),
                        "the grandchild never started, so nothing is proved")

        owner.cancel.set()
        self.assertTrue(_wait_until(finished.is_set, 20, "the run never returned"),
                        "the cancel did not stop the run: it was still reading after 20s")
        self.assertFalse(_running(self.grandchild),
                         "the grandchild outlived the cancel: the child was killed, its tree was not")


class TheParentDiesFirst(unittest.TestCase):
    """الأب بيموت قبل الإلغاء، والابن التاني لازم يموت برضه.

    ده الفرق بين الهوية المسجّلة وقت الولادة والبحث عنها وقت القتل: بعد ما
    الأب يموت، getpgid على pid بتاعه بيرمي ProcessLookupError، والرمي المبلوع
    كان معناه إن الإلغاء رجع بنجاح والابن التاني لسه بياكل المعالج.
    """

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.pidfile = os.path.join(self.folder, "grandchild.pid")
        self.grandchild = 0
        self.addCleanup(self._kill_grandchild)

    def _kill_grandchild(self):
        if not self.grandchild or not _running(self.grandchild):
            return
        try:
            if WINDOWS:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.grandchild)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=15)
            else:
                os.kill(self.grandchild, 9)
        except Exception:
            pass

    def _grandchild_pid(self):
        try:
            with open(self.pidfile, encoding="utf-8") as handle:
                text = handle.read().strip()
        except OSError:
            return 0
        self.grandchild = int(text) if text else 0
        return self.grandchild

    def test_killing_after_the_parent_is_gone_still_reaches_the_grandchild(self):
        script = (
            "import subprocess, sys\n"
            "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'],\n"
            "                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,\n"
            "                       stderr=subprocess.DEVNULL)\n"
            "open(sys.argv[1], 'w').write(str(kid.pid))\n")
        proc = childproc.spawn([sys.executable, "-c", script, self.pidfile],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertTrue(_wait_until(lambda: bool(self._grandchild_pid()), 20,
                                    "the grandchild never started"),
                        "the grandchild never started, so nothing is proved")
        self.assertTrue(_wait_until(lambda: proc.poll() is not None, 20,
                                    "the parent never exited"),
                        "the parent did not exit, so this is not the parent-dead case")
        self.assertTrue(_running(self.grandchild),
                        "the grandchild was already gone before the kill, so nothing is proved")
        childproc.kill_tree(proc)
        self.assertTrue(_wait_until(lambda: not _running(self.grandchild), 20,
                                    "the grandchild survived the kill"),
                        "the grandchild survived: the group was looked up after the parent died")

    def test_an_unrecorded_group_is_reported_not_papered_over(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            with self.assertRaises(childproc.KillFailed):
                childproc.kill_tree(proc)
        finally:
            proc.kill()
            proc.wait(10)
