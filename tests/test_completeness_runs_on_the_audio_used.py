# -*- coding: utf-8 -*-
"""اكتمال التفريغ بيتقاس على الصوت اللي اتفرّغ فعلًا، والفشل بيتقال.

العيب: بعد ما شيل الضوضاء بيسيب تراك مش لاقي فيه كلام، الكود بيعيد التفريغ على
التراك الأصلي (before_denoise)، وبعدها بيسلّم `speech` - الملف المنضّف - لـ
`qc.transcription_completeness`. يعني سؤال «فيه كلام مسموع في الفراغ ده؟» كان
بيتسأل على تراك فاضي بالبناء، والحكم بيطلع «سليم» على تفريغ مقطوع. الشخص
بياخد ترجمة ناقصة شكلها سليمة.

الاختبار بيسأل السؤال اللي العيب فيه: أنهي ملف وصل لفحص الاكتمال، مش إيه الحكم
اللي طلع منه - الحكم بيتوقف على الموديل والملف، والملف اللي الفحص أخده مش
بيتوقف على حاجة. الموديل هنا بديل (زي test_burn_isolation) لأن faster-whisper
مش بيتحمّل في الشارد، فالاختبار بيثبت أي مسار وصل للفحص ومش بيثبت الحكم.

ونفس الباب للجزء التاني: فصل الموسيقى وشيل الضوضاء لما بيفشلوا كانوا بيتكتبوا
في السجل بس، والملف بيخلص كأنه تمام. دلوقتي الحالة بتتقال للمستخدم.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import qc  # noqa: E402
import video_clean  # noqa: E402

DENOISE_FAILED = ("Background noise removal failed, so this file is transcribed "
                  "from the original audio")
SEPARATION_FAILED = ("Music separation did not finish, so this file is transcribed "
                     "from the original audio")


class FakeSegment:
    """مقطع بحاجة زي مقطع faster-whisper، وبإشارات ثقة عادية."""

    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text
        self.avg_logprob = -0.2
        self.no_speech_prob = 0.1
        self.compression_ratio = 1.1


class FakeModel:
    """موديل بديل: أول نداء (على التراك المنضّف) مالوش كلام، والتاني عليه كلام."""

    calls = []

    def __init__(self, *args, **kwargs):
        pass

    def transcribe(self, path, **kwargs):
        FakeModel.calls.append(str(path))
        first = len(FakeModel.calls) == 1
        info = types.SimpleNamespace(
            duration=2.0, language="en", language_probability=0.9,
            duration_after_vad=0.0 if first else 1.0)
        if first:
            return [], info
        return [FakeSegment(0.0, 1.0, "hello there")], info


class CompletenessOnTheAudioUsed(unittest.TestCase):
    """البوابة: video_clean.process_one، اللي خط التفريغ بينادي عليها."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="completeness-")
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)
        self.addCleanup(shutil.rmtree, self.home, True)
        self.job = {"cancel": threading.Event(), "proc": None}
        self.statuses = []
        FakeModel.calls = []
        self.ffmpeg = video_clean.tool_path("ffmpeg")
        if not self.ffmpeg:
            self.skipTest("needs ffmpeg")
        self.video = os.path.join(self.home, "clip.mp4")
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", self.video], check=True)
        self.settings = {"quality": "small", "device": "cpu", "language": "en",
                         "clean_video": False, "audio_only": False, "demucs": False,
                         "denoise": True, "word_times": False, "skip_silence": False,
                         "model_by_language": False}

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _fake_whisper(self):
        fake = types.SimpleNamespace(WhisperModel=FakeModel)
        real = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real)
                        if real is not None else sys.modules.pop("faster_whisper", None))

    def _status(self, text):
        self.statuses.append(str(text[0] if isinstance(text, tuple) else text))

    # ---------- 1. الفحص على التراك اللي اتصفر عليه

    def test_the_completeness_check_is_given_the_track_that_was_transcribed(self):
        """بعد الretry، التراك اللي اتصفر هو الأصلي؛ الفحص لازم ياخده هو."""
        self._fake_whisper()
        seen = []
        real = qc.transcription_completeness

        def spy(rows, duration, audio="", **kwargs):
            seen.append(str(audio))
            # بنسيب الفحص يحسب من السطور والمدة بس: الـVAD محتاج موديل حقيقي
            return real(rows, duration, audio="", **kwargs)

        with mock.patch.object(qc, "transcription_completeness", side_effect=spy):
            video_clean.process_one(self.video, self.settings, self.job,
                                    self._status, lambda *args: None)

        self.assertEqual(len(FakeModel.calls), 2,
                         "the denoise retry did not run: %r" % FakeModel.calls)
        self.assertTrue(seen, "the completeness check never ran")
        transcribed = os.path.abspath(FakeModel.calls[-1])
        denoised = os.path.join(video_clean.WORK_DIR, "speech_clean.wav")
        self.assertEqual(os.path.abspath(seen[0]), transcribed,
                         "the completeness check ran on %s, not on the track it transcribed (%s)"
                         % (seen[0], transcribed))
        self.assertNotEqual(os.path.abspath(seen[0]), os.path.abspath(denoised))

    # ---------- 2 و3. الفشل بيتقال

    def test_a_failed_denoise_is_said_out_loud(self):
        """شيل الضوضاء اللي بيفشل ما يسكتش: الملف بيتفرّغ من الأصل، وده بيتقال."""
        real = video_clean.run_cmd

        def fails_on_the_filter(cmd, job=None, **kwargs):
            if "afftdn" in " ".join(str(part) for part in cmd):
                raise RuntimeError("the filter failed")
            return real(cmd, job=job, **kwargs)

        def stop_before_transcription(status):
            self._status(status)
            if "Loading the transcription model" in str(status[0]):
                raise BeforeWhisper()

        with mock.patch.object(video_clean, "run_cmd", side_effect=fails_on_the_filter):
            with self.assertRaises(BeforeWhisper):
                video_clean.process_one(self.video, self.settings, self.job,
                                        stop_before_transcription, lambda *args: None)
        self.assertIn(DENOISE_FAILED, self.statuses,
                      "a failed denoise was silent: %r" % self.statuses)

    def test_a_failed_separation_is_said_out_loud(self):
        """فصل الموسيقى اللي بيفشل ما يسكتش: الملف بيتفرّغ من الأصل، وده بيتقال."""
        def failing_separation(args):
            return [sys.executable, "-c", "import sys; sys.exit(1)"]

        def stop_before_transcription(status):
            self._status(status)
            if "Loading the transcription model" in str(status[0]):
                raise BeforeWhisper()

        with mock.patch.object(video_clean, "demucs_available", return_value=True), \
                mock.patch.object(video_clean, "demucs_command", side_effect=failing_separation):
            with self.assertRaises(BeforeWhisper):
                video_clean.process_one(self.video, dict(self.settings, demucs=True), self.job,
                                        stop_before_transcription, lambda *args: None)
        self.assertIn(SEPARATION_FAILED, self.statuses,
                      "a failed separation was silent: %r" % self.statuses)


class BeforeWhisper(Exception):
    """علامة داخل الاختبار: وقفنا قبل التحميل، وده كل اللي محتاجينه."""


if __name__ == "__main__":
    unittest.main()
