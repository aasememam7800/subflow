# -*- coding: utf-8 -*-
"""نوع المحتوى واللهجة في صفحة الترجمة: الاختيار بيتحفظ، والملاحظة بتقول الحقيقة."""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

try:
    from PySide6 import QtWidgets
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False

from test_qt import FakeEngine


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TranslateLanguageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        from subflow_qt.pages_tools import TranslatePage
        self.engine = FakeEngine()
        self.settings = {}
        self.page = TranslatePage(self.engine, self.settings)

    def tearDown(self):
        # مفيش خيط شغّال بيفضل ورا الاختبار: QThread بتتقتل وهي شغالة بتعلّق الـCI
        try:
            self.page.cancel()
            self.page.wait_for_thread(5000)
        except Exception:
            pass
        self.page.deleteLater()

    def _target(self, code):
        self.page.to_box.setCurrentIndex(self.page.to_box.findData(code))

    def _dialect(self, code):
        self.page.dialect_box.setCurrentIndex(self.page.dialect_box.findData(code))

    def _content(self, code):
        self.page.content_box.setCurrentIndex(self.page.content_box.findData(code))

    def test_the_content_types_are_the_ones_the_layer_offers(self):
        codes = [self.page.content_box.itemData(i) for i in range(self.page.content_box.count())]
        self.assertEqual(codes, ["subtitle", "narration", "lecture"])

    def test_the_dialects_follow_the_target_language(self):
        self._target("ar")
        arabic = [self.page.dialect_box.itemData(i) for i in range(self.page.dialect_box.count())]
        self.assertIn("arz", arabic)
        self.assertIn("msa", arabic)
        self._target("fr")
        french = [self.page.dialect_box.itemData(i) for i in range(self.page.dialect_box.count())]
        self.assertEqual(french, ["neutral"])

    def test_choosing_a_content_type_and_a_dialect_is_saved(self):
        self._target("ar")
        self._content("narration")
        self._dialect("arz")
        self.assertEqual(self.settings["content_type"], "narration")
        self.assertEqual(self.settings["dialect"], "arz")
        self.assertTrue(self.engine.saved)
        self.assertEqual(self.engine.saved[-1]["dialect"], "arz")

    def test_an_engine_without_context_says_the_dialect_will_not_happen(self):
        self._target("ar")
        self._dialect("arz")
        self.page.engine_box.setCurrentIndex(self.page.engine_box.findData("argos"))
        self.assertTrue(self.page.shape_note.text().strip())

    def test_a_context_engine_shows_no_warning(self):
        self.engine.translate_engines = lambda settings=None: [
            ("Argos (offline)", "argos"), ("Hy-MT3", "hymt")]
        self.page.refresh_engines()
        self._target("ar")
        self._dialect("arz")
        self.page.engine_box.setCurrentIndex(self.page.engine_box.findData("hymt"))
        self.assertEqual(self.page.shape_note.text(), "")

    def test_the_shortening_is_off_by_default_and_saved_when_chosen(self):
        self.assertFalse(self.page.tighten_box.isChecked())
        self.page.tighten_box.setChecked(True)
        self.assertTrue(self.settings["tighten_lines"])
        self.assertTrue(self.engine.saved)
        self.assertTrue(self.engine.saved[-1]["tighten_lines"])

    def test_start_passes_the_shortening_choice_to_the_engine(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "a.srt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello there\n")
        self.page.picker.set_path(path)
        self.page.tighten_box.setChecked(True)
        self.page.start()
        for _ in range(400):
            self.app.processEvents()
            if getattr(self.engine, "translate_kwargs", []):
                break
            time.sleep(0.01)
        self.assertTrue(self.engine.translate_kwargs)
        self.assertTrue(self.engine.translate_kwargs[-1].get("tighten"))

    def test_standard_arabic_never_warns(self):
        self._target("ar")
        self._dialect("msa")
        self.page.engine_box.setCurrentIndex(self.page.engine_box.findData("argos"))
        self.assertEqual(self.page.shape_note.text(), "")
