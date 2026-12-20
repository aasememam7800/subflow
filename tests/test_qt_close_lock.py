# -*- coding: utf-8 -*-
"""القفل: X بيقفل الشغل والقفل مع بعض، والطابور والسطور بيرجعوا بعد كده.

العيب اللي الاختبارات دي بتمسكه: النافذة كانت بتستنى العامل ٨ ثواني وبعدين
تقول «استنى وحاول تاني» وتفضل مفتوحة. المستخدم كان بيقتل العملية، وملف الجلسة
يفضل باسم عملية ميتة (أو متجمّدة)، فالفتحة اللي بعدها تلاقي «نسخة مفتوحة» ومفيش
نافذة - النسخة الشبح - والطابور والسطور يضيعوا لأن مفيش حاجة اتحفظت.

القاعدة اللي بيتأكدوا منها: القفل بيقفل. العامل بيتوقف (أو بيتقطع أمره)،
والمفات بيتحفظوا، والقفل بيتفك، والعملية ما تفضلش عايشة.
"""
import os
import sys
import tempfile
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtGui, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

import test_qt  # noqa: E402
from subflow_qt import window as window_module  # noqa: E402
from subflow_qt.state import RUNNING, WAITING  # noqa: E402


class FakeProc(object):
    """الأمر الجاري (ffmpeg) اللي العامل مستنيه."""

    def __init__(self, on_stop):
        self.on_stop = on_stop
        self.stopped = False

    def terminate(self):
        self.stopped = True
        self.on_stop()

    def kill(self):
        self.terminate()


class StubbornEngine(test_qt.FakeEngine):
    """عامل مش بيسمع الإلغاء: بيقف بس لما الأمر اللي في إيده يتقطع.

    ده نفس شكل المحرك وهو في خطوة طويلة: الإلغاء علامة بتتقرا بين الخطوات،
    ومفيش خطوة بتقراها وهي شغالة.
    """

    def __init__(self, folder=None, wedged=False):
        super(StubbornEngine, self).__init__(folder=folder)
        self.wedged = bool(wedged)
        self.started = threading.Event()
        self.release = threading.Event()
        self.proc = None

    def new_job(self):
        job = {"cancel": threading.Event(), "proc": None}
        if not self.wedged:
            self.proc = FakeProc(self.release.set)
            job["proc"] = self.proc
        return job

    def process_one(self, video, settings, job, on_status, on_progress, on_cue=None):
        self.calls.append((video, dict(settings)))
        on_status("Working on " + os.path.basename(video))
        self.started.set()
        self.release.wait(20)
        if job["cancel"].is_set():
            raise self.Cancelled()
        raise RuntimeError("the test never let this finish")


class SlowEngine(test_qt.FakeEngine):
    """عامل بيسمع الإلغاء: زي process_one الحقيقي بين خطواته."""

    def __init__(self, folder=None):
        super(SlowEngine, self).__init__(folder=folder)
        self.started = threading.Event()

    def process_one(self, video, settings, job, on_status, on_progress, on_cue=None):
        self.calls.append((video, dict(settings)))
        on_status("Working on " + os.path.basename(video))
        self.started.set()
        for step in range(600):
            if job["cancel"].is_set():
                raise self.Cancelled()
            on_progress(step % 90, "0:10", "step", False)
            time.sleep(0.01)
        raise RuntimeError("the test never let this finish")


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class CloseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def setUp(self):
        self.i18n.set_language("en")
        self.saved = (window_module.CLOSE_GRACE_MS, window_module.CLOSE_FORCE_MS)
        window_module.CLOSE_GRACE_MS = 400
        window_module.CLOSE_FORCE_MS = 1500
        self.addCleanup(self._restore_grace)

    def _restore_grace(self):
        window_module.CLOSE_GRACE_MS, window_module.CLOSE_FORCE_MS = self.saved

    def data_dir(self):
        folder = tempfile.mkdtemp()
        logs = os.path.join(folder, "logs")
        os.makedirs(logs)
        return folder, logs

    def make(self, logs, engine_class=test_qt.FakeEngine, **kwargs):
        from subflow_qt.window import MainWindow
        fake = engine_class(folder=logs, **kwargs)
        values = fake.load_settings()
        values["ui_language"] = "en"
        self.theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        window.ask_quit = lambda: True
        self.addCleanup(window.close)
        return fake, window

    def wait_started(self, fake, window, seconds=5.0):
        deadline = time.time() + seconds
        while time.time() < deadline and not fake.started.is_set():
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(fake.started.is_set(), "the worker never started")

    def wait_state(self, window, state, seconds=5.0):
        """بيستنى إشارة الملف تتحوّل على الواجهة، مش على الخيط بس."""
        deadline = time.time() + seconds
        while time.time() < deadline and window.batch.files[0].state != state:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual(state, window.batch.files[0].state,
                         "the first file never reached %s" % state)

    def close(self, window):
        event = QtGui.QCloseEvent()
        window._close_app(event)
        self.app.processEvents()
        return event

    # ---------------------------------------------------------------- وسط الشغل
    def test_a_close_mid_work_stops_the_worker_and_writes_the_session(self):
        folder, logs = self.data_dir()
        fake, window = self.make(logs, SlowEngine)
        clip = test_qt.make_video(folder, "one.mp4")
        window.add_paths([clip])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.assertTrue(window.is_busy())
        path = window.session_path()

        event = self.close(window)

        self.assertTrue(event.isAccepted(), "the close was refused while a job was running")
        self.assertFalse(window.is_busy(), "the worker was still running after the close")
        self.assertTrue(os.path.exists(path), "closing mid-work wrote no session")
        self.assertTrue(getattr(fake, "lock_released", False),
                        "the session lock was left behind")
        self.assertFalse(getattr(fake, "exited", None),
                         "the window exited hard with a worker that stops on cancel")

    def test_a_close_with_a_full_queue_brings_every_file_back(self):
        """قفل بطابور مليان وشغل شغال: كل الملفات ترجع، واللي كان شغال يستنى."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, SlowEngine)
        clips = [test_qt.make_video(folder, "part%d.mp4" % index) for index in range(6)]
        window.add_paths(clips)
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        # السطور الحية بتتحط بعد ما الملف يبدأ: _on_file_started بيفضيها لحظة
        # البداية (سطور الملف اللي قبله مش سطوره)، والاختبار كان بيحطها قبل
        # start_batch وبيعتمد على إن الإشارة ما وصلتش لسه - ترتيب بيتغيّر
        # مع أي تغيير في بناء النافذة.
        self.wait_state(window, RUNNING)
        window.batch.files[0].live = [(0.0, 1.0, "half a line")]

        self.close(window)

        _fresh, again = self.make(logs)
        self.app.processEvents()
        self.assertEqual([os.path.abspath(path) for path in clips],
                         [os.path.abspath(entry.path) for entry in again.batch.files],
                         "the queue did not come back whole")
        self.assertEqual(WAITING, again.batch.files[0].state,
                         "a file that was running came back running")
        self.assertEqual([(0.0, 1.0, "half a line")], again.batch.files[0].live,
                         "the lines that were on screen did not come back")
        self.assertFalse(again.is_busy(), "reopening started a job on its own")

    # ---------------------------------------------------------------- الأمر الجاري
    def test_a_worker_that_ignores_the_cancel_is_stopped_by_cutting_its_command(self):
        """الإلغاء لوحده ما بيكفيش: الأمر اللي في إيد العامل بيتقطع."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine)
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)

        event = self.close(window)

        self.assertTrue(event.isAccepted(), "the close was refused")
        self.assertTrue(fake.proc is not None and fake.proc.stopped,
                        "the running command was not stopped")
        self.assertFalse(getattr(fake, "exited", None),
                         "the window exited hard although cutting the command was enough")
        self.assertFalse(window.is_busy(), "the worker survived the close")

    def test_a_worker_that_cannot_be_stopped_does_not_hold_the_window(self):
        """عامل متجمّد: النافذة بتقفل والقفل بيتفك، والعملية بتخرج."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine, wedged=True)
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.addCleanup(fake.release.set)

        event = self.close(window)

        self.assertTrue(event.isAccepted(), "a wedged worker kept the window open")
        self.assertTrue(getattr(fake, "lock_released", False),
                        "the session lock was left behind by a wedged worker")
        self.assertEqual(0, getattr(fake, "exited", None),
                         "the process was not told to exit")
        fake.release.set()
        window.wait_for_thread(3000)


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class SessionLossTest(unittest.TestCase):
    """النسخة اللي خدت الجلسة: الرسالة بتقول الحقيقة عن التعديلات."""

    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def test_unsaved_edits_are_named_when_the_session_is_lost(self):
        """القفل كان بيقرا اسم مش موجود (dirty بدل has_unsaved)، فالرسالة دايمًا
        بتقول «اللي على الجهاز زي ما هو» حتى لو فيه كتابة هتضيع."""
        from subflow_qt.window import MainWindow
        self.i18n.set_language("en")
        folder = tempfile.mkdtemp()
        logs = os.path.join(folder, "logs")
        os.makedirs(logs)
        fake = test_qt.FakeEngine(folder=logs)
        fake.session_is_lost = True
        values = fake.load_settings()
        values["ui_language"] = "en"
        self.theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(window.close)
        subtitle = os.path.join(folder, "lines.srt")
        with open(subtitle, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
        window.lineset.load(subtitle)
        window.lineset._dirty = True
        shown = []
        real = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = staticmethod(
            lambda *args, **kwargs: shown.append(args[-1]))
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real))

        window._watch_session()

        self.assertTrue(shown, "the lost session said nothing")
        from subflow_qt.strings import tr
        self.assertIn(tr("session_lost_unsaved"), shown[0],
                      "unsaved edits were reported as safely on disk")


if __name__ == "__main__":
    unittest.main()
