# -*- coding: utf-8 -*-
"""ملف SSA: النص بيتعرض زي ما هو، مش كأوامر.

العيب: write_ssa كان بيكتب نص الكارت زي ما هو في سطر Dialogue، وSSA نصه زي
ASS: {..} بلوك أوامر و\\N قطع سطر و\\h مسافة صلبة. أي مشغل بيستخدم libass
بيقرا {hello} world كأمر، فالكلمة والأقواس مش بيتعرضوا خالص.

القياس على libass نفسه (ffmpeg، 384x288، أبيض على أسود، عدد النقط المضاءة)،
من ملف كتبه write_ssa:
  "{hello} world" → 865  |  "world" → 865  |  "hello world" → 1601
يعني الأول والتاني نفس الرسم: hello والأقواس مش موجودين.
بعد الإصلاح: نفس الحالة بقت 1904 (الأقواس مرسومة).

البوابة: exports.write_ssa — اللي «تصدير SSA» بينادي عليها.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import exports  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
ZWSP = "\u200b"


def dialogue_lines(path):
    text = io.open(path, encoding="utf-8-sig").read()
    return [line for line in text.splitlines() if line.startswith("Dialogue:")]


def body_of(line):
    """نص الكارت: الجزء اللي بعد آخر فاصلة في سطر Dialogue."""
    return line.rsplit(",,", 1)[-1]


class SsaTextIsText(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="ssa-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.path = os.path.join(self.home, "out.ssa")

    def _write(self, rows, **kwargs):
        exports.write_ssa(self.path, rows, **kwargs)
        return dialogue_lines(self.path)

    def test_braces_in_a_cue_are_escaped(self):
        lines = self._write([[0.0, 1.5, "{hello} world"]])
        self.assertEqual(body_of(lines[0]), "\\{hello\\} world",
                         "the braces went out as an override block: %r" % body_of(lines[0]))

    def test_a_backslash_is_not_an_ass_escape(self):
        lines = self._write([[0.0, 1.5, "C:\\temp\\report"]])
        body = body_of(lines[0])
        self.assertIn("\\" + ZWSP, body, "the backslashes were left as escapes: %r" % body)
        self.assertEqual(body.replace(ZWSP, ""), "C:\\temp\\report",
                         "the text changed on the way out: %r" % body)

    def test_a_real_line_break_is_still_a_line_break(self):
        lines = self._write([[0.0, 1.5, "first line\nsecond line"]])
        self.assertEqual(body_of(lines[0]), "first line\\Nsecond line",
                         "the app's own line break was escaped with the text: %r" % body_of(lines[0]))

    def test_the_style_line_is_untouched(self):
        self._write([[0.0, 1.5, "{hello}"]], font="Tahoma", size=30, outline=3, position="Top")
        text = io.open(self.path, encoding="utf-8-sig").read()
        style = next(line for line in text.splitlines() if line.startswith("Style:"))
        self.assertNotIn("\\{", style, "the style markup was escaped too: %r" % style)
        self.assertIn("Tahoma", style)

    @unittest.skipUnless(FFMPEG, "ffmpeg is not installed here; it draws the frame "
                                 "this test measures")
    def test_libass_draws_the_words_the_person_wrote(self):
        def lit(rows):
            exports.write_ssa(os.path.join(self.home, "frame.ssa"), rows,
                              font="Arial", size=40)
            # المسار بيتكتب نسبةً لمجلد الاختبار، والقراءة على stdout:
            # فلتر ffmpeg بيتقطع عند النقطتين في C:\، وصورة PNG كانت
            # محتاجة PIL. الاتنين اتشالوا: مفيش مسار بحرف قرص، ومفيش import
            # بره المكتبة القياسية - الاختبار بيقيس أو بيسيب، ما بيوقعش.
            argument = "ass=frame.ssa"
            self.assertNotIn(":", argument, "a colon ends the filtergraph argument")
            done = subprocess.run([FFMPEG, "-nostdin", "-loglevel", "error",
                                   "-f", "lavfi", "-i", "color=c=black:s=384x288:d=1",
                                   "-vf", argument, "-frames:v", "1",
                                   "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                  cwd=self.home, stdout=subprocess.PIPE,
                                  check=True, timeout=60)
            return sum(1 for value in done.stdout if value > 40)

        reference = lit([[0.0, 2.0, "hello world"]])
        if not reference:
            self.skipTest("no font here to draw with, so pixels prove nothing")
        braced = lit([[0.0, 2.0, "{hello} world"]])
        self.assertGreaterEqual(braced, reference * 0.95,
                                "libass drew %d pixels for the braced cue against %d for the "
                                "same words without braces: the cue text is still markup"
                                % (braced, reference))


if __name__ == "__main__":
    unittest.main()
