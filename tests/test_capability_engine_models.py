# -*- coding: utf-8 -*-
"""عائلة models: الموديل والجهاز اللي اتختاروا هو اللي بيشتغل، أو البرنامج بيقول ليه لأ.

الفحص بيمشي على كل عضو (7 أعضاء). الموديل نفسه مش بينزل هنا: مدخل التنزيل
بيتقاس عند الحد الفاصل (بيوصل لأي مجلد وبأي زوج)، والقرارات اللي الشاشة
بتبني عليها - الموديل موجود ولا لأ، والملاحظة اللي بتتقال - بتتقاس بحالة
مضبوطة من بره، والجهاز اللي مش موجود بيرجّع «لأ» مش استثناء.
"""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import exports as exports_module  # noqa: E402
import translate as translate_layer  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.models"]


class ModelsFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.models = os.path.join(self.home, "models")
        os.makedirs(self.models, exist_ok=True)
        self._real = (video_clean.MODELS_DIR,)
        video_clean.MODELS_DIR = self.models
        self.addCleanup(self._restore)

    def _restore(self):
        (video_clean.MODELS_DIR,) = self._real

    # ---- الأعضاء ----

    def cuda_available(self):
        self.assertIn(engine.cuda_available(), (True, False))
        # كارت مش موجود أو التعريف بيرمي: «مفيش كارت»، مش شاشة بتقع
        with mock.patch.object(video_clean, "cuda_available",
                               side_effect=RuntimeError("no driver")):
            self.assertFalse(engine.cuda_available())

    def demucs_available(self):
        self.assertIn(engine.demucs_available(), (True, False))
        with mock.patch.object(video_clean, "demucs_available",
                               side_effect=RuntimeError("half installed")):
            self.assertFalse(engine.demucs_available())

    def install_model(self):
        seen = {}

        def fake_install(models_dir, pair, progress=None, cancel=None):
            seen["dir"] = models_dir
            seen["pair"] = pair
            if progress:
                progress(1, 1)

        with mock.patch.object(translate_layer, "install", fake_install):
            engine.install_model("ar_en", lambda *a: None, None)
        self.assertEqual(seen["dir"], self.models, "the model went to a different folder")
        self.assertEqual(seen["pair"], "ar_en")

    def model_cached(self):
        with mock.patch.object(video_clean, "model_cached", lambda quality: True):
            self.assertTrue(engine.model_cached("small"))
        with mock.patch.object(video_clean, "model_cached", lambda quality: False):
            self.assertFalse(engine.model_cached("small"))
        with mock.patch.object(video_clean, "model_cached",
                               side_effect=RuntimeError("cache unreadable")):
            self.assertFalse(engine.model_cached("small"))

    def model_sizes(self):
        sizes = engine.model_sizes()
        self.assertTrue(sizes)
        for quality in ("small", "medium", "large"):
            self.assertIn(quality, sizes)
            self.assertGreater(sizes[quality], 0)
        self.assertGreater(sizes["large"], sizes["small"])
        # نسخة، مش المرجع: الشاشة ما تقدرش تغيّر أرقام المحرك
        sizes["small"] = 0
        self.assertGreater(engine.model_sizes()["small"], 0)

    def quality_note(self):
        with mock.patch.object(video_clean, "model_cached", lambda quality: False):
            note = engine.quality_note("small")
            self.assertTrue(note.strip(), "a model that is not downloaded says nothing")
            self.assertIn(str(engine.model_sizes()["small"]), note)
            self.assertTrue(engine.quality_note("large").strip())
        with mock.patch.object(video_clean, "model_cached", lambda quality: True):
            self.assertEqual(engine.quality_note("small"), "",
                             "a downloaded model still warns about downloading")

    def pdf_available(self):
        self.assertEqual(engine.pdf_available(), bool(exports_module.pdf_available()))
        with mock.patch.object(exports_module, "pdf_available",
                               side_effect=ImportError("no fpdf")):
            self.assertFalse(engine.pdf_available())

    # ---- الفحص ----

    def test_engine_cuda_available(self):
        check_member('family.models', 'engine:cuda_available', self.cuda_available)

    def test_engine_demucs_available(self):
        check_member('family.models', 'engine:demucs_available', self.demucs_available)

    def test_engine_install_model(self):
        check_member('family.models', 'engine:install_model', self.install_model)

    def test_engine_model_cached(self):
        check_member('family.models', 'engine:model_cached', self.model_cached)

    def test_engine_model_sizes(self):
        check_member('family.models', 'engine:model_sizes', self.model_sizes)

    def test_engine_quality_note(self):
        check_member('family.models', 'engine:quality_note', self.quality_note)

    def test_engine_pdf_available(self):
        check_member('family.models', 'engine:pdf_available', self.pdf_available)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        self.assertEqual(sorted(['engine:cuda_available', 'engine:demucs_available', 'engine:install_model', 'engine:model_cached', 'engine:model_sizes', 'engine:pdf_available', 'engine:quality_note']), sorted(members('family.models')))

if __name__ == "__main__":
    unittest.main()
