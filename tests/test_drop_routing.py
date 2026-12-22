# -*- coding: utf-8 -*-
"""السحب على الشاشة كلها: كل امتداد بيروح لوجهته، ورسالة واحدة بتقول راح فين.

الشاشة الواحدة هي هدف السحب كله، مش صندوق واحد. الاختبار هنا بيسحب بحدث Qt
حقيقي على النافذة وعلى ودجت جواها، لأن الخانة اللي بتقبل سحب نص (خانة البحث)
كانت هتاكل الملف وتكتب مساره جوه السطر.

القاعدة اللي بيتأكد منها الملف: مفيش ملف بيتقبل وبعدين يتشال من غير كلمة،
ومفيش ملف بيتحوّل لحاجة تانية عشان يبقى له مكان (نص من غير توقيتات مش سطر
واحد بتوقيت مخترع).
"""
import os
import sys
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)
from qt_teardown import destroy  # noqa: E402

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

import test_qt                                        # noqa: E402
from subflow_qt.strings import tr                     # noqa: E402


def write(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return path


def make_docx(folder, name="report.docx"):
    path = os.path.join(folder, name)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml",
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                         'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>نص</w:t>'
                         '</w:r></w:p></w:body></w:document>')
    return path


def cue_file(folder, name):
    """ملف ترجمة صالح بالامتداد المطلوب."""
    body = "1\n00:00:00,000 --> 00:00:01,000\nhello\n\n2\n00:00:02,000 --> 00:00:03,000\nworld\n"
    if name.endswith(".vtt"):
        body = ("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nhello\n\n"
                "00:00:02.000 --> 00:00:03.000\nworld\n")
    elif name.endswith((".ass", ".ssa")):
        # ملف ASS حقيقي: الشكل القديم هنا كان ناقص قسم الأنماط وصف الـFormat
        # الصح، والمحرك ما كانش بيقراه أصلًا - والاختبار كان بيعدّي لأن
        # القراءة الفاشلة كانت بتتبلع والمحرر بيفضل فاضي.
        body = ("[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\n"
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
                "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
                "MarginL, MarginR, MarginV, Encoding\n"
                "Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
                "0,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1\n\n[Events]\n"
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
                "Effect, Text\n"
                "Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,hello\n"
                "Dialogue: 0,0:00:02.00,0:00:03.00,Default,,0,0,0,,world\n")
    return write(folder, name, body)


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class DropRoutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def setUp(self):
        self.i18n.set_language("ar")

    def make(self, lang="ar"):
        from subflow_qt.window import MainWindow
        self.i18n.set_language(lang)
        engine = test_qt.FakeEngine()
        values = engine.load_settings()
        values["ui_language"] = lang
        self.theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        window.apply_direction()
        window.resize(1440, 900)
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        return engine, window

    def drop(self, target, paths):
        """سحب حقيقي على ودجت جوه النافذة.

        Qt مش بيسلّم حدث Drop مصطنع لدالة notify (بيرفضه قبل الفلتر)، فالسحب
        بيتعمل زي ما Qt بيعمله: DragEnter بيتسلّم عادي، وDrop بيتندَه على
        الفلتر نفسه - نفس الدالة اللي Qt بينادي عليها في البرنامج الشغال.
        """
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(path) for path in paths])
        point = QtCore.QPointF(target.rect().center())
        enter = QtGui.QDragEnterEvent(point.toPoint(), QtCore.Qt.CopyAction, mime,
                                      QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(target, enter)
        event = QtGui.QDropEvent(point, QtCore.Qt.CopyAction, mime,
                                 QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        handled = target.window().eventFilter(target, event)
        self.app.processEvents()
        return event, handled

    def notice(self, window):
        return window.statusBar().currentMessage()

    # ---------- كل نوع لمكانه ----------
    def test_video_and_audio_go_to_the_queue(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")
        audio = test_qt.make_video(folder, "voice.mp3")
        self.drop(window, [clip, audio])
        self.assertEqual([os.path.basename(entry.path) for entry in window.batch.files],
                         ["clip.mp4", "voice.mp3"])
        self.assertIn("2", self.notice(window))
        self.assertEqual(window.lineset.path, "")

    def test_all_four_subtitle_formats_open_in_the_editor(self):
        # srt و ass كانوا شغالين، و vtt و ssa كانوا بيرجعوا «نوع مش معروف»
        for name in ("a.srt", "b.ass", "c.vtt", "d.ssa"):
            _engine, window = self.make()
            folder = tempfile.mkdtemp()
            path = cue_file(folder, name)
            self.drop(window, [path])
            self.assertEqual(os.path.abspath(window.lineset.path), os.path.abspath(path),
                             "%s did not open in the editor" % name)
            self.assertEqual(len(window.batch.files), 0,
                             "%s was queued as media" % name)
            self.assertIn(name, self.notice(window))

    def test_a_glossary_goes_to_the_import_box_in_settings(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = write(folder, "terms.csv", "name,الاسم\nterm,المصطلح\n")
        self.drop(window, [path])
        self.assertEqual(len(window.batch.files), 0)
        page = window._drop_settings.page
        self.assertTrue(window._drop_settings.isVisible(),
                        "the settings page did not open for a dropped glossary")
        self.assertEqual(page.glossary_hint.text(), tr("glossary_ready") % "terms.csv")
        self.assertIn("terms.csv", self.notice(window))

    def test_a_document_opens_in_translate_with_the_file_already_in_it(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = make_docx(folder)
        self.drop(window, [path])
        page = window._translate_dialog.page
        self.assertTrue(window._translate_dialog.isVisible())
        self.assertEqual(os.path.abspath(page.picker.path()), os.path.abspath(path))
        # وضع النص: مالوش توقيتات، فالناتج نص مترجم ومفيش حرق
        self.assertTrue(page.text_mode())
        self.assertIn("report.docx", self.notice(window))

    def test_a_text_file_is_not_invented_into_one_cue(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = write(folder, "notes.txt", "words without any timing information\n")
        self.drop(window, [path])
        # مكانه صفحة الترجمة في وضع النص، مش المحرر ومش الطابور
        self.assertEqual(window.lineset.path, "")
        self.assertEqual(len(window.lineset.lines), 0)
        self.assertEqual(len(window.batch.files), 0)
        page = window._translate_dialog.page
        self.assertEqual(os.path.abspath(page.picker.path()), os.path.abspath(path))
        self.assertTrue(page.text_mode())
        self.assertIn("notes.txt", self.notice(window))

    def test_a_tmx_is_memory_and_the_notice_names_the_import_button(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = write(folder, "memory.tmx",
                     '<?xml version="1.0" encoding="utf-8"?>\n<tmx version="1.4">'
                     '<body><tu><tuv xml:lang="en"><seg>hello</seg></tuv>'
                     '<tuv xml:lang="ar"><seg>مرحبا</seg></tuv></tu></body></tmx>\n')
        self.drop(window, [path])
        self.assertEqual(len(window.batch.files), 0)
        self.assertTrue(window._drop_settings.isVisible())
        message = self.notice(window)
        self.assertIn("memory.tmx", message)
        # الرسالة بتسمّي الزرار بالاسم اللي مكتوب عليه، مش «الإعدادات» عمومًا
        self.assertIn(tr("tm_import"), message)

    # ---------- السحب على أي حتة ----------
    def test_a_drop_on_a_text_field_still_reaches_the_window(self):
        # خانة البحث بتقبل سحب نص بنفسها: من غير الفلتر كان مسار الملف هيتكتب
        # جوه الخانة والملف يضيع
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "field.mp4")
        field = window.workspace.lines.find_field
        _event, handled = self.drop(field, [clip])
        self.assertTrue(handled, "the window filter did not take the drop")
        self.assertEqual([os.path.basename(entry.path) for entry in window.batch.files],
                         ["field.mp4"])
        self.assertEqual(field.text(), "")

    def test_a_drop_on_the_queue_column_and_on_the_lines_panel_both_work(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        for target in (window.workspace.queue, window.workspace.lines,
                       window.workspace.media):
            clip = test_qt.make_video(folder, "anywhere-%d.mp4" % len(window.batch.files))
            _event, handled = self.drop(target, [clip])
            self.assertTrue(handled, "the window filter let a child take the drop")
        self.assertEqual(len(window.batch.files), 3)

    def test_a_drop_on_another_window_is_left_alone(self):
        # نافذة الإعدادات فيها صناديق سحب بتاعة حالها (اختيار القاموس والخط):
        # الفلتر بتاع الشاشة مابياخدهاش منها
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "elsewhere.mp4")
        dialog = window.build_settings_dialog()
        dialog.show()
        self.app.processEvents()
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(clip)])
        event = QtGui.QDropEvent(QtCore.QPointF(10, 10), QtCore.Qt.CopyAction, mime,
                                 QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        self.assertFalse(window.eventFilter(dialog.page, event),
                         "the window took a drop aimed at the settings window")
        self.assertEqual(len(window.batch.files), 0)

    # ---------- سحبة واحدة فيها كل الأنواع ----------
    def test_a_mixed_drop_reaches_every_destination_with_one_notice(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")
        subtitle = cue_file(folder, "subs.vtt")
        glossary = write(folder, "terms.tsv", "name\tالاسم\nterm\tالمصطلح\n")
        document = make_docx(folder, "brief.docx")
        self.drop(window, [clip, subtitle, glossary, document])
        # الطابور
        self.assertEqual([os.path.basename(entry.path) for entry in window.batch.files],
                         ["clip.mp4"])
        # المحرر
        self.assertEqual(os.path.abspath(window.lineset.path), os.path.abspath(subtitle))
        # القاموس جاهز في الإعدادات
        self.assertEqual(window._drop_settings.page.glossary_hint.text(),
                         tr("glossary_ready") % "terms.tsv")
        # المستند في صفحة الترجمة
        self.assertEqual(os.path.abspath(window._translate_dialog.page.picker.path()),
                         os.path.abspath(document))
        # رسالة واحدة بتقول الأربعة
        message = self.notice(window)
        for name in ("clip.mp4", "subs.vtt", "terms.tsv", "brief.docx"):
            self.assertIn(name, message, "the one notice lost %s: %r" % (name, message))

    def test_one_document_at_a_time_is_said_out_loud(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        first = make_docx(folder, "one.docx")
        second = make_docx(folder, "two.docx")
        said = window._route_dropped([first, second])
        message = " ".join(said)
        self.assertIn("one.docx", message)
        self.assertIn("two.docx", message)
        self.assertEqual(os.path.abspath(window._translate_dialog.page.picker.path()),
                         os.path.abspath(first))

    # ---------- الرفض بيقول سببه ----------
    def test_every_refusal_names_the_file_and_the_reason(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        old_word = write(folder, "old.doc", "x")
        encrypted = os.path.join(folder, "locked.docx")
        with open(encrypted, "wb") as handle:
            handle.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
        pdf = write(folder, "scan.pdf", "%PDF-1.4\n")
        unknown = write(folder, "thing.xyz", "x")
        said = " ".join(window._route_dropped([old_word, encrypted, pdf, unknown]))
        self.assertIn("old.doc", said)
        self.assertIn(".docx", said)                 # البديل: احفظه .docx
        self.assertIn("locked.docx", said)
        self.assertIn("كلمة سر", said)               # مش «مش مدعوم»
        self.assertIn("scan.pdf", said)
        self.assertIn("PDF", said)
        self.assertIn("thing.xyz", said)
        self.assertEqual(len(window.batch.files), 0)
        self.assertIsNone(window._translate_dialog,
                          "a refused file opened the translate page")

    def test_a_duplicate_drop_says_it_is_already_in_the_queue(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "twice.mp4")
        window._route_dropped([clip])
        said = window._route_dropped([clip])
        self.assertEqual(len(window.batch.files), 1)
        self.assertIn(tr("route_queue_duplicate") % "twice.mp4", " ".join(said))

    # ---------- الشكل هو اللي بيحدد القاموس ----------
    def test_a_two_column_table_is_a_glossary_and_a_wider_one_is_a_document(self):
        from subflow_qt import routing
        folder = tempfile.mkdtemp()
        pairs = write(folder, "pairs.csv", "name,الاسم\nterm,المصطلح\n")
        wide = write(folder, "sheet.csv", "name,term,note\na,b,c\n")
        one = write(folder, "list.csv", "name\nterm\n")
        self.assertEqual(routing.classify(pairs), routing.PAIRS)
        self.assertEqual(routing.classify(wide), routing.DOCUMENT)
        self.assertEqual(routing.classify(one), routing.DOCUMENT)

    def test_the_new_messages_exist_in_both_languages(self):
        keys = ("route_queue", "route_queue_one", "route_queue_duplicate", "route_pairs",
                "route_pairs_first", "route_memory", "route_document",
                "route_document_first", "route_text", "route_subtitle",
                "route_subtitle_first", "route_subtitle_unsaved", "route_unknown")
        from subflow_qt.strings import _TABLE
        for key in keys:
            self.assertIn(key, _TABLE, "missing string: %s" % key)
            arabic, english = _TABLE[key]
            self.assertTrue(arabic.strip() and english.strip(), "empty string: %s" % key)
            self.assertNotEqual(arabic, english, "untranslated string: %s" % key)

    # ---------- الترجمة: تدخل المحرر أو تترفض بسبب ----------
    def test_a_dropped_subtitle_with_unsaved_edits_is_refused(self):
        """تعديلات مش محفوظة: الملف ما بيدخلش فوقها. قبل كده كان بيتسأل عن اسم
        مش موجود (dirty)، فالجواب دايمًا False والتعديلات بتضيع من غير كلمة."""
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        first = cue_file(folder, "first.srt")
        second = cue_file(folder, "second.srt")
        self.drop(window, [first])
        window.lineset.set_text(0, "edited by hand")
        self.assertTrue(window.lineset.has_unsaved(), "the edit was not recorded as unsaved")

        self.drop(window, [second])

        self.assertEqual(os.path.abspath(first), os.path.abspath(window.lineset.path),
                         "the unsaved file was replaced")
        self.assertEqual("edited by hand", window.lineset.at(0).text,
                         "the hand edit was lost")
        self.assertIn("second.srt", self.notice(window))
        self.assertIn(tr("route_subtitle_unsaved") % "second.srt", self.notice(window))

    def test_a_subtitle_that_is_not_readable_is_refused_with_its_reason(self):
        """ملف مش مقروء: «مش مقروء كترجمة» مش «فتحت الترجمة في المحرر»."""
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        broken = write(folder, "broken.srt", "this is not a subtitle\nneither is this\n")

        self.drop(window, [broken])

        self.assertEqual("", window.lineset.path, "a broken file was taken as a subtitle")
        self.assertIn(tr("editor_broken_file") % "broken.srt", self.notice(window))
        self.assertNotIn(tr("route_subtitle") % "broken.srt", self.notice(window))

    def test_a_refused_subtitle_keeps_the_lines_that_were_there(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        good = cue_file(folder, "good.srt")
        broken = write(folder, "broken.srt", "not a subtitle\n")
        self.drop(window, [good])
        self.assertEqual(2, len(window.lineset))

        self.drop(window, [broken])

        self.assertEqual(os.path.abspath(good), os.path.abspath(window.lineset.path))
        self.assertEqual(2, len(window.lineset), "the refused drop emptied the editor")

    def test_an_empty_subtitle_is_refused_rather_than_opened_empty(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        empty = write(folder, "empty.srt", "")

        self.drop(window, [empty])

        self.assertEqual("", window.lineset.path)
        self.assertIn("empty.srt", self.notice(window))
        self.assertIn(tr("editor_broken_file") % "empty.srt", self.notice(window))

    def test_video_and_subtitle_in_one_drop_both_land(self):
        """السحب الواحد بياخد الاتنين: الفيديو للطابور والترجمة للمحرر."""
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = test_qt.make_video(folder, "clip.mp4")
        subtitle = cue_file(folder, "lines.srt")

        self.drop(window, [clip, subtitle])

        self.assertEqual([os.path.basename(clip)],
                         [os.path.basename(entry.path) for entry in window.batch.files])
        self.assertEqual(os.path.abspath(subtitle), os.path.abspath(window.lineset.path))
        self.assertEqual(2, len(window.lineset))
        self.assertIn("clip.mp4", self.notice(window))
        self.assertIn("lines.srt", self.notice(window))


if __name__ == "__main__":                            # pragma: no cover
    unittest.main()
