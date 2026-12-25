# -*- coding: utf-8 -*-
"""التفريغ بيتحفظ، فمحاولة بعد فشل ما بتعيدش أغلى خطوة في الملف.

الاستكمال اللي كان موجود بيمسك الخطوات اللي بتسيب ملف: الصوت المستخرج
(audio.wav) والصوت المفصول (sep). التفريغ نفسه ما كانش بيتحفظ، فهو الخطوة
الوحيدة اللي كانت بتتعاد كاملة كل مرة: رن طويل فشل في الحرق أو في الترجمة
كان بيرجع يفك ترميز الملف كله من الأول، وده أطول حاجة في الشغل.

اللي بيتحقق هنا: رن بيفشل بعد التفريغ، وبعده رن تاني على نفس الملف بنفس
الإعدادات - والموديل ما بيتسألش تاني خالص، والـSRT بيطلع بنفس النص.
والبوابة التانية: تغيير إعداد بيغيّر التفريغ بيرجّع السؤال، فالكاش ما بيكذبش.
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

import video_clean  # noqa: E402


TEXT = "hello there, this is a short clip"


class FakeWord:
    def __init__(self, start, end, word):
        self.start = start
        self.end = end
        self.word = word


class FakeSegment:
    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text
        self.words = [FakeWord(start, end, word) for word in text.split()]
        self.avg_logprob = -0.2
        self.no_speech_prob = 0.1
        self.compression_ratio = 1.1
        self.language = "en"


class CountingModel:
    """موديل بيعدّ النداءات: السؤال نفسه هو اللي بنقيسه."""

    calls = []

    def __init__(self, *args, **kwargs):
        pass

    def transcribe(self, path, **kwargs):
        CountingModel.calls.append(path)
        info = types.SimpleNamespace(duration=2.0, language="en",
                                     language_probability=0.9, duration_after_vad=1.5)
        return [FakeSegment(0.0, 1.0, TEXT)], info


class ARunKeepsTheTranscription(unittest.TestCase):
    def setUp(self):
        CountingModel.calls = []
        self.home = tempfile.mkdtemp(prefix="keepasr-")
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)
        self.addCleanup(shutil.rmtree, self.home, True)
        import i18n
        i18n.load()
        i18n.set_language("en")
        self.job = {"cancel": threading.Event(), "proc": None}
        self.ffmpeg = video_clean.tool_path("ffmpeg")
        if not self.ffmpeg:
            self.skipTest("needs ffmpeg to make the input file")
        self.video = os.path.join(self.home, "clip.mp4")
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=3",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", self.video], check=True, timeout=120)
        self.settings = {"quality": "small", "device": "cpu", "language": "en",
                         "clean_video": False, "audio_only": False, "demucs": False,
                         "denoise": False, "word_times": True, "skip_silence": False,
                         "model_by_language": False}
        fake = types.SimpleNamespace(WhisperModel=CountingModel)
        real = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real)
                        if real is not None else sys.modules.pop("faster_whisper", None))

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _run(self, settings=None):
        return video_clean.process_one(self.video, dict(settings or self.settings), self.job,
                                       lambda text: None, lambda *args: None)

    def _fail_once(self):
        """الرن بيفشل بعد التفريغ: الحرق بيرمي، فالمحاولة الجاية هي اللي بنقيسها."""
        with mock.patch.object(video_clean, "build_srt",
                               side_effect=RuntimeError("the burn fell over")):
            with self.assertRaises(RuntimeError):
                self._run()

    def test_a_later_attempt_does_not_decode_again(self):
        self._fail_once()
        self.assertEqual(len(CountingModel.calls), 1,
                         "the first attempt did not transcribe, so the fixture proves nothing")
        self.assertTrue(os.path.exists(os.path.join(video_clean.WORK_DIR, "transcript.json")),
                        "the transcription was not kept for the next attempt")
        result = self._run()
        self.assertEqual(len(CountingModel.calls), 1,
                         "the second attempt asked the model again, so the decode was redone")
        self.assertTrue(result and result[0], "the second attempt produced no subtitle")
        with io.open(result[0], encoding="utf-8") as handle:
            self.assertIn("hello there", handle.read(),
                          "the reused transcription did not reach the subtitle")

    def test_a_changed_setting_asks_the_model_again(self):
        self._fail_once()
        before = len(CountingModel.calls)
        self._run(dict(self.settings, quality="medium"))
        self.assertEqual(len(CountingModel.calls), before + 1,
                         "a different model reused a transcription it did not produce")


if __name__ == "__main__":
    unittest.main()
