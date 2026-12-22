# -*- coding: utf-8 -*-
"""The engine chosen for a run is the one that translates it, or the run stops.

The other half of the defect: `window.start_batch` now carries the card's
engine into the run's settings, and this file is about what the engine layer
does with it. `engine.auto_after` used to read the value and pass it on with
no check, so an engine that could not run fell through to a skipped
translation or to whatever the fallback chain picked. Now it stops, and the
message names the engine that was chosen and the one that would have run.

Every engine here is a substitute. `translate_file` is a fake that records the
engine name and writes a two-line srt, and the model directory is empty, so no
translation runs and nothing leaves the machine.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine
import translate


def write_srt(path, lines):
    with open(path, "w", encoding="utf-8") as handle:
        for position, text in enumerate(lines):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, text))
    return path


class AutoEngineChoiceTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.out = tempfile.mkdtemp()
        # مجلد موديلات فاضي: مفيش موديل Argos ولا نموذج Hy-MT3 على الجهاز
        self.models = tempfile.mkdtemp()
        self.old_out = engine._vc.OUT_DIR
        self.old_models = engine._vc.MODELS_DIR
        engine._vc.OUT_DIR = self.out
        engine._vc.MODELS_DIR = self.models
        self.addCleanup(self._restore_folders)
        # اللغة المكتشفة عالم في video_clean: اختبار تفريغ قبله بيسيبها بلغة
        # تانية، ولو طلعت نفس لغة الهدف الكود بيعتبر الترجمة مش محتاجة.
        self.old_detected = engine.detected_language
        engine.detected_language = lambda: ""
        self.addCleanup(setattr, engine, "detected_language", self.old_detected)
        self.old_has_video = engine.has_video_stream
        engine.has_video_stream = lambda path: False
        self.addCleanup(setattr, engine, "has_video_stream", self.old_has_video)
        # مفاتيح محفوظة من اختبار تاني في نفس العملية كانت هتخلّي محرك
        # بمفتاح «جاهز» من غير ما الاختبار ده يحط مفتاح.
        self.old_keys = dict(translate.API_KEYS)
        self.old_states = dict(translate.KEY_STATE)
        translate.API_KEYS.clear()
        translate.KEY_STATE.clear()
        self.addCleanup(self._restore_keys)
        self.source = write_srt(os.path.join(self.folder, "movie.srt"),
                                ["Hello there", "World now"])
        self.calls = []
        self.old_translate = engine.translate_file
        engine.translate_file = self.fake_translate
        self.addCleanup(setattr, engine, "translate_file", self.old_translate)

    def _restore_folders(self):
        engine._vc.OUT_DIR = self.old_out
        engine._vc.MODELS_DIR = self.old_models
        for folder in (self.folder, self.out, self.models):
            shutil.rmtree(folder, ignore_errors=True)

    def _restore_keys(self):
        translate.API_KEYS.clear()
        translate.API_KEYS.update(self.old_keys)
        translate.KEY_STATE.clear()
        translate.KEY_STATE.update(self.old_states)

    def fake_translate(self, path, src, dst, name, progress, cancel, **options):
        self.calls.append((src, dst, name))
        target = os.path.join(self.out, os.path.splitext(os.path.basename(path))[0]
                              + "_" + str(dst) + ".srt")
        write_srt(target, ["one", "two"])
        return target, 2, 0

    def settings(self, **extra):
        values = {"auto_flow": True, "auto_translate_to": "en", "auto_burn": False,
                  "language": "ar", "translate_engine": "auto"}
        values.update(extra)
        return values

    def run_auto_after(self, settings):
        return engine.auto_after(os.path.join(self.folder, "movie.mp4"), self.source,
                                 settings, lambda text: None)

    # ---------- الاختيار بيوصل ----------
    def test_the_run_translates_with_the_engine_in_its_settings(self):
        """المحرك اللي في إعدادات التشغيل هو اللي بيوصل لـtranslate_file."""
        result = self.run_auto_after(self.settings(translate_engine="google",
                                                   online_engines=True))
        self.assertEqual(self.calls, [("ar", "en", "google")])
        self.assertEqual(result["engine"], "google")
        self.assertTrue(result["translated"])

    # ---------- اختيار مش قادر يشتغل: وقوف ----------
    def test_an_engine_that_is_not_in_this_build_stops_the_run(self):
        with self.assertRaises(engine.EngineNotAvailable) as caught:
            self.run_auto_after(self.settings(translate_engine="bing"))
        message = str(caught.exception)
        self.assertIn("bing", message)          # اللي اتختار
        self.assertNotIn("Auto", message)       # ومفيش بديل بيتقال من غير دليل
        self.assertEqual(self.calls, [], "a substituted engine was used")

    def test_a_missing_argos_model_stops_the_run(self):
        with self.assertRaises(engine.EngineNotAvailable) as caught:
            self.run_auto_after(self.settings(translate_engine="argos"))
        message = str(caught.exception)
        self.assertIn("Argos", message)
        self.assertNotIn("Auto", message)
        self.assertEqual(self.calls, [])

    def test_a_missing_key_stops_the_run(self):
        with self.assertRaises(engine.EngineNotAvailable) as caught:
            self.run_auto_after(self.settings(translate_engine="deepl",
                                              online_engines=True))
        message = str(caught.exception)
        self.assertIn("DeepL", message)
        self.assertNotIn("Auto", message)
        self.assertEqual(self.calls, [])

    def test_an_online_engine_that_is_off_stops_the_run(self):
        with self.assertRaises(engine.EngineNotAvailable) as caught:
            self.run_auto_after(self.settings(translate_engine="google"))
        message = str(caught.exception)
        self.assertIn("Google", message)
        self.assertNotIn("Auto", message)
        self.assertEqual(self.calls, [])

    def test_the_stop_does_not_claim_a_fallback_that_would_not_have_run(self):
        """الرسالة بتسمي بديل بس لو فيه بديل كان هيتشغّل فعلًا."""
        with self.assertRaises(engine.EngineNotAvailable) as caught:
            self.run_auto_after(self.settings(translate_engine="bing"))
        message = str(caught.exception)
        self.assertIn("bing", message)
        self.assertNotIn("Auto", message)

    def test_the_stop_names_the_fallback_the_run_would_have_used(self):
        with self.assertRaises(engine.EngineNotAvailable) as caught:
            self.run_auto_after(self.settings(translate_engine="bing",
                                              translate_engine_fallback="google"))
        message = str(caught.exception)
        self.assertIn("bing", message)
        self.assertIn("Google", message)

    def test_the_stop_does_not_name_the_chain_as_the_engine_that_would_run(self):
        """البديل «auto» سلسلة مش محرك: اسمه مش اسم اللي كان هيشتغل فعلًا."""
        with self.assertRaises(engine.EngineNotAvailable) as caught:
            self.run_auto_after(self.settings(translate_engine="bing",
                                              translate_engine_fallback="auto"))
        message = str(caught.exception)
        self.assertIn("bing", message)
        self.assertNotIn("Auto", message,
                         "the chain was named as the engine that would have run")

    def test_the_stop_does_not_translate_with_the_default_engine(self):
        """الوقوف مش تخطّي: الملف ما بيكملش «تم من غير ترجمة» بمحرك تاني."""
        with self.assertRaises(engine.EngineNotAvailable):
            self.run_auto_after(self.settings(translate_engine="bing"))
        self.assertEqual(self.calls, [])
        self.assertEqual([name for name in os.listdir(self.out) if name.endswith(".srt")],
                         [], "a translation file was written after the stop")


if __name__ == "__main__":
    unittest.main()
