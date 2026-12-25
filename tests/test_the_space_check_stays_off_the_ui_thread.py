# -*- coding: utf-8 -*-
"""فحص المساحة ما بيشغّلش ffprobe وهو واقف على خيط الواجهة.

القياس اللي الباب ده اتفتح عشانه: `engine.preflight` بينادي `probe_video`
(ffprobe) جوه، فكل بدء وكل نافذة «قبل البدء» بتجمّد الشاشة بمدة الـffprobe.
التست بيحرس الضمان نفسه: مفيش probe على خيط الواجهة، والقرار بيرجع، والسطر
بيقول إن الرقم حد أدنى لما مدة فيديو تكون مش معروفة.
"""
import os
import threading
import time
import unittest
from unittest import mock

from test_qt import HAVE_QT, WorkspaceFixture, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheSpaceCheckStaysOffTheUiThread(WorkspaceFixture, unittest.TestCase):
    def _window(self, durations=()):
        """نافذة محركها بيستخدم فحص المساحة الحقيقي، عشان نقيس النداء الحقيقي."""
        import engine as real_engine
        import video_clean
        _engine, window = self.make()
        window.engine.preflight = (lambda videos, settings, **rest:
                                   real_engine.preflight(videos, settings, **rest))
        folder, paths = self.files("clip.mp4")
        window.add_paths(paths)
        self.assertTrue(wait_until(self.app, lambda: len(window.batch.files) == 1))
        for entry, seconds in zip(window.batch.files, durations):
            entry.duration = seconds
        return window, paths[0], video_clean

    def test_no_probe_runs_on_the_ui_thread_and_the_loop_keeps_turning(self):
        window, video, video_clean = self._window()
        probes = []

        def slow_probe(path):
            probes.append(path)
            time.sleep(0.5)
            return (0, "00:01:00.000")

        with mock.patch.object(video_clean, "probe_video", slow_probe), \
             mock.patch("engine.free_space_gb", lambda: 99.0), \
             mock.patch("engine.model_cached", lambda quality: True):
            started = time.time()
            decision = window._space_is_enough([video])
            took = time.time() - started
        self.assertEqual(probes, [], "ffprobe ran on the UI thread inside the space check")
        self.assertTrue(decision, "the check refused to start with plenty of space")
        # الـprobe المجهّز بياخد نص ثانية؛ لو اتنادى على خيط الواجهة النداء نفسه
        # هياخد نص ثانية، والقياس ده هو اللي بيقول إن الشاشة ما اتجمّدتش.
        self.assertLess(took, 0.2, "the space check cost the UI thread the probe's time")

    def _stub_question(self, window, answer):
        """بيسجّل الأسئلة ويرد بزرار النافذة المطلوب، وبيرجّع القايمة اللي بيتسجل فيها."""
        import subflow_qt.window as window_module
        answer = (window_module.QtWidgets.QMessageBox.Yes if answer
                  else window_module.QtWidgets.QMessageBox.No)
        asked = []
        real = window_module.QtWidgets.QMessageBox.question
        def question(*args, **kwargs):
            asked.append(args[2])
            return answer
        window_module.QtWidgets.QMessageBox.question = staticmethod(question)
        self.addCleanup(lambda: setattr(window_module.QtWidgets.QMessageBox, "question", real))
        return asked

    def _stub_preflight(self, window, info):
        window.engine.preflight = lambda paths, settings, **rest: dict(info)

    def test_the_middle_case_asks_instead_of_informing(self):
        # طول مش معروف والمساحة أقل من ضعف الحد الأدنى: السؤال بيتسأل، والتشغيل
        # بيكمل على «نعم». الحد الأدنى لوحده بيعدي دايمًا، فالمقارنة المباشرة
        # كانت هتسيب الحالة دي من غير سؤال.
        window, video, _video_clean = self._window()
        self._stub_preflight(window, {"enough": True, "needed_gb": 1.0, "free_gb": 1.5,
                                      "hours_estimated": True})
        asked = self._stub_question(window, True)
        self.assertTrue(window._space_is_enough([video]), "Yes did not continue the job")
        self.assertEqual(len(asked), 1, "the middle case was informed, not asked")
        self.assertIn("مش معروف", asked[0], "the question does not say the length is unknown")

    def test_the_comfortable_case_informs_without_a_dialog(self):
        window, video, _video_clean = self._window()
        self._stub_preflight(window, {"enough": True, "needed_gb": 1.0, "free_gb": 5.0,
                                      "hours_estimated": True})
        asked = self._stub_question(window, False)
        self.assertTrue(window._space_is_enough([video]))
        self.assertEqual(asked, [], "a comfortable disk still asked a question")

    def test_a_known_length_keeps_the_old_behaviour(self):
        window, video, _video_clean = self._window()
        self._stub_preflight(window, {"enough": False, "needed_gb": 3.4, "free_gb": 1.0,
                                      "hours_estimated": False})
        asked = self._stub_question(window, True)
        self.assertTrue(window._space_is_enough([video]))
        self.assertEqual(len(asked), 1, "a known length that does not fit did not ask")
        self.assertIn("3.4", asked[0])
        self.assertNotIn("مش معروف", asked[0], "a known length was described as unknown")

    def test_a_watch_start_does_not_probe_on_the_ui_thread(self):
        # طريق المتابعة هو اللي بيبدأ ملف لما يستقر في الفولدر، وهو المكان اللي
        # مفيش حد قاعد فيه: لو الـffprobe اشتغل هنا، الشاشة بتتجمّد في اللحظة
        # اللي المفروض الملف يبدأ فيها.
        import os
        from subflow_qt.folder_watch import Fingerprint
        window, video, video_clean = self._window(durations=(0,))
        window.engine.preflight = (lambda videos, settings, **rest:
                                   __import__("engine").preflight(videos, settings, **rest))
        probes = []

        def slow_probe(path):
            probes.append(path)
            time.sleep(0.5)
            return (0, "00:01:00.000")

        signature = Fingerprint.from_stat(os.stat(video))
        with mock.patch.object(video_clean, "probe_video", slow_probe), \
             mock.patch("engine.free_space_gb", lambda: 99.0), \
             mock.patch("engine.model_cached", lambda quality: True), \
             mock.patch.object(window.engine, "preflight", window.engine.preflight):
            started = time.time()
            window.watch_host.start_watched(video, signature)
            took = time.time() - started
        self.assertEqual(probes, [], "ffprobe ran on the UI thread when a watched file started")
        self.assertLess(took, 0.2, "the watch start cost the UI thread the probe's time")

    def test_no_probe_runs_on_the_ui_thread_when_a_file_finishes(self):
        # مسار الإشارة اللي بتخلّص الملف كان بيجيب المدة بـffprobe على خيط
        # الواجهة لما تكون المدة لسه صفر. المدة بتيجي من القياس اللي على خيط
        # تاني، ولو مش موجودة تفضل «مش معروفة» - اللي بيفرق إن مفيش probe هنا.
        window, video, _video_clean = self._window()
        window.batch.files[0].duration = 0.0
        calls = []

        def slow_hours(path):
            calls.append(threading.current_thread() is threading.main_thread())
            time.sleep(0.2)
            return 1.0

        srt = os.path.join(os.path.dirname(video), "clip.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n")
        with mock.patch.object(window.engine, "video_hours", slow_hours):
            window._on_file_done(video, srt, "", 1, {})
        self.assertNotIn(True, calls,
                         "ffprobe ran on the UI thread when the file finished")
        self.assertEqual(window.batch.files[0].duration, 0.0,
                         "a duration appeared without the queue measuring it")

    def test_the_line_says_the_estimate_is_unknown_and_the_start_still_goes(self):
        from subflow_qt.preflight import PreflightDialog
        window, video, video_clean = self._window(durations=(0,))
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(dialog.deleteLater)
        with mock.patch("engine.free_space_gb", lambda: 99.0), \
             mock.patch("engine.model_cached", lambda quality: True):
            window._fill_space_line(dialog)
        text = dialog.space_line.text()
        self.assertTrue(dialog.space_line.isVisibleTo(dialog), "no space line at all")
        self.assertIn("على الأقل", text,
                      "the line reads like a decision while the length is a guess")

    def test_a_known_length_gives_the_plain_line(self):
        from subflow_qt.preflight import PreflightDialog
        window, video, video_clean = self._window(durations=(3600,))
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(dialog.deleteLater)
        with mock.patch("engine.free_space_gb", lambda: 99.0), \
             mock.patch("engine.model_cached", lambda quality: True):
            window._fill_space_line(dialog)
        text = dialog.space_line.text()
        self.assertNotIn("على الأقل", text, "a known length still reads as a guess")
        self.assertIn("المساحة", text)
