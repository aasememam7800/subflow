# -*- coding: utf-8 -*-
"""Two burns of the same video get two names, and each one keeps its own text.

unique_path picks a name that does not exist yet and the encode writes to it
afterwards - a check followed by a use. Two burns of the same file both pick
`clip_subtitled.mp4` and both write `.part-clip_subtitled.mp4`, so one burn's
file is silently replaced by the other's: the person gets one video with one of
the two sets of captions and no way to tell that the other one vanished.

The door is burn_subs. The interleaving is forced with an event, not raced.
"""
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import video_clean  # noqa: E402


def write_srt(path, text):
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write("1\n00:00:00,000 --> 00:00:03,000\n%s\n" % text)
    return path


class OneVideoTwoBurns(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="subflow-names-")
        self.addCleanup(subprocess.call, ["rm", "-rf", self.home])
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _video(self):
        ffmpeg = video_clean.tool_path("ffmpeg")
        if not ffmpeg:
            self.skipTest("needs ffmpeg")
        target = os.path.join(self.home, "clip.mp4")
        subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=3",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", target], check=True)
        return target

    def _burn(self, video, srt, out_dir):
        old = video_clean.OUT_DIR
        video_clean.OUT_DIR = out_dir
        try:
            job = {"cancel": threading.Event(), "proc": None}
            return video_clean.burn_subs(video, srt, job, lambda text: None)
        finally:
            video_clean.OUT_DIR = old

    def test_two_burns_of_one_video_keep_their_own_text(self):
        """نفس الفيديو، حرقين في نفس اللحظة: ملفين، وكل واحد بنصه.

        الترميز هنا مزيّف عن قصد: بيكتب نص الترجمة اللي جانبه في الملف الناتج.
        السؤال اللي الاختبار بيسأله مش شكل الفيديو، هو: هل الشخص عنده الملفين،
        ولا واحد فيهم مسح التاني؟ الفيديو الحقيقي بيتجرّب في test_burn_*.
        """
        video = self._video()
        srt_a = write_srt(os.path.join(self.home, "a.srt"), "AAAAAAAA")
        srt_b = write_srt(os.path.join(self.home, "b.srt"), "BBBBBBBBBB")
        state = {"started": False, "b_ready": threading.Event(),
                 "release": threading.Event(), "b_error": None}
        local = threading.local()
        real_run_cmd = video_clean.run_cmd
        made = {}
        texts = {"a": "AAAAAAAA", "b": "BBBBBBBBBB"}

        def encode(cmd, *args, **kwargs):
            # اللي بيعمله ffmpeg هنا: بيكتب على الملف المؤقت اللي اداوله
            with io.open(cmd[-1], "w", encoding="utf-8") as handle:
                handle.write(texts[getattr(local, "who", "a")])
            return ""

        def run_b():
            local.who = "b"
            try:
                made["b"] = self._burn(video, srt_b, video_clean.OUT_DIR)
            except Exception as error:      # noqa: BLE001 - reported below
                state["b_error"] = repr(error)

        def hook(cmd, *args, **kwargs):
            if getattr(local, "who", "") == "b":
                state["b_ready"].set()
                state["release"].wait(60)
                return encode(cmd, *args, **kwargs)
            if not state["started"]:
                state["started"] = True
                # B بيبدأ هنا: بيحجز اسمه وبيقف قبل ما يكتب، فالاتنين حاجزين
                thread = threading.Thread(target=run_b, daemon=True)
                thread.start()
                self.assertTrue(state["b_ready"].wait(60),
                                "the second burn never reached its encode")
                try:
                    return encode(cmd, *args, **kwargs)
                finally:
                    state["release"].set()
                    thread.join(120)
            return encode(cmd, *args, **kwargs)

        with mock.patch.object(video_clean, "run_cmd", side_effect=hook):
            made["a"] = self._burn(video, srt_a, video_clean.OUT_DIR)

        self.assertIsNone(state["b_error"], state["b_error"])
        self.assertNotEqual(made["a"], made["b"],
                            "both burns wrote the same file: %s" % made["a"])
        with io.open(made["a"], encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "AAAAAAAA",
                             "the first burn's file holds the other burn's text")
        with io.open(made["b"], encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "BBBBBBBBBB",
                             "the second burn's file holds the other burn's text")

    def test_a_name_is_claimed_and_not_just_checked(self):
        """الاسم بيتحجز بإنشاء حصري: اللي بعده بياخد اللي بعده، مش نفسه."""
        first = os.path.join(self.home, "out.mp4")
        one = video_clean.claim_output(first)
        two = video_clean.claim_output(first)
        self.assertNotEqual(one[0], two[0])
        self.assertTrue(os.path.exists(one[1]), "the claim left no file behind")
        self.assertTrue(os.path.exists(two[1]), "the claim left no file behind")
        self.assertFalse(os.path.exists(one[0]),
                         "claiming a name created the final name before any encode")


if __name__ == "__main__":
    unittest.main()
