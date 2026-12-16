# -*- coding: utf-8 -*-
"""الفحص المسبق (الموديل والمساحة) وقوالب شكل الترجمة."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from qtpump import pump

from PySide6 import QtWidgets

import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine, wait_until


class PrecheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, behavior=None, settings=None):
        engine = FakeEngine(behavior or {})
        window = MainWindow(engine, engine.load_settings() if settings is None else settings)
        window.show()
        pump(self.app)
        return engine, window

    def video(self):
        path = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(path, "wb") as handle:
            handle.write(b"\0")
        return path

    # ---- الفحص المسبق ----
    def test_model_note_says_the_first_run_downloads_it(self):
        engine, window = self.make()
        self.assertIn("First run downloads the model", window.transcribe.pre_label.text())
        self.assertIn("464", window.transcribe.pre_label.text())

    def test_no_model_note_when_the_model_is_on_the_pc(self):
        engine, window = self.make(behavior={"cached": True})
        self.assertIn("already on this PC", window.transcribe.pre_label.text())

    def test_space_line_appears_once_a_file_is_in_the_queue(self):
        engine, window = self.make()
        page = window.transcribe
        self.assertNotIn("Space:", page.pre_label.text())
        page.add_paths([self.video()])
        self.assertIn("Space:", page.pre_label.text())
        self.assertNotIn("less free space", page.pre_label.text())

    def test_low_space_is_said_before_starting(self):
        engine, window = self.make(behavior={"cached": True, "free_gb": 0.5})
        page = window.transcribe
        page.add_paths([self.video()])
        self.assertIn("less free space", page.pre_label.text())

    def test_starting_without_enough_space_asks_and_obeys_no(self):
        engine, window = self.make(behavior={"cached": True, "free_gb": 0.5})
        page = window.transcribe
        page.add_paths([self.video()])
        asked = []
        real = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: asked.append(args) or QtWidgets.QMessageBox.No)
        try:
            page.start()
        finally:
            QtWidgets.QMessageBox.question = real
        self.assertEqual(len(asked), 1)
        self.assertFalse(page.is_busy())
        self.assertIn("Cancelled", page.status.text())
        self.assertEqual(getattr(engine, "calls", []), [])

    def test_starting_without_enough_space_can_continue(self):
        engine, window = self.make(behavior={"cached": True, "free_gb": 0.5})
        page = window.transcribe
        page.add_paths([self.video()])
        real = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: QtWidgets.QMessageBox.Yes)
        try:
            page.start()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        finally:
            QtWidgets.QMessageBox.question = real
        self.assertEqual(len(engine.calls), 1)

    # ---- القوالب ----
    def test_saving_a_preset_keeps_the_style_in_settings(self):
        engine, window = self.make()
        page = window.burn
        page.size_box.setValue(34)
        page.outline_box.setValue(4)
        real = QtWidgets.QInputDialog.getText
        QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: ("Big yellow", True))
        try:
            page.save_preset()
        finally:
            QtWidgets.QInputDialog.getText = real
        saved = page.settings["presets"]["Big yellow"]
        self.assertEqual(saved["font_size"], 34)
        self.assertEqual(saved["outline"], 4)
        self.assertEqual(page.preset_box.currentData(), "Big yellow")
        self.assertIn("saved", page.status.text().lower())

    def test_applying_a_preset_sets_the_widgets(self):
        engine, window = self.make(settings={"presets": {
            "Small": {"font_size": 14, "font_color": "Yellow", "position": "Top",
                      "outline": 1, "font_name": ""}}})
        page = window.burn
        page.preset_box.setCurrentIndex(page.preset_box.findData("Small"))
        pump(self.app)
        self.assertEqual(page.size_box.value(), 14)
        self.assertEqual(page.outline_box.value(), 1)
        self.assertEqual(page.color_box.currentData(), "Yellow")
        self.assertEqual(page.pos_box.currentData(), "Top")
        self.assertEqual(page.settings["font_size"], 14)

    def test_deleting_a_preset_removes_it(self):
        engine, window = self.make(settings={"presets": {
            "Old": {"font_size": 20, "font_color": "White", "position": "Bottom",
                    "outline": 2, "font_name": ""}}})
        page = window.burn
        page.preset_box.setCurrentIndex(page.preset_box.findData("Old"))
        self.assertTrue(page.preset_delete_btn.isEnabled())
        page.delete_preset()
        self.assertNotIn("Old", page.settings["presets"])
        self.assertEqual(page.preset_box.currentData(), "")
        self.assertFalse(page.preset_delete_btn.isEnabled())


if __name__ == "__main__":
    unittest.main()
