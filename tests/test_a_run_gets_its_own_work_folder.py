# -*- coding: utf-8 -*-
"""Every run works in its own folder, so two runs cannot write on each other.

The door for the burn half is burn_subs, and for the transcription half it is
process_one. Before this file, all three burn paths shared WORK_DIR/burn and
each one deleted that folder before writing its own subs.srt, and every
transcription wrote audio.wav, cache.json, speech_clean.wav and sep/ into
WORK_DIR itself. What kept two runs apart was a pair of flags in the Qt pages,
not the filesystem.

The interleavings here are forced with an event rather than raced, so the tests
say the same thing on a slow box as on a fast one.
"""
import io
import os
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

import tkstub  # noqa: E402

tkstub.install()

import video_clean  # noqa: E402


def write_srt(path, text, start="00:00:00,000", end="00:00:04,000"):
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write("1\n%s --> %s\n%s\n" % (start, end, text))
    return path


class A_RunGetsItsOwnWorkFolder(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="subflow-work-")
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

    def _video(self, name="clip.mp4", seconds=4, frequency=440):
        ffmpeg = video_clean.tool_path("ffmpeg")
        if not ffmpeg:
            self.skipTest("needs ffmpeg")
        target = os.path.join(self.home, name)
        subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=%d" % seconds,
                        "-f", "lavfi", "-i", "sine=frequency=%d:duration=%d" % (frequency, seconds),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", target], check=True)
        return target

    # ---------- the burn half ----------
    def test_two_burns_at_once_do_not_put_their_text_in_the_same_file(self):
        """اللي بيقراه ffmpeg بتاع حرق لازم يكون نص الحرق ده، مش نص التاني.

        B بيكتب subs.srt بتاعه ويقف جوّه الترميز (يعني فولدره لسه موجود)،
        وA بيفتح الملف اللي هو على وشك يقراه. على الكود القديم الملف ده هو
        ملف B، فالحرق بيحرق النص الغلط في الفيديو من غير أي خطأ.
        """
        video = self._video()
        other = self._video("clip2.mp4")
        srt_a = write_srt(os.path.join(self.home, "a.srt"), "AAAAAAAA")
        srt_b = write_srt(os.path.join(self.home, "b.srt"), "BBBBBBBBBB")
        state = {"started": False, "seen": None, "b_ready": threading.Event(),
                 "release": threading.Event(), "b_error": None}
        local = threading.local()
        real_run_cmd = video_clean.run_cmd
        job_a = {"cancel": threading.Event(), "proc": None}
        job_b = {"cancel": threading.Event(), "proc": None}
        made = {}

        def run_b():
            local.is_b = True
            try:
                made["b"] = video_clean.burn_subs(other, srt_b, job_b, lambda text: None)
            except Exception as error:      # noqa: BLE001 - the test reports it
                state["b_error"] = repr(error)

        def hook(cmd, *args, **kwargs):
            joined = " ".join(cmd)
            if "subtitles=" in joined and getattr(local, "is_b", False):
                # B خلّص كتابة subs.srt وبيقف هنا: فولدره موجود وملفه هو اللي
                # على القرص في اللحظة اللي A هيفتح فيها الملف
                state["b_ready"].set()
                state["release"].wait(60)
                return real_run_cmd(cmd, *args, **kwargs)
            if "subtitles=" in joined and not state["started"]:
                state["started"] = True
                thread = threading.Thread(target=run_b, daemon=True)
                thread.start()
                self.assertTrue(state["b_ready"].wait(60),
                                "the second burn never reached its encode")
                folder = kwargs.get("cwd") or "."
                with io.open(os.path.join(folder, "subs.srt"), "r", encoding="utf-8") as handle:
                    state["seen"] = handle.read()
                try:
                    return real_run_cmd(cmd, *args, **kwargs)
                finally:
                    state["release"].set()
                    thread.join(120)
            return real_run_cmd(cmd, *args, **kwargs)

        with mock.patch.object(video_clean, "run_cmd", side_effect=hook):
            made["a"] = video_clean.burn_subs(video, srt_a, job_a, lambda text: None)
        self.assertIsNone(state["b_error"], state["b_error"])
        self.assertTrue(os.path.exists(made["a"]))
        self.assertIsNotNone(state["seen"], "the first burn never reached its encode")
        self.assertIn("AAAAAAAA", state["seen"],
                      "the file the first burn read held the other burn's text")
        self.assertNotIn("BBBBBBBBBB", state["seen"])

    def test_a_finished_burn_does_not_take_the_other_burn_s_subtitle_file(self):
        """حرق بيخلص جوّه نافذة حرق تاني كان بيمسح الفولدر، والتاني يفشل.

        ده نفس السبب بالنتيجة التانية: واحد بيشيل الملف اللي التاني محتاجه،
        فالخطأ اللي بيوصل للمستخدم بيقول ffmpeg مش قادر يفتح الملف.
        """
        video = self._video()
        other = self._video("clip2.mp4")
        srt_a = write_srt(os.path.join(self.home, "a.srt"), "AAAAAAAA")
        srt_b = write_srt(os.path.join(self.home, "b.srt"), "BBBBBBBBBB")
        state = {"started": False, "b_error": None}
        real_run_cmd = video_clean.run_cmd
        made = {}

        def hook(cmd, *args, **kwargs):
            joined = " ".join(cmd)
            if "subtitles=" in joined and not state["started"]:
                state["started"] = True
                job_b = {"cancel": threading.Event(), "proc": None}
                try:
                    made["b"] = video_clean.burn_subs(other, srt_b, job_b, lambda text: None)
                except Exception as error:  # noqa: BLE001 - the test reports it
                    state["b_error"] = repr(error)
            return real_run_cmd(cmd, *args, **kwargs)

        job_a = {"cancel": threading.Event(), "proc": None}
        with mock.patch.object(video_clean, "run_cmd", side_effect=hook):
            made["a"] = video_clean.burn_subs(video, srt_a, job_a, lambda text: None)
        self.assertIsNone(state["b_error"], state["b_error"])
        self.assertTrue(os.path.exists(made["b"]))
        self.assertTrue(os.path.exists(made["a"]),
                        "the first burn failed because the second one removed its subtitle file")

    def test_a_burn_leaves_no_folder_behind(self):
        video = self._video(seconds=2)
        srt = write_srt(os.path.join(self.home, "a.srt"), "hello", end="00:00:02,000")
        job = {"cancel": threading.Event(), "proc": None}
        video_clean.burn_subs(video, srt, job, lambda text: None)
        left = [name for name in os.listdir(video_clean.WORK_DIR) if name.startswith("burn-")]
        self.assertEqual(left, [], "a finished burn left its folder: %r" % left)
        self.assertFalse(os.path.exists(os.path.join(video_clean.WORK_DIR, "burn")))

    # ---------- the transcription half ----------
    def _settings(self, **extra):
        settings = {"quality": "small", "device": "cpu", "language": "auto",
                    "demucs": False, "clean_video": False, "audio_only": False,
                    "denoise": False, "word_times": False}
        settings.update(extra)
        return settings

    def test_two_transcriptions_at_once_do_not_write_one_audio_file(self):
        """الاستخراج في تشغيلين متزامنين لازم يكتب في مكانين مختلفين."""
        first = self._video("one.mp4", frequency=440)
        second = self._video("two.mp4", frequency=880)
        barrier = threading.Barrier(2)
        extracted = {}
        local = threading.local()
        real_run_cmd = video_clean.run_cmd

        class StopBeforeTheModel(Exception):
            pass

        def hook(cmd, *args, **kwargs):
            joined = " ".join(cmd)
            if "-vn" in cmd and "sine" not in joined:
                name = getattr(local, "name", "?")
                extracted[name] = cmd[-1]
                try:
                    barrier.wait(60)
                except threading.BrokenBarrierError:
                    pass
            return real_run_cmd(cmd, *args, **kwargs)

        def run(name, video):
            local.name = name
            job = {"cancel": threading.Event(), "proc": None}

            def stop(status):
                text = status[0] if isinstance(status, (tuple, list)) else str(status)
                if "transcription model" in str(text).lower():
                    raise StopBeforeTheModel()

            try:
                video_clean.process_one(video, self._settings(), job, stop, lambda *args: None)
            except StopBeforeTheModel:
                pass
            except Exception as error:  # noqa: BLE001 - reported below
                extracted[name + " error"] = repr(error)

        with mock.patch.object(video_clean, "run_cmd", side_effect=hook):
            threads = [threading.Thread(target=run, args=("one", first), daemon=True),
                       threading.Thread(target=run, args=("two", second), daemon=True)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(180)
        self.assertNotIn("one error", extracted, extracted.get("one error"))
        self.assertNotIn("two error", extracted, extracted.get("two error"))
        self.assertIn("one", extracted, "the first run never extracted any audio")
        self.assertIn("two", extracted, "the second run never extracted any audio")
        self.assertNotEqual(extracted["one"], extracted["two"],
                            "both runs extracted their audio to the same file: %s" % extracted["one"])

    def test_a_failed_run_leaves_the_work_where_the_next_attempt_looks(self):
        """الاستمرار من محاولة فاشلة لازم يفضل شغال بعد ما بقى لكل تشغيل فولدره."""
        video = self._video(seconds=2)

        class StopBeforeTheModel(Exception):
            pass

        def stop(status):
            text = status[0] if isinstance(status, (tuple, list)) else str(status)
            if "transcription model" in str(text).lower():
                raise StopBeforeTheModel()

        def failing_run():
            job = {"cancel": threading.Event(), "proc": None}
            with self.assertRaises(StopBeforeTheModel):
                video_clean.process_one(video, self._settings(), job, stop, lambda *args: None)

        failing_run()
        audio = os.path.join(video_clean.WORK_DIR, "audio.wav")
        cache = os.path.join(video_clean.WORK_DIR, "cache.json")
        self.assertTrue(os.path.exists(audio),
                        "a failed run left nothing for the next attempt to continue from")
        self.assertTrue(os.path.exists(cache), "a failed run left no cache")

        commands = []
        real_run_cmd = video_clean.run_cmd

        def hook(cmd, *args, **kwargs):
            commands.append(" ".join(cmd))
            return real_run_cmd(cmd, *args, **kwargs)

        statuses = []

        def status(text):
            statuses.append(str(text))
            stop(text)

        job = {"cancel": threading.Event(), "proc": None}
        with mock.patch.object(video_clean, "run_cmd", side_effect=hook):
            with self.assertRaises(StopBeforeTheModel):
                video_clean.process_one(video, self._settings(), job, status, lambda *args: None)
        self.assertFalse([line for line in commands if "-vn" in line],
                         "the second attempt extracted the audio again instead of reusing it")
        self.assertTrue([line for line in statuses if "earlier attempt" in line],
                        "the run did not say it was continuing from an earlier attempt: %r" % statuses)

    def test_a_run_that_finishes_leaves_no_run_folder(self):
        """الفولدر بيتقفل في الآخر - نجاح بيتمسح، وفشل بيسيب اللي ينفع نكمّل منه."""
        video = self._video(seconds=2)
        job = {"cancel": threading.Event(), "proc": None}
        with mock.patch.object(video_clean, "_process_one", return_value=("srt", "txt", [], 1)):
            self.assertEqual(
                video_clean.process_one(video, self._settings(), job,
                                        lambda text: None, lambda *args: None),
                ("srt", "txt", [], 1))
        left = []
        root = video_clean.runs_root()
        if os.path.isdir(root):
            left = os.listdir(root)
        self.assertEqual(left, [], "a finished run left its work folder: %r" % left)


if __name__ == "__main__":
    unittest.main()
