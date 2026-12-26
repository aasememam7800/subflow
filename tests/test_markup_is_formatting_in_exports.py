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

try:
    from test_pdf_actual_text import extracted_lines
except Exception:                                     # pragma: no cover
    extracted_lines = None


def _pdf_ready():
    """fpdf2 موجود وخط عربي موجود: الاتنين شرط لكتابة PDF هنا."""
    if extracted_lines is None:
        return False
    try:
        import fpdf  # noqa: F401
    except Exception:
        return False
    try:
        font_path, _name = exports._find_font()
    except Exception:
        return False
    return bool(font_path)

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


class AnUnbalancedTagIsNotInterpreted(unittest.TestCase):
    """الوسم اللي مالوش قفلة بيفضل نص: مفيش قفلة بنخترعها.

    `<i>open` لو اتفسّر «مايل لحد آخر السطر» يبقى إحنا غيّرنا اللي المستخدم
    كتبه، وفي VTT الملف بيطلع غير صالح: `<i>` مفتوح في كارت، واللاعب ممكن يميل
    باقي الكارت أو باقي الملف. والقفلة اللي لوحدها كانت بتتشال بهدوء، وده تغيير
    صامت برضه.
    """

    def test_an_unclosed_tag_stays_text(self):
        self.assertEqual([("<i>open", False, False, False)],
                         subtitles.markup_runs("<i>open"))

    def test_a_close_with_no_open_stays_text(self):
        self.assertEqual([("</i>stray", False, False, False)],
                         subtitles.markup_runs("</i>stray"))

    def test_a_line_of_tags_only_stays_text_rather_than_an_empty_cue(self):
        """`<i></i>` مالوش كلام: كارت فاضي بيبان زي ملف اتظبط."""
        self.assertEqual([("<i></i>", False, False, False)],
                         subtitles.markup_runs("<i></i>"))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "tags.srt")
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:02,000\n<i></i>\n\n")
            rows = subtitles.read_subs(path)
            target = os.path.join(folder, "tags.vtt")
            exports.write_vtt(target, rows)
            with io.open(target, encoding="utf-8") as handle:
                text = handle.read()
        self.assertIn("&lt;i&gt;&lt;/i&gt;", text,
                      "a line of tags became an empty cue instead of the text the person wrote")

    def test_the_written_vtt_never_carries_an_unclosed_tag(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "mixed.srt")
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:02,000\n<i>open and <b>bold</b>\n\n"
                             "2\n00:00:02,000 --> 00:00:03,000\n</u>stray and <u>fine</u>\n\n")
            rows = subtitles.read_subs(path)
            target = os.path.join(folder, "mixed.vtt")
            exports.write_vtt(target, rows)
            with io.open(target, encoding="utf-8") as handle:
                text = handle.read()
        for tag in ("i", "b", "u"):
            self.assertEqual(text.count("<%s>" % tag), text.count("</%s>" % tag),
                             "the written vtt carries an unbalanced <%s>" % tag)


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


class ASpanAcrossALineBreak(unittest.TestCase):
    """الوسم اللي بيفتح في سطر ويقفل في اللي بعده: الكارت بيتقري مرة واحدة.

    VTT وDOCX بيمشوا سطر سطر، فلو كل سطر اتقري لوحده الوسم في السطر التاني
    يطلع نص. القراءة على الكارت كله، والكتابة على السطر، والحالة بتوصل مع
    السطر - وكل سطر بيتكتب مقفول، لأن WebVTT بيقرا السطر وحده.
    """

    CUE = "<i>one line\nand a second</i> plain"

    def rows(self, folder):
        path = os.path.join(folder, "break.srt")
        with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\n" + self.CUE + "\n\n")
        return path, subtitles.read_subs(path)

    def test_vtt_keeps_the_span_on_both_lines_and_closes_each(self):
        with tempfile.TemporaryDirectory() as folder:
            _path, rows = self.rows(folder)
            target = os.path.join(folder, "break.vtt")
            exports.write_vtt(target, rows)
            with io.open(target, encoding="utf-8") as handle:
                text = handle.read()
        self.assertIn("<i>one line</i>", text)
        self.assertIn("<i>and a second</i> plain", text,
                      "the span was printed as text on the second line")
        self.assertNotIn("&lt;i&gt;", text)
        for tag in ("i", "b", "u"):
            self.assertEqual(text.count("<%s>" % tag), text.count("</%s>" % tag),
                             "the written vtt carries an unbalanced <%s>" % tag)

    def test_docx_keeps_the_span_on_both_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            _path, rows = self.rows(folder)
            target = os.path.join(folder, "break.docx")
            exports.write_docx(target, rows)
            xml = zipfile.ZipFile(target).read("word/document.xml").decode("utf-8")
        self.assertEqual(2, xml.count("<w:i/>"),
                         "the span did not carry across the line break")
        self.assertNotIn("&lt;i&gt;", xml, "the tag was printed as text")
        self.assertIn("and a second", xml)

    def test_a_tags_only_line_does_not_swallow_the_cue(self):
        """سطر كله وسوم جنب سطر فيه كلام: الكارت لازم يوصل بجسمه.

        الحكم على «كله وسوم» كان على الكارت قبل القسمة، فسطر `<i></i>` كان
        بيطلع سطر فاضي - والسطر الفاضي في WebVTT بيقفل الكارت، فالنص اللي في
        السطر التاني بيبقى بره الكارت خالص. ده مش تنسيق غلط، ده ترجمة ضايعة.
        """
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "tags.srt")
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:02,000\n<i></i>\nthe words that must ship\n\n")
            rows = subtitles.read_subs(path)
            target = os.path.join(folder, "tags.vtt")
            exports.write_vtt(target, rows)
            with io.open(target, encoding="utf-8") as handle:
                text = handle.read()
        cue = text.split("--> 00:00:02.000", 1)[1]
        self.assertIn("the words that must ship", cue,
                      "the cue lost its body: an empty line closed it")
        self.assertIn("&lt;i&gt;&lt;/i&gt;", cue,
                      "the tags-only line was dropped instead of shipped as the text the person wrote")

    def test_a_blank_line_inside_a_cue_does_not_end_it(self):
        """السطر الفاضي فاصل في WebVTT: الكاتب ما يطلّعوش جوه كارت."""
        written = exports.vtt_text("first\n\nsecond")
        self.assertIn("first", written)
        self.assertIn("second", written)
        self.assertNotIn("\n\n", written,
                         "an empty line was written into the cue, which ends it")

    def test_the_ssa_keeps_it_too(self):
        with tempfile.TemporaryDirectory() as folder:
            _path, rows = self.rows(folder)
            target = os.path.join(folder, "break.ssa")
            exports.write_ssa(target, rows)
            with io.open(target, encoding="utf-8-sig") as handle:
                line = [l for l in handle.read().splitlines() if l.startswith("Dialogue")][0]
        self.assertIn("{\\b0\\i1\\u0}one line", line)
        self.assertIn("{\\b0\\i1\\u0}and a second", line)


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

    def test_an_unmatched_tag_is_written_so_no_renderer_reads_it(self):
        """libass بيفسّر `<i>`؛ الوسم غير المتطابق بيتكتب `<{}i>` فما بيتفسّرش.

        بلوك الأوامر الفاضي مش بيتطبع، فاللي بيتعرض `<i>`. لو كتبناه `<i>` كان
        القارئ هيميل باقي السطر - نفس التغيير الصامت اللي في VTT، بس محصور في
        السطر بدل الملف.
        """
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "open.srt")
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:02,000\n<i>open and </u>stray\n\n")
            rows = subtitles.read_subs(path)
            target = os.path.join(folder, "open.ssa")
            exports.write_ssa(target, rows)
            with io.open(target, encoding="utf-8-sig") as handle:
                line = [l for l in handle.read().splitlines() if l.startswith("Dialogue")][0]
        self.assertIn("<{}i>open", line)
        self.assertIn("<{}/u>stray", line)
        self.assertNotIn("<i>", line, "an unmatched tag reached the file as a tag")
        self.assertNotIn("<\\i1>", line)

    def test_the_plain_segment_between_two_styled_runs_is_plain(self):
        """ASS بتفضل شغالة على آخر حالة: المقطع العادي لازم يقفل اللي قبله.

        `<i>a</i> plain <i>b</i>`: لو المقطع العادي اتكتب من غير بلوك، الميل
        اللي فتحه `a` بيفضل شغال على `plain`. الاختبار بيسأل عن الكلمة اللي
        بينهم، مش عن وجود الميل في المقاطع المايلة.
        """
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "between.srt")
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:02,000\n<i>a</i> plain <i>b</i> end\n\n")
            rows = subtitles.read_subs(path)
            target = os.path.join(folder, "between.ssa")
            exports.write_ssa(target, rows)
            with io.open(target, encoding="utf-8-sig") as handle:
                line = [l for l in handle.read().splitlines() if l.startswith("Dialogue")][0]
        self.assertIn("{\\b0\\i0\\u0} plain", line,
                      "the plain segment carried the emphasis of the run before it")
        self.assertIn("{\\b0\\i0\\u0} end", line,
                      "the emphasis stayed in force to the end of the line")

    def test_a_span_across_a_line_break_holds_on_both_lines_and_closes_each(self):
        """`\\N` مش قفلة: ASS بيكمّل الميل على السطر اللي بعده.

        الوسم اللي بيفتح في سطر ويقفل في اللي بعده لازم يبقى مايل في الاتنين،
        وكل سطر لازم يقفل حالته قبل القطع، وإلا الميل يسري على اللي بعده.
        """
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "break.srt")
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:02,000\n<i>one line\nand a second</i> plain\n\n")
            rows = subtitles.read_subs(path)
            target = os.path.join(folder, "break.ssa")
            exports.write_ssa(target, rows)
            with io.open(target, encoding="utf-8-sig") as handle:
                line = [l for l in handle.read().splitlines() if l.startswith("Dialogue")][0]
        self.assertIn("{\\b0\\i1\\u0}one line", line)
        self.assertIn("{\\b0\\i1\\u0}and a second", line,
                      "the span did not carry across the line break")
        self.assertIn("{\\b0\\i0\\u0}\\N", line,
                      "the first line did not close its state before the break")
        self.assertIn("{\\b0\\i0\\u0} plain", line)

    def test_a_raw_carriage_return_never_reaches_the_file(self):
        """الكاتب ما يعتمدش على إن القارئ نظّف: صف فيه CR خام لازم يتكتب سليم."""
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "cr.ssa")
            exports.write_ssa(target, [[0.0, 2.0, "first line\r\nsecond line\r"]])
            with io.open(target, encoding="utf-8-sig", newline="") as handle:
                text = handle.read()
        dialogue = [line for line in text.split("\r\n") if line.startswith("Dialogue")][0]
        self.assertNotIn("\r", dialogue.replace("\r\n", ""))
        self.assertIn("first line\\Nsecond line", dialogue,
                      "the two lines were not written as one cue with a break")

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

    def test_the_written_pdf_carries_the_words_and_no_tag(self):
        """الملف نفسه، مش الصفوف اللي قبله: الحقل اللي بيتقرا من الـPDF.

        الاختبار اللي فوق بيسأل دالة قبل الكاتب؛ لو السطر اللي بيستخدمها اتشال
        من write_pdf كل الاختبارات تفضل خضرا. ده بيقرا الملف المكتوب.
        """
        if not _pdf_ready():
            raise unittest.SkipTest("no fpdf2 or no font with Arabic support here; CI has both")
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "markup.pdf")
            exports.write_pdf(target, [[0.0, 2.0, "<i>italic</i> and plain"]], title="<b>Title</b>")
            lines = extracted_lines(target)
        joined = " ".join(" ".join(line) for line in lines if isinstance(line, (list, tuple))) \
            if lines and isinstance(lines[0], (list, tuple)) else " ".join(lines)
        self.assertIn("italic", joined, "the word did not reach the pdf text layer")
        self.assertIn("plain", joined)
        self.assertNotIn("<i>", joined, "the tag was printed into the pdf")
        self.assertNotIn("Title<", joined)


if __name__ == "__main__":
    unittest.main()
