# -*- coding: utf-8 -*-
"""حجم قنوات المِل بيتبع إعداد الموديل نفسه، لكل موديل.

الباب: تشغيل large-v3 على set v1. الموديل كان بيوصل للترميز ومعاه مدخل بـ80
قناة، والـencoder بتاعه عايز 128، فطلع ValueError: Invalid input features
shape: expected (1, 128, 3000), but got (1, 80, 3000). السبب إن الاستخراج اتبنى
بالحجم الافتراضي 80 - وده صح للـsmall (اللي مش بيبعت preprocessor_config.json
خالص) وغير صح لأي موديل بيعلن 128.

الاختبار بيسأل السؤال اللي العيب فيه: الحجم اللي الاستخراج اتبنى بيه هو الحجم
اللي الموديل بيقوله؟ مش «هل الشغل نجح» - الشغل على موديل GPU مش بيتشغل في
الشارد، فالاختبار بيثبت القيمة اللي وصلت للاستخراج.
"""
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASR_EVAL = os.path.join(HERE, "tests", "asr-eval")
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if ASR_EVAL not in sys.path:
    sys.path.insert(0, ASR_EVAL)

import run_main  # noqa: E402


def write_config(folder, payload):
    path = os.path.join(folder, "preprocessor_config.json")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(payload if isinstance(payload, str) else json.dumps(payload))


class DeclaredFeatureSizeTest(unittest.TestCase):
    """القراءة من ملف الموديل، والحالات اللي الملف فيها مش صالح."""

    def test_a_model_that_declares_128_is_read_as_128(self):
        with tempfile.TemporaryDirectory() as folder:
            write_config(folder, {"feature_size": 128})
            self.assertEqual(128, run_main.declared_feature_size(folder))

    def test_a_model_that_declares_80_is_read_as_80(self):
        with tempfile.TemporaryDirectory() as folder:
            write_config(folder, {"feature_size": 80})
            self.assertEqual(80, run_main.declared_feature_size(folder))

    def test_a_model_with_no_config_falls_back_to_80(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(80, run_main.declared_feature_size(folder))

    def test_a_config_that_is_not_json_falls_back_to_80(self):
        with tempfile.TemporaryDirectory() as folder:
            write_config(folder, "{not json")
            self.assertEqual(80, run_main.declared_feature_size(folder))

    def test_a_config_without_a_feature_size_falls_back_to_80(self):
        with tempfile.TemporaryDirectory() as folder:
            write_config(folder, {"chunk_length": 30})
            self.assertEqual(80, run_main.declared_feature_size(folder))

    def test_a_feature_size_that_is_not_a_number_falls_back_to_80(self):
        with tempfile.TemporaryDirectory() as folder:
            write_config(folder, {"feature_size": "wide"})
            self.assertEqual(80, run_main.declared_feature_size(folder))


class TheExtractorFollowsTheModelTest(unittest.TestCase):
    """الاستخراج بيتبني بالحجم اللي الموديل بيقوله، مش بقيمة ثابتة."""

    def setUp(self):
        self.built = []
        self.models = []

        class FakeExtractor(object):
            def __init__(self, **kwargs):
                self.feature_size = kwargs.get("feature_size", 80)
                self.kwargs = kwargs

        class FakeModel(object):
            def __init__(self, model_dir, device=None, compute_type=None):
                # faster-whisper بيبني استخراجه من الملف؛ الموديل البديل هنا
                # بيبني واحد بالحجم الافتراضي، وده بالظبط الحالة اللي العيب فيها.
                self.model_dir = model_dir
                self.feature_extractor = FakeExtractor()
                self.device = device
                self.compute_type = compute_type

        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = FakeModel
        feature = types.ModuleType("faster_whisper.feature_extractor")
        feature.FeatureExtractor = FakeExtractor
        fake.feature_extractor = feature
        self.saved = {name: sys.modules.get(name) for name in
                      ("faster_whisper", "faster_whisper.feature_extractor")}
        sys.modules["faster_whisper"] = fake
        sys.modules["faster_whisper.feature_extractor"] = feature
        self.built = self.built

    def tearDown(self):
        for name, module in self.saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def test_a_model_declaring_128_gets_an_extractor_of_128(self):
        with tempfile.TemporaryDirectory() as folder:
            write_config(folder, {"feature_size": 128})
            model = run_main.load_model(folder)
            self.assertEqual(128, model.feature_extractor.feature_size,
                             "the extractor was built with %s, and the model declares 128"
                             % model.feature_extractor.feature_size)

    def test_a_model_declaring_nothing_keeps_the_default_80(self):
        with tempfile.TemporaryDirectory() as folder:
            model = run_main.load_model(folder)
            self.assertEqual(80, model.feature_extractor.feature_size)

    def test_the_declared_size_is_passed_rather_than_the_name_of_a_model(self):
        # المطلوب إن القاعدة تقرا من الموديل، مش من قايمة أسماء: موديل جديد
        # بيكتب 96 في ملفه لازم ياخد 96 من غير ما حد يعدّل كود.
        with tempfile.TemporaryDirectory() as folder:
            write_config(folder, {"feature_size": 96})
            model = run_main.load_model(folder)
            self.assertEqual(96, model.feature_extractor.feature_size)


if __name__ == "__main__":
    unittest.main()
