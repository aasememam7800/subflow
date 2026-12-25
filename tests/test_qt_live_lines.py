# -*- coding: utf-8 -*-
"""السطور بتظهر في المحرر وهي بتتكتب، مش بعد ما الملف كله يخلص.

العيب: أثناء التفريغ المحرر فاضي، والخطوط كلها كانت بتوصل مرة واحدة في
file_done. الاختبارات دي بتمسك الطرفين: المحرك بيبلّغ بكل سطر أول ما يتولّد،
والنافذة بتحطه في المحرر من غير ما تلمس ملف على القرص.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtWidgets  # noqa: E402

import engine  # noqa: E402
import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt.state import RUNNING, LineSet  # noqa: E402
from subflow_qt.window import MainWindow  # noqa: E402
from test_qt import FakeEngine, make_video  # noqa: E402
from qt_teardown import destroy  # noqa: E402


class LiveLinesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        i18n.set_language("en")
        fake = FakeEngine()
        values = fake.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(destroy, window)
        return fake, window

    def test_a_cue_reaches_the_editor_while_the_file_is_still_running(self):
        _engine, window = self.make()
        path = make_video(window.engine.tmp, "clip.mp4")
        window.add_paths([path])
        entry = window.batch.files[0]
        entry.state = RUNNING
        window.show_file(0)

        window._on_partial(path, [(0.0, 1.25, "first line")])
        window._on_partial(path, [(1.25, 2.5, "second line")])

        self.assertEqual(["first line", "second line"],
                         [line.text for line in window.lineset.lines])
        self.assertEqual("", window.lineset.path,
                         "live rows must not be attached to a file on disk")

    def test_a_cue_for_a_file_that_is_not_selected_is_kept_for_it(self):
        _engine, window = self.make()
        first = make_video(window.engine.tmp, "one.mp4")
        second = make_video(window.engine.tmp, "two.mp4")
        window.add_paths([first, second])
        window.show_file(0)

        window._on_partial(second, [(0.0, 1.0, "from the other file")])
        self.assertEqual([], [line.text for line in window.lineset.lines])
        window.show_file(1)
        self.assertEqual(["from the other file"],
                         [line.text for line in window.lineset.lines])

    def test_the_finished_file_replaces_the_live_rows(self):
        _engine, window = self.make()
        path = make_video(window.engine.tmp, "clip.mp4")
        window.add_paths([path])
        entry = window.batch.files[0]
        entry.state = RUNNING
        window._on_partial(path, [(0.0, 1.0, "live row")])
        self.assertEqual(1, len(window.lineset.lines))

        entry.state = RUNNING
        window._on_file_done(path, "", "", 0, {})
        self.assertEqual([], list(getattr(entry, "live", [])))
        self.assertEqual([], window.lineset.lines)

    def test_the_engine_passes_the_cue_callback_through(self):
        seen = {}

        def fake_process_one(video, settings, job, on_status, on_progress, on_cue=None, batch=None):
            seen["on_cue"] = on_cue
            if on_cue is not None:
                on_cue(0.0, 1.0, "one")
            return "", "", [], 0

        original = engine._vc.process_one
        engine._vc.process_one = fake_process_one
        try:
            calls = []
            engine.process_one("x.mp4", {}, {}, lambda *a: None,
                               lambda *a: None, on_cue=lambda *a: calls.append(a))
        finally:
            engine._vc.process_one = original
        self.assertIsNotNone(seen.get("on_cue"))
        self.assertEqual([(0.0, 1.0, "one")], calls)

    def test_a_live_row_cannot_be_edited_and_exposes_no_undo(self):
        """السطور الحية للقراءة بس: تعديلها كان بيتوه أول ما الملف الحقيقي يوصل."""
        fake = FakeEngine()
        lines = LineSet(fake)
        lines.show_live([(0.0, 1.0, "one")])
        self.assertTrue(lines.live)
        self.assertFalse(lines.set_text(0, "typed over"))
        self.assertFalse(lines.set_time(0, "end", 5.0))
        self.assertFalse(lines.can_undo())
        self.assertFalse(lines.can_redo())
        self.assertFalse(lines.delete_rows([0]))
        self.assertEqual("one", lines.lines[0].text)

    def test_editing_opens_again_when_the_real_subtitle_loads(self):
        fake = FakeEngine()
        lines = LineSet(fake)
        lines.show_live([(0.0, 1.0, "one")])
        path = os.path.join(fake.tmp, "final.srt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\none\n")
        lines.load(path)
        self.assertFalse(lines.live)
        self.assertTrue(lines.set_text(0, "edited"))
        self.assertEqual("edited", lines.lines[0].text)

    def test_the_editor_refuses_typing_while_the_rows_are_live(self):
        _engine, window = self.make()
        path = make_video(window.engine.tmp, "clip.mp4")
        window.add_paths([path])
        entry = window.batch.files[0]
        entry.state = RUNNING
        window.show_file(0)
        window._on_partial(path, [(0.0, 1.0, "live row")])
        self.app.processEvents()
        self.assertEqual(QtWidgets.QAbstractItemView.NoEditTriggers,
                         window.workspace.lines.view.editTriggers(),
                         "the editor still accepts typing on a live row")
        self.assertFalse(window.lineset.set_text(0, "typed over"))

    def test_show_live_never_arms_the_autosave(self):
        fake = FakeEngine()
        lines = LineSet(fake)
        lines.load("")
        lines.show_live([(0.0, 1.0, "one")])
        self.assertFalse(lines._dirty)
        self.assertFalse(lines._timer.isActive())


if __name__ == "__main__":
    unittest.main()

