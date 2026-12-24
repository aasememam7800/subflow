# -*- coding: utf-8 -*-
"""مش بنطلب word timestamps من الموديل، والسبب مكتوب في الكود نفسه.

العيب: التطبيق كان بيطلب محاذاة كلمات (word_timestamps=True) في كل ملف، وما
بيقراهاش في أي مكان: الصف بيتكتب (start, end, text) من المقطع، والتقسيم
بيتحسب بنسبة عدد الحروف (subtitles.py). يعني كلفة فك تشفير في كل ملف، ومسار
تقسيم شكله أدق مما هو.

القياس اللي القرار اتبنى عليه (من اللي عمله الـqueue على set v1):
  - على small، عند 38 حد كارت: نسبة الحروف متوسط 628 مللي مقابل 759
    للمحاذاة، الوسيط 619 مقابل 730، ونسبة الحروف كسبت 29 حد مقابل 9.
  - في أول ست مقاطع بالـsmall، ولا مقطع عدّى 84 حرف للكارت، يعني التقسيم
    نفسه ما اشتغلش.
  - large-v3 ما اتحمّلش على أي من الجهازين (2 جيجا، مفيش swap)، فالموديل
    اللي محاذاته أضعف هو اللي اتقاس.

البوابة: video_clean.process_one — اللي بتنده transcribe() على الموديل.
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


class RecordingModel:
    """موديل بيسجّل اللي اتنادى بيه، وبيرجّع مقطع واحد."""

    calls = []

    def __init__(self, *args, **kwargs):
        pass

    def transcribe(self, path, **kwargs):
        RecordingModel.calls.append(dict(kwargs))
        info = types.SimpleNamespace(duration=2.0, language="en",
                                     language_probability=0.9, duration_after_vad=1.0)
        return [FakeSegment(0.0, 1.0, "hello there")], info


class BeforeWhisper(Exception):
    pass


class WeDoNotAskForWordTimings(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="word-times-")
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)
        self.addCleanup(shutil.rmtree, self.home, True)
        self.job = {"cancel": threading.Event(), "proc": None}
        ffmpeg = video_clean.tool_path("ffmpeg")
        if not ffmpeg:
            self.skipTest("needs ffmpeg to make the input file")
        self.video = os.path.join(self.home, "clip.mp4")
        subprocess.run([ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", self.video], check=True, timeout=120)
        self.settings = dict(video_clean.default_settings())
        self.settings.update({"quality": "small", "device": "cpu", "language": "en",
                              "demucs": False, "denoise": False, "clean_video": False,
                              "audio_only": False})
        RecordingModel.calls = []
        fake = types.SimpleNamespace(WhisperModel=RecordingModel)
        real = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real)
                        if real is not None else sys.modules.pop("faster_whisper", None))

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _transcribe_kwargs(self, settings):
        video_clean.process_one(self.video, settings, self.job, lambda _t: None,
                                lambda *args: None)
        self.assertTrue(RecordingModel.calls, "the model was never asked to transcribe")
        return RecordingModel.calls[0]

    def test_the_model_is_not_asked_for_word_timings(self):
        used = self._transcribe_kwargs(dict(self.settings))
        self.assertNotIn("word_timestamps", used,
                         "the app still pays for word timings it never reads: %r" % (used,))

    def test_a_stored_preference_does_not_put_the_request_back(self):
        """الإعداد القديم يفضل مخزّن، لكنه ما يرجّعش الطلب ولا يوقف الملف."""
        used = self._transcribe_kwargs(dict(self.settings, word_times=True))
        self.assertNotIn("word_timestamps", used,
                         "a stored word_times=True still reaches the model: %r" % (used,))


if __name__ == "__main__":
    unittest.main()
