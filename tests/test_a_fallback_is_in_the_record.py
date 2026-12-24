# -*- coding: utf-8 -*-
"""الرجوع للأصل بيتكتب في سجل الرن، والخطوتين اللي كانت ساكتة بتتكلم.

العيب: شيل الضوضاء وفصل الموسيقى لما يفشلوا بقوا يقولوا للمستخدم (اتصلح قبل
كده)، بس الحالة نفسها ما كانتش بتتكتب في أي حتة بتفضل: سطر حالة بيعدّي،
وسطر في السجل. والخطوتين التانيتين - بناء الفيديو النضيف ونسخة الصوت - كانوا
ساكتين خالص: السجل بس، والرن بيكمّل كأن كل حاجة اشتغلت.

اللي بيتحقق هنا: بعد الرن، ملف الثقة جنب الترجمة فيه audio_fallbacks بيقول
أنهي خطوة رجعت للأصل وليه، والحالة بتتقال للشخص. وده بيتحقق بإننا بنفشّل
الخطوة نفسها، مش بإننا نقرا الـexcept.

البوابة: video_clean.process_one — نفس الباب اللي الملف بيدخل منه.
"""
import io
import json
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

import video_clean  # noqa: E402


class FakeSegment:
    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text
        self.avg_logprob = -0.2
        self.no_speech_prob = 0.1
        self.compression_ratio = 1.1


class FakeModel:
    """موديل بديل: التفريغ نفسه مش موضوع الاختبار، الحالة اللي حواليه هي."""

    def __init__(self, *args, **kwargs):
        pass

    def transcribe(self, path, **kwargs):
        info = types.SimpleNamespace(duration=2.0, language="en",
                                     language_probability=0.9, duration_after_vad=1.0)
        return [FakeSegment(0.0, 1.0, "hello there")], info


class AFallbackIsInTheRecord(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="fallback-")
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)
        self.addCleanup(shutil.rmtree, self.home, True)
        # الرسايل بتتبني من i18n، وبدون تحميلها msg() بترجّع القالب مش الجملة،
        # فالفحص على آخر جملة محتاج اللغة محمّلة.
        import i18n
        i18n.load()
        i18n.set_language("en")
        self.job = {"cancel": threading.Event(), "proc": None}
        self.statuses = []
        self.ffmpeg = video_clean.tool_path("ffmpeg")
        if not self.ffmpeg:
            self.skipTest("needs ffmpeg to make the input file")
        self.video = os.path.join(self.home, "clip.mp4")
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", self.video], check=True, timeout=120)
        self.settings = {"quality": "small", "device": "cpu", "language": "en",
                         "clean_video": False, "audio_only": False, "demucs": False,
                         "denoise": False, "word_times": False, "skip_silence": False,
                         "model_by_language": False}
        fake = types.SimpleNamespace(WhisperModel=FakeModel)
        real = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real)
                        if real is not None else sys.modules.pop("faster_whisper", None))

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _status(self, text):
        # الرسالة مؤجلة (مفتاح + معاملات) وبتترجم وقت العرض، فبنمرّرها على
        # render عشان نقيس النص اللي الشخص بيقراه مش مفتاحه.
        self.statuses.append(video_clean.render(text))

    def _run(self, settings=None):
        return video_clean.process_one(self.video, dict(settings or self.settings), self.job,
                                       self._status, lambda *args: None)

    def _record(self):
        """ملف الثقة اللي جنب الترجمة: سجل الرن اللي بيفضل بعد ما البرنامج يقفل."""
        found = [name for name in os.listdir(video_clean.OUT_DIR)
                 if name.endswith(".confidence.json")]
        self.assertEqual(len(found), 1, "no run record was written: %r" % (os.listdir(video_clean.OUT_DIR),))
        with io.open(os.path.join(video_clean.OUT_DIR, found[0]), encoding="utf-8") as handle:
            return json.load(handle)

    def _steps(self):
        return [item.get("step") for item in self._record().get("audio_fallbacks", [])]

    def _output_steps(self):
        return [item.get("step") for item in self._record().get("output_fallbacks", [])]

    def _closing(self):
        """آخر رسالة اتقالت للشخص: الجملة اللي بتلخّص الرجوع للأصل، لو فيه."""
        return self.statuses[-1] if self.statuses else ""

    def test_a_clean_run_records_no_fallback(self):
        self._run()
        self.assertEqual(self._steps(), [], "a run with nothing wrong recorded a fallback")

    def test_a_failed_separation_is_in_the_record(self):
        def failing_separation(args):
            return [sys.executable, "-c", "import sys; sys.exit(1)"]

        with mock.patch.object(video_clean, "demucs_available", return_value=True), \
                mock.patch.object(video_clean, "demucs_command", side_effect=failing_separation):
            self._run(dict(self.settings, demucs=True))
        self.assertIn("demucs", self._steps(),
                      "the run transcribed the original audio and the record does not say so")
        self.assertTrue(any("separation" in status.lower() for status in self.statuses),
                        "nobody was told: %r" % self.statuses)
        self.assertIn("music separation", self._closing().lower(),
                      "the last thing said does not name the step that fell back: %r"
                      % (self.statuses,))

    def test_a_missing_separation_tool_is_in_the_record(self):
        with mock.patch.object(video_clean, "demucs_available", return_value=False):
            self._run(dict(self.settings, demucs=True))
        self.assertIn("demucs", self._steps(),
                      "music separation was asked for, not installed, and the record is silent")

    def test_a_failed_denoise_is_in_the_record(self):
        real = video_clean.run_cmd

        def fails_on_the_filter(cmd, job=None, **kwargs):
            if "afftdn" in " ".join(str(part) for part in cmd):
                raise RuntimeError("the filter failed")
            return real(cmd, job=job, **kwargs)

        with mock.patch.object(video_clean, "run_cmd", side_effect=fails_on_the_filter):
            self._run(dict(self.settings, denoise=True))
        self.assertIn("denoise", self._steps(),
                      "the file was transcribed without cleaning and the record is silent")
        self.assertTrue(any("noise" in status.lower() for status in self.statuses),
                        "nobody was told: %r" % self.statuses)

    def test_a_failed_clean_video_is_in_the_record_and_says_so(self):
        real = video_clean.run_cmd

        def fails_on_the_clean_video(cmd, job=None, **kwargs):
            if any(str(part).endswith("_clean.mp4") for part in cmd):
                raise RuntimeError("the mux failed")
            return real(cmd, job=job, **kwargs)

        with mock.patch.object(video_clean, "run_cmd", side_effect=fails_on_the_clean_video):
            srt_path, _txt, extras, _count = self._run(dict(self.settings, clean_video=True))
        self.assertIn("clean_video", self._output_steps(),
                      "the clean copy was never built and the record is silent")
        self.assertNotIn("clean_video", self._steps(),
                         "a missing extra file was recorded as the audio being replaced")
        self.assertFalse([path for path in extras if str(path).endswith("_clean.mp4")])
        self.assertTrue(any("no clean copy" in status.lower() for status in self.statuses),
                        "the clean-video failure has no message of its own: %r" % self.statuses)
        self.assertNotIn("original audio", self._closing().lower(),
                         "the run said it used the original audio, and the audio it "
                         "transcribed never changed: %r" % (self.statuses,))

    def test_a_failed_audio_copy_is_in_the_record_and_says_so(self):
        with mock.patch.object(video_clean.shutil, "copyfile",
                               side_effect=OSError("no room")):
            _srt, _txt, extras, _count = self._run(dict(self.settings, audio_only=True))
        self.assertIn("audio_copy", self._output_steps(),
                      "the separate audio was never written and the record is silent")
        self.assertNotIn("audio_copy", self._steps(),
                         "a missing extra file was recorded as the audio being replaced")
        self.assertEqual([path for path in extras if str(path).endswith("_audio.wav")], [])
        self.assertTrue(any("no separate audio" in status.lower() for status in self.statuses),
                        "the audio-copy failure has no message of its own: %r" % self.statuses)
        self.assertNotIn("original audio", self._closing().lower(),
                         "the run said it used the original audio, and the audio it "
                         "transcribed never changed: %r" % (self.statuses,))


    def test_a_skipped_separation_with_noise_removal_still_names_the_audio_used(self):
        """الفصل ما اشتغلش ونزع الضوضاء اشتغل: اللي اتفرّغ هو الملف المنضّف، مش الأصل.

        الجملة كانت بتتحسب من قايمة الخطوات اللي فشلت، فأول خطوة تفشل بتخلّي
        الجملة تقول «من الصوت الأصلي» حتى لو خطوة بعدها غيّرت الصوت فعلًا.
        """
        with mock.patch.object(video_clean, "demucs_available", return_value=False):
            self._run(dict(self.settings, demucs=True, denoise=True))
        self.assertIn("demucs", self._steps(),
                      "music separation was skipped and the record is silent")
        self.assertEqual(self._record().get("speech_from"), "denoise",
                         "the run transcribed the cleaned file and the record does not say so")
        self.assertNotIn("original audio", self._closing().lower(),
                         "the run said it used the original audio and it transcribed the "
                         "cleaned one: %r" % (self.statuses,))
        self.assertIn("cleaned audio", self._closing().lower(),
                      "the closing line does not say which audio was used: %r"
                      % (self.statuses,))

    def test_a_failed_noise_removal_after_separation_still_names_the_audio_used(self):
        """الفصل نجح ونزع الضوضاء فشل: اللي اتفرّغ هو الصوت المفصول، مش الأصل."""
        real_cmd = video_clean.run_cmd

        def fake_demucs(args):
            script = ("import os, shutil, sys\n"
                      "args = sys.argv[1:]\n"
                      "sep = args[args.index('-o') + 1]\n"
                      "out = os.path.join(sep, 'htdemucs', 'audio')\n"
                      "os.makedirs(out, exist_ok=True)\n"
                      "shutil.copyfile(args[-1], os.path.join(out, 'vocals.wav'))\n")
            return [sys.executable, "-c", script] + list(args)

        def fails_on_the_filter(cmd, job=None, **kwargs):
            if "afftdn" in " ".join(str(part) for part in cmd):
                raise RuntimeError("the filter failed")
            return real_cmd(cmd, job=job, **kwargs)

        with mock.patch.object(video_clean, "demucs_available", return_value=True), \
                mock.patch.object(video_clean, "demucs_command", side_effect=fake_demucs), \
                mock.patch.object(video_clean, "run_cmd", side_effect=fails_on_the_filter):
            self._run(dict(self.settings, demucs=True, denoise=True))
        self.assertIn("denoise", self._steps(),
                      "noise removal failed and the record is silent")
        self.assertEqual(self._record().get("speech_from"), "demucs",
                         "the run transcribed the separated vocals and the record does not say so")
        self.assertNotIn("original audio", self._closing().lower(),
                         "the run said it used the original audio and it transcribed the "
                         "separated vocals: %r" % (self.statuses,))
        self.assertIn("separated audio", self._closing().lower(),
                      "the closing line does not say which audio was used: %r"
                      % (self.statuses,))


if __name__ == "__main__":
    unittest.main()
