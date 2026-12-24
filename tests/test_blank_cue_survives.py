# -*- coding: utf-8 -*-
"""الكارت الفاضي بيفضل في الملف: القارئ ما بيمسحوش، والكتابة بترجّعه.

الكارت اللي نصّه فاضي مش عطل: ده اللي بيخلّي الشاشة تفضى من وقته لحد الكارت
اللي بعده. القارئ كان بيعدّيه، فكل كتابة - حفظ المحرر، تصدير، كتابة المحرك -
كانت بتمسحه من ملف المستخدم نهائي، ومفيش حاجة بتقول إن ده حصل.

الباب هنا هو `subtitles.read_subs` (والقارئ التاني `parse_srt_text`)، والدليل
ذهاب وعودة: نفس التلات كروت بتخرج زي ما دخلت، الوسطاني فاضي، والتوقيتات ما
اتغيّرتش. وشيل الإصلاح من القارئ والاختبار بيسقط: الكارت الوسطاني بيختفي.

القرارات الباقية كلها في الاختبار كمان، لأن كل واحد فيهم قرار مش تفصيلة:
- فحص الجودة ما بيفحصش كارت فاضي (مالوش نص يتقري).
- ملف TXT ما بيكتبش سطر فاضي (مفيش كلام يتكتب)، لكن SRT و VTT بيحفظوا الكارت
  لأنهم بيحملوا توقيت.
- الترجمة ما بتحوّلش كارت فاضي لكلام: المحرك ممكن يرجّع نص من عنده، والكارت
  ده معناه «مافيش نص هنا».
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import exports  # noqa: E402
import subtitles  # noqa: E402
import translate  # noqa: E402

SRT = ("1\n00:00:00,000 --> 00:00:05,000\nfirst line\n\n"
       "2\n00:00:03,000 --> 00:00:05,000\n\n"
       "3\n00:00:05,000 --> 00:00:07,000\nlast line\n\n")

ROWS = [[0.0, 5.0, "first line"], [3.0, 5.0, ""], [5.0, 7.0, "last line"]]


class BlankCueTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.source = os.path.join(self.folder, "talk.srt")
        with open(self.source, "w", encoding="utf-8") as handle:
            handle.write(SRT)

    def read_text(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    # ---------- القارئ ----------
    def test_the_reader_keeps_the_blank_cue_with_its_timing(self):
        rows = subtitles.read_subs(self.source)
        self.assertEqual(3, len(rows), "the blank cue was dropped on the way in")
        self.assertEqual(ROWS, rows)
        self.assertTrue(subtitles.is_blank(rows[1]))
        self.assertFalse(subtitles.is_blank(rows[0]))

    def test_the_fallback_reader_keeps_it_too(self):
        """القارئ التاني لوحده: الملف اللي pysubs2 مش موجود عشانه."""
        rows = subtitles.parse_srt_text(SRT)
        self.assertEqual(ROWS, rows)

    def test_a_save_puts_the_blank_cue_back_in_the_file(self):
        """نفس الكاتب اللي المحرك بيحفظ بيه (و`LineSet.save` بينادي عليه)."""
        target = os.path.join(self.folder, "saved.srt")
        engine.save_subs(target, subtitles.read_subs(self.source))
        written = self.read_text(target)
        self.assertEqual(3, written.count("-->"), "a save dropped the blank cue")
        self.assertEqual(ROWS, subtitles.read_subs(target))

    def test_the_round_trip_changes_nothing(self):
        target = os.path.join(self.folder, "round.srt")
        rows = subtitles.read_subs(self.source)
        subtitles.write_srt(target, rows, newline="\n")
        self.assertEqual(rows, subtitles.read_subs(target))
        self.assertIn("00:00:03,000 --> 00:00:05,000", self.read_text(target))

    # ---------- القرارات في المستهلكين ----------
    def test_saving_an_edited_vtt_keeps_a_blank_cue_instead_of_refusing(self):
        """VTT فيه كارت فاضي: الحفظ كان بيرفضه لأنه شاف سطر نص فاضي جوه الكارت."""
        original = os.path.join(self.folder, "talk.vtt")
        with open(original, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("WEBVTT\n\n1\n00:00:00.000 --> 00:00:05.000\nfirst line\n\n"
                         "2\n00:00:05.000 --> 00:00:07.000\nlast line\n\n")
        destination = os.path.join(self.folder, "edited.vtt")
        subtitles.write_edited_vtt(destination, original, ROWS)
        written = self.read_text(destination)
        self.assertEqual(3, written.count("-->"),
                         "the vtt save dropped the cue that holds the timing")

    def test_the_quality_check_does_not_judge_a_blank_cue(self):
        """كارت فاضي مش «قصير» ولا «سريع»: مالوش نص يتقري."""
        found = subtitles.issues(ROWS, "arabic")
        self.assertEqual([], [note for note in found if note["index"] == 1],
                         "the quality check reported the blank cue as a problem")

    def test_the_text_export_has_no_empty_line_but_the_timed_ones_keep_the_cue(self):
        self.assertEqual(["first line", "last line"], exports.txt_lines(ROWS))
        vtt = os.path.join(self.folder, "out.vtt")
        exports.write_vtt(vtt, ROWS)
        self.assertEqual(3, self.read_text(vtt).count("-->"),
                         "the vtt export dropped the cue that holds the timing")

    def test_a_blank_cue_is_never_turned_into_text_by_translation(self):
        """محرك بيرجّع كلام لأي نص، حتى الفاضي: الكارت الفاضي بيفضل فاضي."""
        with mock.patch.object(translate, "route", return_value=["ar-en"]), \
                mock.patch.object(translate, "is_installed", return_value=True), \
                mock.patch.object(translate, "_translate_batch",
                                  side_effect=lambda _models, _pair, chunk:
                                  ["TRANSLATED " + str(text) for text in chunk]):
            output = translate.translate_texts("models", "ar", "en",
                                               ["first line", "", "last line"])
        self.assertEqual(3, len(output), "translation changed the line count")
        self.assertEqual("", output[1], "a blank cue came back as text")
        self.assertEqual("TRANSLATED first line", output[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
