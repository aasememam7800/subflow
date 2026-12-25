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
from unittest import mock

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

    def test_a_half_second_tone_stays_where_it_is(self):
        """الأعمدة بعرض الوقت مش بعرض الشريحة: نغمة نص ثانية تفضل نص ثانية.

        أول نسخة من الإصلاح كانت بتاخد المتوسط لكل شريحة 64 كيلوبايت، وده
        8.192 ثانية على 4 كيلوهرتز: نغمة نص ثانية عند 10 ثانية في ملف 30
        ثانية طلّعت 55 عمود من 7.5 لـ14.9 ثانية، كلهن 1.0، والأساس 4 أعمدة.
        الموجة هي اللي الشخص بيبص عليها عشان يعرف الصوت فين، فعمود معناه
        «متوسط 8 ثواني» مش بيوري حد الكارت.

        الإصلاح: كل 100 مللي (400 عينة) بتتحول لرقم واحد، والقايمة بتتقصّر
        بالنص لما تكبر، فالأعمدة بتفضل بعرض الوقت مهما طال الملف.
        """
        mixed = os.path.join(self.home, "mixed.wav")
        ffmpeg = engine._vc.tool_path("ffmpeg")
        # صمت 10 ثانية، نغمة نص ثانية، صمت 19.5 - فالطفرة عند 10.0 بالظبط
        subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "anullsrc=r=4000:cl=mono:d=10",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5:sample_rate=4000",
                        "-f", "lavfi", "-i", "anullsrc=r=4000:cl=mono:d=19.5",
                        "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[a]",
                        "-map", "[a]", "-ac", "1", "-ar", "4000", mixed],
                       check=True, timeout=120)
        peaks = engine.audio_peaks(mixed, 220)
        self.assertEqual(len(peaks), 220)
        loud = [index for index, value in enumerate(peaks) if value > 0.2]
        self.assertTrue(loud, "the tone produced no bars at all")
        self.assertLessEqual(len(loud), 12,
                             "a half-second tone lit %d bars of 220, so the wave "
                             "smears the sound instead of showing where it is" % len(loud))
        expected = int(10.0 / 30.0 * 220)
        self.assertLessEqual(abs(max(loud, key=lambda i: peaks[i]) - expected), 4,
                             "the loudest bar is not where the tone is")

    def test_a_cancel_stops_the_computation(self):
        """الإلغاء بيتأكد بحالة، مش بمدة.

        المدة اللي كانت هنا (`elapsed < max(0.4, full/2)`) بتقيس إزاي الجهاز
        بيفتح عملية جديدة: `childproc.kill_tree` بينادي `taskkill /T /F` على
        ويندوز، وده spawn كامل، فالمدة بتطلع أكبر من التشغيل الكامل نفسه على
        ماكينة مشغولة. على نفس الشجرة الأخضر مرة والأحمر مرتين - والرقم مش
        بيفرّق بين «الحساب وقف» و«الماكينة كانت مشغولة».

        الحالة اللي بتتأكد هنا: should_stop اتسأل، والنتيجة []، والعملية اللي
        اتفتحت للقراءة بقت ميتة بعد ما النداء رجع. والمدة بتتطبع كدليل.
        """
        started = time.time()
        full = engine.audio_peaks(self.path, 220)
        full_seconds = time.time() - started
        self.assertEqual(len(full), 220, "the baseline run produced no peaks")

        seen = []
        killed = []
        real_kill = engine._kill_quietly

        def record_kill(proc):
            # حالة العملية وقت ما القتل وصلها، مش بعده: طفل مات خلاص
            # بيعدّي `poll() is not None` برضه، فالسطر ده هو اللي بيفرّق
            # بين إلغاء قطع حساب شغال وإلغاء استنى الحساب يخلص.
            killed.append((proc, proc.poll()))
            real_kill(proc)

        def should_stop():
            seen.append(1)
            return len(seen) >= 1

        with mock.patch.object(engine, "_kill_quietly", record_kill):
            started = time.time()
            cancelled = engine.audio_peaks(self.path, 220, should_stop=should_stop)
            elapsed = time.time() - started

        self.assertEqual(cancelled, [], "a cancelled computation returned a result")
        self.assertTrue(seen, "should_stop was never asked")
        self.assertTrue(killed, "the cancel path never killed the process it started")
        proc, alive_at_kill = killed[0]
        self.assertIsNone(
            alive_at_kill,
            "the child had already exited when the kill landed, so the cancel waited "
            "for the computation instead of stopping it")
        self.assertIsNotNone(
            proc.poll(),
            "the process the cancel killed was still running when the call returned")
        print("\ncancel: asked=%d killed=%d elapsed=%.3fs full=%.3fs"
              % (len(seen), len(killed), elapsed, full_seconds))


if __name__ == "__main__":
    unittest.main()
