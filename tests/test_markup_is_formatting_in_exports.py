# -*- coding: utf-8 -*-
"""وسم المستخدم في التصدير: تشكيل في الصيغة اللي بتعرف تشكّل، ومش حروف في كل حال.

الحرق بيرسم `<i>` و`<b>` و`<u>`، والقراءة بتسيبهم نص في الصف. التصدير كان
بيكتبهم زي ما هم في كل صيغة: VTT بيهرّبهم فيقراها المشاهد `&lt;i&gt;`،
وSSA وDOCX وPDF بيطبعوهم حروفًا. الصيغ التلاتة الأولى بتعرف تشكّل، فبتاخد
الوسم تشكيل؛ PDF خطه وش واحد فبيشيل الوسم بدل ما يطبعه.
"""
import io
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import exports  # noqa: E402
import subtitles  # noqa: E402

SRT = ("1\n00:00:00,000 --> 00:00:02,000\n"
       "<i>italic</i> and <b>bold</b> and <u>under</u> and <font color=red>red</font>\n\n")


def read_rows(folder):
    path = os.path.join(folder, "talk.srt")
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(SRT)
    return path, subtitles.read_subs(path)


class TheRunsOfALine(unittest.TestCase):
    def test_a_nested_line_is_read_as_three_runs(self):
        runs = subtitles.markup_runs("<i>a<b>b</i>c</b>")
        self.assertEqual([("a", False, True, False), ("b", True, True, False),
                          ("c", True, False, False)], runs)

    def test_a_tag_we_do_not_render_stays_text(self):
        runs = subtitles.markup_runs("<font color=red>x</font>")
        self.assertEqual([("<font color=red>x</font>", False, False, False)], runs)

    def test_a_line_with_no_markup_is_one_plain_run(self):
        self.assertEqual([("plain", False, False, False)], subtitles.markup_runs("plain"))

    def test_the_plain_form_keeps_every_word(self):
        self.assertEqual("abc", subtitles.plain_markup("<i>a<b>b</i>c</b>"))


class TheVttCarriesItAsMarkup(unittest.TestCase):
    def test_the_emphasis_tags_stay_tags_and_the_rest_is_escaped(self):
        with tempfile.TemporaryDirectory() as folder:
            path, rows = read_rows(folder)
            target = os.path.join(folder, "talk.vtt")
            exports.write_vtt(target, rows)
            with io.open(target, encoding="utf-8") as handle:
                text = handle.read()
        self.assertIn("<i>italic</i>", text, "the italic reached the viewer as characters")
        self.assertIn("<b>bold</b>", text)
        self.assertIn("<u>under</u>", text)
        self.assertIn("&lt;font color=red&gt;", text,
                      "a tag we do not render was passed through as markup")
        self.assertNotIn("&lt;i&gt;", text)

    def test_a_brace_in_the_text_is_still_escaped(self):
        self.assertEqual("a &amp; b &lt;c&gt;", exports.vtt_text("a & b <c>"))


class TheSsaCarriesItAsOverrideTags(unittest.TestCase):
    def dialogue(self, folder):
        path, rows = read_rows(folder)
        target = os.path.join(folder, "talk.ssa")
        exports.write_ssa(target, rows)
        with io.open(target, encoding="utf-8-sig") as handle:
            return [line for line in handle.read().splitlines()
                    if line.startswith("Dialogue")][0]

    def test_the_italic_is_an_ass_command(self):
        with tempfile.TemporaryDirectory() as folder:
            line = self.dialogue(folder)
        self.assertIn("{\\b0\\i1\\u0}italic", line)
        self.assertNotIn("<i>", line, "the tag was written as text")
        self.assertIn("{\\b1\\i0\\u0}bold", line)

    def test_a_brace_in_the_text_is_still_escaped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "brace.srt")
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:02,000\n<i>a {b} c</i>\n\n")
            rows = subtitles.read_subs(path)
            target = os.path.join(folder, "brace.ssa")
            exports.write_ssa(target, rows)
            with io.open(target, encoding="utf-8-sig") as handle:
                line = [l for l in handle.read().splitlines() if l.startswith("Dialogue")][0]
        self.assertIn("\\{b\\}", line, "a brace in the user's text became an ASS command")


class TheDocxCarriesItAsRuns(unittest.TestCase):
    def test_the_italic_bold_and_underline_are_run_properties(self):
        with tempfile.TemporaryDirectory() as folder:
            path, rows = read_rows(folder)
            target = os.path.join(folder, "talk.docx")
            exports.write_docx(target, rows)
            xml = zipfile.ZipFile(target).read("word/document.xml").decode("utf-8")
        self.assertIn("<w:i/>", xml, "the italic is not a run property")
        self.assertIn("<w:b/>", xml)
        self.assertIn('<w:u w:val="single"/>', xml)
        self.assertNotIn("&lt;i&gt;", xml, "the tag was written as text")

    def test_the_words_are_still_all_there(self):
        with tempfile.TemporaryDirectory() as folder:
            path, rows = read_rows(folder)
            target = os.path.join(folder, "talk.docx")
            exports.write_docx(target, rows)
            xml = zipfile.ZipFile(target).read("word/document.xml").decode("utf-8")
        for word in ("italic", "bold", "under", "red"):
            self.assertIn(word, xml)


class ThePdfDropsItRatherThanPrintingIt(unittest.TestCase):
    def test_the_rows_given_to_the_pdf_have_no_tags(self):
        rows = [(0.0, 2.0, "<i>italic</i> and plain")]
        plain, title = exports._pdf_plain(rows, "<b>Title</b>")
        self.assertEqual([[0.0, 2.0, "italic and plain"]], plain)
        self.assertEqual("Title", title)


if __name__ == "__main__":
    unittest.main()
