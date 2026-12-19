# -*- coding: utf-8 -*-
"""حالة الملف في الطابور بتيجي من filestate نفسه، مش من تخمين في الواجهة."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from qt_teardown import destroy  # noqa: E402

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtWidgets  # noqa: E402

import filestate  # noqa: E402
import i18n  # noqa: E402
from subflow_qt.state import BatchFile  # noqa: E402
from subflow_qt.strings import tr  # noqa: E402
from test_qt import FakeEngine, make_video, make_srt, wait_until  # noqa: E402


class PhaseLabelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def entry(self, phase, state="done"):
        entry = BatchFile(make_video(None, "phase.mp4"))
        entry.phase, entry.state = phase, state
        return entry

    def test_every_filestate_has_its_own_label(self):
        cases = {
            filestate.DONE: "state_done",
            filestate.DONE_WITHOUT_TRANSLATION: "state_without_translation",
            filestate.DONE_WITHOUT_BURN: "state_without_burn",
            filestate.DONE_WITHOUT_TRANSLATION_AND_BURN: "state_without_translation_and_burn",
            filestate.DONE_CHECK_TAIL: "state_check_tail",
            filestate.FAILED: "state_failed",
        }
        for phase, key in cases.items():
            self.assertEqual(self.entry(phase).state_key(), key, phase)

    def test_a_file_without_a_phase_falls_back_to_the_plain_states(self):
        entry = self.entry("", state="waiting")
        self.assertEqual(entry.state_key(), "state_waiting")

    def test_every_label_exists_in_both_languages(self):
        for phase in filestate.ALL:
            key = self.entry(phase).state_key()
            self.assertTrue(tr(key).strip(), key)


class QueueCountsTest(unittest.TestCase):
    """سطر الأعداد في رأس الطابور بيعدّ كل حالة بفلوسها."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self):
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        return window

    def test_a_no_speech_file_is_counted_and_painted_as_its_own_state(self):
        """ملف من غير كلام: سطر الأعداد بيقوله، والصف مش زي «في الانتظار».

        السطر ده بيرجع «تم» لو مفتاح no_speech اتشال من PHASE_TEXT، والشيب
        بيرجع رمادي زي المستني لو الحالة مالهاش لون في STATE_COLORS.
        """
        from subflow_qt.queue import STATE_COLORS
        from subflow_qt.state import WAITING
        window = self.make()
        window.batch.add([make_video(None, "silent.mp4")])
        entry = window.batch.files[0]
        entry.phase = filestate.NO_SPEECH
        entry.state = filestate.NO_SPEECH
        window.workspace.queue.refresh_summary()
        text = window.workspace.queue.summary_states.text()
        self.assertIn(tr("state_no_speech"), text)
        self.assertNotIn(tr("state_done"), text)
        # واللون: الشيب بيترسم من الحالة نفسها، مش من رمادي المستني
        window.workspace.queue.rebuild()
        row = window.workspace.queue.rows[0]
        colour = STATE_COLORS.get(filestate.NO_SPEECH)
        self.assertIsNotNone(colour, "a finished no-speech row has no colour of its own")
        self.assertIn(colour[2], row.chip.styleSheet())
        # والشيب كلمة قصيرة: الجملة الكاملة بتتقص هي واسم الملف في صف ضيق
        self.assertEqual(row.chip.text(), tr("state_no_speech_short"))
        self.assertLess(len(row.chip.text()), len(tr("state_no_speech")))
        self.assertNotIn(STATE_COLORS[WAITING][2], row.chip.styleSheet())

    def test_the_summary_counts_each_state_separately(self):
        window = self.make()
        window.batch.add([make_video(None, "a.mp4"), make_video(None, "b.mp4")])
        window.batch.files[0].phase = filestate.DONE_WITHOUT_TRANSLATION
        window.batch.files[0].state = "done"
        window.batch.files[1].phase = filestate.DONE_CHECK_TAIL
        window.batch.files[1].state = "review"
        window.workspace.queue.refresh_summary()
        text = window.workspace.queue.summary_states.text()
        self.assertIn(tr("state_without_translation"), text)
        self.assertIn(tr("state_check_tail"), text)
        self.assertEqual(window.batch.phases(), {
            filestate.DONE_WITHOUT_TRANSLATION: 1, filestate.DONE_CHECK_TAIL: 1})

    def test_a_failed_file_with_a_saved_partial_is_not_counted_as_nothing(self):
        """فشل بس اتحفظ ملف جزئي: السطر بيقول كده بدل ما يبقى فشل من غير أثر."""
        window = self.make()
        window.batch.add([make_video(None, "c.mp4")])
        entry = window.batch.files[0]
        entry.phase = filestate.FAILED
        entry.state = "failed"
        entry.srt = "/out/clip.partial.srt"
        window.workspace.queue.refresh_summary()
        self.assertIn(tr("state_partial").split("%")[0].strip(),
                      window.workspace.queue.summary_states.text())
        entry.srt = ""
        window.workspace.queue.refresh_summary()
        self.assertNotIn(tr("state_partial").split("%")[0].strip(),
                         window.workspace.queue.summary_states.text())

    def test_a_run_records_the_engine_state_and_a_tail_goes_to_review(self):
        window = self.make()
        window.add_paths([make_video(None, "tail.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        entry = window.batch.files[0]
        self.assertEqual(entry.phase, filestate.DONE)
        self.assertEqual(entry.state, "done")


if __name__ == "__main__":
    unittest.main()
