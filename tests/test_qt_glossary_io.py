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

from PySide6 import QtCore, QtWidgets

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
        cls.pages = []

    def make_window(self, settings=None):
        """نفس نافذة الإعدادات اللي الشل بيفتحها، من غير ما نفتحها بالـexec."""
        engine = FakeEngine({})
        window = MainWindow(engine, engine.load_settings() if settings is None else settings)
        window.show()
        dialog = window.build_settings_dialog()
        dialog.show()
        self.app.processEvents()
        self.addCleanup(self.dispose_window, window)
        return engine, window, dialog

    def dispose_window(self, window):
        window.close()
        window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(window, QtCore.QEvent.DeferredDelete)
        self.app.processEvents()

    def make(self, settings=None):
        engine, window, dialog = self.make_window(settings)
        self.pages.append((window, dialog))     # عشان تفضل عايشة للاختبار
        return engine, dialog.page

    def wait(self, page, timeout=15.0):
        """بنستنى خيط الاستيراد يخلص زي ما الواجهة الحقيقية بتستنى."""
        deadline = time.monotonic() + timeout
        while page._memory_thread is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()
        self.assertIsNone(page._memory_thread, "the memory job did not finish before the deadline")

    def test_the_buttons_are_locked_while_an_import_runs(self):
        engine, page = self.make()
        gate = threading.Event()
        self.addCleanup(gate.set)
        worker_started = threading.Event()
        started = []

        def slow_import(path, encoding=""):
            started.append(path)
            worker_started.set()
            gate.wait(10)
            return {"read": 1, "added": 1, "total": 1}

        engine.import_tm = slow_import
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.assertTrue(worker_started.wait(5), "the import worker never started")
        self.app.processEvents()
        self.assertEqual(started, [source])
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
        engine, window, dialog = self.make_window()
        self.pages.append((window, dialog))
        page = dialog.page
        finished = []
        worker_started = threading.Event()
        release_worker = threading.Event()
        self.addCleanup(release_worker.set)

        def slow_import(path, encoding=""):
            worker_started.set()
            release_worker.wait(10)
            finished.append(path)
            return {"read": 1, "added": 1, "total": 1}

        engine.import_tm = slow_import
        source = os.path.join(tempfile.mkdtemp(), "tm.tmx")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "")):
            page.tm_import_btn.click()
        self.assertTrue(worker_started.wait(5), "the import worker never started")
        self.app.processEvents()
        self.assertTrue(page.is_busy())
        # الإغلاق لازم يوصل للانتظار والعامل لسه شغال، وبعدين يستنى فعلًا.
        # نسخة main بتعمل ده بخطّاف على wait_for_thread؛ الطريقة القديمة كانت
        # بتقيس الزمن وتفترض إن العامل هيخلص لوحده، وده كان بيعدّي بالحظ.
        original_wait = page.wait_for_thread

        def release_and_wait(timeout_ms):
            self.assertEqual(finished, [], "close must reach the wait while the worker is active")
            release_worker.set()
            return original_wait(timeout_ms)

        with mock.patch.object(page, "wait_for_thread", side_effect=release_and_wait) as wait:
            self.assertTrue(dialog.close())
        wait.assert_called_once()
        self.assertEqual(len(finished), 1)
        self.assertFalse(page.is_busy())

    def test_a_failing_import_shows_the_reason_and_unlocks_the_buttons(self):
        engine, page = self.make()

        def refuse(path, encoding=""):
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
        self.assertEqual(engine.settings_saved.get("glossary_text"),
                         page.settings.get("glossary_text"))

    def test_encoding_choice_is_saved_then_retried_once_as_the_named_argument(self):
        from subflow_qt.pages import EncodingDialog
        from subflow_qt.strings import tr
        engine, page = self.make()
        attempts = []
        dialog_threads = []
        source = os.path.join(tempfile.mkdtemp(), "ambiguous.csv")
        with open(source, "wb") as handle:
            handle.write("ÆØ,x\n".encode("cp1252"))
        original = engine.import_glossary

        def track(path, settings, *, encoding=""):
            attempts.append(encoding)
            return original(path, settings, encoding)

        def choose(dialog):
            dialog_threads.append(QtCore.QThread.currentThread())
            dialog.choose("cp1256")
            return QtWidgets.QDialog.Accepted

        engine.import_glossary = track
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(source, "")), \
                mock.patch.object(EncodingDialog, "exec", choose):
            page.glossary_import_btn.click()
            self.wait(page)
        self.assertEqual(attempts, ["", "cp1256"])
        self.assertEqual(dialog_threads, [self.app.thread()])
        self.assertEqual(engine.saved[-1]["file_encodings"][source], "cp1256")
        self.assertIn("ئط=x", page.glossary_edit.toPlainText())
        self.assertEqual(page.glossary_hint.text(), tr("glossary_imported") % (1, 1))

    def test_encoding_choice_is_not_retried_after_a_settings_refusal(self):
        from subflow_qt.pages import EncodingDialog
        from subflow_qt.strings import tr
        engine, page = self.make()
        attempts = []
        source = os.path.join(tempfile.mkdtemp(), "ambiguous.csv")
        with open(source, "wb") as handle:
            handle.write("ÆØ,x\n".encode("cp1252"))
        original = engine.import_glossary

        def track(path, settings, *, encoding=""):
            attempts.append(encoding)
            return original(path, settings, encoding)

        def choose(dialog):
            dialog.choose("cp1256")
            return QtWidgets.QDialog.Accepted

        engine.import_glossary = track
        engine.save_settings = lambda settings: False
        before = page.glossary_edit.toPlainText()
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(source, "")), \
                mock.patch.object(EncodingDialog, "exec", choose):
            page.glossary_import_btn.click()
            self.wait(page)
        self.assertEqual(attempts, [""])
        self.assertEqual(engine.remembered_encoding(page.settings, source), "")
        self.assertEqual(page.glossary_edit.toPlainText(), before)
        self.assertIn(tr("settings_not_saved"), page.glossary_hint.text())
        self.assertTrue(page.save_status.isVisible())

    def test_a_glossary_write_refusal_does_not_change_the_active_glossary(self):
        from subflow_qt.strings import tr
        engine, page = self.make()
        source = os.path.join(tempfile.mkdtemp(), "terms.csv")
        memory_io.write_glossary(source, [("cue", "سطر")])
        engine.save_settings = lambda settings: False
        before = dict(page.settings)
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName", return_value=(source, "")):
            page.glossary_import_btn.click()
            self.wait(page)
        self.assertEqual(page.settings, before)
        self.assertEqual(page.glossary_edit.toPlainText(), before.get("glossary_text", ""))
        self.assertEqual(page.glossary_hint.text(), tr("settings_not_saved"))
        self.assertTrue(page.save_status.isVisible())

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
