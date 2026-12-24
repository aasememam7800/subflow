# -*- coding: utf-8 -*-
"""An external command gets a deadline, and stopping it stops what it started.

The door here is run_cmd, which every external step goes through (extraction,
demucs, denoise, clean-video, burn, pip). Before this file, run_cmd had a
timeout branch that exactly one of its call sites passed: a hung ffmpeg sat
there until the user gave up, and cancelling killed the process we spawned and
left its children running.

The deadline is idle time, not total time: a two-hour burn keeps printing
progress and must not be killed at the mark, while a command that prints
nothing for the idle window is stopped.
"""
import inspect
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

# على صندوق لينكس tkinter مش مسطّب، وvideo_clean بيسحبه
import tkstub  # noqa: E402

tkstub.install()

import video_clean  # noqa: E402


def alive(pid):
    """العملية لسه بتشتغل؟

    os.kill(pid, 0) لوحده مش كفاية: العملية اللي اتقتلت ولسه ما اتمسحتش من
    الجدول (زومبي) بترد عليه بنجاح، فكان الاختبار بيقول «لسه شغالة» عن عملية
    ميتة. الحالة من /proc هي اللي بتفرّق.
    """
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open("/proc/%d/stat" % pid, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False
    except Exception:
        return True


class ACommandCannotRunForever(unittest.TestCase):
    def setUp(self):
        # الرسالة بتتترجم: الاختبار بيقرا الكلام الإنجليزي عشان يقول إن الفرع
        # الصح هو اللي اشتغل، مش عشان يثبّت الصياغة (ده شغل check_release).
        self.previous_language = video_clean.i18n.language()
        video_clean.i18n.set_language("en")
        self.addCleanup(video_clean.i18n.set_language, self.previous_language)

    def test_every_call_site_gets_a_deadline_without_asking_for_one(self):
        """الافتراضي هو الإصلاح: الأماكن اللي مش بتعدّي مهلة هي الأغلبية."""
        default = inspect.signature(video_clean.run_cmd).parameters["idle_timeout"].default
        self.assertIsNotNone(default, "run_cmd still runs forever unless the caller remembers")
        self.assertEqual(default, video_clean.DEFAULT_IDLE_TIMEOUT)
        self.assertGreater(video_clean.DEFAULT_IDLE_TIMEOUT, 60)

    def test_a_silent_hung_command_is_stopped(self):
        """الأمر بيسكت، والوقت المسموح نص ثانية، والأمر نفسه عايش خمسة.

        الخمسة دي عمر الـfixture نفسه مش حد أداء: من غير الإصلاح الأمر بيعيش
        الخمسة ويخلص عادي، فالاختبار بيفشل («سبناه يخلص، يبقى مفيش حاجة وقفته»)
        وما بيتعلّقش.

        الدليل على إن الابن مات هو ملف بيكتبه هو لو كمّل لعمره (تلات ثواني)،
        مش سؤال لنظام التشغيل عن الـpid: على ويندوز os.kill(pid, 0) مش فحص
        حياة، بيرمي OSError على pid مش قادر يفتحه بدل ما يقول مات.
        """
        home = tempfile.mkdtemp(prefix="subflow-deadline-")
        self.addCleanup(shutil.rmtree, home, True)
        pid_file = os.path.join(home, "child.pid")
        finished_file = os.path.join(home, "child.finished")
        child_code = ("import sys, time\n"
                      "time.sleep(3)\n"
                      "open(sys.argv[1], 'w').write('finished')\n")
        code = ("import subprocess, sys, time\n"
                "child = subprocess.Popen([sys.executable, '-c', sys.argv[2], sys.argv[1]])\n"
                "open(sys.argv[3], 'w').write(str(child.pid))\n"
                "time.sleep(5)\n")
        seen = {}

        def cleanup():
            try:
                with open(pid_file, "r", encoding="utf-8") as handle:
                    pid = int(handle.read().strip() or 0)
            except Exception:
                return
            if pid:
                try:
                    os.kill(pid, 9)
                except Exception:
                    pass

        self.addCleanup(cleanup)
        started = time.time()
        try:
            video_clean.run_cmd([sys.executable, "-u", "-c", code,
                                 finished_file, child_code, pid_file],
                                idle_timeout=0.5)
        except RuntimeError as error:
            seen["error"] = error
        elapsed = time.time() - started
        self.assertIn("error", seen,
                      "the command was allowed to finish, so nothing ended it")
        self.assertIn("stopped responding", str(seen["error"]))
        self.assertLess(elapsed, 2.5,
                        "the command ran %.1f s: the deadline did not end it" % elapsed)
        deadline = time.time() + 4
        while time.time() < deadline and not os.path.exists(finished_file):
            time.sleep(0.1)
        self.assertFalse(os.path.exists(finished_file),
                         "the command's child finished its own work, so the deadline "
                         "did not stop it")

    def test_a_command_that_keeps_talking_is_not_stopped(self):
        """الحكم على السكوت مش على الطول: ترميز طويل بيكتب تقدّمه لازم يكمّل."""
        code = ("import sys, time\n"
                "for i in range(20):\n"
                "    print('tick', i, flush=True)\n"
                "    time.sleep(0.2)\n")
        output = video_clean.run_cmd([sys.executable, "-u", "-c", code], idle_timeout=1)
        self.assertIn("tick 19", output, "a command that kept printing was killed anyway")

    def test_the_windows_stop_goes_through_the_tree(self):
        """شكل الأمر على ويندوز - تحقق من الشكل، مش من السلوك.

        مفيش killpg على ويندوز، والـpid اللي بنقتله بيولّد أبناء. taskkill /T
        هو اللي بيمشي على الشجرة هناك، وده الجزء اللي مش ممكن يتشغّل على لينكس.
        """
        calls = []

        class FakeProc(object):
            pid = 4242

            def wait(self, timeout=None):
                raise RuntimeError("still running")

            def kill(self):
                calls.append("kill")

        with mock.patch.object(video_clean, "WINDOWS", True), \
                mock.patch.object(video_clean.subprocess, "run",
                                  side_effect=lambda cmd, **kw: calls.append(cmd)):
            video_clean._end_process(FakeProc())
        self.assertTrue(calls, "nothing was run to stop the command")
        self.assertEqual(calls[0][:2], ["taskkill", "/T"], calls[0])
        self.assertIn("/PID", calls[0])
        self.assertIn("4242", calls[0])
        self.assertIn("kill", calls,
                      "the command was never killed outright after the tree kill did not take")

    def test_cancelling_takes_the_children_with_it(self):
        """demucs بيشغّل بايثون تاني: قتل الأب لوحده بيسيب التفريغ شغال في الخلفية."""
        if os.name == "nt":
            self.skipTest("this checks the process-group path, which is POSIX-only")
        home = tempfile.mkdtemp(prefix="subflow-children-")
        self.addCleanup(shutil.rmtree, home, True)
        marker = os.path.join(home, "child.pid")
        code = ("import subprocess, sys, time\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
                "open(sys.argv[1], 'w').write(str(child.pid))\n"
                "time.sleep(120)\n")
        job = {"cancel": threading.Event(), "proc": None}
        seen = {}
        child = {"pid": None}

        def work():
            try:
                video_clean.run_cmd([sys.executable, "-u", "-c", code, marker], job)
            except video_clean.Cancelled:
                seen["cancelled"] = True
            except Exception as error:
                seen["error"] = repr(error)

        def cleanup():
            # الاختبار القديم بيسيب الطفل عايش: منمسحوش بنفسنا هيقعد 120 ثانية
            pid = child["pid"]
            if pid and alive(pid):
                try:
                    os.kill(pid, 9)
                except Exception:
                    pass

        self.addCleanup(cleanup)
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                with open(marker, "r", encoding="utf-8") as handle:
                    text = handle.read().strip()
            except Exception:
                text = ""
            if text:
                child["pid"] = int(text)
                break
            time.sleep(0.05)
        self.assertIsNotNone(child["pid"], "the fake command never wrote its child's pid")
        job["cancel"].set()
        thread.join(30)
        self.assertTrue(seen.get("cancelled"), seen)
        deadline = time.time() + 10
        while time.time() < deadline and alive(child["pid"]):
            time.sleep(0.1)
        self.assertFalse(alive(child["pid"]),
                         "cancelling left the command's child running (pid %s)" % child["pid"])


if __name__ == "__main__":
    unittest.main()
