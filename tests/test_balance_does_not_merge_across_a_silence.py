# -*- coding: utf-8 -*-
"""كارتين بينهم صمت ما بيتلمّوش في كارت واحد.

الباب: `subtitles.reflow` — نفس الدالة اللي بتلمّ سطور التفريغ في كروت قبل
ما تتكتب في الـSRT. اللمّ بيمدّ الكارت الأول لحد نهاية التاني، فلو بينهم
صمت، النص التاني بيظهر على الشاشة من بداية الأول: بيتقري قبل وقته بالصمت
كله. `balance` كانت بتسأل عن الطول والقراية والمدة الكلية، ومش بتسأل عن
الصمت اللي بيتغطّى في النص.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import subtitles  # noqa: E402


def spans(rows):
    return [(round(float(start), 3), round(float(end), 3)) for start, end, _text in rows]


class BalanceDoesNotMergeAcrossASilence(unittest.TestCase):
    def test_two_short_cards_four_and_a_half_seconds_apart_stay_two(self):
        rows = [[0.0, 1.0, "مرحبا بكم"],
                [5.5, 6.2, "في الاجتماع"]]
        out = subtitles.reflow(rows, "arabic")
        covering = [span for span in spans(out) if span[0] <= 1.0 and span[1] >= 5.5]
        self.assertEqual(
            covering, [],
            "a card covers the 4.5s silence between the two cues, so the second "
            "line is on screen from the start of the first: %r" % (out,))
        self.assertEqual(len(out), 2, "the two cues no longer produce two cards: %r" % (out,))
        self.assertTrue(any(span[0] >= 5.5 for span in spans(out)),
                        "the second cue lost its own start time: %r" % (out,))

    def test_two_cues_that_touch_still_merge(self):
        """الحارس: اللمّ نفسه لسه شغال - الفرق صمت مش طول."""
        rows = [[0.0, 0.4, "مرحبا"], [0.45, 0.8, "بكم"]]
        out = subtitles.reflow(rows, "arabic")
        self.assertEqual(len(out), 1,
                         "two touching short cues no longer merge into one card: %r"
                         % (out,))
        self.assertIn("مرحبا", out[0][2])
        self.assertIn("بكم", out[0][2])

    def test_a_gap_of_exactly_the_limit_still_merges(self):
        """الحد نفسه داخل: الصمت المسموح نص ثانية، ومش أقل منه."""
        gap = 0.5
        rows = [[0.0, 0.4, "مرحبا"], [0.4 + gap, 0.8 + gap, "بكم"]]
        out = subtitles.reflow(rows, "arabic")
        self.assertEqual(len(out), 1,
                         "a gap of exactly MERGE_GAP_SECONDS no longer merges: %r"
                         % (out,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
