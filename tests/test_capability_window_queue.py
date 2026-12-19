# -*- coding: utf-8 -*-
"""الطابور وما حواليه: كل عنصر بيعمل اللي اسمه بيقوله، في الشاشة الحقيقية.

الصف ده بيجمع عناصر من أكتر من شاشة (الطابور، كارت القالب، شاشة قبل البدء،
نافذة السجل، لوحة المتابعة)، فكل فحص هنا بيقيس سلوك العنصر نفسه: الصف اللي
اتمسح، الحقل اللي اتكتب فيه، النافذة اللي اتفتحت على المحتوى الصح.

عنصر واحد سايب شخصي: `button` بتاع إشعار التحديث، لأن حالته بتتبني من فحص
تحديث كامل، ومكانه الطبيعي صف لوحده مش صف الطابور.
"""
import os
import tempfile
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets
    from subflow_qt.preflight import PreflightDialog


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class QueuePanelTest(WorkspaceFixture, unittest.TestCase):
    def test_ui_control_clear_btn(self):
        _engine, window = self.make(behavior={}, lang="en")
        folder, (a, b) = self.files("a.mp4", "b.mp4")
        window.add_paths([a, b])
        self.assertEqual(len(window.batch.files), 2)
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Yes):
            window.workspace.queue.clear_btn.click()
        self.app.processEvents()
        self.assertEqual(window.batch.files, [], "clear left files in the queue")
        self.assertTrue(os.path.exists(a) and os.path.exists(b),
                        "clearing the queue deleted the files on disk")

    def test_ui_control_area(self):
        _engine, window = self.make(behavior={}, lang="en")
        folder, (a,) = self.files("a.mp4")
        area = window.workspace.queue.area
        self.assertTrue(area.widget() is not None)
        before = area.widget().layout().count()
        window.add_paths([a])
        self.app.processEvents()
        self.assertEqual(len(window.workspace.queue.rows), 1)
        self.assertGreaterEqual(area.widget().layout().count(), before)
        # الصف اللي اتضاف هو ابن الحاوية اللي جوه منطقة التمرير
        self.assertIn(window.workspace.queue.rows[0], area.widget().findChildren(type(window.workspace.queue.rows[0])))


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PresetFieldsTest(WorkspaceFixture, unittest.TestCase):
    def card(self):
        _engine, window = self.make(behavior={}, lang="en")
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        self.app.processEvents()
        with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
            window.open_preflight()
        import subflow_qt.window as window_module
        return window

    def build_card(self, window):
        from subflow_qt.preflight import PresetCard
        card = window.findChildren(PresetCard)
        if card:
            return card[-1]
        return None

    def test_ui_control_name(self):
        window = self.card()
        card = self.build_card(window)
        self.assertIsNotNone(card, "the preset card was not built")
        card.name.setText("عميل القاهرة")
        card.name.editingFinished.emit()
        self.app.processEvents()
        self.assertIn("القاهرة", str(window.batch.preset.name or ""))

    def test_ui_control_naming(self):
        window = self.card()
        card = self.build_card(window)
        card.naming.setText("{name}_{lang}")
        card.naming.editingFinished.emit()
        self.app.processEvents()
        self.assertEqual(window.batch.preset.naming, "{name}_{lang}")
        entry = window.batch.files[0]
        produced = window.batch.preset.output_name(entry.path)
        self.assertIn("_", produced, "the naming pattern did not reach the output name")

    def test_ui_control_out(self):
        window = self.card()
        card = self.build_card(window)
        target = tempfile.mkdtemp()
        card.out.setText(target)
        card.out.editingFinished.emit()
        self.app.processEvents()
        self.assertEqual(os.path.abspath(window.batch.preset.out_dir), os.path.abspath(target))

    def test_ui_control_src(self):
        window = self.card()
        card = self.build_card(window)
        index = card.src.findData("ar")
        self.assertGreaterEqual(index, 0)
        card.src.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(window.batch.preset.src, "ar")

    def test_ui_control_dst(self):
        window = self.card()
        card = self.build_card(window)
        index = card.dst.findData("en")
        self.assertGreaterEqual(index, 0)
        card.dst.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(window.batch.preset.dst, "en")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class OtherScreensTest(WorkspaceFixture, unittest.TestCase):
    def test_ui_control_table(self):
        _engine, window = self.make(behavior={}, lang="en")
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        self.app.processEvents()
        with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
            window.open_preflight()
        tables = window.findChildren(QtWidgets.QTableWidget)
        self.assertTrue(tables, "the pre-flight table was not built")
        table = tables[-1]
        self.assertEqual(table.rowCount(), 1, "the pre-flight table does not list the queued file")
        self.assertIn("clip.mp4", table.item(0, 0).text())

    def test_ui_control_view(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_log_dialog()
        self.assertIn("App started", dialog.view.toPlainText(),
                      "the log view shows nothing from this run")
        self.assertTrue(dialog.view.isReadOnly())

    def test_ui_control_folder_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_log_dialog()
        dialog.folder_btn.click()
        self.app.processEvents()
        self.assertTrue(getattr(engine, "opened", []), "the log folder button opened nothing")

    def test_ui_control_open_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        page = window.open_translate(path)
        produced = make_srt(None, "clip_en.srt", lines=2)
        page.last_output = produced
        page.open_btn.click()
        self.app.processEvents()
        self.assertIn(("file", produced), getattr(engine, "opened", []),
                      "the open button did not open the file it just produced")
        page.last_output = ""
        page.open_btn.click()
        self.app.processEvents()
        self.assertEqual(getattr(engine, "opened", [])[-1], ("file", produced),
                         "with no output the button opened something else")

    def test_ui_control_open_output(self):
        engine, window = self.make(behavior={}, lang="en")
        watch = window.watch
        watch.activity_button.click()
        self.app.processEvents()
        watch.open_output.click()
        self.app.processEvents()
        self.assertIn(("folder", engine.output_dir()), getattr(engine, "opened", []))

    def test_ui_control_choose(self):
        engine, window = self.make(behavior={}, lang="en")
        watch = window.watch
        target = tempfile.mkdtemp()
        with mock.patch.object(QtWidgets.QFileDialog, "getExistingDirectory",
                               return_value=target):
            watch.choose.click()
        self.app.processEvents()
        self.assertEqual(os.path.abspath(getattr(watch, "folder", "") or ""),
                         os.path.abspath(target), "the watch folder button set no folder")

    def test_ui_control_newest(self):
        engine, window = self.make(behavior={}, lang="en")
        watch = window.watch
        watch.activity_button.click()
        self.app.processEvents()
        before = watch.before
        watch.newest.click()
        self.app.processEvents()
        self.assertIsNone(watch.before, "newest did not go back to the first page")
        self.assertEqual(watch.before, before if before is None else watch.before)

    def test_ui_control_older(self):
        engine, window = self.make(behavior={}, lang="en")
        watch = window.watch
        watch.activity_button.click()
        self.app.processEvents()
        # صفحة واحدة: مفيش أقدم، والزرار بيقول كده بدل ما يدوس على الفاضي
        self.assertFalse(watch.older.isEnabled())


if __name__ == "__main__":
    unittest.main()
