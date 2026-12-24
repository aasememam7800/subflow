# -*- coding: utf-8 -*-
"""ملف VTT: النص بيتقرا زي ما هو، مش كوسوم.

العيب: write_vtt كان بيكتب نص الكارت زي ما هو. في WebVTT، & بتبدأ مرجع حرف،
و< بتبدأ وسم (<b>، <c>، <v>)، وأي حاجة بعد < مش وسم صالح بتتشال من النص.

القياس بمحلل حقيقي (ffmpeg، ملف VTT → SRT، نفس الملف قبل الإصلاح):
  "a & b < c"   → رجع "a & b "            (باقي السطر اختفى)
  "x &amp;lt; y" → رجع "x &lt; y"          (&amp; اتقرأ كمرجع فالنص اتغيّر)
  "one --> two"  → رجع زي ما هو عند ffmpeg، بس المواصفة بتمنع --> في النص:
                   WebVTT 1، بلوك الكارت، البند 5: النص «must not contain the
                   substring "-->">. المحللات مش متفقين على التسامح هنا، وده
                   سبب المنع نفسه.
بعد الإصلاح، نفس الحالات: "a & b < c" و"one --> two" و"x &amp;lt; y" رجعوا
زي ما دخلوا بالظبط، والملف مافيهوش --> في أي نص.

البوابة: exports.write_vtt — اللي «تصدير VTT» بينادي عليها.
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

ROWS = [[0.0, 1.0, "one"],
        [1.0, 2.0, "a & b < c"],
        [2.0, 3.0, "one --> two"],
        [3.0, 4.0, "x &amp;lt; y"],
        [4.0, 5.0, "سطر عربي عادي"]]


def payloads(path):
    """نص الكروت من الملف: السطور اللي مش WEBVTT ولا رقم ولا توقيت."""
    lines = io.open(path, encoding="utf-8").read().splitlines()
    return [line for line in lines if line.strip() and line.strip() != "WEBVTT"
            and "-->" not in line and not line.strip().isdigit()]


class VttTextIsText(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="vtt-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.path = os.path.join(self.home, "out.vtt")
        exports.write_vtt(self.path, ROWS)
        self.payload = payloads(self.path)

    def test_ampersand_and_angle_brackets_are_escaped(self):
        self.assertIn("a &amp; b &lt; c", self.payload,
                      "the text went through raw: %r" % (self.payload,))

    def test_no_cue_text_contains_the_cue_separator(self):
        """المواصفة بتمنع --> في النص، والملف اللي بنكتبه ما ينفعش يحتويه."""
        for line in self.payload:
            self.assertNotIn("-->", line, "a cue payload contains the separator: %r" % line)
        self.assertIn("one --&gt; two", self.payload,
                      "the arrow was dropped instead of escaped: %r" % (self.payload,))

    def test_an_entity_in_the_text_is_not_read_as_one(self):
        self.assertIn("x &amp;amp;lt; y", self.payload,
                      "an entity in the text was decoded by the reader: %r" % (self.payload,))

    def test_plain_text_is_untouched(self):
        self.assertIn("one", self.payload)
        self.assertIn("سطر عربي عادي", self.payload)

    @unittest.skipUnless(FFMPEG, "ffmpeg is not installed here; it is the parser "
                                 "this test uses to read the file back")
    def test_a_parser_reads_back_exactly_what_was_written(self):
        target = os.path.join(self.home, "back.srt")
        subprocess.run([FFMPEG, "-nostdin", "-loglevel", "error", "-y",
                        "-i", self.path, target], check=True, timeout=60)
        text = io.open(target, encoding="utf-8").read()
        for original in ("a & b < c", "one --> two", "x &amp;lt; y", "سطر عربي عادي"):
            self.assertIn(original, text,
                          "the parser read back something else: %r" % text)


if __name__ == "__main__":
    unittest.main()
