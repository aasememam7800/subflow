# -*- coding: utf-8 -*-
"""التصدير الرأسي والحرق الأفقي بيتفقوا على المسار الصوتي اللي بيتسلّم.

العيب: الحرق الأفقي بيسيب ffmpeg يختار، وffmpeg بياخد المسار اللي الحاوية
بتعلّمه default. التصدير الرأسي كان بيكتب `-map 0:a:0` صريح، يعني أول مسار،
فملف واحد فيه نسخة أصلية ونسخة مدبلجة بيطلع بموسيقى مختلفة حسب أي زر اتضغط.
والاتنين بيسلّموا ملف اسمه نهائي، فالمستخدم مش عارف مين فيهم اللي سمعه.

الاختبار بيقيس الصوت المسلَّم نفسه: المسارين نغمتين بترددين مختلفين (440 و880
هرتز)، والافتراضي هو 880. العدّاد هنا هو عدد مرات قطع الصفر في عيّنة من
الصوت، واللي بيدي التردد - مش قراءة الـargv.

التصدير الرأسي مقفول دلوقتي (subflow_qt/frozen.py: vertical_output مش في
UNLOCKED)، فالعيب مش واصل لحد بواجهة. الإصلاح ده بيمنع اختلاف بين مسارين
مش بيتشاف، مش إصلاح لمستخدم.
"""
import array
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import vertical_output  # noqa: E402
import video_clean  # noqa: E402

LOW, HIGH = 440, 880


class VerticalCarriesTheDefaultTrack(unittest.TestCase):
    """البوابة: burn_vertical و burn_subs، يعني الزرارين اللي بيسلّموا MP4."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="vertical-audio-")
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)
        self.addCleanup(shutil.rmtree, self.home, True)
        self.job = {"cancel": threading.Event(), "proc": None}
        self.ffmpeg = video_clean.tool_path("ffmpeg")
        self.ffprobe = video_clean.tool_path("ffprobe")
        if not self.ffmpeg or not self.ffprobe:
            self.skipTest("needs ffmpeg and ffprobe")
        self.srt = os.path.join(self.home, "subs.srt")
        with io.open(self.srt, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,500\nhello there\n\n")

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _two_track_clip(self):
        """مسار 440 هرتز الأول (مش افتراضي)، و880 هرتز التاني (افتراضي)."""
        target = os.path.join(self.home, "two-tracks.mkv")
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=%d:duration=2" % LOW,
                        "-f", "lavfi", "-i", "sine=frequency=%d:duration=2" % HIGH,
                        "-map", "0:v", "-map", "1:a", "-map", "2:a",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-metadata:s:a:0", "language=eng",
                        "-metadata:s:a:1", "language=ara",
                        "-disposition:a:0", "0", "-disposition:a:1", "default",
                        "-shortest", target], check=True)
        return target

    def _hertz(self, path):
        """تردد الصوت المسلَّم، من عدد مرات قطع الصفر في ثانية من منتصفه."""
        done = subprocess.run([self.ffmpeg, "-v", "error", "-i", path, "-vn",
                               "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                              capture_output=True)
        data = done.stdout
        self.assertTrue(data, "the delivered file has no audio to measure")
        samples = array.array("h")
        samples.frombytes(data[:len(data) // 2 * 2])
        middle = samples[len(samples) // 3: len(samples) // 3 + 8000]
        crossings = sum(1 for index in range(1, len(middle))
                        if (middle[index - 1] < 0) != (middle[index] < 0))
        return crossings / 2.0

    def test_the_vertical_export_carries_the_track_the_container_marks_default(self):
        """التصدير الرأسي كان بياخد أول مسار، مش الافتراضي."""
        source = self._two_track_clip()
        style = dict(video_clean.default_settings())
        style.update(vertical_output.preset("tiktok"))
        target, _rows, _emitted = video_clean.burn_vertical(
            source, self.srt, self.job, lambda _t: None, style)
        hertz = self._hertz(target)
        self.assertAlmostEqual(hertz, HIGH, delta=60,
                               msg="the vertical export carried %d Hz, not the default %d Hz"
                                   % (hertz, HIGH))

    def test_both_exports_carry_the_same_track(self):
        """الملف الواحد ما يطلعش بموسيقى مختلفة حسب أي زر اتضغط."""
        source = self._two_track_clip()
        style = dict(video_clean.default_settings())
        style.update(vertical_output.preset("tiktok"))
        vertical, _rows, _emitted = video_clean.burn_vertical(
            source, self.srt, self.job, lambda _t: None, style)
        horizontal = video_clean.burn_subs(source, self.srt, self.job, lambda _t: None,
                                           video_clean.DEFAULT_BURN_STYLE)
        self.assertAlmostEqual(self._hertz(vertical), self._hertz(horizontal), delta=60,
                               msg="the two exports of one file disagree about the audio track")


if __name__ == "__main__":
    unittest.main()
