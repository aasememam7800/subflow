# -*- coding: utf-8 -*-
"""القاموس وذاكرة الترجمة: الاستيراد والتصدير من الإعدادات فعلًا."""
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from PySide6 import QtWidgets

import i18n
import memory_io
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine


class GlossaryIoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, settings=None):
        engine = FakeEngine({})
        window = MainWindow(engine, engine.load_settings() if settings is None else settings)
        window.show()
        window.show_page(window.prefs)
        self.app.processEvents()
        return engine, window.prefs

    def test_importing_a_glossary_file_reaches_the_box_and_the_settings(self):
        engine, page = self.make()
        folder = tempfile.mkdtemp()
        source = os.path.join(folder, "terms.csv")
        memory_io.write_glossary(source, [("SubFlow", "سب فلو"), ("cue", "سطر")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.glossary_import_btn.click()
        self.app.processEvents()
        self.assertIn("SubFlow=سب فلو", page.glossary_edit.toPlainText())
        self.assertIn("cue=سطر", page.settings.get("glossary_text"))
        self.assertIn("2", page.glossary_hint.text())
        self.assertEqual(engine.saved[-1].get("glossary_text"),
                         page.settings.get("glossary_text"))

    def test_exporting_writes_what_is_in_the_box(self):
        engine, page = self.make()
        page.glossary_edit.setPlainText("SubFlow=سب فلو\ncue=سطر\n")
        page._save_glossary()
        target = os.path.join(tempfile.mkdtemp(), "out.csv")
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=(target, "")):
            page.glossary_export_btn.click()
        self.app.processEvents()
        self.assertEqual(memory_io.read_glossary(target),
                         [("SubFlow", "سب فلو"), ("cue", "سطر")])
        self.assertIn("2", page.glossary_hint.text())

    def test_a_bad_file_says_so_and_changes_nothing(self):
        engine, page = self.make()
        before = page.glossary_edit.toPlainText()
        broken = os.path.join(tempfile.mkdtemp(), "broken.tmx")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("<tmx><body>")
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(broken, "")):
            page.glossary_import_btn.click()
        self.app.processEvents()
        self.assertEqual(page.glossary_edit.toPlainText(), before)
        self.assertIn("Failed", page.glossary_hint.text())

    def test_cancelling_the_dialog_does_nothing(self):
        engine, page = self.make()
        before = page.glossary_edit.toPlainText()
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=("", "")):
            page.glossary_import_btn.click()
        self.app.processEvents()
        self.assertEqual(page.glossary_edit.toPlainText(), before)
        self.assertFalse(getattr(engine, "memory_calls", []))

    def test_importing_a_memory_file_reports_the_new_total(self):
        engine, page = self.make()
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.app.processEvents()
        self.assertIn("1", page.tm_label.text())
        self.assertEqual(engine.memory_calls[-1][0], "import_tm")

    def test_exporting_the_memory_writes_a_file(self):
        engine, page = self.make()
        target = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=(target, "")):
            page.tm_export_btn.click()
        self.app.processEvents()
        self.assertTrue(os.path.isfile(target))
        self.assertEqual(engine.memory_calls[-1][0], "export_tm")

    def test_the_buttons_are_labelled_in_the_ui_language(self):
        engine, page = self.make()
        page.retranslate()
        self.assertEqual(page.glossary_import_btn.text(), "Import glossary")
        self.assertEqual(page.glossary_export_btn.text(), "Export glossary")
        self.assertEqual(page.tm_import_btn.text(), "Import memory")
        self.assertEqual(page.tm_export_btn.text(), "Export memory")


if __name__ == "__main__":
    unittest.main()
