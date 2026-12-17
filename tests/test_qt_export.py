# -*- coding: utf-8 -*-
"""اختبارات صفحة التصدير (WebVTT / ASS / Word / PDF) بمحرك مزيّف."""
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from PySide6 import QtWidgets

import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine, wait_until


def make_srt(rows=("hello", "world")):
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "clip.srt")
    with open(path, "w", encoding="utf-8") as handle:
        for index, text in enumerate(rows, 1):
            handle.write("%d\n00:00:0%d,000 --> 00:00:0%d,500\n%s\n\n" % (index, index, index, text))
    return path


class ExportPageTest(unittest.TestCase):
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
        self.app.processEvents()
        return window, engine, window.export_page

    def idle(self, page):
        return lambda: not page.is_busy()

    def test_six_formats_and_nothing_enabled_without_a_file(self):
        window, _engine, page = self.make()
        self.assertEqual(sorted(page.buttons), ["ass", "docx", "pdf", "ssa", "txt", "vtt"])
        for button in page.buttons.values():
            self.assertFalse(button.isEnabled())

    def test_picking_a_file_enables_the_buttons(self):
        window, _engine, page = self.make()
        page.picker.set_path(make_srt())
        self.app.processEvents()
        for button in page.buttons.values():
            self.assertTrue(button.isEnabled())

    def test_each_format_calls_the_engine_and_shows_the_file(self):
        for kind in ("vtt", "ass", "ssa", "txt", "docx", "pdf"):
            window, engine, page = self.make()
            page.picker.set_path(make_srt())
            page.export(kind)
            self.assertTrue(page.is_busy())
            self.assertTrue(wait_until(self.app, self.idle(page)))
            self.assertEqual(engine.export_calls, [(page.picker.path(), kind)])
            self.assertIn("out." + kind, page.result_text.text())
            self.assertFalse(page.result_card.isHidden())

    def test_failure_is_shown_and_the_page_recovers(self):
        window, _engine, page = self.make({"clip.srt": "fail"})
        page.picker.set_path(make_srt())
        page.export("docx")
        self.assertTrue(wait_until(self.app, self.idle(page)))
        self.assertIn("no room on the disk", page.result_text.text())
        for button in page.buttons.values():
            self.assertTrue(button.isEnabled())

    def test_pdf_button_is_disabled_when_the_library_is_missing(self):
        window, _engine, page = self.make({"pdf": False})
        page.picker.set_path(make_srt())
        self.app.processEvents()
        self.assertFalse(page.buttons["pdf"].isEnabled())
        self.assertTrue(page.buttons["vtt"].isEnabled())
        self.assertTrue(page.note.text())

    def test_one_job_at_a_time_locks_the_other_pages(self):
        window, _engine, page = self.make({"clip.srt": "slow"})
        page.picker.set_path(make_srt())
        page.export("vtt")
        self.assertTrue(page.is_busy())
        self.assertTrue(window.transcribe.locked)
        self.assertTrue(window.burn.locked)
        page.cancel()
        self.assertTrue(wait_until(self.app, self.idle(page), 6000))

    def test_export_button_does_nothing_without_a_file(self):
        window, engine, page = self.make()
        page.export("vtt")
        self.assertFalse(page.is_busy())
        self.assertEqual(getattr(engine, "export_calls", []), [])
        self.assertIn("Choose", page.status.text())


if __name__ == "__main__":
    unittest.main()
