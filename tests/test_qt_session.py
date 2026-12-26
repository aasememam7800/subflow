# -*- coding: utf-8 -*-
"""الوقوف لما نسخة تانية تاخد الجلسة: رسالة واحدة، إلغاء زي الزرار، وقفل."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtWidgets

import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine
from qt_teardown import destroy  # noqa: E402
import brand


class SessionStandDownTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self):
        engine = FakeEngine({})
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        return engine, window

    def _catch_messages(self):
        shown = []
        real = QtWidgets.QMessageBox.information

        def fake(parent, title, text, *args, **kwargs):
            shown.append(text)
            return QtWidgets.QMessageBox.Ok

        QtWidgets.QMessageBox.information = staticmethod(fake)
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real))
        # سؤال «فيه تعديلات مش محفوظة» مش جزء من الاختبار: بنرد «آه» عشان ما يعلّقش
        real_question = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: QtWidgets.QMessageBox.Yes)
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "question", real_question))
        return shown

    def test_nothing_happens_while_the_session_is_ours(self):
        engine, window = self.make()
        shown = self._catch_messages()
        window._watch_session()
        self.assertEqual(shown, [])
        self.assertFalse(window._standing_down)
        self.assertTrue(window.session_timer.isActive())

    def test_a_taken_session_closes_the_window_and_says_it_once(self):
        engine, window = self.make()
        engine.session_is_lost = True
        shown = self._catch_messages()
        window._watch_session()
        window._watch_session()          # بعد ما وقفنا: مفيش رسالة تانية
        self.assertTrue(window._standing_down)
        self.assertFalse(window.session_timer.isActive())
        self.assertEqual(len(shown), 1, shown)
        self.assertIn(brand.say("Another copy of {product} took over"), shown[0])
        self.assertIn("files on the disk were not changed", shown[0])
        self.assertFalse(window.isVisible())

    def test_stand_down_cancels_the_run_the_way_the_button_does(self):
        engine, window = self.make()
        engine.session_is_lost = True
        cancelled = []

        def cancel():
            window.busy = False
            cancelled.append("cancel")

        window.busy = True
        window.cancel = cancel
        asked = []
        window.ask_quit = lambda: asked.append(1) or True
        shown = self._catch_messages()
        window._watch_session()
        self.assertEqual(cancelled, ["cancel"], "the run was not cancelled")
        self.assertEqual(asked, [], "the user was asked instead of just stopping")
        self.assertEqual(len(shown), 1)

    def test_edits_are_flushed_before_the_window_closes(self):
        """مفيش زرار حفظ: أي تعديل بيتكتب لوحده قبل القفل."""
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "clip.srt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n")
        window.lineset.load(path)
        window.lineset.set_text(0, "edited")
        window.close()
        self.assertTrue(engine.saved)
        self.assertIn("edited", open(path, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
