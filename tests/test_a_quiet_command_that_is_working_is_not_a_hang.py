# -*- coding: utf-8 -*-
"""A command that prints nothing but keeps working is not a hang.

The idle deadline added in #359 kills a command that has printed nothing for
900 seconds. That is right for a command that has stopped, and wrong for one
that is computing: a step that unpacks an archive or runs a long computation in
silence looks exactly like a hang to a reader that only watches the output, and
killing it throws away real work.

So the deadline now asks the question it means: is the process still using the
processor? On POSIX the sample is the process group from /proc (the group the
command already gets, `start_new_session`). On Windows it is GetProcessTimes on
the process handle plus the direct children from a Toolhelp snapshot - ctypes
from the standard library, no dependency. Where the machine cannot measure, the
answer is "no evidence of work" and the old behaviour stands rather than a guess.
"""
import os
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import video_clean  # noqa: E402


BUSY_CHILD = ("import time\n"
              "end = time.time() + 2.5\n"
              "value = 0\n"
              "while time.time() < end:\n"
              "    value += 1\n"
              "print('finished')\n")
IDLE_CHILD = ("import time\n"
              "time.sleep(3)\n"
              "print('finished')\n")


class AQuietCommandThatIsWorkingIsNotAHang(unittest.TestCase):
    def setUp(self):
        # الرسالة بتتترجم: الاختبار بيقرا الكلام الإنجليزي عشان يقول إن الفرع
        # الصح هو اللي اشتغل، مش عشان يثبّت الصياغة.
        self.previous_language = video_clean.i18n.language()
        video_clean.i18n.set_language("en")
        self.addCleanup(video_clean.i18n.set_language, self.previous_language)

    def test_a_silent_command_that_is_working_survives_the_deadline(self):
        """Half a second of silence is a hang only if nothing is happening."""
        started = time.time()
        try:
            video_clean.run_cmd([sys.executable, "-u", "-c", BUSY_CHILD], idle_timeout=0.6)
        except RuntimeError as error:
            self.fail("a command that was working was stopped as a hang: %s" % error)
        self.assertGreater(time.time() - started, 2.0,
                           "the command was ended before it finished its work")

    def test_a_silent_command_that_is_idle_is_still_stopped(self):
        """The case the deadline exists for must still be caught."""
        started = time.time()
        with self.assertRaises(RuntimeError) as caught:
            video_clean.run_cmd([sys.executable, "-u", "-c", IDLE_CHILD], idle_timeout=0.6)
        self.assertIn("stopped responding", str(caught.exception))
        self.assertLess(time.time() - started, 2.5,
                        "the idle command was allowed to run to its own end")

    def test_the_measurement_is_what_extends_the_deadline(self):
        """Not a longer number: the gate itself, proved by removing it."""
        original = video_clean._still_working
        video_clean._still_working = lambda proc, sample_seconds=0.5: False
        try:
            with self.assertRaises(RuntimeError) as caught:
                video_clean.run_cmd([sys.executable, "-u", "-c", BUSY_CHILD],
                                    idle_timeout=0.6)
        finally:
            video_clean._still_working = original
        self.assertIn("stopped responding", str(caught.exception))

    def test_no_measurement_means_the_old_behaviour(self):
        """Where the machine cannot measure, the answer is not a guess."""
        original = video_clean._group_cpu_seconds
        video_clean._group_cpu_seconds = lambda pid: None
        try:
            fake = type('FakeProc', (), {'pid': os.getpid()})()
            self.assertFalse(video_clean._still_working(fake))
        finally:
            video_clean._group_cpu_seconds = original

    def test_the_reading_moves_with_real_work(self):
        """The sampler reads the process it was given, not a constant."""
        if os.name == "nt":
            self.skipTest("the POSIX sampler is proved by the two tests above")
        child = subprocess.Popen([sys.executable, "-u", "-c", BUSY_CHILD])
        try:
            first = video_clean._group_cpu_seconds(child.pid)
            self.assertIsNotNone(first, "the sampler could not read /proc")
            time.sleep(0.6)
            second = video_clean._group_cpu_seconds(child.pid)
            self.assertIsNotNone(second)
            self.assertGreater(second, first, "a busy process showed no processor time")
        finally:
            child.wait()


if __name__ == "__main__":
    unittest.main()
