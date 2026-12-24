# -*- coding: utf-8 -*-
"""الصوت جوّه الملف المسلَّم: كوديك الحاوية لازم يتشغّل، مش يتنسخ وخلاص.

ffmpeg بيقبل FLAC (وpcm وvorbis وwma) جوّه MP4 وبيخرج بكود صفر، فـ`-c:a copy`
كان "بينجح" والملف بيتسلّم بمسار صوت مش بيتشغّل على QuickTime ولا معرض صور
الموبايل. المستخدم بيشوف صورة من غير صوت ومفيش حاجة بتقول ليه.

القاعدة: لو الحاوية مش شايلة الكوديك، بيتحوّل لـaac قبل الترميز، والسبب بيتكتب
في سجل التشغيل. البوابة هنا هي burn_subs على ملفات حقيقية.
"""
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

import video_clean  # noqa: E402


class BurnAudioInsideMp4(unittest.TestCase):
    """البوابة: video_clean.burn_subs، اللي زرار الحرق بينادي عليها."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="burn-audio-")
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

    def _clip(self, name, audio_codec, container):
        target = os.path.join(self.home, name + "." + container)
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", audio_codec, "-shortest", target], check=True)
        return target

    def _audio_codec(self, path):
        done = subprocess.run(
            [self.ffprobe, "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_name", "-of", "json", path],
            capture_output=True, text=True)
        streams = json.loads(done.stdout or "{}").get("streams") or []
        self.assertTrue(streams, "no audio stream in %s" % path)
        return streams[0].get("codec_name")

    def test_a_flac_track_is_re_encoded_so_the_audio_plays(self):
        """mkv بصوت flac: الملف المسلَّم كان بيطلع flac، وصامت على مشغلات كتير."""
        source = self._clip("flac-video", "flac", "mkv")
        self.assertEqual(self._audio_codec(source), "flac",
                         "the source was not built with flac, so this test proves nothing")
        made = video_clean.burn_subs(source, self.srt, self.job, lambda _t: None,
                                     video_clean.DEFAULT_BURN_STYLE)
        self.assertEqual(self._audio_codec(made), "aac")

    def test_an_aac_track_is_still_delivered_as_aac(self):
        """الحد التاني: الصوت اللي الحاوية شايلاه بيتسلّم زي ما هو."""
        source = self._clip("aac-video", "aac", "mp4")
        made = video_clean.burn_subs(source, self.srt, self.job, lambda _t: None,
                                     video_clean.DEFAULT_BURN_STYLE)
        self.assertEqual(self._audio_codec(made), "aac")


if __name__ == "__main__":
    unittest.main()
