# -*- coding: utf-8 -*-
"""The burn tab writes a temporary, and the final name only appears when it is done.

The tab's burn wrote ffmpeg straight onto the name the person will open. Kill
the app mid-encode (a lock screen, Task Manager, a power cut) and a half-written
mp4 is sitting there wearing the name of a finished file; the next preview takes
`_2` and leaves the broken one beside it. And because the name was chosen by
checking whether it existed, two burns of the same video both chose it.

The door is `BurnTab.run_ffmpeg`. The encode is faked here - the question is the
name, not the picture - and the interleaving is forced with an event.
"""
import os
import shutil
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


def write_srt(path, text="hello"):
    import io
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write("1\n00:00:00,000 --> 00:00:02,000\n%s\n" % text)
    return path


class TheBurnTabWritesATemporary(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="subflow-tab-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)
        self.job = {"cancel": threading.Event(), "proc": None}
        self.srt = write_srt(os.path.join(self.home, "a.srt"))

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _video(self, name="clip.mp4"):
        ffmpeg = video_clean.tool_path("ffmpeg")
        if not ffmpeg:
            self.skipTest("needs ffmpeg")
        target = os.path.join(self.home, name)
        subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=1",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", target], check=True)
        return target

    def _tab(self):
        """الصفحة نفسها مش محتاجة تتبني: الطريقة دي هي الباب، وبتاخد self.job."""
        tab = video_clean.BurnTab.__new__(video_clean.BurnTab)
        tab.job = self.job
        return tab

    def test_the_final_name_never_exists_while_the_encode_is_running(self):
        video = self._video()
        final = os.path.join(video_clean.OUT_DIR, "clip_subtitled.mp4")
        seen = {}

        def hook(cmd, *args, **kwargs):
            # اللي بيعمله ffmpeg: بيكتب على الملف اللي اداوله. لو ده الاسم
            # النهائي، يبقى الملف الناقص لابس اسم ناتج جاهز من أول لحظة.
            with open(cmd[-1], "wb") as handle:
                handle.write(b"half a video")
            seen["final_existed"] = os.path.exists(final)
            raise video_clean.Cancelled()

        with mock.patch.object(video_clean, "run_cmd", side_effect=hook):
            with self.assertRaises(video_clean.Cancelled):
                self._tab().run_ffmpeg(False, video, self.srt)
        self.assertFalse(seen["final_existed"],
                         "the encode was writing the name the person will open")
        left = sorted(os.listdir(video_clean.OUT_DIR))
        self.assertEqual(left, [], "a cancelled burn left files behind: %r" % left)

    def test_two_burns_of_one_video_get_two_names(self):
        video = self._video()
        state = {"started": False, "b_ready": threading.Event(),
                 "release": threading.Event(), "b_error": None}
        local = threading.local()
        made = {}

        def encode(cmd, *args, **kwargs):
            with open(cmd[-1], "wb") as handle:
                handle.write(b"video")
            return ""

        def run_b():
            local.who = "b"
            try:
                made["b"] = self._tab().run_ffmpeg(False, video, self.srt)
            except Exception as error:      # noqa: BLE001 - reported below
                state["b_error"] = repr(error)

        def hook(cmd, *args, **kwargs):
            if getattr(local, "who", "") == "b":
                state["b_ready"].set()
                state["release"].wait(60)
                return encode(cmd, *args, **kwargs)
            if not state["started"]:
                state["started"] = True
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
            made["a"] = self._tab().run_ffmpeg(False, video, self.srt)
        self.assertIsNone(state["b_error"], state["b_error"])
        self.assertNotEqual(made["a"], made["b"],
                            "both burns wrote the same file: %s" % made["a"])
        self.assertTrue(os.path.exists(made["a"]))
        self.assertTrue(os.path.exists(made["b"]))


if __name__ == "__main__":
    unittest.main()
