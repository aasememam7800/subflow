# -*- coding: utf-8 -*-
"""ترجمة بتوصل مع الفيديو في نفس الدروب: صف الطابور بيقول كده."""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SiblingSubtitleTest(WorkspaceFixture, unittest.TestCase):
    def test_a_video_dropped_with_its_srt_names_the_srt_on_its_row(self):
        # الدروب بيسيب الترجمة في المحرر والفيديو في الطابور، فالصف كان بيبان
        # كأن مفيش ترجمة جت معاه خالص. السطر اللي في الصف هو المكان الوحيد اللي
        # اللي بيبص على الطابور بيعرف منه إن ترجمة جت مع الفيديو.
        _engine, window = self.make()
        video = make_video()
        srt = make_srt()
        window.open_paths([video, srt])
        self.assertEqual(len(window.batch.files), 1)
        entry = window.batch.files[0]
        self.assertEqual(entry.sibling_srt, srt)
        self.assertTrue(wait_until(self.app, lambda: len(window.workspace.queue.rows) == 1))
        row = window.workspace.queue.rows[0]
        self.assertIn("clip.srt", row._meta_text())
        # عرض بس: مسار التصدير ما اتغيّرش، والتفريغ مش بيتخطّى
        self.assertEqual(entry.srt, "")

    def test_a_video_dropped_alone_says_nothing_about_a_subtitle(self):
        # نفس الصف من غير ترجمة معاه: مفيش سطر بيوعد بحاجة مش موجودة.
        _engine, window = self.make()
        video = make_video()
        window.open_paths([video])
        entry = window.batch.files[0]
        self.assertEqual(entry.sibling_srt, "")
        self.assertTrue(wait_until(self.app, lambda: len(window.workspace.queue.rows) == 1))
        row = window.workspace.queue.rows[0]
        self.assertNotIn("clip.srt", row._meta_text())

    def test_a_subtitle_for_another_video_is_not_paired(self):
        # المطابقة بالاسم من غير الامتداد: ترجمة اسمها مختلف ما بتتكتبش على
        # الفيديو ده، وإلا الصف بيقول ترجمة مش بتاعته.
        _engine, window = self.make()
        video = make_video(name="clip.mp4")
        other = make_srt(name="other.srt")
        window.open_paths([video, other])
        entry = window.batch.files[0]
        self.assertEqual(entry.sibling_srt, "")
        self.assertTrue(wait_until(self.app, lambda: len(window.workspace.queue.rows) == 1))
        row = window.workspace.queue.rows[0]
        self.assertNotIn("other.srt", row._meta_text())
