# -*- coding: utf-8 -*-
"""اختبار منع الهلوسة بعد التفريغ: فلتر التكرار ومفاتيح Whisper.

Whisper على الصمت أو الموسيقى بيولّد سطور مكرّرة أو حلقة من نفس الكلمة.
الفلتر ده بيشيلها لما المفتاح يكون شغال، والافتراضي إنه مقفول.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import subtitles  # noqa: E402


class TestLoopDetection(unittest.TestCase):
    def test_the_same_word_repeated_is_a_loop(self):
        self.assertTrue(subtitles.looks_like_loop("لا لا لا لا لا"))
        self.assertTrue(subtitles.looks_like_loop("شكرا شكرا شكرا شكرا"))

    def test_normal_speech_is_not_a_loop(self):
        self.assertFalse(subtitles.looks_like_loop("شكرا جزيلا لك على المشاهدة"))
        self.assertFalse(subtitles.looks_like_loop("لا لا"))
        self.assertFalse(subtitles.looks_like_loop(""))

    def test_punctuation_does_not_hide_a_loop(self):
        self.assertTrue(subtitles.looks_like_loop("لا، لا، لا، لا، لا"))


class TestDropRepetitions(unittest.TestCase):
    def test_a_third_identical_line_is_dropped(self):
        rows = [[0.0, 1.0, "شكرا"], [1.0, 2.0, "شكرا"], [2.0, 3.0, "شكرا"],
                [3.0, 4.0, "مرحبا"]]
        kept, dropped = subtitles.drop_repetitions(rows)
        self.assertEqual(dropped, 1)
        self.assertEqual([row[2] for row in kept], ["شكرا", "شكرا", "مرحبا"])

    def test_a_loop_line_is_dropped(self):
        rows = [[0.0, 1.0, "لا لا لا لا لا لا"], [1.0, 2.0, "كلام عادي"]]
        kept, dropped = subtitles.drop_repetitions(rows)
        self.assertEqual(dropped, 1)
        self.assertEqual([row[2] for row in kept], ["كلام عادي"])

    def test_empty_lines_are_dropped(self):
        rows = [[0.0, 1.0, "  "], [1.0, 2.0, "كلام"]]
        kept, dropped = subtitles.drop_repetitions(rows)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(kept), 1)

    def test_timings_of_the_kept_lines_are_unchanged(self):
        rows = [[0.0, 1.5, "شكرا"], [1.5, 2.5, "شكرا"], [2.5, 3.5, "شكرا"]]
        kept, _dropped = subtitles.drop_repetitions(rows)
        self.assertEqual(kept[0], [0.0, 1.5, "شكرا"])
        self.assertEqual(kept[1], [1.5, 2.5, "شكرا"])

    def test_nothing_is_dropped_on_clean_speech(self):
        rows = [[0.0, 1.0, "السلام عليكم"], [1.0, 2.0, "إزيك"], [2.0, 3.0, "أهلا"]]
        kept, dropped = subtitles.drop_repetitions(rows)
        self.assertEqual(dropped, 0)
        self.assertEqual(len(kept), 3)


class TestWiring(unittest.TestCase):
    """المفاتيح بتتبعت لـfaster-whisper بس لما تبقى شغالة."""

    def setUp(self):
        self.source = open(os.path.join(HERE, "video_clean.py"), encoding="utf-8").read()

    def test_previous_text_is_not_used_when_the_switch_is_on(self):
        self.assertIn('kwargs["condition_on_previous_text"] = False', self.source)
        self.assertIn('if settings.get("skip_silence")', self.source)

    def test_the_repetition_filter_runs_only_behind_the_switch(self):
        self.assertIn("subtitles.drop_repetitions(rows)", self.source)

    def test_model_by_language_is_off_by_default(self):
        self.assertIn('"model_by_language": False', self.source)
        self.assertIn('"skip_silence": False', self.source)
        self.assertIn('"reading_pass": False', self.source)

    def test_vad_is_still_on_by_default(self):
        self.assertIn('"vad_filter": True', self.source)


class TestWorkerThreads(unittest.TestCase):
    """مفيش استيراد engine جوّه خيط الشغل.

    اللي وقع: `_text` كان بيعمل `import engine` جوّه الخيط، وأول استيراد لـengine
    بيسحب video_clean وtkinter. لو أي حاجة فيه فشلت كان SystemExit بيطلع جوّه
    الخيط، والخيط بيموت من غير finished، وQt بيعمل abort للتطبيق كله.
    """

    def setUp(self):
        self.source = open(os.path.join(HERE, "subflow_qt", "worker.py"), encoding="utf-8").read()

    def test_worker_does_not_import_the_engine(self):
        code = [line.split("#")[0].strip() for line in self.source.splitlines()]
        imports = [line for line in code if line in ("import engine", "from engine import")]
        self.assertEqual(imports, [], "worker.py imports the engine inside the worker thread")

    def test_the_renderer_is_registered_from_the_main_thread(self):
        self.assertIn("def set_renderer(", self.source)
        window = open(os.path.join(HERE, "subflow_qt", "window.py"), encoding="utf-8").read()
        self.assertIn("worker.set_renderer(", window)

    def test_missing_renderer_falls_back_to_the_raw_text(self):
        sys.path.insert(0, HERE)
        from subflow_qt import worker
        worker.set_renderer(None)
        self.assertEqual(worker._text("hello"), "hello")
        worker.set_renderer(lambda value: "[" + str(value) + "]")
        self.assertEqual(worker._text("hello"), "[hello]")
        worker.set_renderer(lambda value: (_ for _ in ()).throw(RuntimeError("boom")))
        self.assertEqual(worker._text("hello"), "hello")
        worker.set_renderer(None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
