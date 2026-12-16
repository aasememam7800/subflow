# -*- coding: utf-8 -*-
"""«افتح فولدر الناتج لما يخلص» وزر آخر فيديو اتحرق."""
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


class LastRunTest(unittest.TestCase):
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
        window.show_page(window.transcribe)
        pump(self.app)
        return engine, window.transcribe

    def video(self):
        path = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(path, "wb") as handle:
            handle.write(b"\0")
        return path

    def run_once(self, page, **toggles):
        page.add_paths([self.video()])
        for name, value in toggles.items():
            getattr(page, name).setChecked(value)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))

    # ---- الفتح التلقائي للفولدر ----
    def test_switch_is_saved_with_the_engine_key(self):
        engine, page = self.make()
        page.open_after_cb.setChecked(True)
        settings = page._collect()
        self.assertTrue(settings["open_output_after"])
        self.assertTrue(settings["open_output_after_user"])

    def test_switch_opens_the_folder_when_a_run_finishes(self):
        engine, page = self.make()
        page.open_after_cb.setChecked(True)
        self.run_once(page)
        self.assertIn(engine.output_dir(), engine.opened)

    def test_nothing_opens_when_the_switch_is_off(self):
        engine, page = self.make()
        page.open_after_cb.setChecked(False)
        self.run_once(page)
        self.assertNotIn(engine.output_dir(), engine.opened)

    # ---- آخر تشغيل ----
    def test_button_is_disabled_before_anything_is_burned(self):
        engine, page = self.make()
        self.assertFalse(page.last_run_btn.isEnabled())
        self.assertIn("burned video", page.last_run_btn.text())

    def test_burned_file_of_the_run_is_remembered(self):
        engine, page = self.make()
        page.auto_cb.setChecked(True)
        self.run_once(page)
        self.assertEqual(len(engine.last_run()), 1)
        self.assertTrue(engine.last_run()[0].endswith("video_subtitled.mp4"))
        self.assertTrue(page.last_run_btn.isEnabled())
        self.assertIn("burned video", page.last_run_btn.text())

    def test_several_burned_files_switch_the_button_to_the_folder(self):
        engine, page = self.make()
        engine.last_run_files = ["/out/a.mp4", "/out/b.mp4"]
        page._refresh_last_run()
        self.assertIn("folder", page.last_run_btn.text())
        page.open_last_run()
        self.assertIn(engine.output_dir(), engine.opened)

    def test_one_burned_file_opens_that_file(self):
        engine, page = self.make()
        engine.last_run_files = ["/out/one.mp4"]
        page._refresh_last_run()
        page.open_last_run()
        self.assertIn("/out/one.mp4", engine.opened)

    def test_a_new_run_clears_the_previous_list_first(self):
        engine, page = self.make()
        engine.last_run_files = ["/out/old.mp4"]
        page._refresh_last_run()
        self.run_once(page)          # مفيش حرق في التشغيل ده
        self.assertEqual(engine.last_run(), [])


if __name__ == "__main__":
    unittest.main()
