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
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtGui, QtWidgets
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

    def process_one(self, video, settings, job, on_status, on_progress, on_cue=None, batch=None):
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

    def process_one(self, video, settings, job, on_status, on_progress, on_cue=None, batch=None):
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
        # اللغة اللي الاختبار محتاجها، واللي كانت موجودة بترجع في الآخر: الجلسة
        # دي كانت بتسيب en وراها، وأي ملف بعده بيفترض العربي كان بيفشل حسب
        # ترتيب التشغيل - عيب بيظهر أول ما حد يعيد توزيع الشاردات
        self.addCleanup(self.i18n.set_language, self.i18n.language())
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

    def wait_for(self, predicate, seconds=20.0):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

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

    def wait_busy(self, window, seconds=5.0):
        """الشغل بدأ فعلًا: الحالة بتتغيّر بإشارة، فمش مضمون إنها وصلت مع started."""
        self.assertTrue(self.wait_for(window.is_busy, seconds),
                        "the window never reported itself busy")

    class PersonClose(QtGui.QCloseEvent):
        """إغلاق جاي من نظام النوافذ: `spontaneous()` بتقول إن بني آدم هو اللي طلب.

        الاختبارات اللي تحت بتوصف مسار المستخدم - القفل، والمهلة، والسؤال - فبتدخل
        من نفس الباب اللي ضغطة X بتدخل منه. القفل البرمجي المجرّد مالوش سؤال،
        وده متغطي لوحده في tests/test_qt_workspace_queue.py.
        """

        def spontaneous(self):
            return True

    def close(self, window, by_a_person=True):
        event = self.PersonClose() if by_a_person else QtGui.QCloseEvent()
        window._close_app(event)
        self.app.processEvents()
        return event

    # ---------------------------------------------------------------- وسط الشغل
    def test_the_language_this_suite_changes_is_put_back(self):
        """اللغة اللي الملف ده بيحطها بترجع زي ما كانت، مش تفضل ورا الجلسة."""
        before = self.i18n.language()
        self.i18n.set_language("ar")
        try:
            self.setUp()
            self.doCleanups()
            self.assertEqual(self.i18n.language(), "ar",
                             "the suite left its own language behind for the next file")
        finally:
            self.i18n.set_language(before)

    def test_a_close_mid_work_stops_the_worker_and_writes_the_session(self):
        folder, logs = self.data_dir()
        # عامل مش بيسمع الإلغاء: الحالة «بيقفل» تفضل موجودة لحد ما يوقف،
        # فبنشوفها. الاختبار ده بيغطي الحالة دي بس: عامل بيسمع الإلغاء
        # بيسيب الحالة «بيقفل» على طول، والاختبار ده ما بيثبتش حاجة عنها.
        fake, window = self.make(logs, StubbornEngine)
        self.addCleanup(fake.release.set)
        clip = test_qt.make_video(folder, "one.mp4")
        window.add_paths([clip])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.wait_busy(window)
        path = window.session_path()

        event = self.close(window)

        # القفل ما بيستناش على خيط الواجهة: الضغطة بترجع، والقفل بيكمّل لوحده
        self.assertFalse(event.isAccepted(), "the close was accepted synchronously")
        self.assertTrue(window._close_pending, "no pending close was started")
        self.assertTrue(os.path.exists(path), "closing mid-work wrote no session")
        fake.release.set()                            # الشغل وقف
        self.assertTrue(self.wait_for(lambda: not window._close_pending),
                        "the pending close never finished after the work stopped")
        self.assertFalse(window.is_busy(), "the worker was still running after the close")
        self.assertTrue(getattr(fake, "lock_released", False),
                        "the session lock was left behind")
        self.assertFalse(getattr(fake, "exited", None),
                         "the window exited hard with a worker that stopped by itself")

    def test_a_quit_the_program_started_stops_the_work_and_writes_the_session(self):
        """خروج برمجي وسط الشغل: مفيش سؤال، والشغل بيتوقف، والجلسة بتتكتب.

        ده اللي بيحصل لما البرنامج يقفل نفسه (`_finish_close` بينادي
        `_request_quit()`)، أو بعد تحديث. قبل الإصلاح كان بيسأل سؤال محدش
        بيجاوبه فيتع hangs؛ وبعد ما اتشال السؤال لازم يبان إن الشغل ما ضاعش
        بصمت: العامل بيوقف، والجلسة مكتوبة، والسبب مكتوب في `closelog`.
        """
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine)
        self.addCleanup(fake.release.set)
        clip = test_qt.make_video(folder, "one.mp4")
        window.add_paths([clip])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.wait_busy(window)
        path = window.session_path()
        asked = []
        window.ask_quit = lambda: asked.append(True) or True

        window._request_quit()

        self.assertEqual(asked, [], "a programmatic quit asked a question nobody answers")
        self.assertTrue(window._close_pending, "no pending close was started")
        self.assertTrue(os.path.exists(path), "a programmatic quit mid-work wrote no session")
        fake.release.set()
        self.assertTrue(self.wait_for(lambda: not window._close_pending),
                        "the pending close never finished after the work stopped")
        self.assertFalse(window.is_busy(), "the worker was still running after the quit")
        self.assertTrue(getattr(fake, "lock_released", False),
                        "the session lock was left behind")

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
        self.assertTrue(self.wait_for(lambda: not window._close_pending),
                        "the pending close never finished, so nothing was written to reopen")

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

    # ------------------------------------------------- القفل ما بيستناش وما بيسيبش نسخة
    def test_a_close_while_busy_never_blocks_the_window_and_finishes_itself(self):
        """X والشغل شغال: الضغطة بترجع فورًا، والنافذة بتقفل لوحدها لما الشغل يقف."""
        from subflow_qt.strings import tr as _tr
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine)
        window.show()
        self.app.processEvents()
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.addCleanup(fake.release.set)

        # Deterministic instead of a race: the handler has to return without
        # pumping the event loop. Processing events here would let the stubborn
        # worker change state underneath the assertions, and on a busy machine
        # a time bound fails without anything in the code being wrong.
        event = QtGui.QCloseEvent()
        pumped = []
        real_process = self.app.processEvents

        def counted(*args, **kwargs):
            pumped.append(1)
            return real_process(*args, **kwargs)

        self.app.processEvents = counted
        started = time.time()
        try:
            window._close_app(event)
        finally:
            self.app.processEvents = real_process
        elapsed = time.time() - started

        self.assertEqual(pumped, [],
                         "the close handler pumped the event loop instead of returning")
        # The bound is a hang guard, not a race: one second is far above any
        # machine this runs on, and it is the only thing that catches a handler
        # that blocks on a lock or a thread join rather than on the event loop.
        self.assertLess(elapsed, 1.0,
                        "closing blocked the GUI thread for a second or more")
        self.assertFalse(event.isAccepted(),
                         "the close was accepted while the worker was still running")
        self.assertTrue(window._close_pending, "no pending close was started")
        self.assertTrue(window.isVisible(), "the window went while the work was running")
        self.assertEqual(window.workspace.lines.strip_text.text(),
                         _tr("close_stopping") % "one.mp4",
                         "the pending state must name the file it is finishing")
        fake.release.set()                            # الشغل وقف
        self.assertTrue(self.wait_for(lambda: not window.isVisible()),
                        "the window did not close itself once the work stopped")

    def test_a_close_during_a_sync_waits_for_it_instead_of_taking_the_thread_down(self):
        """المزامنة مش `busy`، فقفل ما بيستنهاش كان بياخد النافذة وخيطها شغال."""
        class FakeRunner(object):
            """زي راينر المزامنة الحقيقي: الإلغاء علامة، والخيط بيقف لما يشوفها."""

            def __init__(self):
                self.running = True
                self.cancelled = 0

            def is_running(self):
                return self.running

            def cancel(self):
                self.cancelled += 1

            def wait(self, timeout_ms):
                return True

        folder, logs = self.data_dir()
        fake, window = self.make(logs, SlowEngine)
        window.show()
        self.app.processEvents()
        runner = FakeRunner()
        window._sync_runner = runner
        window._syncing = True
        self.addCleanup(lambda: (setattr(window, "_syncing", False),
                                 setattr(window, "_sync_runner", None)))

        event = self.close(window)

        self.assertFalse(event.isAccepted(),
                         "the window closed while the sync thread was still running")
        self.assertTrue(window._close_pending)
        self.assertTrue(window.isVisible())
        runner.running = False
        window._syncing = False
        window._maybe_finish_pending_close()
        self.assertTrue(self.wait_for(lambda: not window.isVisible()),
                        "the pending close did not finish once the sync stopped")

    def test_a_close_that_outlives_the_grace_cuts_the_command_and_asks_once(self):
        """الشغل طول: الأمر اللي في إيد العامل بيتقطع، وبعدها سؤال واحد مش «حاول تاني»."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine)
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.wait_busy(window)
        self.close(window)
        self.assertTrue(window._close_pending)

        asked = []
        window.ask_force_close = lambda: asked.append(True) or True
        window._close_wait_expired()                  # زي ما المؤقت عمل بالظبط

        self.assertEqual(len(asked), 1, "the grace must end in a question, not a dead end")
        self.assertTrue(fake.proc is not None and fake.proc.stopped,
                        "the running command was not cut when the grace expired")
        self.assertTrue(self.wait_for(lambda: not window.isVisible()),
                        "saying close now did not close the window")

    def test_declining_the_force_close_keeps_waiting_and_finishes_when_the_work_stops(self):
        """«استنى» معناها استمر في الانتظار، مش إن القفل اتلغي."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine, wedged=True)
        window.show()
        self.app.processEvents()
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.addCleanup(fake.release.set)
        self.close(window)

        window.ask_force_close = lambda: False
        window._close_wait_expired()

        self.assertTrue(window._close_pending, "declining the question cancelled the close")
        self.assertTrue(window.isVisible(), "the window went although the user said wait")
        fake.release.set()                            # الشغل وقف بعدين
        self.assertTrue(self.wait_for(lambda: not window.isVisible()),
                        "the close did not finish once the work stopped")

    def test_a_force_close_question_with_no_answer_closes_anyway(self):
        """محدش رد على السؤال: البرنامج بيقفل، وإلا عامل متجمّد بيسيب نسخة شبح.

        ده اللي بيحمي من اللي مش قاعد قدام الجهاز، وهو الفرق بين «بنسأل» و
        «بنستنى للأبد».
        """
        from subflow_qt.strings import tr as _tr
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine, wedged=True)
        window.show()
        self.app.processEvents()
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.addCleanup(fake.release.set)
        self.close(window)

        window.ask_force_close = lambda: None          # محدش رد
        window._close_wait_expired()

        self.assertTrue(self.wait_for(lambda: getattr(fake, "exited", None) == 0),
                        "a question nobody answered did not force the exit")
        self.assertTrue(self.wait_for(lambda: not window.isVisible()),
                        "a question nobody answered left the window open on a wedged worker")
        self.assertTrue(getattr(fake, "lock_released", False),
                        "the session lock was left behind when the answer never came")
        self.assertIn("No answer", _tr("close_no_answer"),
                      "the no-answer string must exist in English too")

    # ---------------------------------------------------------------- الأمر الجاري
    def test_a_worker_that_ignores_the_cancel_is_stopped_by_cutting_its_command(self):
        """الإلغاء لوحده ما بيكفيش: الأمر اللي في إيد العامل بيتقطع."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine)
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.wait_busy(window)

        event = self.close(window)
        self.assertFalse(event.isAccepted(), "the close was accepted synchronously")
        self.assertTrue(window._close_pending)
        window.ask_force_close = lambda: True
        window._close_wait_expired()                  # المهلة خلصت

        self.assertTrue(fake.proc is not None and fake.proc.stopped,
                        "the running command was not cut when the grace expired")
        self.assertTrue(self.wait_for(lambda: not window._close_pending),
                        "the pending close never finished")
        self.assertFalse(getattr(fake, "exited", None),
                         "the window exited hard although cutting the command was enough")
        self.assertFalse(window.is_busy(), "the worker survived the close")

    def test_a_force_close_asks_the_translate_page_to_stop(self):
        """القفل الاضطراري بيسأل شغل صفحة الترجمة يقف، ما بيسيبهوش وراه."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine, wedged=True)
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.wait_busy(window)
        self.addCleanup(fake.release.set)
        page = mock.Mock()
        page.is_busy.return_value = True
        window._translate_dialog = mock.Mock(page=page)

        window._force_close("user")

        page.cancel.assert_called_once_with()

    def test_a_force_close_stops_every_worker_the_close_waits_for(self):
        """قايمة واحدة: كل اللي القفل بيستناه هو اللي القفل الاضطراري بيطلبه يقف.

        كانت في قايمتين - واحدة في الانتظار وواحدة في القفل الاضطراري - وأي خيط
        يتزود في واحدة كان بيتنسى في التانية. الاختبار بيسأل `_running_work`
        وبعدين يشوف نفس الحاجات اتطلب منها تقف.
        """
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine, wedged=True)
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.wait_busy(window)
        self.addCleanup(fake.release.set)
        page = mock.Mock()
        page.is_busy.return_value = True
        window._translate_dialog = mock.Mock(page=page)
        burn = mock.Mock()
        burn.is_running.return_value = True
        window._burn_runner = burn

        running = window._running_work()
        window._force_close("user")

        self.assertIn(page, running, "the translate page is not in the one list")
        self.assertIn(burn, running, "the burn runner is not in the one list")
        page.cancel.assert_called_once_with()
        burn.cancel.assert_called()

    def test_the_force_close_keeps_no_list_of_its_own(self):
        """حارس: القفل الاضطراري ما يسمّيش خيوط بنفسه.

        القايمة التانية هي العيب نفسه: خيط يتزود في قايمة الانتظار ويتنسى في
        قايمة الإلغاء. الاختبار بيقرا الكود، لأن أول ما حد يكتب `_burn_runner`
        في `_force_close` تاني، القايمتين رجعوا.
        """
        import inspect
        source = inspect.getsource(window_module.MainWindow._force_close)
        self.assertIn("_running_work()", source,
                      "the force close does not take its workers from the one list")
        for name in ("_burn_runner", "_runner", "_sync_runner", "_translate_dialog"):
            self.assertNotIn(name, source,
                             "the force close names %s itself, so it has a list of its own" % name)

    def test_a_worker_that_cannot_be_stopped_does_not_hold_the_window(self):
        """عامل متجمّد: النافذة بتقفل والقفل بيتفك، والعملية بتخرج."""
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine, wedged=True)
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.addCleanup(fake.release.set)

        event = self.close(window)
        self.assertFalse(event.isAccepted(), "the close was accepted synchronously")
        self.assertTrue(window._close_pending, "no pending close was started")
        window.ask_force_close = lambda: None          # محدش رد على السؤال
        window._close_wait_expired()

        self.assertTrue(self.wait_for(lambda: not window._close_pending),
                        "a wedged worker kept the window open")
        self.assertTrue(getattr(fake, "lock_released", False),
                        "the session lock was left behind by a wedged worker")
        self.assertEqual(0, getattr(fake, "exited", None),
                         "the process was not told to exit")
        fake.release.set()
        window.wait_for_thread(3000)

    def test_a_wedged_worker_and_an_explicit_close_now_closes_the_window(self):
        """عامل متجمّد والمستخدم قال «اقفل دلوقتي»: القفل بيتنفّذ، مش يستنى مؤقت.

        الفرق عن اللي قبله إن ده قرار مش سكوت: الإجابة «اقفل» لازم تقفل
        بنفسها، مش تعتمد على مؤقت مفرد خلص خلاص.
        """
        folder, logs = self.data_dir()
        fake, window = self.make(logs, StubbornEngine, wedged=True)
        window.show()
        self.app.processEvents()
        window.add_paths([test_qt.make_video(folder, "one.mp4")])
        self.assertTrue(window.start_batch())
        self.wait_started(fake, window)
        self.addCleanup(fake.release.set)

        event = self.close(window)
        self.assertFalse(event.isAccepted(), "the close was accepted synchronously")
        self.assertTrue(window._close_pending, "no pending close was started")

        closes = []

        class _CloseSpy(QtCore.QObject):
            def eventFilter(self, obj, event):
                if event.type() == QtCore.QEvent.Close:
                    closes.append(True)
                return False

        spy = _CloseSpy()
        window.installEventFilter(spy)
        window.ask_force_close = lambda: True          # المستخدم قال اقفل دلوقتي
        window._close_wait_expired()

        self.assertTrue(self.wait_for(lambda: not window.isVisible()),
                        "an explicit close now left the window waiting on a wedged worker")
        # نافذة مخفية كانت هتعدّي الفحص اللي فوق: القفل بيبعت حدث قفل، والإخفاء مش بيبعته
        self.assertTrue(closes, "the window was hidden, not closed")
        self.assertEqual([w for w in self.app.topLevelWidgets()
                          if isinstance(w, QtWidgets.QMainWindow) and w.isVisible()], [],
                         "a main window is still on screen after the explicit close")
        self.assertEqual(0, getattr(fake, "exited", None),
                         "an explicit close now did not tell the process to exit")
        self.assertTrue(getattr(fake, "lock_released", False),
                        "an explicit close now left the session lock behind")
        self.assertIn("the user chose to close now", "\n".join(fake.logs),
                      "the log does not say which close path was taken")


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
        self.addCleanup(self.i18n.set_language, self.i18n.language())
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
