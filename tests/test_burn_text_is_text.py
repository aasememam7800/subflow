# -*- coding: utf-8 -*-
"""نص الترجمة بيوصل للحرق كنص، مش كأوامر ASS.

العيب: نسخة الحرق كانت بتتكتب بالنص زي ما هو. libass بيقرا {...} بلوك أوامر
(مكان/لون/حجم) وبيقرا \\N قطع سطر و\\h مسافة صلبة، فالكلام اللي فيه قوس أو باك
سلاش كان بيتشال أو بيتحرّك أو يتقطع سطر من غير ما حد يطلبه.

القياس على libass نفسه (ffmpeg، 384x288، أبيض على أسود، عدد النقط المضاءة):
  "{hello} world"  → 865   |  "world" → 865   |  "hello world" → 1601
  أي إن "hello" والأقواس مش مرسومين خالص.
  "\\{hello\\} world" → 1904 (الأقواس مرسومة)، و"{\\u200bhello\\u200b} world" → 865
  (المسافة الصفرية جوّه الأقواس ما بتحلّش حاجة).
  "aaaa\\Nbbbb" → سطرين، "aaaa\\" + مسافة صفرية + "Nbbbb" → سطر واحد وفيه باك سلاش.

البوابة: video_clean.write_burnable_srt — الدالة اللي بتكتب الملف اللي ffmpeg
بيقراه، واللي المعاينة والفحص بيمشوا عليها.
"""
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import delivery_qa  # noqa: E402
import subtitles    # noqa: E402
import video_clean  # noqa: E402

ZWSP = "\u200b"


def write_source(path, rows):
    blocks = []
    for index, (start, end, text) in enumerate(rows, 1):
        blocks.append("%d\n%s --> %s\n%s\n" % (index, video_clean.srt_time(start),
                                               video_clean.srt_time(end), text))
    io.open(path, "w", encoding="utf-8", newline="\n").write("\n".join(blocks))


def burn_lines(path):
    """سطور النص في نسخة الحرق، من غير أرقام وتوقيتات."""
    lines = io.open(path, encoding="utf-8-sig").read().splitlines()
    return [line for line in lines if line.strip() and "-->" not in line
            and not line.strip().isdigit()]


class BurnTextIsText(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="burn-text-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.source = os.path.join(self.home, "subs.srt")
        self.target = os.path.join(self.home, "burn.srt")

    def _burn(self, rows, top=False):
        write_source(self.source, rows)
        video_clean.write_burnable_srt(self.source, self.target, top=top)
        return burn_lines(self.target)

    def test_braces_in_a_cue_reach_the_burn_copy_escaped(self):
        lines = self._burn([[0.0, 1.5, "{hello} world"]])
        self.assertIn("\\{hello\\} world", lines[0],
                      "the braces went through as an override block: %r" % lines[0])

    def test_a_backslash_survives_the_burn_copy(self):
        lines = self._burn([[0.0, 1.5, "C:\\Users\\ali"]])
        self.assertIn("\\" + ZWSP, lines[0], "the backslash was dropped: %r" % lines[0])
        self.assertEqual(lines[0].replace(ZWSP, ""), "C:\\Users\\ali",
                         "the text changed on the way to the burn: %r" % lines[0])

    def test_a_backslash_N_from_the_editor_does_not_become_a_line_break(self):
        r"""\N من المحرر مش من ملف SRT: القارئ بيحوّل \N لسطر جديد عند الاستيراد
        (قاعدة الاستيراد، مش الحرق)، فالحالة دي بتدخل من burn_ready_rows مباشرة."""
        rows = subtitles.burn_ready_rows([[0.0, 1.5, "C:\\temp\\New"]])
        self.assertNotIn("\\N", rows[0][2].replace("\\" + ZWSP, ""),
                         "a backslash-N is still an ASS line break: %r" % rows[0][2])
        self.assertIn("\\" + ZWSP, rows[0][2], "the backslash was dropped: %r" % rows[0][2])

    def test_the_top_tag_is_still_markup_when_the_cue_goes_on_top(self):
        lines = self._burn([[0.0, 1.5, "{hello} world"]], top=True)
        self.assertTrue(lines[0].startswith(subtitles.TOP_TAG),
                        "the position tag was escaped with the text: %r" % lines[0])
        self.assertIn("\\{hello\\}", lines[0],
                      "the cue's own braces were left as an override: %r" % lines[0])

    def test_the_quality_check_reads_the_same_text_the_burn_writes(self):
        rows = [[0.0, 1.5, "{hello} world"], [1.5, 3.0, "C:\\Users\\ali"]]
        for top in (False, True):
            burned = self._burn(rows, top=top)
            checked = [row[2] for row in delivery_qa.burn_rows(rows, top=top)]
            self.assertEqual(checked, burned,
                             "the check and the burn disagree about the same cue text")

    def test_the_direction_mark_is_still_added_to_a_neutral_ending(self):
        lines = self._burn([[0.0, 1.5, "النسخة 4.0.1"]])
        self.assertTrue(lines[0].endswith(subtitles.RLM),
                        "the RLM that keeps the number in place is gone: %r" % lines[0])


if __name__ == "__main__":
    unittest.main()
