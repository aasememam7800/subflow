# -*- coding: utf-8 -*-
"""تنضيف الخيط بيتنفّذ على خيط الواجهة، مش على الخيط اللي بيقفل.

`thread.finished` بتتبعت من الخيط العامل، وربطها بـlambda بلا receiver بينفّذ
الدالة في نفس الخيط اللي بعت الإشارة. فالتنضيف - اللي بيمسح الويدجت، وبيستنى
الخيط على نفسه في release_thread، وبيكمّل قفل معلّق بيلمس QWidget - كان بيحصل
على خيط التفريغ. النتيجة: wait() على نفسه، وويدجت بيتلمس من غير خيط الواجهة.

الاختبار ده بيدخل من الباب اللي العيب بيدخل منه: تشغيل حقيقي بينتهي، وبنسجّل
الخيط اللي `_cleanup_thread` اتنفّذ عليه. مش بديل عن العيب - ده العيب نفسه.
"""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import test_qt  # noqa: E402
from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402

if HAVE_QT:
    from PySide6 import QtCore  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ThreadCleanupAffinityTest(WorkspaceFixture, unittest.TestCase):
    def test_the_cleanup_of_a_finished_thread_runs_on_the_ui_thread(self):
        _engine, window = self.make(behavior={}, lang="en")
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "one.mp4")
        window.add_paths([clip])

        ui_thread = QtCore.QThread.currentThread()
        seen = []
        original = window._cleanup_thread

        def spy(thread, worker_):
            seen.append(QtCore.QThread.currentThread())
            original(thread, worker_)

        window._cleanup_thread = spy
        self.assertTrue(window.start_batch(), "the batch did not start")

        deadline = time.time() + 60
        while time.time() < deadline and not seen:
            self.app.processEvents()
            time.sleep(0.01)

        self.assertTrue(seen, "the worker finished but the cleanup never ran")
        self.assertIs(
            seen[0], ui_thread,
            "the thread cleanup ran on the worker thread, not the UI thread: "
            "it waits for the thread on itself and touches widgets from a "
            "thread that does not own them")

    def test_the_thread_is_released_after_its_own_finish_signal(self):
        # الوجه التاني للعيب نفسه: release_thread من داخل الخيط بترجع False،
        # فالـQThread بيفضل في القايمة بدل ما يتحرّر.
        from subflow_qt import worker as worker_module
        _engine, window = self.make(behavior={}, lang="en")
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "one.mp4")
        window.add_paths([clip])
        graveyard_before = len(worker_module._GRAVEYARD)
        self.assertTrue(window.start_batch())

        deadline = time.time() + 60
        while time.time() < deadline and window.thread is not None:
            self.app.processEvents()
            time.sleep(0.01)

        self.assertIsNone(window.thread, "the finished thread was never cleaned up")
        self.assertEqual(
            len(worker_module._GRAVEYARD), graveyard_before,
            "a finished thread was parked in the graveyard instead of released: "
            "release_thread waited for the thread from inside itself")


if __name__ == "__main__":
    unittest.main(verbosity=2)
