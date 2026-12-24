# -*- coding: utf-8 -*-
"""اختبار علامة RLM اللي بتثبّت اتجاه العربي وقت الحرق.

العيب اتأكد بالحرق الفعلي: سطر عربي بينتهي بقوس فيه أرقام («نسخة 4.0.1 (2026)»)
بيطلع من libass والأقواس في مكان غلط. علامة RLM في آخر السطر بتصلحه.
الاختبارات دي بتحمي القاعدة والربط بمسار الحرق.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import subtitles  # noqa: E402


class TestNeedsMark(unittest.TestCase):
    def test_a_line_ending_with_a_bracketed_number_needs_the_mark(self):
        self.assertTrue(subtitles.needs_rtl_mark("نسخة 4.0.1 (2026)"))
        self.assertTrue(subtitles.needs_rtl_mark("شاهد الحلقة (5)"))
        self.assertTrue(subtitles.needs_rtl_mark("الإصدار 4.0.1 (٢٠٢٦)"))

    def test_a_line_ending_with_a_latin_word_needs_the_mark(self):
        self.assertTrue(subtitles.needs_rtl_mark("مشروع SubFlow"))
        self.assertTrue(subtitles.needs_rtl_mark("مدة الفيديو 5"))

    def test_a_line_ending_with_arabic_does_not_need_it(self):
        self.assertFalse(subtitles.needs_rtl_mark("السلام عليكم"))
        self.assertFalse(subtitles.needs_rtl_mark("شاهد الحلقة (5) الآن"))
        self.assertFalse(subtitles.needs_rtl_mark("مُحَمَّدٌ"))

    def test_english_only_lines_are_left_alone(self):
        self.assertFalse(subtitles.needs_rtl_mark("Version 4.0.1 (2026)"))
        self.assertFalse(subtitles.needs_rtl_mark(""))
        self.assertFalse(subtitles.needs_rtl_mark(None))


class TestMarkRows(unittest.TestCase):
    def test_the_mark_is_added_once(self):
        rows = [[0.0, 1.0, "نسخة 4.0.1 (2026)"]]
        once = subtitles.mark_rtl(rows)
        twice = subtitles.mark_rtl(once)
        self.assertTrue(once[0][2].endswith(subtitles.RLM))
        self.assertEqual(once[0][2], twice[0][2])

    def test_timings_and_other_lines_are_untouched(self):
        rows = [[0.5, 2.5, "السلام عليكم"], [3.0, 4.0, "نسخة 4.0.1 (2026)"]]
        marked = subtitles.mark_rtl(rows)
        self.assertEqual(marked[0], [0.5, 2.5, "السلام عليكم"])
        self.assertEqual(marked[1][:2], [3.0, 4.0])

    def test_the_user_file_is_not_the_one_we_mark(self):
        """العلامة بتتضاف في نسخة الحرق المؤقتة بس، مش في ملف المستخدم.

        الاختبار ده كان بيعدّ سطر في المصدر، وده كان بيحرس الشكل مش السلوك.
        دلوقتي بيكتب ملف مستخدم، بيمرّره على باب الحرق، وبيتأكد من الحاجتين:
        النسخة اللي الحرق بيقراها فيها العلامة، وملف المستخدم زي ما هو بالبايت.
        """
        import shutil
        import tempfile

        import video_clean

        home = tempfile.mkdtemp(prefix="rtl-user-")
        self.addCleanup(shutil.rmtree, home, True)
        source = os.path.join(home, "user.srt")
        target = os.path.join(home, "burn.srt")
        original = ("1\n00:00:00,000 --> 00:00:01,500\n"
                    "\u0646\u0633\u062e\u0629 4.0.1 (2026)\n\n")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(original)
        video_clean.write_burnable_srt(source, target)
        with open(target, encoding="utf-8-sig") as handle:
            burned = handle.read()
        self.assertIn("\u200f", burned, "the burn copy was not marked: %r" % burned)
        with open(source, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), original,
                             "the user's own file was rewritten with the mark")


class TestTextDirection(unittest.TestCase):
    """اتجاه النص بيتحدد من النص، مش من لغة الواجهة."""

    def test_arabic_text_is_rtl_whatever_the_interface_is(self):
        from subflow_qt import bidi
        self.assertTrue(bidi.is_rtl("الملف اللي إحنا بنتكلم عنه"))
        self.assertTrue(bidi.text_direction("الملف اللي إحنا بنتكلم عنه", False))

    def test_latin_text_is_ltr_inside_an_arabic_interface(self):
        from subflow_qt import bidi
        self.assertFalse(bidi.is_rtl("The file we are talking about"))
        self.assertFalse(bidi.text_direction("The file we are talking about", True))

    def test_a_text_with_no_letters_falls_back_to_the_interface(self):
        from subflow_qt import bidi
        self.assertIsNone(bidi.is_rtl("00:00:01,000"))
        self.assertTrue(bidi.text_direction("00:00:01,000", True))
        self.assertFalse(bidi.text_direction("", False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
