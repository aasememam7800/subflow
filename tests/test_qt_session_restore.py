# -*- coding: utf-8 -*-
"""إعادة الفتح من نافذة حقيقية: الطابور والسطور بيرجعوا، ومفيش شغل بيبدأ لوحده.

اختبارات session_store بتثبت إن الملف بيروح وييجي. الاختبارات دي بتثبت إن
النافذة نفسها بتكتبه وقت القفل وبتقراه وقت الفتح — ولو الاتنين دول مش موجودين،
كل اختبارات الملف بتفضل خضر والمستخدم لسه بيضيّع طابوره.

كل محرك اختبار بياخد مجلد بيانات لوحده (logs جوه مجلد)، لأن ملف الجلسة بيتحط
جنب logs: من غير العزل ده اختبار كان بيسترجع طابور اختبار تاني.
"""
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

from PySide6 import QtGui, QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt.state import RUNNING, WAITING  # noqa: E402
from subflow_qt.window import MainWindow  # noqa: E402
from test_qt import FakeEngine, make_video  # noqa: E402
from qt_teardown import destroy  # noqa: E402


class SessionRestoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def data_dir(self):
        """مجلد بيانات للبرنامج، ومعه logs: ملف الجلسة بيتحط جنبه."""
        folder = tempfile.mkdtemp()
        logs = os.path.join(folder, "logs")
        os.makedirs(logs)
        return folder, logs

    def make(self, logs, videos=None):
        i18n.set_language("en")
        fake = FakeEngine(folder=logs)
        values = fake.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(destroy, window)
        return fake, window

    def test_closing_writes_the_session_and_reopening_brings_it_back(self):
        folder, logs = self.data_dir()
        fake, window = self.make(logs)
        first = make_video(folder, "one.mp4")
        second = make_video(folder, "two.mp4")
        window.add_paths([first, second])
        window.batch.files[0].state = RUNNING
        window.batch.files[0].live = [(0.0, 1.0, "half a line")]

        path = window.session_path()
        self.assertFalse(os.path.exists(path), "a session was written before closing")
        self.assertTrue(window.save_session(), "closing did not write the session")
        self.assertTrue(os.path.exists(path))

        _fresh, again = self.make(logs)
        self.assertEqual([first, second], [entry.path for entry in again.batch.files])
        self.assertEqual([(0.0, 1.0, "half a line")], again.batch.files[0].live,
                         "the lines that were on screen did not come back")
        self.assertEqual(WAITING, again.batch.files[0].state,
                         "a file that was running came back running")

    def test_the_close_path_itself_writes_the_session(self):
        """الاختبار اللي بيمسك العيب: قفل النافذة هو اللي بيكتب الملف."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs)
        window.add_paths([make_video(folder, "one.mp4")])
        path = window.session_path()
        self.assertFalse(os.path.exists(path))

        window._close_app(QtGui.QCloseEvent())

        self.assertTrue(os.path.exists(path), "closing the window wrote no session")
        _fresh, again = self.make(logs)
        self.assertEqual(1, len(again.batch.files))

    def test_restoring_starts_no_work(self):
        folder, logs = self.data_dir()
        fake, window = self.make(logs)
        window.add_paths([make_video(folder, "one.mp4")])
        window.batch.files[0].state = RUNNING
        window.save_session()

        fresh, again = self.make(logs)
        self.app.processEvents()
        self.assertFalse(again.is_busy())
        self.assertEqual([], list(fresh.calls), "restore started a job")

    def test_a_corrupt_session_opens_empty_and_stays_on_disk(self):
        _folder, logs = self.data_dir()
        _fake, window = self.make(logs)
        path = window.session_path()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        _fresh, again = self.make(logs)
        self.assertEqual([], list(again.batch.files))
        self.assertTrue(os.path.exists(path), "the unreadable session file was deleted")

    def test_a_file_that_is_gone_is_not_put_back(self):
        folder, logs = self.data_dir()
        _fake, window = self.make(logs)
        keep = make_video(folder, "keep.mp4")
        gone = make_video(folder, "gone.mp4")
        window.add_paths([keep, gone])
        window.save_session()
        os.remove(gone)

        _fresh, again = self.make(logs)
        self.assertEqual([keep], [entry.path for entry in again.batch.files])


if __name__ == "__main__":
    unittest.main()
