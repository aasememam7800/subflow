# -*- coding: utf-8 -*-
"""الجملة اللي بتقول النص بيروح فين موجودة على السطح، مش في بطاقة بس."""
import unittest

from unittest import mock

from test_qt import HAVE_QT, WorkspaceFixture, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class DisclosureTest(WorkspaceFixture, unittest.TestCase):
    def _window_with_engine(self, engine_name):
        _engine, window = self.make(lang="en")
        window.batch.preset.engine_name = engine_name
        window.workspace.queue.retranslate()
        for _ in range(4):
            self.app.processEvents()
        return window

    def test_an_online_engine_says_the_text_goes_to_an_external_service(self):
        # الطرق التلاتة اللي مش بتعدّي على بطاقة «قبل البدء» (إعادة المحاولة،
        # المتابعة، زر البدء جنب القايمة) لازم تقول نفس الجملة.
        window = self._window_with_engine("google")
        text = window.workspace.queue.disclosure.text()
        self.assertIn("Google", text)
        self.assertIn("external service", text)
        self.assertTrue(window.workspace.queue.disclosure.isVisibleTo(window.workspace.queue))

    def test_an_on_device_engine_says_the_text_stays_here(self):
        window = self._window_with_engine("argos")
        text = window.workspace.queue.disclosure.text()
        self.assertIn("stays on this machine", text)

    def test_an_unknown_engine_does_not_claim_the_text_stays_here(self):
        # الاسم اللي مش محرك ما ينفعش ياخد وعد «بيفضل على الجهاز» بالاحتياطي:
        # `is_online_engine` بترجّع False لأي اسم مش في القايمة، وكان الفوتر
        # بيقول «محلي / من غير إنترنت» على اسم مش موجود أصلًا.
        window = self._window_with_engine("no-such-engine")
        text = window.workspace.queue.disclosure.text()
        self.assertIn("not known", text)
        self.assertNotIn("stays on this machine", text)
        self.assertNotIn("no internet", window.workspace.queue.footer.text().lower())

    def test_the_disclosure_survives_a_start_from_the_queue_button(self):
        # البدء من جنب القايمة بيدخل على طول من غير البطاقة؛ الجملة لازم تفضل
        # على الشاشة بعد الضغط كمان، مش تختفي مع أول تشغيل.
        window = self._window_with_engine("google")
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        self.assertTrue(wait_until(self.app, lambda: len(window.batch.files) == 1))
        before = window.workspace.queue.disclosure.text()
        window.start_batch()
        for _ in range(10):
            self.app.processEvents()
        self.assertEqual(window.workspace.queue.disclosure.text(), before)
        self.assertTrue(window.workspace.queue.disclosure.isVisibleTo(window.workspace.queue))


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WatchDisclosureTest(WorkspaceFixture, unittest.TestCase):
    def test_a_watched_folder_says_where_the_text_goes(self):
        # الملف اللي بيتلقّط من فولدر مراقَب بيتنفّذ من غير حد قدام الشاشة،
        # فالسطر لازم يكون في بانل المراقبة (مكان قرار المراقبة) وفي سطر
        # المراقبة في الشريط (المكان اللي بيتشاف بعدين) - مش في بطاقة.
        # الميزة مقفولة افتراضيًا، والتست بيفتحها عشان سطر الشريط يتبني.
        import subflow_qt.frozen as frozen_module
        real_enabled = frozen_module.enabled
        with mock.patch.object(frozen_module, "enabled",
                               lambda name: True if name == "folder_watch" else real_enabled(name)):
            _engine, window = self.make(lang="en")
        # المحرك اللي التشغيل بيمشي بيه فعلًا هو اختيار البطاقة لما يكون
        # مختار؛ تسمية القالب لوحدها مش اختيار.
        window.batch.settings["translate_engine"] = "google"
        window._sync_tray()
        self.assertEqual(window.batch.run_engine(), "google",
                         "the run engine is not the one this test sets, so it proves nothing")
        self.assertIn("external service", window.watch.disclosure.text(),
                      "the watch panel does not say where the text goes")
        self.assertIsNotNone(window.activity_action,
                             "the watch line was not built, so this proves nothing")
        self.assertIn("external service", window.activity_action.text(),
                      "the watch activity line does not say where the text goes")
