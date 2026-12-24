# -*- coding: utf-8 -*-
"""الموديل المحلي الناقص بيتقال قبل الدوس، مش بعد الفشل.

العيب: البطاقة كانت بتسأل `engine_blocker`، والدالة دي كانت بترجّع "" للمحركات
المحلية على طول، فبطاقة «قبل البدء» ما كانتش بتقول إن حزمة ar→en مش موجودة.
المستخدم يعرف بعد ما يدوس ترجمة، برسالة «The model is not installed: ar_en».
نفس الشكل اللي اتكرر: البرنامج عارف، وبيقول متأخر.

التقسيم اتقاس على الجهاز ده (100 ثانية كلام حقيقي، ar→en):
  - مفيش موديل: argos وauto فشلوا في 0.0 ثانية، مفيش ملف ناتج.
  - بعد تنزيل حزمة Argos (78 ميجا معلنة، 81,869,670 بايت مثبتة بالبصمة):
    24 سطر دخلوا، 24 خرجوا، التوقيتات زي ما هي، 0.7 ثانية.
"""
import os
import shutil
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import translate  # noqa: E402
import video_clean  # noqa: E402


def make_model(models_dir, pair="ar_en"):
    """حزمة مثبّتة: الملفين اللي is_installed بيسأل عنهم، وبس."""
    base = os.path.join(models_dir, "translate-" + pair)
    os.makedirs(os.path.join(base, "model"), exist_ok=True)
    open(os.path.join(base, "model", "model.bin"), "wb").close()
    open(os.path.join(base, "sentencepiece.model"), "wb").close()
    return base


class TheMissingModelIsNamedBeforeThePress(unittest.TestCase):
    def setUp(self):
        self.models = tempfile.mkdtemp(prefix="models-")
        self.addCleanup(shutil.rmtree, self.models, True)
        self.old = video_clean.MODELS_DIR
        video_clean.MODELS_DIR = self.models
        self.addCleanup(self._restore)
        translate.clear_cache()

    def _restore(self):
        video_clean.MODELS_DIR = self.old

    def test_the_blocker_names_a_missing_local_model(self):
        self.assertEqual(engine.engine_blocker("argos", {}, "ar", "en"), "models_missing")
        self.assertEqual(engine.engine_blocker("auto", {}, "ar", "en"), "models_missing")

    def test_no_blocker_once_the_model_is_installed(self):
        make_model(self.models)
        self.assertEqual(engine.engine_blocker("argos", {}, "ar", "en"), "")
        self.assertEqual(engine.engine_blocker("auto", {}, "ar", "en"), "")

    def test_the_card_text_names_the_pair_and_the_size(self):
        """نفس الكود اللي البطاقة بتكتب بيه، مش نسخة تانية منه في الاختبار."""
        try:
            from subflow_qt import preflight
        except Exception as error:      # بلا PySide6 الاختبار مش قادر يبني البطاقة
            self.skipTest("needs PySide6: %s" % error)
        fake = types.SimpleNamespace(
            batch=types.SimpleNamespace(engine=engine),
            src=types.SimpleNamespace(currentData=lambda: "ar"),
            dst=types.SimpleNamespace(currentData=lambda: "en"))
        text = preflight.PresetCard._models_text(fake)
        self.assertIn("ar\u2192en", text, "the pair is not named: %r" % (text,))
        self.assertIn("78 MB", text, "the size is not named: %r" % (text,))
        make_model(self.models)
        translate.clear_cache()
        self.assertEqual(preflight.PresetCard._models_text(fake), "")

    def test_the_reason_the_person_reads_names_the_pair(self):
        """الوصل، مش الدالة لوحدها: نص السبب اللي بيتعرض لازم يعدّي على التسمية.

        من غير الاختبار ده، مسح أي نداء لـ_models_text من _reason_text أو من
        مسار التشغيل بيسيب التستات خضرا، والبطاقة ترجع للجملة العامة.
        """
        try:
            from subflow_qt import preflight
        except Exception as error:
            self.skipTest("needs PySide6: %s" % error)
        fake = types.SimpleNamespace(
            batch=types.SimpleNamespace(
                engine=engine,
                settings={},
                run_engine=lambda: "argos"),
            src=types.SimpleNamespace(currentData=lambda: "ar"),
            dst=types.SimpleNamespace(currentData=lambda: "en"),
            _REASON_KEYS=preflight.PresetCard._REASON_KEYS,
            )
        fake._models_text = types.MethodType(preflight.PresetCard._models_text, fake)
        text = preflight.PresetCard._reason_text(fake, "note")
        self.assertIn("ar\u2192en", text,
                      "the reason the card shows does not name the pair: %r" % (text,))
        self.assertIn("78 MB", text,
                      "the reason the card shows does not name the size: %r" % (text,))
        make_model(self.models)
        translate.clear_cache()
        self.assertEqual(preflight.PresetCard._reason_text(fake, "note"), "")

    def test_the_online_engines_keep_their_own_reason(self):
        """الموديل المحلي ما بيغطيش على سبب الأونلاين: كل واحد بيقول سببه."""
        self.assertEqual(engine.engine_blocker("mymemory", {}, "ar", "en"), "online_off")
        self.assertEqual(engine.engine_blocker("deepl", {}, "ar", "en"), "online_off")


if __name__ == "__main__":
    unittest.main()
