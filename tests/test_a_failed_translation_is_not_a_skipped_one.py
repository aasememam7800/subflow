# -*- coding: utf-8 -*-
"""ترجمة وقعت وترجمة اتخطّت مش نفس الحالة ولا نفس الكلمة.

العيب: الاتنين بينتهوا في filestate كـ«من غير ترجمة» بنفس السبب (NOTE_TRANSLATE)،
فالصف والتقرير ما بيفرّقوش بين عيب في التشغيل ونقص في التجهيز - والحرق بيكمل
على نص المصدر من غير ما حد يقول إن اللي اتحرق هو المصدر.

المطلوب: سبب مختلف لكل واحدة (failed / skipped)، والحرق بيقول إيه النص اللي
اتحرق، والحالة تفضل من غير ترجمة في الحالتين لأن دي الحقيقة.
"""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import engine  # noqa: E402
import filestate  # noqa: E402
import video_clean as vc  # noqa: E402

SRT = """1
00:00:00,000 --> 00:00:02,000
hello there

2
00:00:02,000 --> 00:00:04,000
second line
"""


class _Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "clip.mp4"
        self.video.write_bytes(b"video")
        self.srt = self.root / "clip.srt"
        self.srt.write_text(SRT, encoding="utf-8")
        self.logs = []
        self.settings = dict(auto_flow=True, auto_translate_to="ar", auto_burn=True,
                             language="en", translate_engine="argos", position="Bottom")
        patcher = mock.patch.multiple(
            vc, log=lambda text: self.logs.append(str(text)),
            MODELS_DIR=str(self.root / "models"))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.multiple(
            engine, log_exception=lambda text, *a, **k: self.logs.append(str(text)))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.multiple(
            engine._translate, run_problem=lambda *a, **k: "")
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.multiple(
            engine, has_video_stream=lambda path: True,
            burn=mock.Mock(return_value=str(self.root / "burned.mp4")),
            detected_language=lambda: "en")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_auto(self, translate):
        job = {"cancel": threading.Event(), "proc": None}
        with mock.patch.object(engine, "translate_file", translate):
            return engine.auto_after(str(self.video), str(self.srt), self.settings,
                                     lambda text: None, job)


class AFailedTranslationIsNotASkippedOne(_Base):
    def test_a_translation_that_broke_says_failed(self):
        def broke(*args, **kwargs):
            raise RuntimeError("the engine died half way")
        out = self.run_auto(broke)
        self.assertEqual(out["translation"], "failed",
                         "a translation that broke was reported as %r" % (out["translation"],))
        self.assertEqual(out["state"], filestate.DONE_WITHOUT_TRANSLATION)

    def test_a_translation_that_was_never_attempted_says_skipped(self):
        engine.detected_language = lambda: ""
        self.settings["language"] = "auto"
        out = self.run_auto(mock.Mock(side_effect=AssertionError("translation was attempted")))
        self.assertEqual(out["translation"], "skipped",
                         "a translation that never ran was reported as %r"
                         % (out["translation"],))

    def test_the_two_are_distinguishable(self):
        def broke(*args, **kwargs):
            raise RuntimeError("the engine died half way")
        failed = self.run_auto(broke)
        engine.detected_language = lambda: ""
        self.settings["language"] = "auto"
        skipped = self.run_auto(mock.Mock(side_effect=AssertionError("translation was attempted")))
        self.assertNotEqual(failed["translation"], skipped["translation"],
                            "a broken translation and a skipped one read the same")

    def test_the_burn_says_which_text_it_burned(self):
        def broke(*args, **kwargs):
            raise RuntimeError("the engine died half way")
        out = self.run_auto(broke)
        self.assertEqual(out.get("burn_text"), "source",
                         "the burn did not say which text it burned")
        self.assertTrue(any("source text" in line for line in self.logs),
                        "the log does not say the source text was burned: %r" % (self.logs,))


class TheTwoReasonsReadDifferently(unittest.TestCase):
    """اللي بيشوفه الشخص: الكلمتين لازم يختلفوا ويقولوا إن اللي اتحرق هو المصدر."""

    def test_the_two_strings_are_not_the_same_sentence(self):
        from subflow_qt import strings
        failed = strings.tr("translation_failed")
        skipped = strings.tr("translation_skipped")
        self.assertTrue(failed and skipped, "one of the two reasons has no string")
        self.assertNotEqual(failed, skipped,
                            "a broken translation and a skipped one read the same")

    def test_both_say_what_the_video_carries(self):
        from subflow_qt import strings
        for key in ("translation_failed", "translation_skipped"):
            ar, en = dict(strings._TABLE)[key]
            self.assertIn("الأصلي", ar, "%s does not say the video carries the source" % key)
            self.assertIn("original", en, "%s does not say the video carries the source" % key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
