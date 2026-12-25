# -*- coding: utf-8 -*-
"""فحص المساحة اللي بيفشل مش «مساحة كفاية».

ثلاث نسخ من نفس العيب: `_space_is_enough` في نافذة الشاشة الواحدة، ومسار
المتابعة (`_WatchHost.start_watched`)، والصفحة القديمة في `pages.py`. كلها
كانت `except Exception: return True` / `enough = True`، والتشغيل بيكمّل على
تخمين ويموت عند الكتابة بعد ساعات شغل.
"""
import unittest
from unittest import mock

from test_qt import HAVE_QT, WorkspaceFixture


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class AnUnknownSpaceCheckStopsTheRun(WorkspaceFixture, unittest.TestCase):
    def test_the_window_does_not_start_a_run_on_an_unknown_space(self):
        from PySide6 import QtWidgets
        from subflow_qt.strings import tr
        engine, window = self.make(lang="en")
        _folder, paths = self.files("one.mp4")
        window.add_paths(paths)

        def broken(*_args, **_kwargs):
            raise OSError("the disk could not be read")

        engine.preflight = broken
        shown = []
        with mock.patch.object(QtWidgets.QMessageBox, "warning",
                               side_effect=lambda *args, **kwargs: shown.append(args)):
            enough = window._space_is_enough([paths[0]], dict(window.settings))
        self.assertFalse(enough, "an unknown space answer was read as enough space")
        self.assertTrue(shown, "the run stopped without saying why")
        self.assertEqual(shown[0][1:], (tr("space_title"), tr("space_check_failed")))

    def test_a_watch_handoff_records_the_failure_instead_of_running(self):
        engine, window = self.make(lang="en")
        _folder, paths = self.files("one.mp4")
        outcomes = []
        window.watch_host.watchedOutcome.connect(
            lambda *args: outcomes.append(args))

        def broken(*_args, **_kwargs):
            raise OSError("the disk could not be read")

        engine.preflight = broken
        started = window.watch_host.start_watched(paths[0], "signature")
        self.assertFalse(started, "the hand-off started a run on an unknown space answer")
        self.assertEqual([item[2] for item in outcomes], ["watch_space_unknown"],
                         "the watch log never learned the run did not start: %r" % (outcomes,))

    def test_the_older_page_stops_too(self):
        """نفس السطر في `TranscribePage`، بيتقاس من غير بناء الصفحة كلها."""
        from PySide6 import QtWidgets
        from subflow_qt.pages import TranscribePage
        from subflow_qt.strings import tr

        class Status(object):
            def __init__(self):
                self.text = ""

            def setText(self, value):
                self.text = value

        page = TranscribePage.__new__(TranscribePage)
        page.status = Status()
        page.engine = mock.Mock()
        page.engine.log_exception = lambda *args: None
        page.preflight = mock.Mock(side_effect=OSError("the disk could not be read"))
        self.assertFalse(page._space_is_enough(),
                         "the older page still starts a run on an unknown space answer")
        self.assertEqual(page.status.text, tr("space_check_failed"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
