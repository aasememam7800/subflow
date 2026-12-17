# -*- coding: utf-8 -*-
"""حالة الملف: الخطوات التلقائية اللي فشلت ما تتحسبش «تم»."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import filestate  # noqa: E402


class StateTest(unittest.TestCase):
    def test_a_clean_run_is_done(self):
        self.assertEqual(filestate.state_for([]), filestate.DONE)
        self.assertEqual(filestate.state_for(["tidy", "no_video"]), filestate.DONE)

    def test_a_failed_translation_is_not_done(self):
        self.assertEqual(filestate.state_for(["translate"]),
                         filestate.DONE_WITHOUT_TRANSLATION)

    def test_a_missing_model_counts_as_no_translation(self):
        """«الموديل مش منزّل» = الترجمة اتخطّت، فالناتج من غير ترجمة."""
        self.assertEqual(filestate.state_for(["model"]),
                         filestate.DONE_WITHOUT_TRANSLATION)

    def test_a_failed_burn_is_not_done(self):
        self.assertEqual(filestate.state_for(["burn"]), filestate.DONE_WITHOUT_BURN)

    def test_both_failing_has_its_own_state(self):
        self.assertEqual(filestate.state_for(["translate", "burn"]),
                         filestate.DONE_WITHOUT_TRANSLATION_AND_BURN)
        self.assertEqual(filestate.state_for(["model", "burn"]),
                         filestate.DONE_WITHOUT_TRANSLATION_AND_BURN)

    def test_a_failed_transcription_wins_over_everything(self):
        self.assertEqual(filestate.state_for(["translate", "burn"], failed=True),
                         filestate.FAILED)

    def test_a_suspect_tail_is_its_own_state(self):
        self.assertEqual(filestate.state_for([], check_tail=True),
                         filestate.DONE_CHECK_TAIL)
        self.assertEqual(filestate.state_for(["tidy"], check_tail=True),
                         filestate.DONE_CHECK_TAIL)
        counts = filestate.summarize([filestate.DONE_CHECK_TAIL,
                                      filestate.DONE])
        self.assertEqual(counts[filestate.DONE_CHECK_TAIL], 1)
        self.assertEqual(counts[filestate.DONE], 1)
        self.assertFalse(filestate.is_partial(filestate.DONE_CHECK_TAIL))
        self.assertFalse(filestate.is_complete(filestate.DONE_CHECK_TAIL))
        self.assertTrue(filestate.is_review(filestate.DONE_CHECK_TAIL))

    def test_a_failed_transcription_wins_over_a_suspect_tail(self):
        self.assertEqual(filestate.state_for([], failed=True, check_tail=True),
                         filestate.FAILED)

    def test_partial_and_complete(self):
        self.assertTrue(filestate.is_partial(filestate.DONE_WITHOUT_BURN))
        self.assertFalse(filestate.is_partial(filestate.DONE))
        self.assertFalse(filestate.is_partial(filestate.FAILED))
        self.assertTrue(filestate.is_complete(filestate.DONE))
        self.assertFalse(filestate.is_complete(filestate.DONE_WITHOUT_TRANSLATION))

    def test_summary_has_every_key_and_counts_unknowns_as_done(self):
        counts = filestate.summarize([filestate.DONE,
                                      filestate.DONE_WITHOUT_TRANSLATION,
                                      filestate.DONE_WITHOUT_TRANSLATION,
                                      filestate.FAILED,
                                      "something-new", None])
        self.assertEqual(sorted(counts), sorted(filestate.ALL))
        self.assertEqual(counts[filestate.DONE], 3)
        self.assertEqual(counts[filestate.DONE_WITHOUT_TRANSLATION], 2)
        self.assertEqual(counts[filestate.DONE_WITHOUT_BURN], 0)
        self.assertEqual(counts[filestate.DONE_WITHOUT_TRANSLATION_AND_BURN], 0)
        self.assertEqual(counts[filestate.FAILED], 1)


if __name__ == "__main__":
    unittest.main()
