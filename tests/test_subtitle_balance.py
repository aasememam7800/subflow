# -*- coding: utf-8 -*-
"""آخر كارت في الملف: مفيش حاجة بعده تحميه، فكان بيفضل قصير للأبد.

`balance` بيوسّع الكارت القصير لحد بداية اللي بعده ناقص 0.05، ولما مفيش اللي
بعده كان بياخد `end` نفسه كحد، فشرط `limit > end` ما بيتحققش والكارت الأخير
عمره ما اتمدد. النتيجة: ملف بيتحرق بنجاح وبعدين فحص المدة بيقول فاشل.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import subtitles      # noqa: E402
import delivery_qa    # noqa: E402


class FinalCueTest(unittest.TestCase):

    def test_the_last_cue_extends_when_nothing_follows_it(self):
        rows = [[0.0, 3.0, "This is a fairly long first line of dialogue that fills the whole card."],
                [3.1, 3.5, "Yes indeed, and here is a good deal more text than fits in one short cue."]]
        out = subtitles.reflow(rows, "latin")
        last = out[-1]
        self.assertIn("Yes indeed", last[2])
        self.assertGreaterEqual(
            round(last[1] - last[0], 3), 0.9,
            "the final cue is still %.1f s; nothing follows it, so nothing stops it "
            "from reaching the reading minimum" % (last[1] - last[0]))
        check = delivery_qa.check_min_duration(out, delivery_qa.profile_for())
        self.assertEqual(check["status"], delivery_qa.PASS, check)

    def test_a_cue_with_something_after_it_still_stops_before_it(self):
        rows = [[0.0, 0.5, "Hi"],
                [0.6, 6.0, "A long line that keeps going for a while and fills the card completely."]]
        out = subtitles.reflow(rows, "latin")
        first = out[0]
        self.assertLessEqual(
            round(first[1], 3), 0.55,
            "the first cue ran past the cue that follows it: %r" % (out,))


if __name__ == "__main__":
    unittest.main()
