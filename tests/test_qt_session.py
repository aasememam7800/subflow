# -*- coding: utf-8 -*-
"""الوقوف لما نسخة تانية تاخد الجلسة: رسالة واحدة، إلغاء زي الزرار، وقفل."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from qtpump import pump
from PySide6 import QtWidgets

import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine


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
        window.show_page(window.transcribe)
        pump(self.app)
        self.addCleanup(window.close)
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
        self.assertIn("Another copy of SubFlow took over", shown[0])
        self.assertIn("files on the disk were not changed", shown[0])
        self.assertFalse(window.isVisible())

    def test_stand_down_cancels_the_run_the_way_the_button_does(self):
        engine, window = self.make()
        engine.session_is_lost = True
        page = window.transcribe
        state = {"busy": True}
        cancelled = []

        def cancel():
            state["busy"] = False
            cancelled.append("cancel")

        page.is_busy = lambda: state["busy"]
        page.cancel = cancel
        page.wait_for_thread = lambda ms: True
        asked = []
        window.ask_quit = lambda: asked.append(1) or True
        shown = self._catch_messages()
        window._watch_session()
        self.assertEqual(cancelled, ["cancel"], "the run was not cancelled")
        self.assertEqual(asked, [], "the user was asked instead of just stopping")
        self.assertEqual(len(shown), 1)

    def test_unsaved_edits_are_named_in_the_message(self):
        engine, window = self.make()
        engine.session_is_lost = True
        window.editor.has_unsaved = lambda: True
        shown = self._catch_messages()
        window._watch_session()
        self.assertEqual(len(shown), 1)
        self.assertIn("had not saved", shown[0])


if __name__ == "__main__":
    unittest.main()
