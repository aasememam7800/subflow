# -*- coding: utf-8 -*-
"""Qt delivery tests for whole-window drops and existing child drop targets."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_qt import FakeEngine, HAVE_QT  # noqa: E402

if HAVE_QT:
    from PySide6 import QtCore, QtGui, QtWidgets
    import i18n
    from subflow_qt import theme
    from subflow_qt.pages import TranscribePage
    from subflow_qt.window import MainWindow

    class TrackedWindow(MainWindow):
        def __init__(self, *args):
            self.received_drops = 0
            super().__init__(*args)

        def dropEvent(self, event):
            self.received_drops += 1
            super().dropEvent(event)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WindowDropTests(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(self.app, False)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        stub = patch.object(TranscribePage, "preflight", return_value=None)
        stub.start()
        self.addCleanup(stub.stop)
        engine = FakeEngine()
        settings = engine.load_settings()
        settings["ui_language"] = "en"
        self.window = TrackedWindow(engine, settings)
        self.window.apply_direction()
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self._close_window)

    def _close_window(self):
        with patch.object(QtWidgets.QMessageBox, "question", return_value=QtWidgets.QMessageBox.Yes):
            self.window.close()
        self.window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.app.processEvents()

    def file(self, name, text="sample"):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def subtitle(self):
        return self.file("movie.srt", "1\n00:00:00,000 --> 00:00:01,000\nHello\n")

    def drop(self, target, paths, after_enter=None):
        # QDropEvent only borrows the MIME object. Keep both alive through delivery.
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(str(path)) for path in paths])
        pos = target.rect().center()
        args = (QtCore.Qt.CopyAction, mime, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        enter = QtGui.QDragEnterEvent(pos, *args)
        self.app.sendEvent(target, enter)
        self.assertTrue(enter.isAccepted())
        if after_enter:
            after_enter()
        drop = QtGui.QDropEvent(QtCore.QPointF(pos), *args)
        self.app.sendEvent(target, drop)
        self.assertTrue(drop.isAccepted())

    def test_the_window_accepts_a_drag_and_clears_the_highlight_after_drop(self):
        window = self.window
        self.drop(window, [self.file("movie.mp4")],
                  lambda: self.assertTrue(window._drop_frame.isVisible()))
        self.assertFalse(window._drop_frame.isVisible())
        self.assertEqual(window.received_drops, 1)

    def test_a_video_on_a_non_drop_child_goes_to_transcribe(self):
        window = self.window
        window.show_page(window.editor)
        video = self.file("movie.mp4")
        self.drop(window.side, [video])
        self.assertEqual(window.transcribe.queue, [video])
        self.assertIs(window.stack.currentWidget(), window.transcribe)
        self.assertEqual(window.received_drops, 1)

    def test_a_subtitle_lands_in_the_editor_and_is_announced_there(self):
        window = self.window
        subtitle = self.subtitle()
        self.drop(window.side, [subtitle])
        self.assertEqual(window.editor.picker.path(), subtitle)
        self.assertIs(window.stack.currentWidget(), window.editor)
        self.assertIn("Opened the subtitle in the editor: movie.srt", window.statusBar().currentMessage())

    def test_a_sidebar_subtitle_drop_keeps_hidden_unsaved_editor_changes(self):
        window = self.window
        cue = "1\n00:00:00,000 --> 00:00:01,000\n{}\n"
        first = self.file("first.srt", cue.format("Before the edit"))
        second = self.file("second.srt", cue.format("A different file"))
        window.show_page(window.editor)
        self.assertTrue(window.editor.picker.set_path(first))
        window.editor.table.item(0, 3).setText("My unsaved edit")
        self.assertTrue(window.editor.has_unsaved())
        self.assertTrue(window.editor._undo)
        undo = list(window.editor._undo)
        window.show_page(window.export_page)
        self.drop(window.side, [second])
        self.assertIs(window.stack.currentWidget(), window.export_page)
        self.assertEqual(window.editor.picker.path(), first)
        self.assertEqual(window.editor.path, first)
        self.assertEqual(window.editor.rows[0][2], "My unsaved edit")
        self.assertEqual(window.editor._undo, undo)
        self.assertTrue(window.editor.has_unsaved())
        self.assertIn("unsaved edits", window.statusBar().currentMessage())
        self.assertIn("second.srt", window.statusBar().currentMessage())

    def test_window_drop_does_not_bypass_disabled_or_locked_transcribe(self):
        window = self.window
        page = window.transcribe
        video = self.file("movie.mp4")
        for busy, locked in ((True, False), (False, True)):
            with self.subTest(busy=busy, locked=locked), patch.object(page, "busy", busy):
                page.set_locked(locked)
                self.assertEqual(page.choose_btn.isEnabled(), not busy)
                window.show_page(window.export_page)
                self.drop(window.side, [video])
                self.assertEqual(page.queue, [])
                self.assertIs(window.stack.currentWidget(), window.export_page)
                self.assertIn("Nothing was added", window.statusBar().currentMessage())
        page.set_locked(False)

    def test_a_mixed_drop_routes_each_file_by_what_it_is(self):
        window = self.window
        video, subtitle = self.file("movie.mp4"), self.subtitle()
        self.drop(window.side, [video, subtitle])
        self.assertEqual(window.transcribe.queue, [video])
        self.assertEqual(window.editor.picker.path(), subtitle)
        self.assertIs(window.stack.currentWidget(), window.editor)

    def test_an_unsupported_file_names_the_file_in_the_notice(self):
        window = self.window
        self.drop(window.side, [self.file("notes.xyz")])
        self.assertEqual(window.transcribe.queue, [])
        self.assertIn("notes.xyz", window.transcribe.status.text())

    def test_the_queue_choose_button_replaces_the_dashed_panel(self):
        window = self.window
        page = window.transcribe
        self.assertIsNone(page.findChild(QtWidgets.QFrame, "DropZone"))
        self.assertTrue(page.choose_btn.isVisible())
        self.assertEqual(page.choose_btn.text(), "Choose files")
        video = self.file("movie.mp4")
        with patch.object(QtWidgets.QFileDialog, "getOpenFileNames",
                          return_value=([video], "")) as choose:
            page.choose_btn.click()
        choose.assert_called_once()
        self.assertEqual(page.queue, [video])
        self.assertEqual(window.received_drops, 0)

    def test_the_picker_consumes_supported_and_wrong_types_without_bubbling(self):
        window = self.window
        window.show_page(window.editor)
        picker = window.editor.picker
        subtitle = self.subtitle()
        accepted = []
        picker.pathChanged.connect(accepted.append)
        self.drop(picker, [subtitle])
        self.drop(picker, [self.file("movie.mp4")])
        self.assertEqual(picker.path(), subtitle)
        self.assertEqual(accepted, [subtitle])
        self.assertIn(".srt", picker.text.toolTip())
        self.assertEqual(window.received_drops, 0)

    def test_picker_and_window_emit_a_folder_without_queuing_existing_media(self):
        window = self.window
        window.show_page(window.editor)
        self.file("existing.mp4")
        seen = []
        window.folderDropped.connect(seen.append)
        self.drop(window.editor.picker, [self.folder])
        self.assertEqual(window.received_drops, 0)
        self.assertEqual(window.editor.picker.path(), "")
        self.assertIn("folder", window.editor.picker.text.toolTip())
        self.drop(window.side, [self.folder])
        self.assertEqual(window.received_drops, 1)
        self.assertEqual([Path(path) for path in seen], [self.folder, self.folder])
        self.assertEqual(window.transcribe.queue, [])
        self.assertIn("was not queued", window.statusBar().currentMessage())


if __name__ == "__main__":
    unittest.main()
