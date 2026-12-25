# -*- coding: utf-8 -*-
"""بنطلب من الموديل محاذاة الكلمات، وبنستهلكها في مكان بيبان.

القرار القديم (P1-10) كان بيقول: مفيش حاجة بتقرا المحاذاة، فمش بنطلبها. الحاجة
اللي بتقراها بقت موجودة: تقسيم الكارت اللي بيعدّي 7 ثواني بياخد حدّه من ساعة
الكلمات (subtitles._fit_duration)، لأن الحد المحسوب بنسبة الحروف طلّع سطر
متأخر 482 مللي على 100 ثانية كلام حقيقي.

القياس اللي بيفتح الباب ده من تاني، على نفس المقطع (small, int8, beam 5, VAD):
  - نسبة الحروف: أوسخ حد 482 مللي، 1 من 23 حد فوق 300.
  - العدّ بالكلمات: أوسخ حد 700 مللي - أسوأ، مرفوض.
  - ساعة الكلمات: 23 من 23 عند 0 مللي.
  - الكلفة: 3 تشغيلات لكل وضع على نفس الجهاز، زمن transcribe لكل 100 ثانية
    صوت: 29.54s بدون المحاذاة (وسيط) و30.34s معاها - +2.7%.

البوابة: video_clean.process_one — اللي بتنده transcribe() على الموديل، وبتجمّع
ساعة الكلمات من المقاطع اللي بتتساب.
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


class TheWordClockIsAskedForAndUsed(unittest.TestCase):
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

    def test_the_model_is_asked_for_word_timings(self):
        used = self._transcribe_kwargs(dict(self.settings))
        self.assertIs(used.get("word_timestamps"), True,
                      "the splitter reads the word clock, so the clock must be asked for: %r"
                      % (used,))

    def test_a_stored_preference_does_not_change_the_request(self):
        """الإعداد القديم مخزّن، وما بيفرقش: الطلب واحد في الحالتين."""
        off = self._transcribe_kwargs(dict(self.settings))
        RecordingModel.calls = []
        on = self._transcribe_kwargs(dict(self.settings, word_times=True))
        self.assertEqual(off.get("word_timestamps"), on.get("word_timestamps"))

    def test_the_clock_reaches_the_splitter(self):
        """الكلمات اللي رجعت من الموديل بتوصل للتقسيم، مش بتترمي."""
        segment_words = [types.SimpleNamespace(start=0.0, end=0.4, word=" hello"),
                         types.SimpleNamespace(start=0.4, end=0.9, word=" there")]
        original = FakeSegment.__init__

        def with_words(self, start, end, text):
            original(self, start, end, text)
            self.words = segment_words

        FakeSegment.__init__ = with_words
        self.addCleanup(setattr, FakeSegment, "__init__", original)
        seen = {}
        real = video_clean.subtitles.word_spans_for

        def spy(rows, clock):
            seen["clock"] = list(clock)
            return real(rows, clock)

        video_clean.subtitles.word_spans_for = spy
        self.addCleanup(setattr, video_clean.subtitles, "word_spans_for", real)
        self._transcribe_kwargs(dict(self.settings))
        self.assertEqual([round(entry[0], 3) for entry in seen.get("clock", [])],
                         [0.0, 0.4],
                         "the word clock never reached the splitter")
        # النهاية بتوصل كمان: الساعة اللي بتوصل للقارئ فيها البداية والنهاية.
        # إن القارئ نفسه بيسيبها هو اللي بيقيسه
        # tests/test_a_cue_ends_where_its_word_does.py، مش السطر ده.
        self.assertEqual([round(entry[1], 3) for entry in seen.get("clock", [])],
                         [0.4, 0.9],
                         "the word ends were dropped before the splitter saw them")


if __name__ == "__main__":
    unittest.main()
