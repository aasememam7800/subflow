# -*- coding: utf-8 -*-
"""الساعة بتوصل من الموديل للسطر النهائي، مش لكل طرف لوحده.

اللي بيتحقق هنا: الموديل بيرجّع كلمات بتوقيتاتها، والصف اللي بيطلع من الرن
نفسه (الـSRT اللي بيتكتب) بيتقسم عند حد كلمة باختيار الساعة - مش بنسبة الحروف.
الاختبارات التانية بتثبت كل طرف لوحده: واحد بيتجسّس على إن الساعة اتطلبت
(test_the_word_clock_is_asked_for)، وواحد بينادي _fit_duration بساعة جاهزة
(test_line_boundaries_follow_the_words). مفيش واحد فيهم بيثبت إن اللي رجع من
الساعة هو اللي اتقسّم عليه الشغل الحقيقي، ولا إن الحد اللي طلع هو حد الساعة
مش حد نسبة الحروف - وده اللي هنا.

البوابة: video_clean.process_one، والملف اللي بيتقرا هو الـSRT اللي بيتكتب.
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

import subtitles  # noqa: E402
import video_clean  # noqa: E402


TEXT = "فإنك إن داومت النظر فيه لم تعدم فوائده وفهم معانيه على مر الأيام"
WORDS = TEXT.split()
# توقيتات مش متساوية عن قصد: الكلام بيقف بعد الكلمة الخامسة، فالساعة بتختار
# الكلمة الرابعة (الأقرب لنص المدة) ونسبة الحروف بتختار السابعة.
STARTS = [0.0, 0.5, 1.0, 1.5, 2.0, 5.5, 5.8, 6.0, 6.2, 6.5, 6.8, 7.1, 7.3]
END = 7.4


class FakeWord:
    def __init__(self, start, end, word):
        self.start = start
        self.end = end
        self.word = word


class FakeSegment:
    def __init__(self, start, end, text, words):
        self.start = start
        self.end = end
        self.text = text
        self.words = words
        self.avg_logprob = -0.2
        self.no_speech_prob = 0.1
        self.compression_ratio = 1.1
        self.language = "ar"


class FakeModel:
    """مقطع واحد طويل، وكلماته بتوقيتات معروفة - التفريغ نفسه مش موضوعنا."""

    def __init__(self, *args, **kwargs):
        pass

    def transcribe(self, path, **kwargs):
        assert kwargs.get("word_timestamps") is True, \
            "the run did not ask the model for word timings, so there is no clock to test"
        words = [FakeWord(STARTS[i], STARTS[i] + 0.3, WORDS[i]) for i in range(len(WORDS))]
        info = types.SimpleNamespace(duration=END, language="ar",
                                     language_probability=0.9, duration_after_vad=END)
        return [FakeSegment(0.0, END, TEXT, words)], info


class TheWordClockReachesTheFinishedSubtitle(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="wordclock-")
        self.old = (video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR)
        video_clean.APP_DATA = self.home
        video_clean.WORK_DIR = os.path.join(self.home, "work")
        video_clean.OUT_DIR = os.path.join(self.home, "output")
        os.makedirs(video_clean.WORK_DIR, exist_ok=True)
        os.makedirs(video_clean.OUT_DIR, exist_ok=True)
        self.addCleanup(self._restore)
        self.addCleanup(shutil.rmtree, self.home, True)
        # الرسايل بتتبني من i18n، وبدون تحميلها msg() بترجّع القالب مش الجملة
        import i18n
        i18n.load()
        i18n.set_language("en")
        self.job = {"cancel": threading.Event(), "proc": None}
        self.ffmpeg = video_clean.tool_path("ffmpeg")
        if not self.ffmpeg:
            self.skipTest("needs ffmpeg to make the input file")
        self.video = os.path.join(self.home, "clip.mp4")
        subprocess.run([self.ffmpeg, "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=8",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", self.video], check=True, timeout=120)
        self.settings = {"quality": "small", "device": "cpu", "language": "ar",
                         "clean_video": False, "audio_only": False, "demucs": False,
                         "denoise": False, "word_times": True, "skip_silence": False,
                         "model_by_language": False}
        fake = types.SimpleNamespace(WhisperModel=FakeModel)
        real = sys.modules.get("faster_whisper")
        sys.modules["faster_whisper"] = fake
        self.addCleanup(lambda: sys.modules.__setitem__("faster_whisper", real)
                        if real is not None else sys.modules.pop("faster_whisper", None))

    def _restore(self):
        video_clean.APP_DATA, video_clean.WORK_DIR, video_clean.OUT_DIR = self.old

    def _run(self):
        result = video_clean.process_one(self.video, dict(self.settings), self.job,
                                         lambda text: None, lambda *args: None)
        self.assertTrue(result, "the run produced no subtitle at all")
        return result[0]

    def _cards(self):
        with io.open(self._run(), encoding="utf-8") as handle:
            body = handle.read()
        cards = []
        for block in body.strip().split("\n\n"):
            lines = [line for line in block.splitlines() if line.strip()]
            if len(lines) >= 3:
                cards.append((lines[1], " ".join(lines[2:])))
        return cards

    def test_the_row_is_split_where_the_word_clock_says(self):
        cards = self._cards()
        self.assertGreater(len(cards), 1, "the cue was never split, so nothing is proved")
        middle = END / 2.0
        expected = min(range(1, len(STARTS)), key=lambda i: abs(STARTS[i] - middle))
        self.assertEqual(cards[0][1].split(), WORDS[:expected],
                         "the first card does not end at the word the clock chose: %r"
                         % (cards[0],))
        _, _, end = cards[0][0].partition(" --> ")
        self.assertAlmostEqual(video_clean.parse_time(end), STARTS[expected], places=2,
                               msg="the card ends at %r, not at the word's own start %r"
                                   % (end, STARTS[expected]))

    def test_the_character_share_would_have_cut_somewhere_else(self):
        """البوابة: الحد اللي طلع مش الحد اللي نسبة الحروف بتطلعه.

        من غير الساعة، التقسيم بيرجع لنسبة الحروف - فالاختبار ده هو اللي بيفشل
        لما الساعة تتشال، بدل ما يعدّي على نفس الحد بالصدفة.
        """
        cards = self._cards()
        self.assertGreater(len(cards), 1, "the cue was never split, so nothing is proved")
        halves = subtitles._halve_text(TEXT, "arabic")
        self.assertIsNotNone(halves, "the fixture no longer splits by character share")
        share_cut = len(halves[0].split())
        self.assertNotEqual(len(cards[0][1].split()), share_cut,
                            "the card ends where the character share ends, so the word "
                            "clock never reached the finished subtitle: %r" % (cards[0],))


if __name__ == "__main__":
    unittest.main()
