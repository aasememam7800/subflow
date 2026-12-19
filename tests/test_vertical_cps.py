# -*- coding: utf-8 -*-
"""التصدير الرأسي: الحد اللي الملف اتحرق بيه هو الحد اللي التقرير بيقيس بيه.

الحرق كان بيبني التخطيط بالافتراضي العربي (20 CPS) والتقرير بيبنيه بعائلة
الملف، فتصدير ياباني بيتحرق على 20 ويتحاكم على 9. الاختبار ده بيصدّر فعلًا
ويتأكد إن الرقم واحد في الاتنين.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_preset_delivery_gate as gate   # noqa: E402
import vertical_output                     # noqa: E402

JAPANESE = "これは日本語の字幕です"


class VerticalCpsTest(unittest.TestCase):

    def test_a_cjk_vertical_export_burns_and_reports_the_same_cps(self):
        ffmpeg, _ffprobe = gate._tools()
        style = vertical_output.preset("reels")
        with tempfile.TemporaryDirectory() as base:
            target, rows, measured, layout, srt = gate._export(
                base, ffmpeg, style, [(0.0, 2.0, JAPANESE)], duration=2)
            report = gate._report(target, srt, layout, rows, measured)

        arabic = vertical_output.caption_layout(style)
        japanese = vertical_output.caption_layout(style, "japanese")
        self.assertEqual(
            layout.cps, japanese.cps,
            "the burn used %.1f CPS for Japanese text; the Japanese limit is %.1f "
            "(the Arabic default is %.1f)" % (layout.cps, japanese.cps, arabic.cps))
        self.assertNotEqual(layout.cps, arabic.cps,
                            "the burn fell back to the Arabic default")
        speed = gate._check(report, "speed")
        self.assertEqual(
            speed["limit"], layout.cps,
            "the report judged at %r while the burn used %r" % (speed["limit"], layout.cps))


if __name__ == "__main__":
    unittest.main()
