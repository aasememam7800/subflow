# -*- coding: utf-8 -*-
"""A start is refused while a run is already going, and the refusal is not silent.

The transcribe page refuses to start when it is busy or when something else in
the app has locked it (a translation or a burn). That flag pair is the only
thing that keeps two runs out of the same work folder, so the refusal is a
behaviour a person depends on: pressing start again must not open a second run
over the first one.

This file asserts the behaviour through the page's own door (start), not the
button state and not the internals, and it does not change pages.py.
"""
import shutil
import tempfile
import unittest

from test_qt import HAVE_QT, FakeEngine, destroy, make_video

import tkstub  # noqa: E402

tkstub.install()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class AStartIsRefusedWhileARunIsGoing(unittest.TestCase):
    def setUp(self):
        from test_qt import QtWidgets
        from subflow_qt.pages import TranscribePage

        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        self.folder = tempfile.mkdtemp(prefix="subflow-start-")
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.engine = FakeEngine(folder=self.folder)
        self.page = TranscribePage(self.engine, self.engine.load_settings())
        self.addCleanup(destroy, self.page)
        self.page.queue = [make_video(self.folder, "a.mp4")]
        self.started = []
        self.page._start_run = lambda *args, **kwargs: self.started.append(args)

    def test_a_second_start_is_refused_while_the_page_is_busy(self):
        self.page.busy = True
        self.page.start()
        self.assertEqual(self.started, [],
                         "a second start opened a run while the first was still going")

    def test_a_start_is_refused_while_another_page_holds_the_lock(self):
        """القفل هو اللي بيمنع تفريغ وفيه ترجمة أو حرق شغالين في نفس الوقت."""
        self.page.locked = True
        self.page.start()
        self.assertEqual(self.started, [],
                         "a start opened a run while another part of the app was working")

    def test_a_start_goes_ahead_when_nothing_is_running(self):
        """الضابط: لو ده فشل، الاتنين اللي فوق بيعدّوا على صفحة ما بتبدأش أصلًا."""
        self.page.busy = False
        self.page.locked = False
        self.page.start()
        self.assertEqual(len(self.started), 1,
                         "start did nothing when the page was free: the refusals above "
                         "would pass on a page that never starts")


if __name__ == "__main__":
    unittest.main()
