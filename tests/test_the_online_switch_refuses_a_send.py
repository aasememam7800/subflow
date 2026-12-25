# -*- coding: utf-8 -*-
"""مفتاح «اسمح بمحركات أونلاين» بيمنع الإرسال فعلًا - والسبب بيوصل للصف.

ده الضمان نفسه، والجمل اللي على الواجهات بتتكلم عنه. التست بيتأكد من تلاتة:
الرفض بيحصل برسالة الإعداد من الكتالوج، ومفيش أي طلب طلع على الشبكة، والصف
بيروي نفس الجملة دي على الطريقين اللي مش بيعدّوا على البطاقة.

الفرق المهم: الصف مش بيتأكد إنه «فيه سبب» - أي سبب. الفشل اللي بيتفعّل هنا هو
النداء الحقيقي على translate_rows بمحرك أونلاين والمفتاح مقفول، فالسبب اللي
بيوصل للصف هو جملة الكتالوج اللي المحرك نفسه رماها. لو الجملة اتخفت وبقى
الصف بيوري كلام عام، التست بيقع.
"""
import unittest
from unittest import mock

from test_qt import HAVE_QT, WorkspaceFixture, wait_until


def _catalogue_message():
    import translate
    return translate.t("Online engines are off: nothing was sent to any service. "
                       "Turn them on in Settings first.")


class TheSwitchRefusesTheSend(unittest.TestCase):
    def test_an_online_engine_with_the_switch_off_sends_nothing_and_says_why(self):
        import translate
        sent = []

        def no_send(*args, **kwargs):
            sent.append(1)
            raise AssertionError("something was sent to a service with online engines off")

        with mock.patch.object(translate.urllib.request, "urlopen", no_send):
            translate.set_online_allowed(False)
            try:
                # المحرك نفسه (EngineError) مش Exception: محاولة إرسال بترفع
                # AssertionError من no_send، ولو الرفض اتشال لازم توصل كإرسال
                # حصل، مش كرسالة غلط.
                with self.assertRaises(translate.EngineError) as caught:
                    translate.translate_rows(None, "en", "ar",
                                             [[1, "00:00:00,000", "00:00:02,000", "hello"]],
                                             engine="google")
            finally:
                translate.set_online_allowed(False)
        self.assertEqual(str(caught.exception), _catalogue_message())
        self.assertEqual(sent, [], "a request went out before the refusal")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheRefusalReachesTheRow(WorkspaceFixture, unittest.TestCase):
    """الصف بيروي جملة الكتالوج، مش أي سبب - على زرار الدفعة وعلى المتابعة."""

    def _refused_start(self, window, video, start):
        """تشغيل حقيقي بمحرك أونلاين والمفتاح مقفول، وبيرجّع الطلبات اللي طلعت."""
        import translate
        sent = []
        rows = [[1, "00:00:00,000", "00:00:02,000", "hello"]]

        def no_send(*args, **kwargs):
            sent.append(1)
            raise AssertionError("something was sent to a service with online engines off")

        def process_one(video, settings, job, on_status, on_progress, on_cue=None, batch=None):
            # النداء الحقيقي: المفتاح هو اللي بيرفض هنا، والرسالة من الكتالوج.
            return translate.translate_rows(None, "en", "ar", rows, engine="google")

        with mock.patch.object(translate.urllib.request, "urlopen", no_send):
            translate.set_online_allowed(False)
            try:
                with mock.patch.object(window.engine, "process_one", process_one):
                    start()
                    self.assertTrue(wait_until(self.app, lambda: window.batch.files
                                               and window.batch.files[0].state == "failed",
                                               timeout=10),
                                    "the refused start never reached a failed row")
            finally:
                translate.set_online_allowed(False)
        return sent

    def _assert_the_row_says_why(self, window, sent):
        entry = window.batch.files[0]
        row = window.workspace.queue.rows[0]
        self.assertIn(_catalogue_message(), str(entry.error),
                      "the row's entry does not carry the catalogue sentence")
        self.assertTrue(row.reason.isVisibleTo(row), "the reason exists but the row does not show it")
        self.assertIn(_catalogue_message(), row.reason.text(),
                      "the row shows a reason, but not the one the engine gave")
        self.assertEqual(sent, [], "a request went out before the refusal")

    def test_the_queue_button_shows_the_reason_on_the_row(self):
        _engine, window = self.make()
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        self.assertTrue(wait_until(self.app, lambda: len(window.batch.files) == 1))
        sent = self._refused_start(window, video, window.start_batch)
        self._assert_the_row_says_why(window, sent)

    def test_a_watch_start_shows_the_reason_on_the_row(self):
        _engine, window = self.make()
        folder, (video,) = self.files("clip.mp4")
        if not hasattr(window.watch_host, "start_watched"):
            self.skipTest("this build has no watch host")
        # البصمة الحقيقية للملف: المتابعة بتقارن بيها قبل ما تقرا الميديا،
        # والنص مكانها بيرمي TypeError اللي بيتحوّل لرسالة فشل - يعني التست
        # كان هينجح على غلطته هو، مش على الرفض.
        import os
        from subflow_qt.folder_watch import Fingerprint
        signature = Fingerprint.from_stat(os.stat(video))
        with mock.patch.object(window.engine, "preflight", lambda *a, **k: {"enough": True}):
            sent = self._refused_start(window, video,
                                       lambda: window.watch_host.start_watched(video, signature))
        self._assert_the_row_says_why(window, sent)
