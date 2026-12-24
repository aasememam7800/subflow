# -*- coding: utf-8 -*-
"""الملف اللي الحرق بيسلّمه: اسمه النهائي مشغول بعد نجاح الترميز بس، وبيتفتح.

ثلاثة عيوب في نفس المكان، وكل واحد ليه بوابته هنا:

1. ffmpeg بيكتب على الاسم النهائي على طول، فقتل العملية في نص الترميز (قفل
   الجهاز، إنهاء المهمة، انقطاع الكهربا) بيسيب mp4 ناقص بنفس الاسم اللي
   الناتج الجاهز بياخده. الحرق اللي بعده بياخد `_2` ويسب الناقص جنبه، فالمستخدم
   عنده ملفان واحد منهم مش بيتفتح ومفيش حاجة بتقول أنهي فيهم.
2. libx264 بياخد عمق اللون وصيغة العيّنات من المصدر. موبايل بيسجّل 10-بت أو
   4:2:2 بيطلع من الحرق 10-بت، والملف ده مش بيتفتح على QuickTime ولا معرض
   صور الموبايل ولا المتصفح.
3. من غير faststart الـmoov بيفضل في آخر الملف: المشغل لازم ينزّل الملف كله
   قبل أول كادر.

وبوابة رابعة على نفس المدخل: ترجمة فاضية (ملف بلا سطر، أو سطور كلها مسافات)
كانت بتتحرق. ffmpeg بيخرج بكود صفر، والملف بيطلع اسمه `_subtitled` ومن غير أي
كابشن. الحرق بيرفض قبل الترميز ويقول السبب.

كل الاختبارات دي بتضرب ffmpeg الحقيقي على كليب بيتولّد هنا، مش mock على الـargv.
"""
import io
import json
import os
import shutil
import subprocess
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

STYLE = video_clean.DEFAULT_BURN_STYLE
DELIVERED = "_subtitled.mp4"
TEMP = ".part-"


class BurnDeliversARealFile(unittest.TestCase):
    """البوابة: video_clean.burn_subs، اللي زرار الحرق بينادي عليها."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="burn-output-")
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

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    # ---------- أدوات

    def _clip(self, seconds=2, size="320x180", pix_fmt="yuv420p"):
        target = os.path.join(self.home, "clip-%s-%s.mp4" % (size, pix_fmt))
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i",
                        "testsrc=size=%s:rate=15:duration=%s" % (size, seconds),
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%s" % seconds,
                        "-c:v", "libx264", "-pix_fmt", pix_fmt,
                        "-c:a", "aac", "-shortest", target], check=True)
        return target

    def _srt(self, rows, name="subs.srt"):
        path = os.path.join(self.home, name)
        with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
            for index, row in enumerate(rows, 1):
                handle.write("%d\n%s --> %s\n%s\n\n" % (index, row[0], row[1], row[2]))
        return path

    def _probe(self, path):
        done = subprocess.run(
            [self.ffprobe, "-v", "error", "-print_format", "json",
             "-show_streams", path], capture_output=True, text=True)
        streams = [stream for stream in
                   (json.loads(done.stdout or "{}").get("streams") or [])
                   if stream.get("codec_type") == "video"]
        self.assertTrue(streams, "no video stream in %s" % path)
        return streams[0]

    def _delivered(self):
        """الملفات اللي واخدة اسم الناتج، مش الاسم المؤقت اللي جنبه."""
        return sorted(name for name in os.listdir(video_clean.OUT_DIR)
                      if name.endswith(DELIVERED) and not name.startswith(TEMP))

    # ---------- 1. الاسم النهائي

    def test_the_delivered_name_is_free_while_the_encode_runs(self):
        """بينما ffmpeg شغال، مفيش ملف بالاسم النهائي: ده اللي الخام كان بيكسره."""
        video = self._clip()
        srt = self._srt([("00:00:00,000", "00:00:01,500", "hello there")])
        listings = []
        real = video_clean.run_cmd
        stop = threading.Event()

        def sample():
            # بنبص على فولدر الخروج من جوه نداء ffmpeg نفسه: مش سباق مع الزمن
            while not stop.is_set():
                listings.append(sorted(os.listdir(video_clean.OUT_DIR)))
                time.sleep(0.005)

        def sampling(cmd, job=None, **kwargs):
            watcher = threading.Thread(target=sample, daemon=True)
            watcher.start()
            try:
                return real(cmd, job=job, **kwargs)
            finally:
                stop.set()
                watcher.join(5)

        with mock.patch.object(video_clean, "run_cmd", side_effect=sampling):
            made = video_clean.burn_subs(video, srt, self.job, lambda _t: None, STYLE)

        self.assertTrue(listings, "the encode was never observed running")
        taken = [name for listing in listings for name in listing
                 if name.endswith(DELIVERED) and not name.startswith(TEMP)]
        self.assertEqual(taken, [],
                         "the delivered name was taken while the encode was still running: %r"
                         % sorted(set(taken)))
        self.assertTrue(any(name.startswith(TEMP) for listing in listings for name in listing),
                        "the encode wrote nothing at a temporary name; the samples were %r"
                        % listings[:3])
        self.assertEqual(self._delivered(), [os.path.basename(made)],
                         "the finished burn did not leave exactly one delivered file")

    def test_a_burn_that_dies_mid_encode_leaves_nothing_under_the_delivered_name(self):
        """القتل مش استثناء: مفيش كود بينضّف، فالاسم النهائي لازم يفضل زي ما هو."""
        video = self._clip()
        srt = self._srt([("00:00:00,000", "00:00:01,500", "hello there")])

        def dies(cmd, job=None, **kwargs):
            # نفس اللي بيفضل على القرص لما العملية تتقتل في نص الكتابة
            with open(str(cmd[-1]), "wb") as handle:
                handle.write(b"\0" * 4096)
            raise SystemExit("the process died mid-encode")

        with mock.patch.object(video_clean, "run_cmd", side_effect=dies):
            with self.assertRaises(SystemExit):
                video_clean.burn_subs(video, srt, self.job, lambda _t: None, STYLE)

        self.assertEqual(self._delivered(), [],
                         "a burn that died left a file under the delivered name: %r"
                         % os.listdir(video_clean.OUT_DIR))

    # ---------- 2 و3. خصائص الملف المسلَّم

    def test_a_ten_bit_source_is_delivered_as_eight_bit(self):
        """موبايل 10-بت كان بيطلع من الحرق 10-بت، ومش بيتفتح على مشغلات كتير."""
        video = self._clip(pix_fmt="yuv420p10le")
        self.assertEqual(self._probe(video).get("pix_fmt"), "yuv420p10le",
                         "the source was not built ten-bit, so this test proves nothing")
        srt = self._srt([("00:00:00,000", "00:00:01,500", "hello there")])
        made = video_clean.burn_subs(video, srt, self.job, lambda _t: None, STYLE)
        self.assertEqual(self._probe(made).get("pix_fmt"), "yuv420p")

    def test_the_delivered_file_carries_its_index_at_the_front(self):
        """من غير faststart المشغل بينزّل الملف كله قبل أول كادر."""
        video = self._clip()
        srt = self._srt([("00:00:00,000", "00:00:01,500", "hello there")])
        made = video_clean.burn_subs(video, srt, self.job, lambda _t: None, STYLE)
        with open(made, "rb") as handle:
            blob = handle.read()
        index = blob.find(b"moov")
        media = blob.find(b"mdat")
        self.assertGreaterEqual(index, 0, "the delivered file has no moov box")
        self.assertGreaterEqual(media, 0, "the delivered file has no mdat box")
        self.assertLess(index, media,
                        "the index sits after the media (moov at %d, mdat at %d)" % (index, media))

    # ---------- 4. ترجمة فاضية

    def test_a_subtitle_file_with_no_cue_is_not_burned(self):
        """ملف بلا سطر: الحرق بيرفض قبل ما يشغّل ffmpeg خالص."""
        video = self._clip()
        srt = os.path.join(self.home, "empty.srt")
        with io.open(srt, "w", encoding="utf-8") as handle:
            handle.write("")
        with mock.patch.object(video_clean, "run_cmd") as encode:
            with self.assertRaises(RuntimeError) as caught:
                video_clean.burn_subs(video, srt, self.job, lambda _t: None, STYLE)
        encode.assert_not_called()
        self.assertTrue(str(caught.exception).strip(), "the refusal said nothing")
        self.assertEqual(self._delivered(), [],
                         "an empty translation was burned: %r" % os.listdir(video_clean.OUT_DIR))

    def test_a_subtitle_file_whose_lines_are_all_spaces_is_not_burned(self):
        video = self._clip()
        srt = self._srt([("00:00:00,000", "00:00:01,500", "   "),
                         ("00:00:01,500", "00:00:02,000", "\t")], name="blank.srt")
        with mock.patch.object(video_clean, "run_cmd") as encode:
            with self.assertRaises(RuntimeError) as caught:
                video_clean.burn_subs(video, srt, self.job, lambda _t: None, STYLE)
        encode.assert_not_called()
        self.assertTrue(str(caught.exception).strip(), "the refusal said nothing")
        self.assertEqual(self._delivered(), [],
                         "a translation with no visible line was burned: %r"
                         % os.listdir(video_clean.OUT_DIR))


if __name__ == "__main__":
    unittest.main()
