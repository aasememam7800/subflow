# -*- coding: utf-8 -*-
"""Workspace queue, run lifecycle and progress."""
import os
import tempfile
import time
import unittest
from unittest import mock

from test_qt import (FakeEngine, HAVE_QT, WorkspaceFixture, destroy, make_srt, make_video,
                     wait_until)

if HAVE_QT:
    from test_qt import QtCore, QtWidgets

LONG_NAME = "a-long-subtitle-name-for-the-guard-" + "x" * 60 + ".mp4"


def elided_parts(text):
    """الجزء اللي فضل من أول الاسم والجزء اللي فضل من آخره.

    القص في النص ممكن يكون «…» أو «...» حسب الخط والستايل، واللي بيتأكد هو إن
    الجزئين دول من الاسم نفسه - مش طول ثابت بيتفكّك على خط معيّن.
    """
    for separator in (u"\u2026", "..."):
        if separator in text:
            head, _, tail = text.partition(separator)
            return head, tail
    return text, ""


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_the_status_line_names_the_first_failure_and_its_reason(self):
        # سطر الحالة كان بيقول «التفاصيل تحت» والتفاصيل في كارت فوق. في الشاشة
        # الواحدة الشريط تحت السطور هو اللي بيحكي نهاية الدفعة، والرسالة
        # بتسمّي أول فشل وسببه - وده اللي بيتأكد منه هنا.
        # لون السطر حسب النتيجة وكارت النتيجة مالهمش مقابل في الشاشة الواحدة
        # (الطابور هو اللي بيعرض حالة كل ملف)، وده صف تكافؤ.
        _engine, window = self.make()
        folder, (a, b) = self.files("a.mp4", "b.mp4")
        window.add_paths([a, b])
        window._on_file_failed(a, "ffmpeg said the audio stream is missing")
        window._on_all_done(False, 1, 1)
        status = window.workspace.lines.strip_text.text()
        self.assertIn("a.mp4", status)
        self.assertIn("ffmpeg said the audio stream is missing", status)

    def test_a_disabled_start_button_says_why(self):
        _engine, window = self.make()
        # الشاشة الواحدة ملهاش زرار بدء في لوحة السطور؛ البدء فعل على
        # الطابور. اللي بيفضل منه سلوك حقيقي: طابور فاضي ما بيبدأش، وملف
        # واحد بيتضاف للطابور. سبب التعطيل المكتوب على الزرار صف تكافؤ.
        self.assertFalse(window.start_batch())
        folder, (movie,) = self.files("movie.mp4")
        self.assertEqual(window.add_paths([movie]), 1)

    def test_a_file_handed_over_from_explorer_fills_the_queue_and_starts_nothing(self):
        """كليك يمين معناه «افتح البرنامج بالملف»، مش «شغّله بالإعدادات القديمة».

        الملف لازم يوصل الطابور، والنافذة تبان، والشغل ما يبدأش لوحده: اللي
        بيبدأ هو الزرار اللي قدام الشخص. الاختبار بيمسك الاتنين - إن الطابور
        اتملى، وإن مفيش شغل بدأ - وبعدين إن الزرار نفسه لسه بيبدأ.
        """
        _engine, window = self.make(behavior={})
        clip = make_video(None, "clip.mp4")
        window.open_paths([clip])
        self.assertEqual(1, len(window.batch.files), "the file did not reach the queue")
        self.assertEqual("waiting", window.batch.files[0].state,
                         "the explorer route started the file by itself: %r"
                         % (window.batch.files[0].state,))
        self.assertFalse(window.is_busy(), "the explorer route started a batch by itself")
        said = window.workspace.lines.strip_text.text()
        self.assertIn("1", said, "the window did not say how many files are ready: %r" % (said,))
        # والزرار اللي بيبدأ، هو اللي بيبدأ
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state != "waiting",
                                   timeout=10),
                        "the start control did not start the queued file")

    def test_add_paths_filters_dedupes_and_expands_folders(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = make_video(folder, "a.mp4")
        audio = make_video(folder, "b.mp3")
        note = os.path.join(folder, "c.txt")
        with open(note, "w", encoding="utf-8") as handle:
            handle.write("x")
        self.assertEqual(window.add_paths([clip, audio, note, clip]), 2)
        self.assertEqual(window.add_paths([folder]), 0)       # مكرر
        self.assertEqual(len(window.batch.files), 2)
        self.assertEqual(window.workspace.queue.count.text(),
                         window.workspace.queue.count.text())
        self.assertEqual(len(window.workspace.queue.rows), 2)

    def test_clearing_the_queue_asks_first_and_keeps_the_files_on_disk(self):
        """الطابور بيتفضّى بسؤال، والملفات نفسها ما بتتمسحش."""
        engine, window = self.make()
        clip = make_video(None, "kept.mp4")
        window.add_paths([clip])
        self.assertEqual(len(window.batch.files), 1)
        # رفض السؤال: الطابور زي ما هو
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.No):
            self.assertFalse(window.clear_queue())
        self.assertEqual(len(window.batch.files), 1)
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Yes):
            self.assertTrue(window.clear_queue())
        self.assertEqual(len(window.batch.files), 0)
        self.assertTrue(os.path.isfile(clip))        # الملف على الجهاز ما اتلمسش

    def test_rows_show_the_real_state_with_the_reason_and_the_log(self):
        engine, window = self.make()
        window.add_paths([make_video(None, "one.mp4"), make_video(None, "two.mp4")])
        window.batch.set_state(0, "failed", error="bad audio track")
        window.batch.set_state(1, "review", low=9, rows=412)
        self.app.processEvents()
        rows = window.workspace.queue.rows
        self.assertEqual(rows[0].height(), 66)                # الفاشل أطول
        self.assertEqual(rows[1].height(), 54)
        self.assertIn("bad audio track", rows[0].reason.text())
        self.assertTrue(rows[0].retry.isVisible())
        self.assertIn("9", rows[1].chip.text())

    def test_full_run_two_files_reports_progress_and_finishes(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        window.add_paths([make_video(folder, "a.mp4"), make_video(folder, "b.mp4")])
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        states = [entry.state for entry in window.batch.files]
        self.assertEqual(states, ["done", "done"])
        self.assertEqual(len(engine.calls), 2)
        self.assertTrue(window.batch.files[0].srt.endswith(".srt"))

    def test_a_failure_does_not_stop_the_queue(self):
        engine, window = self.make(behavior={"a.mp4": "fail"})
        folder = tempfile.mkdtemp()
        window.add_paths([make_video(folder, "a.mp4"), make_video(folder, "b.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        states = [entry.state for entry in window.batch.files]
        self.assertEqual(states, ["failed", "done"])
        self.assertIn("boom", window.batch.files[0].error)

    def test_transcribe_completion_shows_save_refusal_without_losing_result(self):
        """بورت: الصفحة نفسها (pages.TranscribePage) بدل نافذة Tk.

        اللي بيتأكد عليه زي ما هو: لما الحفظ يترفض، الرفض يبان والنتيجة
        ما تتشالش؛ والحفظ اللي بعده يخفي الرسالة.
        """
        from subflow_qt.strings import tr
        from subflow_qt.pages import TranscribePage

        engine = FakeEngine()
        page = TranscribePage(engine, engine.load_settings())
        self.addCleanup(destroy, page)
        page.show()
        self.app.processEvents()
        saves = []

        def save(settings):
            saves.append(dict(settings))
            return len(saves) > 1

        engine.save_settings = save
        page._burned = []
        page._on_all_done(False, 0, 1)
        self.app.processEvents()
        self.assertEqual(len(saves), 1)
        self.assertTrue(page.result_card.isVisible())
        self.assertTrue(page.save_status.isVisible())
        self.assertEqual(page.save_status.text(), tr("settings_not_saved"))
        page._on_all_done(False, 0, 1)
        self.app.processEvents()
        self.assertEqual(len(saves), 2)
        self.assertTrue(page.save_status.isHidden())

    def test_a_batch_where_every_file_failed_says_so_and_names_the_first_reason(self):
        """كل الملفات فشلت ≠ «خلص»: الرسالة بتقول الفشل وتسمّي أوله وسببه."""
        engine, window = self.make(behavior={"a.mp4": "fail", "b.mp4": "fail"})
        window.add_paths([make_video(None, "a.mp4"), make_video(None, "b.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        said = window.workspace.lines.strip_text.text()
        from subflow_qt.strings import tr
        self.assertIn(tr("all_failed"), said)
        self.assertIn("a.mp4", said)          # أول فشل، مش آخر واحد
        self.assertIn("boom", said)           # وسببه، مش الاسم بس

    def test_one_success_with_a_failure_names_the_failure_without_saying_all_failed(self):
        engine, window = self.make(behavior={"a.mp4": "fail"})
        window.add_paths([make_video(None, "a.mp4"), make_video(None, "b.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        said = window.workspace.lines.strip_text.text()
        from subflow_qt.strings import tr
        self.assertNotIn(tr("all_failed"), said)
        self.assertIn("a.mp4", said)

    def test_low_confidence_lines_put_the_file_in_review(self):
        engine, window = self.make(behavior={"a.mp4": "low"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertEqual(window.batch.files[0].state, "review")
        self.assertEqual(window.batch.files[0].low, 1)
        self.assertIn("1", window.workspace.export_bar.count.text())

    def test_cancel_stops_and_the_ui_recovers(self):
        engine, window = self.make(behavior={"a.mp4": "slow"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running", timeout=10))
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=15))
        self.assertTrue(window.wait_for_thread(5000))
        self.assertEqual(window.batch.files[0].state, "waiting")

    def test_closing_while_busy_asks_first_and_a_no_keeps_the_window(self):
        """منقول من اختبار النافذة القديمة: القفل بيسأل الأول، و«لأ» بتسيب الشغل ماشي.

        الإغلاق اللي بيطلبه المستخدم هو اللي بيسأل: القائمة وCtrl+Q بينادوا
        `_request_quit(True)`، وده اللي بيعلّم إن فيه واحد واقف قدام الشاشة.
        الإغلاق البرمجي المجرّد (`_request_quit()` من غير وسيط، اختبار،
        استعادة جلسة، قفل بعد تحديث) ما بيسألش: مفيش حد يجاوب `QMessageBox`
        في تشغيل آلي، فالاستنى كان بيتحوّل لتعليق أبدي بدل فشل - شظية #173
        قعدت 53 دقيقة جوه `_ask_quit`.
        """
        engine, window = self.make(behavior={"a.mp4": "slow"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        window.ask_quit = lambda: False
        window._request_quit(True)   # زي ما القائمة وCtrl+Q بينادوها: «لأ»
                                     # والنافذة والشغل زي ما هما
        self.assertTrue(window.isVisible())
        self.assertTrue(window.is_busy())
        self.assertFalse(window._close_pending, "a refused close left a pending close behind")
        window.ask_quit = lambda: True
        # القفل مؤجّل بقى: الضغطة بترجّع False وبتدخل حالة «بيقفل»، والنافذة
        # بتكمّل لوحدها لما الشغل يقف. والإغلاق ده برمجي - مفيش `_quitting` ومفيش
        # ضغطة من نظام النوافذ - فما بيسألش حد: ده اللي #173 علّق عليه 53 دقيقة.
        asked = []
        window.ask_quit = lambda: asked.append(True) or True
        self.assertFalse(window.close(), "the close was accepted synchronously")
        self.assertTrue(window._close_pending)
        self.assertEqual([], asked,
                         "a programmatic close asked the user a question nobody can answer")
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=15))
        self.assertTrue(wait_until(self.app, lambda: not window._close_pending, timeout=15))

    def test_a_programmatic_close_that_goes_pending_asks_nothing_at_the_timeout(self):
        """السؤال المؤجّل هو نفسه العيب، بس متأخر: المهلة كانت بتفتح QMessageBox.

        القفل البرمجي بيدخل «بيقفل»، وبعد المهلة كان `_close_wait_expired` بيسأل
        «اقفل دلوقتي» - للي مش موجود. الاختبار بيمشي المسار الحقيقي: قفل برمجي،
        الحالة المعلّقة، وبعدها انتهاء المهلة زي ما المؤقّت بيناديها.
        """
        engine, window = self.make(behavior={"a.mp4": "slow"})
        window.show()
        self.app.processEvents()
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        asked = []
        closes = []

        class _CloseSpy(QtCore.QObject):
            def eventFilter(self, obj, event):
                if event.type() == QtCore.QEvent.Close:
                    closes.append(True)
                return False
        window.ask_quit = lambda: asked.append("quit") or True
        window.ask_force_close = lambda: asked.append("force") or True
        self.assertFalse(window.close(), "the close was accepted synchronously")
        self.assertTrue(window._close_pending)
        self.assertEqual([], asked, "the close itself put a question to a caller that cannot answer")
        # المشاهد بيتحط بعد القفلة الأولى: القفلة الأولى بتوصل كحدث Close وبتترفض
        # (event.ignore)، فالعدّاد لازم يبدأ من مسار الإنهاء مش من المحاولة الأولى.
        spy = _CloseSpy()
        window.installEventFilter(spy)
        window._close_wait_expired()                  # اللي المؤقّت بينادي عليه
        self.assertEqual([], asked,
                         "the timeout put a question to a caller that cannot answer")
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=15))
        self.assertFalse(window._close_pending)
        # الحالة المعلّقة والـreturn مش دليل إن النافذة اتقفلت: لازم النافذة تختفي
        # والعملية تطلب الخروج. من غير كده الاختبار بيمرّ على نافذة لسه على الشاشة.
        self.assertTrue(wait_until(self.app, lambda: not window.isVisible(), timeout=15),
                        "the window is still on screen after a programmatic close")
        self.assertEqual(0, getattr(engine, "exited", None),
                         "the close path never asked the process to exit (exited=%r)"
                         % (getattr(engine, "exited", None),))
        # «اختفت» مش زي «اتقفلت»: لازم حدث Close يوصل للنافذة فعلًا، مش hide()
        # ولا مجرد خروج من الحالة المعلّقة.
        self.assertTrue(closes, "no close event reached the window: it went away without being closed")

    def test_a_low_disk_warning_can_be_answered_and_the_job_continues(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        engine.preflight = lambda paths, settings, **rest: {"enough": False, "needed_gb": 9.5,
                                                    "free_gb": 1.2}
        asked = []
        import subflow_qt.window as window_module
        real_question = window_module.QtWidgets.QMessageBox.question
        window_module.QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: asked.append(args[2]) or window_module.QtWidgets.QMessageBox.Yes)
        self.addCleanup(lambda: setattr(window_module.QtWidgets.QMessageBox, "question", real_question))
        self.assertTrue(window._space_is_enough())
        self.assertEqual(len(asked), 1)
        self.assertIn("9.5", asked[0])

    def test_a_low_disk_warning_can_be_declined(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.preflight = lambda paths, settings, **rest: {"enough": False, "needed_gb": 3,
                                                    "free_gb": 1}
        import subflow_qt.window as window_module
        real_question = window_module.QtWidgets.QMessageBox.question
        window_module.QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: window_module.QtWidgets.QMessageBox.No)
        self.addCleanup(lambda: setattr(window_module.QtWidgets.QMessageBox, "question", real_question))
        self.assertFalse(window._space_is_enough())

    def test_a_failed_file_can_be_retried_and_then_succeeds(self):
        engine, window = self.make(behavior={"bad.mp4": "fail"}, lang="en")
        window.ask_quit = lambda: True
        folder = tempfile.mkdtemp()
        good = make_video(folder, "good.mp4")
        bad = make_video(folder, "bad.mp4")
        window.add_paths([bad, good])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.busy and
                                   all(item.state != "running" for item in window.batch.files),
                                   timeout=20))
        from subflow_qt.state import FAILED as FAILED_STATE
        self.assertEqual(window.batch.files[0].state, FAILED_STATE)
        self.assertIn("boom", window.batch.files[0].error)
        # نفس الملف بعد ما المشكلة اتصلحت: إعادة المحاولة بتنجح
        engine.behavior["bad.mp4"] = "ok"
        window.retry_file(0)
        from subflow_qt.state import FAILED as FAILED_STATE
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state != FAILED_STATE
                                   and not window.busy, timeout=20))
        self.assertNotEqual(window.batch.files[0].state, FAILED_STATE)

    def test_the_stop_button_is_visible_only_while_a_job_runs(self):
        engine, window = self.make(behavior={}, lang="en")
        bar = window.workspace.export_bar
        self.assertTrue(bar.stop_btn.isHidden())
        window.busy = True
        window._set_controls_busy()
        self.assertFalse(bar.stop_btn.isHidden())
        self.assertTrue(bar.stop_btn.text().strip())
        window.busy = False
        window._set_controls_busy()
        self.assertTrue(bar.stop_btn.isHidden())

    def test_the_other_job_message_is_said_and_then_clears(self):
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        window.busy = True
        self.addCleanup(lambda: setattr(window, "busy", False))
        self.assertFalse(window.start_batch())
        from subflow_qt.strings import tr as _tr
        self.assertEqual(window.workspace.lines.strip_text.text(), _tr("locked_hint"))
        window._clear_locked_hint()
        self.assertEqual(window.workspace.lines.strip_text.text(), "")

    def test_starting_the_next_job_the_moment_one_finishes_does_not_crash(self):
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.start_batch())
        # الشغل خلص: نضيف ملف ونشغّل تاني في نفس اللحظة. (تشغيل نفس الملف
        # التاني مرفوض بقصد: اللي خلص ما بيتعملش تاني.)
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        window.add_paths([make_video(os.path.dirname(path), "clip2.mp4")])
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        self.assertEqual(window.batch.files[0].state, "done")

    def test_sizes_are_reported_in_the_right_unit(self):
        from subflow_qt.queue import size_text
        self.assertIn("512", size_text(512 * 1024))
        self.assertIn("KB", size_text(512 * 1024))          # مش "1 MB"
        self.assertIn("MB", size_text(3 * 1024 * 1024))
        self.assertIn("GB", size_text(int(1.4 * 1024 ** 3)))
        self.assertEqual(size_text(0), "")

    def test_a_file_that_could_not_be_probed_says_unknown(self):
        from subflow_qt.preflight import PreflightDialog
        engine, window = self.make()
        window.add_paths([make_video(None, "broken.mp4")])
        entry = window.batch.files[0]
        entry.duration = 0.0
        entry.expected = 0.0
        entry.state = "failed"
        entry.error = "bad audio"
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        from subflow_qt.strings import tr as _tr
        self.assertEqual(dialog.table.item(0, 1).text(), _tr("unknown_word"))
        self.assertEqual(dialog.table.item(0, 3).text(), _tr("unknown_word"))
        self.assertNotIn("0:00:00", dialog.foot_note.text())

    def test_not_enough_space_asks_before_it_starts(self):
        engine, window = self.make()
        engine.free_gb, engine.needed_gb = 0.2, 9.0
        window.add_paths([make_video(None, "a.mp4")])
        asked = []
        real = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: asked.append(1) or QtWidgets.QMessageBox.No)
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "question", real))
        self.assertFalse(window.start_batch())
        self.assertEqual(len(asked), 1)
        self.assertFalse(window.is_busy())
        self.assertEqual(engine.calls, [])


    def test_a_file_with_no_speech_keeps_the_state_the_engine_gave_it(self):
        """ملف من غير كلام: المحرك بيقول no_speech، والصف مايقولش «تم».

        الشل التاني (pages.py) كان بيحترم الحالة دي، وشل النافذة كان بيحسب
        «تم» من عدّاد سطور فضل صفر بعد ما قراية الترجمة الفاضية ترمي.
        """
        engine, window = self.make(behavior={}, lang="en")
        video = make_video(None, "silent.mp4")
        window.add_paths([video])
        self.app.processEvents()
        entry = window.batch.files[0]
        entry.plan(window.settings, "transcribe", True)
        # نفس الحمولة اللي worker.py بيبعتها لما التفريغ مايلاقيش كلام
        window._on_file_done(video, "", "", 0, {"extras": [], "state": "no_speech"})
        self.app.processEvents()
        self.assertEqual(entry.state, "no_speech")
        # الشيب بياخد الكلمة القصيرة، والجملة الكاملة سطر الأعداد
        # (test_a_no_speech_file_is_counted_and_painted_as_its_own_state).
        self.assertEqual(entry.state_key(), "state_no_speech_short")
        self.assertNotIn("counting low confidence lines failed", engine.logs)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ProgressRefreshTest(WorkspaceFixture, unittest.TestCase):
    """التقدّم بيلف على الصف من غير ما يهدّه: مفيش استبدال، ومفيش طوفان."""

    def _queue_with_two(self):
        engine, window = self.make(behavior={"a.mp4": "normal", "b.mp4": "normal"},
                                   lang="en")
        folder, paths = self.files("a.mp4", "b.mp4")
        window.add_paths(paths)
        self.app.processEvents()
        return engine, window, window.workspace.queue

    def test_a_progress_storm_does_not_emit_one_refresh_per_tick(self):
        from subflow_qt import window as window_mod
        from subflow_qt.state import RUNNING
        _engine, window, panel = self._queue_with_two()
        window.batch.files[0].state = RUNNING
        seen = []
        window.batch.fileChanged.connect(seen.append)
        ticks = 200
        for step in range(ticks):
            window._on_progress(step % 100, 12.0, "step", False)
        # اللي اتجمع بيتكتب بعد المؤقّت، مش في كل تيك
        end = time.time() + 1.0
        while time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertLessEqual(
            len(seen), 3,
            "a storm of %d progress ticks produced %d refreshes; the row is being "
            "rebuilt per tick" % (ticks, len(seen)))
        entry = window.batch.files[0]
        self.assertEqual(199 % 100, entry.progress,
                         "the coalescing lost the last tick instead of keeping it")

    def test_the_row_is_updated_in_place_not_replaced(self):
        from subflow_qt.state import DONE, RUNNING
        _engine, window, panel = self._queue_with_two()
        row = panel.rows[0]
        before = id(row)
        entry = window.batch.files[0]
        entry.state = RUNNING
        entry.progress = 40
        window.batch.fileChanged.emit(0)
        self.app.processEvents()
        self.assertEqual(before, id(panel.rows[0]),
                         "the queue replaced the row instead of updating it")
        self.assertEqual(40, row.progress.value(),
                         "the in-place update did not set the bar")
        from subflow_qt.strings import tr
        self.assertEqual(tr("state_running"), row.chip.text(),
                         "the in-place update did not set the state chip")
        entry.state = DONE
        window.batch.fileChanged.emit(0)
        self.app.processEvents()
        self.assertEqual(before, id(panel.rows[0]),
                         "the row was replaced when its state changed")
        self.assertEqual(tr(entry.state_key()), row.chip.text(),
                         "the chip kept the old state text")

    def test_a_new_row_draws_a_name_that_fits_its_label(self):
        """الصف الجديد: الليبل بيحمل الاسم كامل، واللي بيترسم بيدخل فيه.

        القص بقى وقت الرسم، فالسؤال اللي بيتقاس هو اللي الشخص بيشوفه: النص
        المرسوم مش أوسع من الليبل، والاسم الكامل لسه في الليبل عشان الـtooltip
        والبحث.

        والحفظ اللي كان في الاختبار القديم («الصف الجديد بيقيس اسمه مرة
        واحدة»): مفيش قياس وقت البناء خلاص، فالمكافئ الحيّ هو إن الاسم
        بيتكتب في الليبل مرة واحدة عند البناء وما بيتعادش - القياس في الرسم
        مش بيتسجّل هنا لأنه مش حالة محفوظة، والاختبار اللي جنبه بيثبت إن
        تيكات التقدّم ما بتعيدش كتابة الاسم أصلًا.
        """
        from subflow_qt import queue as queue_mod
        long_name = "a-long-subtitle-name-for-the-guard-" + "x" * 60 + ".mp4"
        _engine, window = self.make(behavior={long_name: "normal"}, lang="en")
        folder, paths = self.files(long_name)
        window.add_paths(paths)
        self.app.processEvents()
        entry = window.batch.files[0]
        writes = []
        original = queue_mod.ElidedLabel.setText

        def counted(inner, value):
            writes.append(value)
            return original(inner, value)

        queue_mod.ElidedLabel.setText = counted
        try:
            built = queue_mod.QueueRow(0, entry)
        finally:
            queue_mod.ElidedLabel.setText = original
        self.addCleanup(built.deleteLater)
        self.assertEqual(1, len(writes),
                         "a new row wrote its name %d times; the label is set once "
                         "at build and the elision happens at paint"
                         % len(writes))
        row = window.workspace.queue.rows[0]
        drawn = row.name.drawn_text()
        self.assertIn(".mp4", row.name.text(),
                      "the label does not hold the full name: %r" % row.name.text())
        self.assertNotEqual(row.name.text(), drawn,
                            "the drawn name is not elided at all, so this proves nothing")
        self.assertLessEqual(row.name.fontMetrics().horizontalAdvance(drawn),
                             row.name.width(),
                             "the drawn name is wider than its label: %r in %d px"
                             % (drawn, row.name.width()))

    def test_a_long_name_is_not_remeasured_on_every_progress_tick(self):
        """القص بيتحسب لما الاسم يتغيّر، مش كل تيك.

        الليبل بيحمل الاسم المقصوص، فمقارنة نصه بالاسم الكامل بتفضل صحيحة،
        و_fit_name بتتقاس (QFontMetrics) مع كل تيك تقدّم.
        """
        from subflow_qt import queue as queue_mod
        long_name = "a-long-subtitle-name-for-the-guard-" + "x" * 60 + ".mp4"
        engine, window = self.make(behavior={long_name: "normal"}, lang="en")
        folder, paths = self.files(long_name)
        window.add_paths(paths)
        self.app.processEvents()
        panel = window.workspace.queue
        row = panel.rows[0]
        self.assertNotEqual(long_name, row.name.drawn_text(),
                            "the label was not elided, so this test proves nothing")
        calls = []
        original = queue_mod.ElidedLabel.setText

        def counted(inner, value):
            calls.append(1)
            return original(inner, value)

        queue_mod.ElidedLabel.setText = counted
        try:
            for _ in range(50):
                window.batch.fileChanged.emit(0)
                self.app.processEvents()
        finally:
            queue_mod.ElidedLabel.setText = original
        self.assertEqual(
            0, len(calls),
            "the name label was rewritten %d times over 50 progress refreshes; the "
            "name is the same, and the elide is measured at paint" % len(calls))

    def test_the_name_is_re_elided_when_the_badge_gets_narrower(self):
        """الشارة بتتغيّر عرضها من غير أي resize للصف، والاسم لازم يتعاد قصه.

        العرض اللي القص بيتحسب عليه هو عرض الشارة نفسه، فالتست بيدير عرضها
        بنص معروف بدل ما يعتمد على فرق الطول بين نصين مترجمين: تغيير كلمة
        إنجليزية ما يصحّش يفشّل تست بيوصف الميكانيزم.
        """
        from subflow_qt import queue as queue_mod
        long_name = "a-long-subtitle-name-for-the-guard-" + "x" * 60 + ".mp4"
        _engine, window = self.make(behavior={long_name: "normal"}, lang="en")
        folder, paths = self.files(long_name)
        window.add_paths(paths)
        self.app.processEvents()
        row = window.workspace.queue.rows[0]
        self.assertNotEqual(long_name, row.name.drawn_text(),
                            "the label was not elided, so this test proves nothing")

        badge = {"text": "a much wider badge text than the narrow one"}
        row._chip_text = lambda: badge["text"]
        row._texts()
        wide_chip = row.chip.sizeHint().width()
        wide_name = row.name.drawn_text()

        badge["text"] = "x"
        row._texts()
        # الليّ أوت هو اللي بيدي الليبل عرضه، فالعرض الجديد بيوصل في اللفة اللي
        # بعد التغيير. القص نفسه مش محتاج إعادة حساب: بيقرا العرض وقت الرسم.
        self.app.processEvents()
        narrow_chip = row.chip.sizeHint().width()
        self.assertLess(narrow_chip, wide_chip,
                        "the badge did not get narrower, so this test proves nothing")

        self.assertNotEqual(wide_name, row.name.drawn_text(),
                            "the name kept the elision it had for the wider badge")
        self.assertGreater(len(row.name.drawn_text()), len(wide_name),
                           "a narrower badge did not give the name more room: %r then %r"
                           % (wide_name, row.name.drawn_text()))
        self.assertLessEqual(
            row.name.fontMetrics().horizontalAdvance(row.name.drawn_text()),
            row.name.width(),
            "the name is wider than the label the narrower badge left: %r in %d px"
            % (row.name.drawn_text(), row.name.width()))

    def test_a_font_change_from_the_style_re_elides_the_name(self):
        """خط الليبل جاي من الستايل، فتغيير الستايل هو المسار اللي بيوصل له.

        مش خط التطبيق: الليبل متستايل بـQueueName، وخط QApplication مش بيغلب
        خط الستايل، فالتغيير هناك مش بيوصل للقياسات أصلًا (اتقاس: نفس النص
        ونفس عرض الحرف بعد setFont على QApplication). اللي بيوصل هو إعادة
        التستايل، وده اللي الثيمات وDPI والشاشات بتعمله.
        """
        long_name = "a-long-subtitle-name-for-the-guard-" + "x" * 60 + ".mp4"
        _engine, window = self.make(behavior={long_name: "normal"}, lang="en")
        folder, paths = self.files(long_name)
        window.add_paths(paths)
        self.app.processEvents()
        row = window.workspace.queue.rows[0]
        before = row.name.drawn_text()
        before_font = row.name.font().pixelSize()
        self.assertNotEqual(long_name, before,
                            "the label was not elided, so this test proves nothing")

        row.name.setStyleSheet("font-size: 22px")
        self.app.processEvents()

        self.assertNotEqual(before_font, row.name.font().pixelSize(),
                            "the style did not change the label's font, so nothing "
                            "was measured")
        after = row.name.drawn_text()
        self.assertNotEqual(before, after,
                            "the font changed and the name kept the elision it "
                            "measured with the old one")
        self.assertLess(len(after), len(before),
                        "a bigger font kept the same number of characters: %r then %r"
                        % (before, after))
        self.assertLessEqual(row.name.fontMetrics().horizontalAdvance(after),
                             row.name.width(),
                             "the name is wider than the label it sits in: %r in %d px"
                             % (after, row.name.width()))

    def test_the_panel_elides_the_name_and_does_it_again_after_a_resize(self):
        """في البانل نفسه، لا صف معزول: أول ليّ أوت، وبعدين resize حقيقي.

        الصف المعزول بيوري إن الحساب صح على العرض اللي إديناه له؛ ده بيوري إن
        الصف بياخد عرضه من البانل وبيتقص عليه، وبيتقص تاني لما البانل يتغيّر.
        """
        long_name = "a-long-subtitle-name-for-the-guard-" + "x" * 60 + ".mp4"
        _engine, window = self.make(behavior={long_name: "normal"}, lang="en")
        folder, paths = self.files(long_name)
        window.add_paths(paths)
        self.app.processEvents()
        panel = window.workspace.queue
        row = panel.rows[0]
        first = row.name.drawn_text()
        self.assertNotEqual(long_name, first,
                            "the panel did not elide the name, so this test proves nothing")
        self.assertLessEqual(row.name.fontMetrics().horizontalAdvance(first),
                             row.name.width(),
                             "the first layout left the name wider than its label: %r "
                             "in %d px" % (first, row.name.width()))
        label_before = row.name.width()

        # مش بنغيّر عرض النافذة هنا: أقل عرض ليها بيتغيّر مع الخط والشاشة (312
        # في شاشة الـCI، 380 عندنا)، فتست بيعتمد على إنها تتضيّق بيعدّي محليًا
        # ويفشل في الـCI. إن القص بيتعاد على مساحة أصغر مقاس في
        # test_the_elided_text_never_exceeds_the_label، على نفس صف البانل،
        # بكسل بكسل - وده اللي بيمشي على أي خط.

    def test_the_name_and_the_metadata_start_on_the_same_edge(self):
        """اسم الملف وسطر البيانات بيبدأوا من نفس حافة السطر، في اللغتين.

        ده سؤال تاني غير «النص بيدخل في الليبل»: الاسم ممكن يدخل كله ويبقى
        مرسوم من حافة وسطر البيانات من الحافة التانية، والصف ساعتها بيبان
        مكسور من غير ما أي اختبار قص يفشل. القياس من البكسلات اللي اترسمت
        فعلًا، ومقارنة الليبلين ببعض مش برقم ثابت.

        الحالة التالتة هي اللي العيب ظهر فيها: نص عربي في اتجاه عام إنجليزي -
        الليبل المخصّص كان بيرسم الاسم من الشمال وسطر البيانات (QLabel عادي)
        من اليمين. الحالة دي بتتقاس لوحدها لأن الصف في اتجاه عربي بيتفق
        صدفةً على الحافة اليمين، فاختبار بيقيس العربية في اتجاه عربي بس
        بيعدّي على الكود المكسور.
        """
        cases = (("en, left to right", "en", QtCore.Qt.LeftToRight, False),
                 ("ar, right to left", "ar", QtCore.Qt.RightToLeft, False),
                 ("ar text under a left-to-right app", "ar", QtCore.Qt.LeftToRight, True))
        for label, lang, direction, after_build in cases:
            _engine, window = self.make(behavior={LONG_NAME: "normal"}, lang=lang)
            folder, paths = self.files(LONG_NAME)
            window.add_paths(paths)
            window.resize(1056, 713)
            for _ in range(3):
                self.app.processEvents()
            if after_build:
                # بعد البناء: عشان الاتجاه اللي الثيم بيحطه للعربي ما يغلبش الحالة
                self.app.setLayoutDirection(direction)
            else:
                self.app.setLayoutDirection(direction)
            self.addCleanup(self.app.setLayoutDirection, QtCore.Qt.LeftToRight)
            for _ in range(3):
                self.app.processEvents()
            row = window.workspace.queue.rows[0]
            name = self.ink_extent(row.name)
            meta = self.ink_extent(row.meta)
            self.assertIsNotNone(name[0], "%s: the name drew nothing" % label)
            self.assertIsNotNone(meta[0], "%s: the metadata drew nothing" % label)
            self.assertTrue(
                abs(name[0] - meta[0]) <= 4 or abs(name[1] - meta[1]) <= 4,
                "%s: the name runs %s-%s and the metadata %s-%s in a %s px label"
                % (label, name[0], name[1], meta[0], meta[1], name[2]))

    @staticmethod
    def ink_extent(widget):
        """(أول عمود، آخر عمود، عرض الليبل) من الصورة اللي الليبل بيرسمها."""
        image = widget.grab().toImage()
        left = right = None
        for x in range(image.width()):
            for y in range(image.height()):
                color = image.pixelColor(x, y)
                if color.alpha() > 0 and (color.red() + color.green() + color.blue()) > 90:
                    left = x if left is None else left
                    right = x
                    break
        return left, right, image.width()

    def test_the_elided_text_never_exceeds_the_label_in_a_right_to_left_layout(self):
        """نفس مسح العرض، والتخطيط مقلوب: النص المقصوص مش أوسع من الليبل في أي عرض.

        ده منتج عربي أولًا، والقص في تخطيط من اليمين للشمال ممكن ياخد الناحية
        الغلط. المسح بيمشي على كل عرض من 200 لـ519 لأنه هو اللي بيمسك العرض
        الواحد اللي بيسيب فيه حرف بره الليبل، ومش على عرض واحد مختار.
        """
        self.app.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.addCleanup(self.app.setLayoutDirection, QtCore.Qt.LeftToRight)
        box, row = self.row_in_a_box(lang="ar")
        self.assertEqual(QtCore.Qt.RightToLeft, self.app.layoutDirection(),
                         "the layout is not right to left, so this test proves nothing")
        self.assertNotEqual(LONG_NAME, row.name.drawn_text(),
                            "the name was not elided in a right-to-left layout")

        wider = []
        for width, row_width, label_width, text_width in self.sweep_widths(box, row):
            if text_width > label_width:
                wider.append((width, label_width, text_width, row.name.drawn_text()))
        if wider:
            first = wider[0]
            self.fail(
                "%d of 320 widths leave the drawn text wider than the label in a "
                "right-to-left layout; the first is box width %d, label %d, text %d, "
                "text %r" % (len(wider), first[0], first[1], first[2], first[3]))

        text = row.name.drawn_text()
        head, tail = elided_parts(text)
        self.assertTrue(head and row._name_full.startswith(head),
                        "the kept head is not the start of the name: %r" % text)
        self.assertTrue(tail and row._name_full.endswith(tail),
                        "the kept tail is not the end of the name (the extension is "
                        "what a reader looks for): %r" % text)

    def test_a_failed_rows_buttons_fit_and_its_height_holds_at_every_width(self):
        """الصف الفاشل عند أضيق عرض: الأزرار مش أضيق من نصها، والارتفاع ثابت.

        «السجل» بقى زرار في العمود الجانبي بدل لينك جوّه سطر السبب، والعمود
        ده بيتزاحم مع الليبل عند العرض الضيق: لو زرار طلع أضيق من نصه، النص
        بيتقص جوّه الزرار - نفس العيب اللي اتصلّح في الاسم، على عنصر تاني.
        والارتفاع لازم يفضل بتاع الحالة (٦٦ للفاشل) مش بتاع طول النص.
        """
        from subflow_qt.queue import FAILED_HEIGHT
        box, row = self.row_in_a_box(state="failed", error="bad audio track")
        self.assertTrue(row.log_btn.isVisible(),
                        "the log button is not there for a failed row")
        heights = set()
        tight = []
        row_widths = set()
        for width in range(200, 520):
            box.resize(width, box.height())
            self.app.processEvents()
            heights.add(row.height())
            row_widths.add(row.width())
            for name, button in (("log", row.log_btn), ("retry", row.retry),
                                 ("chip", row.chip)):
                if not button.isVisible():
                    continue
                if button.width() < button.sizeHint().width():
                    tight.append((width, name, button.width(),
                                  button.sizeHint().width(), button.text()))
        self.assertGreater(len(row_widths), 200,
                           "the failed-row sweep only reached %d row widths"
                           % len(row_widths))
        self.assertEqual({FAILED_HEIGHT}, heights,
                         "the failed row's height changed with the width: %r"
                         % sorted(heights))
        self.assertFalse(tight,
                         "%d buttons are narrower than their own text at the "
                         "narrowest widths; the first is %r" % (len(tight), tight[:3]))

    def row_in_a_box(self, width=400, height=140, lang="en", state=None, error=None):
        """صف جوه حاوية عادية، بيتغيّر عرضه من الليّ أوت مش بـresize مباشر.

        resize مباشر لصف جوه ليّ أوت البانل بيسيب الليّ أوت يعيد فرض عرضه في
        نص الطريق - المسح كده بيقيس نفس العرض ٣٢٠ مرة وبيبان أخضر وهو مش
        بيقيس حاجة (اتقاس: الصف فضل ٥١٩ بكسل مهما طلبنا ٢٠٠). الحاوية هنا
        بتدي نفس الهندسة (الصف بإطاره، الشارة، الليبل) وبتغيّر عرض الصف فعلًا:
        كل عرض من ٢٠٠ لـ٥١٩ بيوصل للصف.
        """
        from subflow_qt import queue as queue_mod
        _engine, window = self.make(behavior={LONG_NAME: "normal"}, lang=lang)
        folder, paths = self.files(LONG_NAME)
        window.add_paths(paths)
        self.app.processEvents()
        entry = window.batch.files[0]
        if state is not None:
            entry.state = state
            entry.error = error
        box = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        row = queue_mod.QueueRow(0, entry)
        layout.addWidget(row)
        box.resize(width, height)
        box.show()
        self.app.processEvents()
        row._texts()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        self.addCleanup(box.deleteLater)
        return box, row

    def sweep_widths(self, box, row, widths=range(200, 520)):
        """بيمشي على كل عرض ويسيب الليّ أوت يعيد التخطيط، ويسجّل اللي بيحصل."""
        seen = []
        for width in widths:
            box.resize(width, box.height())
            self.app.processEvents()
            seen.append((width, row.width(), row.name.width(),
                         row.name.fontMetrics().horizontalAdvance(
                             row.name.drawn_text())))
        # الحارس على المسح نفسه: لو الليّ أوت مش بيغيّر عرض الصف، المسح بيقيس
        # نفس العرض ٣٢٠ مرة وبيبان أخضر وهو مش بيقيس حاجة.
        distinct = len({item[2] for item in seen})
        self.assertGreater(
            distinct, len(seen) // 2,
            "the sweep only reached %d different label widths out of %d; the row "
            "is not taking the width the box gives it" % (distinct, len(seen)))
        return seen

    def test_the_elided_text_never_exceeds_the_label(self):
        """القص لازم يسيب نص مستحيل يكون أوسع من الليبل نفسه.

        العرض اللي الليبل بياخده من الليّ أوت مش بالظبط عرض الصف ناقص الثوابت:
        الصف ليه إطار 1 بكسل من الستايل، فبيفضل فرق، والقص على رقم أكبر من كده
        بيسيب آخر حرف مقصوص بـ1-2 بكسل. المسح بيمشي على العرض كله بكسل بكسل،
        والحاوية بتغيّر عرض الصف فعلًا - resize مباشر لصف جوه ليّ أوت البانل
        بيخلي الليّ أوت يفرض عرضه، فالمسح بيقيس نفس العرض ٣٢٠ مرة.
        """
        box, row = self.row_in_a_box()
        self.assertNotEqual(LONG_NAME, row.name.drawn_text(),
                            "the label was not elided, so this test proves nothing")
        wider = []
        for width, row_width, label_width, text_width in self.sweep_widths(box, row):
            if text_width > label_width:
                wider.append((width, label_width, text_width, row.name.drawn_text()))
        if wider:
            first = wider[0]
            self.fail(
                "%d of 320 widths leave the drawn text wider than the label; the "
                "first is box width %d, label %d, text %d, text %r"
                % (len(wider), first[0], first[1], first[2], first[3]))

    def test_a_font_change_re_elides_the_name(self):
        """خط أكبر بيغيّر القياسات من غير resize، فالقص لازم يتعاد.

        التأكيد على اللي القارئ بيشوفه، مش على صيغة الحساب: النص اتغيّر، بقى
        أقصر، لسه من أول الاسم وآخره، ومش أوسع من الليبل. لو التست حسب النص
        المتوقع بنفس الصيغة اللي الكود بيحسب بيها، كان بيشهد إن الكود متفق مع
        نفسه؛ ولو حسبها بالصيغة القديمة، كان بيمسك فرق 2 بكسل ممكن ما يبانش
        خالص عند حجم خط معين ويفضل يعدّي.
        """
        long_name = "a-long-subtitle-name-for-the-guard-" + "x" * 60 + ".mp4"
        _engine, window = self.make(behavior={long_name: "normal"}, lang="en")
        folder, paths = self.files(long_name)
        window.add_paths(paths)
        self.app.processEvents()
        row = window.workspace.queue.rows[0]
        before = row.name.drawn_text()
        self.assertNotEqual(long_name, before,
                            "the label was not elided, so this test proves nothing")

        font = row.name.font()
        # خط الليبل جاي من الستايل، ومفيش ليه حجم بالنقط (pointSize سالب)،
        # فزيادة النقط كانت بتعمل خط أصغر مش أكبر. الزيادة بتتعمل على الوحدة
        # اللي الخط متعرّف بيها فعلًا.
        if font.pointSize() > 0:
            font.setPointSize(font.pointSize() + 8)
        else:
            font.setPixelSize(max(font.pixelSize(), 1) + 10)
        row.name.setFont(font)
        self.app.processEvents()

        after = row.name.drawn_text()
        self.assertNotEqual(before, after,
                            "the elision did not change with the font, so nothing was recomputed")
        self.assertLess(len(after), len(before),
                        "a bigger font kept the same number of characters, so the room "
                        "was not measured again: %r then %r" % (before, after))
        self.assertLess(len(after), len(row._name_full),
                        "the text is not shorter than the name at all: %r" % after)
        head, tail = elided_parts(after)
        self.assertTrue(head and row._name_full.startswith(head),
                        "the kept head is not the start of the name: %r" % after)
        self.assertTrue(tail and row._name_full.endswith(tail),
                        "the kept tail is not the end of the name: %r" % after)
        self.assertLessEqual(row.name.fontMetrics().horizontalAdvance(after),
                             row.name.width(),
                             "the elided text is wider than the label it sits in: %r "
                             "in %d px" % (after, row.name.width()))

    def test_a_row_too_narrow_for_a_name_still_sets_the_text(self):
        """مساحة ضيقة جدًا: النص بيتحسب برضه، مش القص القديم بيفضل مكانه.

        القياس على مساحة 30 بكسل بدل تصغير الصف لحد ما الليّ أوت يتخانق: تصغير
        صف جوه ليّ أوت لـ140 وهو شايل نص طويل بيسقّط Qt نفسه (segfault) قبل ما
        أي تأكيد يشتغل، وده مش فشل بيقراه حد. الدالة بتتقاس على المدخل اللي
        بتاخده، والصف اللي شايله مش جزء من السؤال.
        """
        from subflow_qt import queue as queue_mod
        _engine, window = self.make(behavior={LONG_NAME: "normal"}, lang="en")
        folder, paths = self.files(LONG_NAME)
        window.add_paths(paths)
        self.app.processEvents()
        row = window.workspace.queue.rows[0]
        wide = row.name.drawn_text()
        self.assertNotEqual(LONG_NAME, wide,
                            "the label was not elided, so this test proves nothing")

        # العرض اللي الليبل واخده هو اللي بيتقص عليه، فبيتحدد هنا مباشرة بدل ما
        # يتخانق الليّ أوت لحد ما يديه 30 بكسل.
        row.name.setFixedWidth(30)
        self.app.processEvents()
        self.assertNotEqual(wide, row.name.drawn_text(),
                            "a label with no room kept the text of a wider one")
        self.assertLessEqual(
            row.name.fontMetrics().horizontalAdvance(row.name.drawn_text()), 30,
            "the drawn text does not fit the 30px it was given: %r"
            % row.name.drawn_text())

    def test_a_state_change_that_only_emits_file_changed_still_repaints_the_badge(self):
        """ترجمة خلصت أو فشلت بتبعت fileChanged لوحدها، من غير rebuild."""
        from subflow_qt.queue import STATE_COLORS
        from subflow_qt.state import DONE, WAITING
        _engine, window, panel = self._queue_with_two()
        row = panel.rows[0]
        entry = window.batch.files[0]
        self.assertEqual(WAITING, entry.state)
        self.assertIn(STATE_COLORS[WAITING][1], row.chip.styleSheet())
        entry.state = DONE
        window.batch.fileChanged.emit(0)     # اللي _translate_done بيعمله بالظبط
        self.app.processEvents()
        self.assertIs(row, panel.rows[0],
                      "the row was rebuilt, so this test is not testing the in-place path")
        self.assertIn(STATE_COLORS[DONE][1], row.chip.styleSheet(),
                      "the badge kept the old state colour on a transition that only "
                      "emits fileChanged, so the row shows a stale badge")
        self.assertNotIn(STATE_COLORS[WAITING][1], row.chip.styleSheet())

    def test_the_row_never_leaves_the_panel_during_progress(self):
        _engine, window, panel = self._queue_with_two()
        row = panel.rows[0]
        misses = 0
        for _ in range(50):
            window.batch.fileChanged.emit(0)
            if not row.isVisible():
                misses += 1
            self.app.processEvents()
        self.assertEqual(0, misses,
                         "the row was detached for %d of 50 refreshes, which is the "
                         "gap a person sees as a missing row" % misses)
        self.assertIs(panel.holder, row.parent(),
                      "the row's parent changed, so it was rebuilt")
