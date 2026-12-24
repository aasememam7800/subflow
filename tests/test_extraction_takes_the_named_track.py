# -*- coding: utf-8 -*-
"""الاستخراج بياخد نفس المسار الصوتي اللي الحرق بياخده، بالاسم.

العيب: الحرق بيسأل ffprobe ويختار المسار اللي الحاوية بتعلّمه default (وإلا
الأول) — لكن الاستخراج اللي التفريغ بيقرا منه ما كانش بيسمّي مسار خالص، فـ
ffmpeg بيختار بنفسه. اختيار ffmpeg مش نفس القاعدة: هو بياخد أكتر مسار فيه
قنوات، وأول واحد عند التعادل، ومش بيبص على default. ملف فيه تعليق صوتي أول
ومسار أساسي معلَّم افتراضي بيتفرّغ من التعليق، ويتحرق على الأساسي: ترجمة
لصوت مش اللي بيتحرق.

الاختبار بيقيس الصوت اللي اتفرّغ فعلًا: مسارين ومفيش افتراضي - الأول أحادي
440 والتاني ستيريو 880. ffmpeg لما يختار بنفسه بياخد أكتر مسار فيه قنوات
(880)، وقاعدة التطبيق بتاخد الأول (440) - وده اللي الحرق بيمشي عليه، فالملف
الواحد كان بيتفرّغ من مسار ويتحرق على مسار تاني. القياس عدد مرات قطع الصفر،
والبوابة process_one.

(القسم الأول والثاني من P1-14 - أوديو MKV وFLAC - اتقفلوا في #315.)
"""
import array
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

LOW, HIGH = 440, 880


class FakeSegment:
    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text
        self.avg_logprob = -0.2
        self.no_speech_prob = 0.1
        self.compression_ratio = 1.1


class FakeModel:
    def __init__(self, *args, **kwargs):
        pass

    def transcribe(self, path, **kwargs):
        info = types.SimpleNamespace(duration=2.0, language="en",
                                     language_probability=0.9, duration_after_vad=1.0)
        return [FakeSegment(0.0, 1.0, "hello there")], info


class BeforeWhisper(Exception):
    """وقفنا بعد الاستخراج: ده كل اللي الاختبار محتاجه."""


class ExtractionTakesTheNamedTrack(unittest.TestCase):
    """البوابة: video_clean.process_one، اللي الاستخراج بيحصل جوّاها."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="stream-")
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
        if not self.ffmpeg or not video_clean.tool_path("ffprobe"):
            self.skipTest("needs ffmpeg and ffprobe")
        self.settings = dict(video_clean.default_settings())
        self.settings.update({"quality": "small", "device": "cpu", "language": "en",
                              "demucs": False, "denoise": False, "clean_video": False,
                              "audio_only": False})
        fake = types.SimpleNamespace(WhisperModel=FakeModel)
        real = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real)
                        if real is not None else sys.modules.pop("faster_whisper", None))

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _two_track_clip(self):
        """مسارين ومفيش افتراضي: الأول أحادي 440، التاني ستيريو 880.

        ده الملف اللي فيه الخلاف: ffmpeg لما يختار بنفسه بياخد أكتر مسار فيه
        قنوات (الستيريو 880)، وقاعدة التطبيق - اللي الحرق بيمشي عليها - بتاخد
        الأول لما مفيش افتراضي (الأحادي 440).
        """
        target = os.path.join(self.home, "two-tracks.mkv")
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=frequency=%d:duration=2" % LOW,
                        "-f", "lavfi", "-i", "sine=frequency=%d:duration=2" % HIGH,
                        "-map", "0:v", "-map", "1:a", "-map", "2:a",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-metadata:s:a:0", "language=eng",
                        "-metadata:s:a:1", "language=ara",
                        "-ac:a:0", "1", "-ac:a:1", "2",
                        "-disposition:a:0", "0", "-disposition:a:1", "0",
                        "-shortest", target], check=True, timeout=120)
        return target

    def _hertz(self, path):
        done = subprocess.run([self.ffmpeg, "-v", "error", "-i", path, "-vn",
                               "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                              capture_output=True, timeout=120)
        data = done.stdout
        self.assertTrue(data, "the extracted file has no audio to measure")
        samples = array.array("h")
        samples.frombytes(data[:len(data) // 2 * 2])
        middle = samples[len(samples) // 3: len(samples) // 3 + 8000]
        crossings = sum(1 for index in range(1, len(middle))
                        if (middle[index - 1] < 0) != (middle[index] < 0))
        return crossings / 2.0

    def _extract(self, source):
        def stop_before_transcription(status):
            text = str(status[0] if isinstance(status, tuple) else status)
            if "Loading the transcription model" in text:
                raise BeforeWhisper()

        with self.assertRaises(BeforeWhisper):
            video_clean.process_one(source, dict(self.settings), self.job,
                                    stop_before_transcription, lambda *args: None)
        wav = os.path.join(video_clean.WORK_DIR, "audio.wav")
        self.assertTrue(os.path.exists(wav), "nothing was extracted")
        return wav

    def test_extraction_takes_the_track_the_app_names(self):
        """ffmpeg بياخد أكتر مسار فيه قنوات؛ قاعدة التطبيق بتاخد الأول."""
        source = self._two_track_clip()
        hertz = self._hertz(self._extract(source))
        self.assertAlmostEqual(hertz, LOW, delta=60,
                               msg="the transcript was made from %d Hz; the app's rule and the "
                                   "burn both name the first track (%d Hz)" % (hertz, LOW))

    def test_extraction_and_the_burn_name_the_same_track(self):
        """ملف واحد ما يتفرّغش من مسار ويتحرق على مسار تاني."""
        source = self._two_track_clip()
        hertz = self._hertz(self._extract(source))
        maps = video_clean.burn_stream_maps(source)
        chosen = [part for part in maps if str(part).startswith("0:a:")]
        self.assertEqual(chosen, ["0:a:0"],
                         "the burn maps %r while the extraction measured %d Hz" % (maps, hertz))
        self.assertAlmostEqual(hertz, LOW, delta=60)


if __name__ == "__main__":
    unittest.main()
