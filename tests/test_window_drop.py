# -*- coding: utf-8 -*-
"""السحب على النافذة كلها: الملف بيروح لمكانه، والهدف القديم زي ما هو.

المستخدم مش المفروض يصوّب على صندوق: بيسحب على البرنامج، والبرنامج بيودّي
الملف بنوعه. الصندوق المنقّط وصناديق الاختيار بتفضل شغالة زي ما هي، وما بياخدوش
الملف مرتين: Qt بيوصّل للسطر الأعمق الأول، والحدث بيطلع لفوق بس لما الابن يرفضه.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_qt import FakeEngine, HAVE_QT, wait_until  # noqa: E402

if HAVE_QT:
    from PySide6 import QtCore, QtGui, QtWidgets


def make_file(folder, name, text="1\n00:00:00,000 --> 00:00:01,000\nHello\n"):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def drop_event(paths):
    """حدث سحب حقيقي بمسارات ملفات، زي اللي بيجي من ويندوز."""
    data = QtCore.QMimeData()
    data.setUrls([QtCore.QUrl.fromLocalFile(path) for path in paths])
    event = QtGui.QDropEvent(QtCore.QPointF(10, 10), QtCore.Qt.CopyAction, data,
                             QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
    return event


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WindowDropTests(unittest.TestCase):
    def setUp(self):
        from subflow_qt import theme
        import i18n
        self.i18n = i18n
        self.i18n.set_language("ar")
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.theme = theme
        self.folder = tempfile.mkdtemp()
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            window.close()
        self.app.processEvents()

    def make(self):
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        settings = engine.load_settings()
        settings["ui_language"] = "ar"
        self.theme.apply(self.app, False)
        window = MainWindow(engine, settings)
        window.show()
        self.app.processEvents()
        self.windows.append(window)
        return window, engine

    def test_the_window_accepts_a_drag_of_files(self):
        window, _engine = self.make()
        self.assertTrue(window.acceptDrops())
        event = drop_event([make_file(self.folder, "a.srt")])
        window.dragEnterEvent(QtGui.QDragEnterEvent(
            QtCore.QPoint(10, 10), QtCore.Qt.CopyAction, event.mimeData(),
            QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        self.assertTrue(window.property("dropHover") in (True, "true"))

    def test_a_video_dropped_on_the_window_reaches_the_queue(self):
        window, _engine = self.make()
        video = os.path.join(self.folder, "movie.mp4")
        with open(video, "wb") as handle:
            handle.write(b"v")
        window.dropEvent(drop_event([video]))
        self.assertIn(video, window.transcribe.queue)
        self.assertIs(window.stack.currentWidget(), window.transcribe)

    def test_a_subtitle_dropped_on_the_window_lands_in_the_editor_and_says_so(self):
        window, _engine = self.make()
        subtitle = make_file(self.folder, "movie.srt")
        window.dropEvent(drop_event([subtitle]))
        self.assertEqual(window.editor.picker.path(), os.path.abspath(subtitle))
        self.assertIs(window.stack.currentWidget(), window.editor)
        # والمستخدم بيتقال له إنها راحت المحرر، مش يدوّر عليها
        self.assertIn(os.path.basename(subtitle), window.transcribe.status.text())

    def test_a_mixed_drop_routes_each_file_by_what_it_is(self):
        window, _engine = self.make()
        video = os.path.join(self.folder, "movie.mp4")
        with open(video, "wb") as handle:
            handle.write(b"v")
        subtitle = make_file(self.folder, "movie.srt")
        pairs = make_file(self.folder, "terms.csv", "SubFlow,سب فلو\ncue,سطر\n")
        window.dropEvent(drop_event([video, subtitle, pairs]))
        self.assertIn(video, window.transcribe.queue)
        self.assertEqual(window.editor.picker.path(), os.path.abspath(subtitle))

    def test_an_unsupported_file_is_answered_not_swallowed(self):
        window, _engine = self.make()
        unknown = make_file(self.folder, "notes.xyz", "whatever")
        window.dropEvent(drop_event([unknown]))
        self.assertEqual(window.transcribe.queue, [])
        self.assertTrue(window.transcribe.status.text().strip(),
                        "the drop was answered with nothing")

    def test_a_drop_on_the_panel_is_not_handled_twice(self):
        """الصندوق بياخد السحب الأول؛ النافذة ما تاخدش نفس الملف تاني."""
        window, _engine = self.make()
        video = os.path.join(self.folder, "movie.mp4")
        with open(video, "wb") as handle:
            handle.write(b"v")
        window.transcribe.drop.dropEvent(drop_event([video]))
        self.assertEqual(window.transcribe.queue.count(video), 1)

    def test_a_picker_says_why_it_refused_a_file(self):
        window, _engine = self.make()
        picker = window.transcribe.srt_picker
        wrong = os.path.join(self.folder, "movie.mp4")
        with open(wrong, "wb") as handle:
            handle.write(b"v")
        picker.dropEvent(drop_event([wrong]))
        self.assertEqual(picker.path(), "")
        self.assertIn(".srt", picker.text.text(), "the refusal said nothing")

    def test_a_folder_on_a_picker_is_sent_to_the_watch_and_says_so(self):
        window, _engine = self.make()
        picker = window.transcribe.srt_picker
        seen = []
        picker.folderDropped.connect(seen.append)
        picker.dropEvent(drop_event([self.folder]))
        self.assertEqual(seen, [self.folder])
        self.assertEqual(picker.path(), "")
        self.assertTrue(picker.text.text().strip())


if __name__ == "__main__":
    unittest.main()
