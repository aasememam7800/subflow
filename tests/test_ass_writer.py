# -*- coding: utf-8 -*-
"""اختبارات ass_writer: الصيغتين، الستايل، العربي، والتنضيف.

قواعد التنضيف هنا مش تخمين: اتأكدت بالحرق الفعلي بـ libass (ffmpeg -vf ass=...)
على الصيغتين. اللي اتأكد:
- النص اللي فيه { } من غير \\{ \\} بيتشال من الصورة خالص (libass بيقراه أوامر).
- \\\\N اللي جوه نص المستخدم بيتحوّل سطر جديد، و\\\\n بيتحوّل مسافة.
- مضاعفة الشرطة مش بتنفع: libass بيرسم الاتنين، فبنحط ZWSP بعدها بدل المضاعفة.
- سطرين عرب بفاصل \\N بيطلعوا بترتيبهم (الأول فوق) زي ما هما.
- المحاذاة 6 في ssa معناها فوق في النص، و2 تحت في النص.
"""
import ast
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import ass_writer  # noqa: E402
import subtitles  # noqa: E402


def read_file(path):
    with open(path, encoding="utf-8-sig") as handle:
        return handle.read()


def field_list(text, label):
    """قايمة خانات سطر Format أو Style، عشان نقارن عددهم."""
    for line in text.splitlines():
        if line.startswith(label):
            rest = line[len(label):].lstrip(",")
            return [part.strip() for part in rest.split(",")]
    raise AssertionError("no %r line in the file" % label)


class Times(unittest.TestCase):
    def test_ass_time_is_h_mm_ss_cc(self):
        cases = [(0.0, "0:00:00.00"), (1.5, "0:00:01.50"), (61.25, "0:01:01.25"),
                 (3661.234, "1:01:01.23"), (90000.0, "25:00:00.00")]
        for seconds, expected in cases:
            self.assertEqual(ass_writer.ass_time(seconds), expected)

    def test_negative_and_missing_seconds_become_zero(self):
        self.assertEqual(ass_writer.ass_time(-5), "0:00:00.00")
        self.assertEqual(ass_writer.ass_time(-0.4), "0:00:00.00")

    def test_ssa_time_is_the_same_format(self):
        for value in (0.0, 2.5, 3599.99, 7200.0):
            self.assertEqual(ass_writer.ssa_time(value), ass_writer.ass_time(value))


class Styles(unittest.TestCase):
    def test_ass_style_line_matches_the_legacy_field_order(self):
        line = ass_writer.ass_style_line("Arial", 22, "#FFFFFF", 2, "Bottom")
        self.assertEqual(
            line,
            "Style: Default,Arial,22,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
            "0,0,0,0,100,100,0,0,1,2,0,2,30,30,30,1")

    def test_ass_style_has_one_value_per_format_field(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.ass")
            ass_writer.write_ass(path, [[0.0, 1.0, "hello"]])
            body = read_file(path)
        wanted = field_list(body, "Format:")
        got = field_list(body, "Style:")
        self.assertEqual(len(got), len(wanted))
        self.assertEqual(got[0], "Default")

    def test_ssa_style_has_one_value_per_format_field(self):
        """دي كانت غلطة في أول نسخة: ستايل ass (23 خانة) في ملف ssa (18 خانة)."""
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.ssa")
            ass_writer.write_ssa(path, [[0.0, 1.0, "hello"]])
            body = read_file(path)
        wanted = field_list(body, "Format:")
        got = field_list(body, "Style:")
        self.assertEqual(len(got), len(wanted))
        self.assertEqual(len(wanted), 18)

    def test_top_and_bottom_use_each_format_own_numbers(self):
        self.assertEqual(ass_writer.ass_alignment("Top"), 8)
        self.assertEqual(ass_writer.ass_alignment("Bottom"), 2)
        self.assertEqual(ass_writer.ssa_alignment("Top"), 6)
        self.assertEqual(ass_writer.ssa_alignment("Bottom"), 2)

    def test_colour_is_bgr_in_both_formats(self):
        self.assertEqual(ass_writer.ass_colour("#FF0000"), "&H000000FF")
        self.assertEqual(ass_writer.ass_colour("00FF00"), "&H0000FF00")
        self.assertEqual(ass_writer.ssa_colour("#FF0000"), "&H0000FF")
        self.assertEqual(ass_writer.ssa_colour("0000FF"), "&HFF0000")

    def test_a_broken_colour_falls_back_to_white(self):
        for broken in ("", "red", "#FFF", "#GGGGGG", None):
            self.assertEqual(ass_writer.ass_colour(broken), "&H00FFFFFF")
            self.assertEqual(ass_writer.ssa_colour(broken), "&HFFFFFF")

    def test_arabic_rows_switch_the_style_encoding(self):
        arabic = [[0.0, 1.0, "السلام عليكم"]]
        with tempfile.TemporaryDirectory() as folder:
            for writer, name in ((ass_writer.write_ass, "a.ass"),
                                 (ass_writer.write_ssa, "a.ssa")):
                path = os.path.join(folder, name)
                writer(path, arabic)
                style = field_list(read_file(path), "Style: Default")
                self.assertEqual(style[-1], "178")
                path = os.path.join(folder, "b" + name)
                writer(path, [[0.0, 1.0, "hello"]])
                style = field_list(read_file(path), "Style: Default")
                self.assertEqual(style[-1], "1")

    def test_the_caller_can_force_the_encoding(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.ass")
            ass_writer.write_ass(path, [[0.0, 1.0, "hello"]], encoding=178)
            self.assertEqual(field_list(read_file(path), "Style: Default")[-1], "178")


class Escaping(unittest.TestCase):
    def test_newline_becomes_an_explicit_line_break(self):
        self.assertEqual(ass_writer.escape_text("one\ntwo"), "one\\Ntwo")
        self.assertEqual(ass_writer.escape_text("one\r\ntwo"), "one\\Ntwo")
        self.assertEqual(ass_writer.escape_text("one\rtwo"), "one\\Ntwo")

    def test_braces_are_escaped_so_they_are_not_override_blocks(self):
        self.assertEqual(ass_writer.escape_text("{note}"), "\\{note\\}")
        self.assertEqual(ass_writer.escape_text("نسخة {4}"), "نسخة \\{4\\}")

    def test_a_plain_backslash_is_left_alone(self):
        """libass بيرسم الشرطة العادية زي ما هي؛ مضاعفتها كانت هتطلع اتنين."""
        self.assertEqual(ass_writer.escape_text("C:\\temp"), "C:\\temp")
        self.assertEqual(ass_writer.escape_text("a\\b c"), "a\\b c")

    def test_a_backslash_before_n_h_does_not_become_an_escape(self):
        for letter in ("N", "n", "h"):
            body = "C:\\%sope" % letter
            escaped = ass_writer.escape_text(body)
            self.assertEqual(escaped, "C:\\" + ass_writer.ZWSP + "%sope" % letter)
            self.assertNotIn("\\" + letter, escaped)

    def test_commas_percent_and_quotes_survive(self):
        text = '50% من "الحل" و 3, 4, 5'
        self.assertEqual(ass_writer.escape_text(text), text)

    def test_arabic_text_comes_out_unchanged(self):
        text = "أهلاً بيك في البرنامج"
        self.assertEqual(ass_writer.escape_text(text), text)

    def test_rtl_mark_is_off_by_default(self):
        rows = [[0.0, 1.0, "نسخة 4.0.1 (2026)"]]
        self.assertEqual(ass_writer.escape_text(rows[0][2]), "نسخة 4.0.1 (2026)")

    def test_rtl_mark_goes_on_the_line_that_needs_it_only(self):
        text = "نسخة 4.0.1 (2026)\nالسلام عليكم"
        escaped = ass_writer.escape_text(text, rtl_marks=True)
        first, second = escaped.split("\\N")
        self.assertTrue(first.endswith(ass_writer.RLM))
        self.assertEqual(second, "السلام عليكم")

    def test_the_rtl_rule_is_the_same_one_the_burn_path_uses(self):
        samples = ["نسخة 4.0.1 (2026)", "شاهد الحلقة (5)", "الإصدار 4.0.1 (٢٠٢٦)",
                   "مشروع SubFlow", "مدة الفيديو 5", "السلام عليكم",
                   "شاهد الحلقة (5) الآن", "مُحَمَّدٌ", "Version 4.0.1 (2026)",
                   "", "سطر بينتهي بمسافة   "]
        for text in samples:
            self.assertEqual(ass_writer.needs_rtl_mark(text),
                             subtitles.needs_rtl_mark(text),
                             "disagreement on %r" % text)


class Files(unittest.TestCase):
    ROWS = [[0.0, 2.0, "Hello world"], [2.5, 4.0, "Second line"]]

    def test_the_ass_file_is_byte_for_byte_the_one_the_app_used_to_write(self):
        """الملف القديم اللي التطبيق بيكتبه، حرف بحرف (النسخة اللي كانت في subtitles)."""
        expected = "\n".join([
            "[Script Info]",
            "ScriptType: v4.00+",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "PlayResX: 384",
            "PlayResY: 288",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
            "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding",
            "Style: Default,Arial,22,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
            "0,0,0,0,100,100,0,0,1,2,0,2,30,30,30,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
            "Effect, Text",
            "Dialogue: 0,0:00:00.00,0:00:02.00,Default,,0,0,0,,Hello world",
            "Dialogue: 0,0:00:02.50,0:00:04.00,Default,,0,0,0,,Second line",
        ])
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.ass")
            ass_writer.write_ass(path, self.ROWS)
            self.assertEqual(read_file(path), expected)

    def test_the_app_writer_is_the_same_code(self):
        with tempfile.TemporaryDirectory() as folder:
            one = os.path.join(folder, "one.ass")
            two = os.path.join(folder, "two.ass")
            ass_writer.write_ass(one, self.ROWS, font="Segoe UI", size=30)
            subtitles.write_ass(two, self.ROWS, font="Segoe UI", size=30)
            self.assertEqual(open(one, "rb").read(), open(two, "rb").read())

    def test_ssa_writer_is_reachable_from_subtitles_too(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.ssa")
            self.assertIsNone(subtitles.write_ssa(path, self.ROWS))
            self.assertIn("ScriptType: v4.00", read_file(path))

    def test_empty_rows_still_make_a_file_that_parses(self):
        for writer, name in ((ass_writer.write_ass, "a.ass"),
                             (ass_writer.write_ssa, "a.ssa")):
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, name)
                writer(path, [])
                body = read_file(path)
                self.assertIn("[Events]", body)
                self.assertNotIn("Dialogue:", body)

    def test_a_real_parser_reads_both_files_back(self):
        try:
            import pysubs2
        except Exception:
            self.skipTest("pysubs2 is not installed here")
        rows = [[0.0, 2.0, "مرحبا بالعالم"], [2.5, 4.5, "Second\nline"]]
        with tempfile.TemporaryDirectory() as folder:
            for writer, name, script in ((ass_writer.write_ass, "a.ass", "v4.00+"),
                                         (ass_writer.write_ssa, "a.ssa", "v4.00")):
                path = os.path.join(folder, name)
                writer(path, rows, font="Segoe UI", size=26)
                subs = pysubs2.load(path, encoding="utf-8-sig")
                self.assertEqual(subs.info.get("ScriptType"), script)
                self.assertEqual(len(subs), 2)
                self.assertAlmostEqual(subs[0].start, 0.0)
                self.assertAlmostEqual(subs[0].end, 2000.0)
                self.assertEqual(subs[0].text, "مرحبا بالعالم")
                self.assertEqual(subs[1].text, "Second\\Nline")
                style = subs.styles["Default"]
                self.assertEqual(style.fontname, "Segoe UI")
                self.assertEqual(style.fontsize, 26.0)
                self.assertEqual(int(style.alignment), 2)
                self.assertEqual(style.encoding, 178)

    def test_the_module_needs_nothing_but_the_standard_library(self):
        path = os.path.join(HERE, "ass_writer.py")
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), path)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertEqual(imported, {"unicodedata"})


if __name__ == "__main__":
    unittest.main()
