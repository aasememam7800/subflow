# -*- coding: utf-8 -*-
"""القاموس وذاكرة الترجمة: الاستيراد والتصدير من الإعدادات فعلًا."""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from PySide6 import QtWidgets

import i18n
import memory_io
from subflow_qt import pages, theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine


class GlossaryIoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make_window(self, settings=None):
        engine = FakeEngine({})
        window = MainWindow(engine, engine.load_settings() if settings is None else settings)
        window.show()
        window.show_page(window.prefs)
        self.app.processEvents()
        return engine, window

    def make(self, settings=None):
        engine, window = self.make_window(settings)
        return engine, window.prefs

    def wait(self, page, timeout=15.0):
        """بنستنى خيط الاستيراد يخلص زي ما الواجهة الحقيقية بتستنى."""
        deadline = time.time() + timeout
        while page._memory_thread is not None and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()

    def test_the_buttons_are_locked_while_an_import_runs(self):
        engine, page = self.make()
        gate = threading.Event()
        started = []

        def slow_import(path, *rest):
            started.append(path)
            gate.wait(10)
            return {"read": 1, "added": 1, "total": 1}

        engine.import_tm = slow_import
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.app.processEvents()
        self.assertTrue(started)
        self.assertFalse(page.tm_import_btn.isEnabled())
        self.assertFalse(page.tm_export_btn.isEnabled())
        self.assertFalse(page.glossary_import_btn.isEnabled())
        self.assertIn("Working", page.tm_label.text())
        # طلب تاني وهو شغال بيترفض، مش بيتنفّذ فوق الأول
        self.assertFalse(page._memory_job(lambda: "second", lambda r: None,
                                          lambda m: None))
        self.assertEqual(len(started), 1)
        gate.set()
        self.wait(page)
        self.assertTrue(page.tm_import_btn.isEnabled())
        self.assertIn("1", page.tm_label.text())

    def test_closing_the_window_while_an_import_runs_waits_for_it(self):
        engine, window = self.make_window()
        page = window.prefs
        finished = []

        def slow_import(path, *rest):
            time.sleep(0.4)
            finished.append(path)
            return {"read": 1, "added": 1, "total": 1}

        engine.import_tm = slow_import
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.app.processEvents()
        self.assertTrue(page.is_busy())
        started = time.time()
        self.assertTrue(window.close())
        self.assertGreaterEqual(time.time() - started, 0.2)
        self.assertEqual(len(finished), 1)
        self.assertFalse(page.is_busy())

    def test_an_import_that_is_waiting_for_review_is_visible_on_the_page(self):
        engine, page = self.make()
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")], "ar", "en")
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.wait(page)
        # العدد لازم يبان في الصفحة على طول، مش مدفون في كارت الذاكرة
        self.assertFalse(page.review_banner.isHidden())
        self.assertIn("1", page.review_label.text())
        self.assertIn("1", page.tm_label.text())

    def test_the_review_list_shows_the_pair_the_file_claimed(self):
        engine, page = self.make()
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("Total", "Gesamt")], "fr", "de")
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.wait(page)
        dialog = pages.ImportReviewDialog(engine, ["ar", "en", "fr", "de"])
        try:
            self.assertEqual(dialog.table.rowCount(), 1)
            self.assertEqual(dialog.table.item(0, 1).text(), "Total")
            self.assertEqual(dialog.table.item(0, 2).text(), "Gesamt")
            self.assertEqual(dialog.table.item(0, 3).text(), "fr → de")
            self.assertEqual(dialog.approve_selected(), 1)
            self.assertEqual(dialog.table.rowCount(), 0)
        finally:
            dialog.deleteLater()
        self.assertEqual(engine.tm_pending_count(), 0)

    def test_the_review_list_can_discard_a_row(self):
        engine, page = self.make()
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("a", "١"), ("b", "٢")], "ar", "en")
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.wait(page)
        dialog = pages.ImportReviewDialog(engine, ["ar", "en"])
        try:
            self.assertEqual(dialog.table.rowCount(), 2)
            self.assertEqual(dialog.discard_selected(), 2)
            self.assertEqual(dialog.table.rowCount(), 0)
        finally:
            dialog.deleteLater()
        self.assertEqual(engine.tm_pending_count(), 0)

    def test_a_failing_import_shows_the_reason_and_unlocks_the_buttons(self):
        engine, page = self.make()

        def refuse(path, *rest):
            raise memory_io.MemoryIOError("الملف أكبر من الحد المسموح (50 ميجا)")

        engine.import_tm = refuse
        source = os.path.join(tempfile.mkdtemp(), "huge.tmx")
        memory_io.write_tm(source, [("a", "ب")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.wait(page)
        self.assertIn("50", page.tm_label.text())
        self.assertTrue(page.tm_import_btn.isEnabled())
        self.assertTrue(page.tm_export_btn.isEnabled())

    def test_importing_a_glossary_file_reaches_the_box_and_the_settings(self):
        engine, page = self.make()
        folder = tempfile.mkdtemp()
        source = os.path.join(folder, "terms.csv")
        memory_io.write_glossary(source, [("SubFlow", "سب فلو"), ("cue", "سطر")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.glossary_import_btn.click()
        self.wait(page)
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
        self.wait(page)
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
        self.wait(page)
        self.assertEqual(page.glossary_edit.toPlainText(), before)
        self.assertIn("Failed", page.glossary_hint.text())

    def test_cancelling_the_dialog_does_nothing(self):
        engine, page = self.make()
        before = page.glossary_edit.toPlainText()
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=("", "")):
            page.glossary_import_btn.click()
        self.wait(page)
        self.assertEqual(page.glossary_edit.toPlainText(), before)
        self.assertFalse(getattr(engine, "memory_calls", []))

    def test_importing_a_memory_file_reports_the_new_total(self):
        engine, page = self.make()
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.wait(page)
        self.assertIn("1", page.tm_label.text())
        self.assertEqual(engine.memory_calls[-1][0], "import_tm")

    def test_exporting_the_memory_writes_a_file(self):
        engine, page = self.make()
        target = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=(target, "")):
            page.tm_export_btn.click()
        self.wait(page)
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
