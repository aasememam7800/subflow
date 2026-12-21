# -*- coding: utf-8 -*-
"""Workspace file drops, subtitle-only inputs and Explorer handoff."""
import os
import tempfile
import time
import unittest
from unittest import mock

from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video, wait_until

if HAVE_QT:
    from test_qt import QtCore, QtGui, QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_a_dropped_docx_goes_to_translate_in_text_mode(self):
        import zipfile
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "report.docx")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml",
                             '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                             'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>نص</w:t>'
                             '</w:r></w:p></w:body></w:document>')
        # المستند مالوش توقيتات، فمكانه صفحة الترجمة في وضع النص: الملف بيتحط
        # فيها على طول، ومش بيتضاف للطابور كأنه فيديو.
        said = window._route_dropped([path])
        self.assertEqual(len(window.batch.files), 0)
        self.assertTrue(any("report.docx" in line for line in said),
                        "a document was routed without naming it: %r" % (said,))
        self.assertIsNotNone(window._translate_dialog, "no translate page was opened")
        page = window._translate_dialog.page
        self.assertEqual(os.path.abspath(page.picker.path()), os.path.abspath(path))
        self.assertTrue(page.text_mode(), "a document must open in text mode")
        self.assertTrue(page.document_mode())

    def test_an_encrypted_document_says_password_not_unsupported(self):
        # «محمي بكلمة سر» و«صيغة مش مدعومة» مشكلة مختلفة وحل مختلف
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "locked.docx")
        with open(path, "wb") as handle:
            handle.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
        said = window._route_dropped([path])
        message = " ".join(said)
        self.assertIn("كلمة سر", message)
        self.assertNotIn("مش مدعوم", message)

    def test_an_old_doc_says_which_format_and_what_to_do(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "old.doc")
        open(path, "wb").write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
        said = window._route_dropped([path])
        self.assertIn(".docx", " ".join(said))

    def test_a_dropped_file_is_classified_by_what_it_is(self):
        from subflow_qt import routing
        folder = tempfile.mkdtemp()
        made = {}
        for name, body in (("movie.mp4", "x"), ("subs.srt", "1\n00:00:00,000 --> 00:00:01,000\nhi\n"),
                           ("styled.ass", "[Script Info]\n"), ("glossary.txt", "name\tالاسم\nterm\tالمصطلح\n"),
                           ("transcript.txt", "just some words with no timings at all\n"),
                           ("sheet.docx", "x")):
            path = os.path.join(folder, name)
            open(path, "w", encoding="utf-8").write(body)
            made[name] = path
        exts = (".mp4", ".mp3", ".wav")
        self.assertEqual(routing.classify(made["movie.mp4"], exts), routing.MEDIA)
        self.assertEqual(routing.classify(made["subs.srt"], exts), routing.SUBTITLE)
        self.assertEqual(routing.classify(made["styled.ass"], exts), routing.SUBTITLE)
        self.assertEqual(routing.classify(made["glossary.txt"], exts), routing.PAIRS)
        self.assertEqual(routing.classify(made["transcript.txt"], exts), routing.TEXT)
        # المستندات بقت مدعومة: docx بيتبعت لوضع النص، والنوع المجهول لسه مجهول
        self.assertEqual(routing.classify(made["sheet.docx"], exts), routing.DOCUMENT)
        unknown = os.path.join(folder, "thing.xyz")
        open(unknown, "w").write("x")
        self.assertEqual(routing.classify(unknown, exts), routing.UNKNOWN)
        # نص عادي فيه فاصل في سطر واحد بس مش قاموس
        mixed = os.path.join(folder, "mixed.txt")
        open(mixed, "w", encoding="utf-8").write("name\tالاسم\nand then a normal sentence\n")
        self.assertEqual(routing.classify(mixed, exts), routing.TEXT)

    def test_a_dropped_subtitle_opens_in_the_editor(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "subs.srt")
        open(srt, "w", encoding="utf-8").write(
            "1\n00:00:00,000 --> 00:00:01,000\nhello\n\n2\n00:00:02,000 --> 00:00:03,000\nworld\n")
        window._route_dropped([srt])
        # المحرر في الشاشة الواحدة هو لوحة السطور: نفس السطور بنفس الترتيب.
        self.assertEqual(os.path.abspath(window.lineset.path), os.path.abspath(srt))
        self.assertEqual([line.text for line in window.lineset.lines], ["hello", "world"])
        # ومش اتضاف للطابور كأنه فيديو
        self.assertEqual(len(window.batch.files), 0)

    def test_a_dropped_text_file_says_it_has_no_timings(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        txt = os.path.join(folder, "transcript.txt")
        open(txt, "w", encoding="utf-8").write("words without any timing information\n")
        said = window._route_dropped([txt])
        # النص مالوش توقيتات: بيتبعت لصفحة الترجمة في وضع النص، ومستحيل يتعامل
        # كسطر واحد بتوقيت مخترع: المحرر بيفضل فاضي والطابور كمان.
        self.assertIn("transcript.txt", " ".join(said))
        self.assertEqual(window.lineset.path, "")
        self.assertEqual(len(window.batch.files), 0)
        page = window._translate_dialog.page
        self.assertEqual(os.path.abspath(page.picker.path()), os.path.abspath(txt))
        self.assertTrue(page.text_mode())

    def test_a_dropped_glossary_goes_to_settings_ready_to_import(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        txt = os.path.join(folder, "glossary.txt")
        open(txt, "w", encoding="utf-8").write("name\tالاسم\nterm\tالمصطلح\n")
        said = window._route_dropped([txt])
        # القاموس بيتجهّز في خانة الاستيراد اللي في الإعدادات، والصفحة بتتفتح
        self.assertIn("glossary.txt", " ".join(said))
        self.assertEqual(len(window.batch.files), 0)
        self.assertIsNotNone(window._drop_settings, "the settings page did not open")
        from subflow_qt.strings import tr
        self.assertEqual(window._drop_settings.page.glossary_hint.text(),
                         tr("glossary_ready") % "glossary.txt")

    def _drop(self, window, paths):
        """سحب حقيقي على النافذة: نفس الحدث اللي Qt بيبعته، مش نداء للدالة."""
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(path) for path in paths])
        point = QtCore.QPointF(window.rect().center())
        event = QtGui.QDropEvent(point, QtCore.Qt.CopyAction, mime,
                                 QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        window.dropEvent(event)
        return event

    def test_dropping_files_on_the_window_fills_the_queue(self):
        """السحب على أي حتة في الشاشة الواحدة بيضيف الملفات، والفولدر بيقول ليه لأ."""
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = make_video(folder, "dropped.mp4")
        note = os.path.join(folder, "notes.txt")
        with open(note, "w", encoding="utf-8") as handle:
            handle.write("x")
        self._drop(window, [clip])
        self.app.processEvents()
        self.assertEqual([os.path.basename(entry.path) for entry in window.batch.files],
                         ["dropped.mp4"])
        # الفولدر مالوش مكان في الطابور، والرد بيقول كده بدل ما يبلع السحبة
        self._drop(window, [folder])
        self.app.processEvents()
        self.assertEqual(len(window.batch.files), 1)
        self.assertIn(os.path.basename(folder), window.statusBar().currentMessage())

    def test_a_dropped_subtitle_opens_in_the_lines_panel_and_other_kinds_say_why(self):
        """قرار المنتج: الترجمة بتتفتح، والنص والمستند والقاموس بيترفضوا بسببهم."""
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        subtitle = make_srt(folder, "dropped.srt", lines=3)
        self._drop(window, [subtitle])
        self.app.processEvents()
        self.assertEqual(os.path.abspath(window.lineset.path), os.path.abspath(subtitle))
        self.assertIn(os.path.basename(subtitle), window.statusBar().currentMessage())
        # نص من غير توقيتات: يترفض بصوت عالي، ومش يتضاف للطابور
        text = os.path.join(folder, "notes.txt")
        with open(text, "w", encoding="utf-8") as handle:
            handle.write("just words\n")
        before = len(window.batch.files)
        self._drop(window, [text])
        self.app.processEvents()
        self.assertEqual(len(window.batch.files), before)
        self.assertIn(os.path.basename(text), window.statusBar().currentMessage())

    def test_dropping_while_busy_adds_nothing_and_says_so(self):
        engine, window = self.make(behavior={"a.mp4": "slow"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        before = len(window.batch.files)
        self._drop(window, [make_video(None, "late.mp4")])
        self.app.processEvents()
        self.assertEqual(len(window.batch.files), before)
        from subflow_qt.strings import tr
        self.assertEqual(window.statusBar().currentMessage(), tr("drop_busy"))
        window.ask_quit = lambda: True
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=15))

    def test_a_subtitle_alone_enters_the_queue_and_is_edited(self):
        """ترجمة لوحدها: تدخل الشاشة وتتعدّل وتتصدّر، والفيديو بيتختار بعدين."""
        engine, window = self.make(behavior={}, lang="en")
        srt = make_srt(None, "alone.srt", lines=3)
        added = window.add_paths([srt])
        self.assertEqual(len(window.batch.files), 1)
        entry = window.batch.files[0]
        self.assertEqual(entry.srt, srt)
        self.assertEqual(entry.path, "")
        window.show_file(0)
        self.app.processEvents()
        self.assertEqual(window.lineset.path, srt)
        self.assertEqual(len(window.lineset), 3)
        self.assertTrue(added)

    def test_a_subtitle_alone_asks_for_its_video_before_burning(self):
        engine, window = self.make(behavior={}, lang="en")
        srt = make_srt(None, "alone2.srt", lines=3)
        video = make_video(None, "alone2.mp4")
        window.add_paths([srt])
        window.show_file(0)
        self.app.processEvents()
        entry = window.batch.files[0]
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(video, "")):
            self.assertEqual(window.attach_video(entry), video)
        self.assertEqual(entry.video, video)
        self.assertEqual(window._entry_video(entry), video)

    def test_a_subtitle_alone_with_no_video_chosen_does_not_burn(self):
        engine, window = self.make(behavior={}, lang="en")
        srt = make_srt(None, "alone3.srt", lines=3)
        window.add_paths([srt])
        window.show_file(0)
        self.app.processEvents()
        entry = window.batch.files[0]
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=("", "")):
            self.assertFalse(window.burn_mp4(entry))
        self.assertEqual(entry.burned, "")

    def test_a_handed_over_video_is_added_and_waits_for_the_start(self):
        """كليك يمين بيضيف الملف ويقف: البدء قرار الشخص، مش خطوة مخفية."""
        engine, window = self.make({"slow.mp4": "slow"})
        _, (path,) = self.files("slow.mp4")
        window.open_paths([path])
        self.assertEqual([entry.path for entry in window.batch.files], [path])
        # الحالة نفسها، مش بس إن المحرك لسه ما اتنادىش: الخيط ممكن ما يكونش
        # وصل للمحرك بعد، فاللي بيثبت إن مفيش بدء هو إن النافذة مش مشغولة.
        self.assertFalse(window.is_busy(),
                         "a file handed over from Explorer started without being asked")
        self.assertEqual([], engine.calls,
                         "a file handed over from Explorer started without being asked")
        # البدء المؤجل كمان: QTimer.singleShot(0, start_batch) مش بيبان في
        # نفس اللحظة، فالـevent loop بيلف شوية قبل ما نقول «مفيش بدء».
        end = time.time() + 0.4
        while time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertFalse(window.is_busy(),
                         "a file handed over from Explorer started without being asked, "
                         "once the event loop had run")
        self.assertEqual([], engine.calls,
                         "a file handed over from Explorer reached the engine without "
                         "being asked, once the event loop had run")
        self.assertTrue(window.start_batch(),
                        "the start control refused to start a queue it was just handed")
        self.assertTrue(wait_until(self.app, lambda: len(engine.calls) == 1),
                        "the start control did not start the handed-over file")
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy()))

    def test_a_handed_over_text_file_goes_where_it_belongs(self):
        engine, window = self.make()
        _, (path,) = self.files("notes.txt")
        window.open_paths([path])
        # مفيش صفحة ترجمة في الشاشة الواحدة: النص بيتقال سببه في شريط الحالة،
        # وأهم حاجة إنه ما بيبدأش تفريغ.
        self.assertIn("notes.txt", window.statusBar().currentMessage())
        self.assertEqual(engine.calls, [], "a text file must not start a transcription")

    def test_a_type_the_app_cannot_use_is_said_in_a_message(self):
        engine, window = self.make()
        _, (path,) = self.files("archive.zip")
        # main كان بيرد برسالة منبثقة؛ الشاشة الواحدة بترد في شريط الحالة.
        # اللي بيتأكد منه ما اتغيرش: الرفض بيتقال وبيسمّي الملف، ومفيش تشغيل.
        window.open_paths([path])
        message = window.statusBar().currentMessage()
        self.assertTrue(message, "a file type the app cannot use was refused silently")
        self.assertIn("archive.zip", message)
        self.assertEqual(engine.calls, [])


if __name__ == "__main__":
    unittest.main()
