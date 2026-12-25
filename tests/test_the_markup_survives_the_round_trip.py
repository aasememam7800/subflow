# -*- coding: utf-8 -*-
"""الوسم اللي المستخدم كتبه بيرجع زي ما هو، والحرف المشفّر بيتفك.

القراءة بتعدي على pysubs2، وهو بيحوّل `<i>` في SRT إلى وسم ASS جوه النص
(`{\\i1}`). الصفوف عندنا نص عادي، فالوسم بيتخزن كنص، وبعدين `ass_literal`
بيهرّب الأقواس (عن حق: `{hello}` كان بيختفي من الحرق)، فالنتيجة إن المايل بيتحول
لأقواس على الشاشة، والحفظ بيكتب `{\\i1}` في ملف المستخدم. الملف بيتغيّر كل مرة
يتفتح فيها ويترجع يتقفل.

و`&amp;` في VTT: بيتقرا زي ما هو، ويتكتب `&amp;amp;`، ويتقرا `&amp;amp;` -
كل دورة بتضاعف. التست بيسأل عن الدورة نفسها: اقرا، اكتب، اقرا تاني، والنص زي ما
هو - مش عن لقطة واحدة.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import pysubs2  # noqa: F401
    HAVE_PYSUBS2 = True
except Exception:                                     # pragma: no cover
    HAVE_PYSUBS2 = False

import exports  # noqa: E402
import subtitles  # noqa: E402

SRT_WITH_ITALIC = ("1\n00:00:00,000 --> 00:00:02,000\n<i>italic line</i>\n\n"
                   "2\n00:00:02,000 --> 00:00:03,000\nplain line\n\n")
VTT_WITH_ENTITY = ("WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.000\nTom &amp; Jerry\n\n")


@unittest.skipUnless(HAVE_PYSUBS2, "pysubs2 is the reader this test is about")
class TheMarkupSurvives(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def write(self, name, text):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def test_the_italic_is_still_markup_after_a_read(self):
        path = self.write("talk.srt", SRT_WITH_ITALIC)
        rows = subtitles.read_subs(path)
        self.assertIn("<i>", rows[0][2],
                      "the italic came back as an ASS tag, so the words carry a command")
        self.assertNotIn("{\\i1}", rows[0][2])

    def test_the_burn_gets_markup_and_not_an_escaped_brace(self):
        path = self.write("talk.srt", SRT_WITH_ITALIC)
        burned = subtitles.burn_ready_rows(subtitles.read_subs(path))
        self.assertIn("<i>", burned[0][2], "the burn was handed no markup to render")
        self.assertNotIn("i1", burned[0][2],
                         "the burn was handed an escaped ASS tag, which draws as text")

    def test_a_srt_survives_read_and_save_unchanged(self):
        path = self.write("talk.srt", SRT_WITH_ITALIC)
        rows = subtitles.read_subs(path)
        again = os.path.join(self.folder, "again.srt")
        subtitles.write_srt(again, rows, newline="\n")
        with open(again, encoding="utf-8") as handle:
            written = handle.read()
        self.assertIn("<i>italic line</i>", written,
                      "the saved file no longer carries the italic the person typed")
        self.assertNotIn("{\\i1}", written,
                         "the saved file carries an ASS tag where the person wrote <i>")
        self.assertEqual(rows, subtitles.read_subs(again),
                         "reading the saved file back gave different cues")

    def test_a_vtt_entity_is_decoded_on_read(self):
        path = self.write("talk.vtt", VTT_WITH_ENTITY)
        rows = subtitles.read_subs(path)
        self.assertEqual("Tom & Jerry", rows[0][2],
                         "the entity reached the cue as text, so it will burn as written")

    def test_a_vtt_round_trip_does_not_double_the_escaping(self):
        path = self.write("talk.vtt", VTT_WITH_ENTITY)
        rows = subtitles.read_subs(path)
        first = os.path.join(self.folder, "first.vtt")
        exports.write_vtt(first, rows)
        rows2 = subtitles.read_subs(first)
        self.assertEqual(rows, rows2, "a second read changed the cues")
        second = os.path.join(self.folder, "second.vtt")
        exports.write_vtt(second, rows2)
        with open(first, encoding="utf-8") as a, open(second, encoding="utf-8") as b:
            self.assertEqual(a.read(), b.read(), "each save escaped the text again")
