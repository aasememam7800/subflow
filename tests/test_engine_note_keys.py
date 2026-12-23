# -*- coding: utf-8 -*-
"""ملاحظة الإنترنت تحت اختيار المحرك تخص المحرك الأونلاين بس.

كان أي محرك مش argos بياخد «MyMemory محتاج إنترنت وله حد يومي»، فـauto
وhy-mt3 - وهما على الجهاز - كانوا بيقولوا للمستخدم إنهم محتاجين نت.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402
import video_clean  # noqa: E402


class TheEngineNoteUnderThePicker(unittest.TestCase):
    def test_a_local_engine_gets_no_internet_note(self):
        for name in ("auto", "hy-mt3", "argos"):
            self.assertEqual(video_clean.engine_note_keys(name), [],
                             "%r runs on this machine and still claims it needs the "
                             "internet" % name)

    def test_an_online_engine_gets_one(self):
        for name in translate.ONLINE_ENGINES + translate.CLOUD_ENGINES:
            self.assertTrue(video_clean.engine_note_keys(name),
                            "%r sends the text out and says nothing about the internet"
                            % name)


if __name__ == "__main__":
    unittest.main()
