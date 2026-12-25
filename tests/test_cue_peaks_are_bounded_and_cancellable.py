# -*- coding: utf-8 -*-
"""أعمدة الموجة: الذاكرة محدودة، والإلغاء بيوقف الحساب فعلًا.

الجزء ده من P1-9 زي التصدير: نفس الملاحظة، نصين. التصدير كان بيقرا الملف
اللي اتفتح بعد الضغط، والموجة كانت بتمسك تفريغ الملف كله في الذاكرة عشان
ترسم 220 عمود، وما كانتش بتلغي: `subprocess.run(stdout=PIPE, timeout=120)`
بيقرا كل الـPCM قبل أي حساب، والإلغاء بيستنى الـtimeout.

الاتنين بيتقاسوا بأرقام مش بقراءة اللوب:

* محدود: ذروة الذاكرة اللي الحساب بيحجزها على ملف طويل بتفضل صغيرة، وعدد
  الأعمدة اللي بيرجع هو المطلوب.
* ملغي: إشارة إلغاء بتترفع بعد أول شريحة، والحساب بيرجع [] في وقت أقل بكتير
  من التفريغ الكامل، مقيس في نفس الاختبار.
"""
import os
import subprocess
import sys
import tempfile
import time
import tracemalloc
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402


def make_audio(seconds, path):
    ffmpeg = engine._vc.tool_path("ffmpeg")
    if not ffmpeg:
        raise unittest.SkipTest("needs ffmpeg")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=%d" % seconds,
                    "-ac", "1", "-ar", "4000", path], check=True, timeout=180)


class TheWaveformIsBounded(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="peaks-")
        self.path = os.path.join(self.home, "long.wav")
        make_audio(600, self.path)

    def test_the_memory_does_not_grow_with_the_file(self):
        """الملف 600 ثانية = 4.8 ميجا PCM؛ الحساب ما بيحجزش زيها."""
        tracemalloc.start()
        try:
            peaks = engine.audio_peaks(self.path, 220)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(len(peaks), 220, "the peak count is not the one asked for")
        self.assertGreater(max(peaks), 0.5, "the peaks carry no signal")
        self.assertLess(peak, 1_500_000,
                        "the computation held %.2f MB of the 4.8 MB decode in memory, "
                        "so it is bounded by the file and not by the bucket count"
                        % (peak / 1024.0 / 1024.0))

    def test_a_cancel_stops_the_computation(self):
        started = time.time()
        full = engine.audio_peaks(self.path, 220)
        full_seconds = time.time() - started
        self.assertEqual(len(full), 220, "the baseline run produced no peaks")

        seen = []

        def should_stop():
            seen.append(1)
            return len(seen) >= 1

        started = time.time()
        cancelled = engine.audio_peaks(self.path, 220, should_stop=should_stop)
        elapsed = time.time() - started
        self.assertEqual(cancelled, [], "a cancelled computation returned a result")
        self.assertTrue(seen, "should_stop was never asked")
        self.assertLess(elapsed, max(0.4, full_seconds / 2.0),
                        "the cancel waited %.2fs for a run that takes %.2fs, so it is "
                        "not cancelling anything" % (elapsed, full_seconds))


if __name__ == "__main__":
    unittest.main()
