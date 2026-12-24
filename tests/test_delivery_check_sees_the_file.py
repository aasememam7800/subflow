# -*- coding: utf-8 -*-
"""فحص التسليم هو آخر بوّابة قبل ما الملف يوصل للمستخدم، فلازم يشوف الملف نفسه.

البوابة اللي هنا هي نفسها اللي التطبيق بينادي عليها بعد الحرق: `check_delivery`
على ملف اتسلّم فعلًا. ثلاث خصائص كانت بتعدّي منه وهي بتخلي الملف مش بيتفتح:

1. صيغة العيّنات: ملف 10-بت (كل موبايل حديث بيسجّل HDR) بيتفتح على VLC وبس،
   وبيعرض صوت من غير صورة على QuickTime ومعرض صور الموبايل والمتصفح.
2. مكان الفهرس: من غير faststart المشغل بينزّل الملف كله قبل أول كادر.
3. مدة مش مقروءة: مقارنة آخر سطر بمدة الملف كانت بتتخطى لما المدة تطلع صفر،
   والفحص كان بيرجع «عدّى» على ملف ما اتقاستش مدته أصلًا.

كل الاختبارات دي بتضرب ffmpeg الحقيقي على ملفات بتتولّد هنا.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import delivery_qa  # noqa: E402
import video_clean  # noqa: E402

CUE = [("00:00:00,000", "00:00:01,500", "hello there")]


class DeliveryCheckSeesTheFile(unittest.TestCase):
    """البوابة: delivery_qa.check_delivery على الملف المسلَّم، زي ما الحرق بيناديها."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="delivery-check-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.ffmpeg = video_clean.tool_path("ffmpeg")
        self.ffprobe = video_clean.tool_path("ffprobe")
        if not self.ffmpeg or not self.ffprobe:
            self.skipTest("needs ffmpeg and ffprobe")
        self.srt = self._srt(CUE)

    def _srt(self, rows, name="subs.srt"):
        path = os.path.join(self.home, name)
        with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
            for index, row in enumerate(rows, 1):
                handle.write("%d\n%s --> %s\n%s\n\n" % (index, row[0], row[1], row[2]))
        return path

    def _video(self, name="clip.mp4", pix_fmt="yuv420p", extra=(), audio=True):
        target = os.path.join(self.home, name)
        command = [self.ffmpeg, "-y", "-loglevel", "error",
                   "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2"]
        if audio:
            command += ["-f", "lavfi", "-i", "sine=frequency=440:duration=2"]
        command += ["-c:v", "libx264", "-pix_fmt", pix_fmt]
        if audio:
            command += ["-c:a", "aac", "-shortest"]
        subprocess.run(command + list(extra) + [target], check=True)
        return target

    def _burned(self, report):
        return next(check for check in report["checks"] if check["id"] == "burned")

    # ---------- 1. صيغة العيّنات

    def test_a_ten_bit_file_is_not_delivered(self):
        """الملف اللي الحرق القديم كان بيسلّمه: 10-بت، بيفتح على VLC وبس."""
        burned = self._video(pix_fmt="yuv420p10le")
        report = delivery_qa.check_delivery(burned, subtitle=self.srt)
        check = self._burned(report)
        self.assertEqual(check["status"], delivery_qa.FAIL)
        self.assertEqual(check["note"], "unplayable_pix_fmt")
        self.assertNotEqual(report["verdict"], delivery_qa.VERDICT_PASS)

    # ---------- 2. مكان الفهرس

    def test_a_file_whose_index_is_at_the_end_is_not_delivered(self):
        """من غير faststart: الـmoov في الآخر، والمشغل بينزّل الملف كله الأول."""
        burned = self._video()
        report = delivery_qa.check_delivery(burned, subtitle=self.srt)
        check = self._burned(report)
        self.assertEqual(check["status"], delivery_qa.FAIL)
        self.assertEqual(check["note"], "index_at_the_end")
        self.assertNotEqual(report["verdict"], delivery_qa.VERDICT_PASS)

    # ---------- 3. مدة مش مقروءة

    def test_a_file_with_no_readable_duration_is_not_a_pass(self):
        """مدة صفر كانت بتخلي مقارنة الذيل تتخطى، والفحص يقول «عدّى»."""
        source = self._video(name="raw.h264", extra=["-an"])
        report = delivery_qa.check_delivery(source, subtitle=self.srt)
        check = self._burned(report)
        self.assertEqual(check["status"], delivery_qa.UNVERIFIED)
        self.assertEqual(check["note"], "duration_unknown")
        self.assertNotEqual(report["verdict"], delivery_qa.VERDICT_PASS)

    # ---------- 4. والحد التاني: ملف سليم بيعدّي

    def test_a_playable_file_with_its_index_at_the_front_passes(self):
        """البوّابة ما بترفضش ملف سليم: 8-بت وfaststart بيعدّي."""
        burned = self._video(extra=["-movflags", "+faststart"])
        report = delivery_qa.check_delivery(burned, subtitle=self.srt)
        check = self._burned(report)
        self.assertEqual(check["status"], delivery_qa.PASS,
                         "a playable file failed the burned check: %r" % check)

    def _restore(self, old):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = old


if __name__ == "__main__":
    unittest.main()
