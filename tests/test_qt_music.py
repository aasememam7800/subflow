# -*- coding: utf-8 -*-
"""اختبارات صفحة فصل الموسيقى: الحالة، التجهيز، الإلغاء، والخيار اللي بيستخدمها."""
import os
import sys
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
from test_qt import FakeEngine


class MusicTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, behavior=None):
        engine = FakeEngine(behavior or {})
        window = MainWindow(engine, engine.load_settings())
        window.show()
        window.show_page(window.music)
        pump(self.app)
        return engine, window.music

    def test_missing_pack_offers_install_and_locks_the_option(self):
        engine, page = self.make({"pack_state": "missing"})
        self.assertIn("Install", page.action_btn.text())
        self.assertFalse(page.demucs_cb.isEnabled())
        self.assertTrue(page.note.text())

    def test_ready_pack_enables_the_option(self):
        engine, page = self.make({"pack_state": "ready"})
        self.assertIn("ready", page.state_label.text().lower())
        self.assertTrue(page.demucs_cb.isEnabled())
        self.assertFalse(page.note.text())

    def test_model_missing_finishes_the_setup_instead_of_reinstalling(self):
        engine, page = self.make({"pack_state": "model-missing"})
        page.toggle()
        self.assertEqual(engine.pack_starts, [True])

    def test_install_starts_the_pack_and_shows_progress(self):
        engine, page = self.make({"pack_state": "missing"})
        page.toggle()
        self.assertEqual(engine.pack_starts, [False])
        self.assertIn("Cancel", page.action_btn.text())
        self.assertIn("pack installing", page.state_label.text())
        self.assertTrue(page._timer.isActive())

    def test_cancel_while_busy_stops_the_pack(self):
        engine, page = self.make({"pack_state": "missing", "pack_busy": True})
        page.refresh()
        self.assertIn("Cancel", page.action_btn.text())
        page.toggle()
        self.assertEqual(engine.pack_stops, 1)

    def test_start_failure_is_reported(self):
        engine, page = self.make({"pack_state": "missing", "pack_start": "fail"})
        page.toggle()
        self.assertIn("Install the pack first", page.status.text())

    def test_the_option_is_saved_and_unchecked_when_the_pack_goes_away(self):
        engine, page = self.make({"pack_state": "ready"})
        page.demucs_cb.setChecked(True)
        self.assertTrue(engine.saved[-1]["demucs"])
        engine.behavior["pack_state"] = "missing"
        page.refresh()
        self.assertFalse(page.demucs_cb.isChecked())
        self.assertFalse(page.demucs_cb.isEnabled())


if __name__ == "__main__":
    unittest.main()
