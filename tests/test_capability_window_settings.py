# -*- coding: utf-8 -*-
"""صفحة الإعدادات وصفحة الترجمة: الحقول بتقبل اللي بيتكتب، والأزرار بتوصل.

الفحص بيفتح نفس النوافذ اللي المستخدم بيفتحها من النافذة الحقيقية، بيكتب في
الحقول الحقيقية، وبيدوس على الأزرار الحقيقية، وبعدين بيسأل المحرك: القاموس
وصل؟ المفتاح اتسجل؟ الذاكرة اتصدّرت؟ وزرار التنزيل طلب الحزم الناقصة فعلًا؟
"""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt, wait_until  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets
    from subflow_qt.pages import SettingsPage


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SettingsFieldsTest(WorkspaceFixture, unittest.TestCase):
    def page(self):
        _engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        self.assertIsNotNone(page, "the settings window has no settings page")
        return window, page

    def test_ui_control_glossary_edit(self):
        window, page = self.page()
        page.glossary_edit.setPlainText("Ahmed=أحمد")
        self.assertTrue(wait_until(self.app, lambda: "Ahmed=أحمد" in
                                   str(window.settings.get("glossary_text") or ""), 3),
                        "the glossary text never reached the settings")
        self.assertEqual(page.glossary_edit.toPlainText(), "Ahmed=أحمد")

    def test_ui_control_corrections_edit(self):
        window, page = self.page()
        page.corrections_edit.setPlainText("غلط=صح")
        self.assertTrue(wait_until(self.app, lambda: "غلط=صح" in
                                   str(window.settings.get("corrections_text") or ""), 3),
                        "the corrections never reached the settings")

    def test_ui_control_deepl_edit(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        page.deepl_edit.setText("deepl-secret")
        page.deepl_edit.editingFinished.emit()
        self.app.processEvents()
        self.assertIn(("deepl_key", "deepl-secret"), getattr(engine, "keys_saved", []),
                      "the key typed in the field was not saved")
        self.assertNotIn("deepl-secret", str(window.settings.get("deepl_key") or ""),
                         "the key was left in the settings file")

    def test_ui_control_gcloud_edit(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        page.gcloud_edit.setText("cloud-secret")
        page.gcloud_edit.editingFinished.emit()
        self.app.processEvents()
        self.assertIn(("google_cloud_key", "cloud-secret"), getattr(engine, "keys_saved", []))

    def test_ui_control_glossary_export_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        page.glossary_edit.setPlainText("Ahmed=أحمد")
        self.assertTrue(wait_until(self.app, lambda: "Ahmed=أحمد" in
                                   str(window.settings.get("glossary_text") or ""), 3),
                        "the glossary was not saved before the export")
        target = os.path.join(tempfile.mkdtemp(), "glossary.csv")
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=(target, "CSV")):
            page.glossary_export_btn.click()
        self.assertTrue(wait_until(self.app, lambda: any(
            call[0] == "export_glossary" for call in getattr(engine, "memory_calls", [])), 3),
            "the export button never reached the engine")
        self.assertTrue(os.path.exists(target), "the glossary export wrote no file")
        with open(target, encoding="utf-8") as handle:
            self.assertIn("أحمد", handle.read())

    def test_ui_control_glossary_import_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        source = os.path.join(tempfile.mkdtemp(), "glossary.csv")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("Cairo,القاهرة\n")
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "CSV")):
            page.glossary_import_btn.click()
        self.assertTrue(wait_until(self.app, lambda: "القاهرة" in
                                   page.glossary_edit.toPlainText(), 3),
                        "the imported glossary never reached the box")

    def test_ui_control_tm_export_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        target = os.path.join(tempfile.mkdtemp(), "tm.csv")
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=(target, "CSV")):
            page.tm_export_btn.click()
        self.assertTrue(wait_until(self.app, lambda: any(
            call[0] == "export_tm" for call in getattr(engine, "memory_calls", [])), 3),
            "the memory export button never reached the engine")
        self.assertTrue(os.path.exists(target))

    def test_ui_control_tm_import_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        source = os.path.join(tempfile.mkdtemp(), "tm.csv")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("hello,أهلا\n")
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(source, "CSV")):
            page.tm_import_btn.click()
        self.assertTrue(wait_until(self.app, lambda: any(
            call[0] == "import_tm" for call in getattr(engine, "memory_calls", [])), 3),
            "the memory import button never reached the engine")

    def test_ui_control_tm_clear_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        path = engine.memory_path()
        import tm as tm_module
        memory = tm_module.open_memory(path)
        memory.put("one", "واحد", "")
        memory.close()
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Yes):
            page.tm_clear_btn.click()
        self.app.processEvents()
        conn = sqlite3.connect(path)
        try:
            left = conn.execute("SELECT COUNT(*) FROM tm").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(left, 0, "clear memory left rows behind")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class MusicButtonTest(WorkspaceFixture, unittest.TestCase):
    def test_ui_control_music_btn(self):
        from subflow_qt.preflight import PreflightDialog
        _engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        window.lineset.load(path)
        self.app.processEvents()
        dialog = PreflightDialog(window.batch, window)
        asked = []
        dialog.musicRequested.connect(lambda: asked.append(True))
        dialog.preset_card.music_btn.click()
        self.app.processEvents()
        self.assertEqual(asked, [True], "the music button asked for nothing")
        # والنافذة بتوصل الطلب ده بفتح صفحة الموسيقى
        opened = []
        window.open_music = lambda: opened.append(True)
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        import subflow_qt.window as window_module
        made = []

        class Recorder(PreflightDialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                made.append(self)

        with mock.patch.object(window_module, "PreflightDialog", Recorder):
            with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
                window.open_preflight()
        self.assertTrue(made, "the pre-flight window was not built")
        made[-1].preset_card.music_btn.click()
        self.app.processEvents()
        self.assertEqual(opened, [True], "the music button in the pre-flight opened nothing")


if __name__ == "__main__":
    unittest.main()
