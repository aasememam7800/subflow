# -*- coding: utf-8 -*-
"""The no-speech rule itself, with no model and no audio.

The acoustic end-to-end cases live in tests/asr_no_speech_e2e.py and need real
Whisper fixtures, so they cannot be the only proof of this rule. These tests
drive the two pure functions in qc directly, so
a change to the thresholds or to the missing-evidence handling fails in CI on
every run.

See tests/asr-no-speech.md for the opt-in acoustic suite.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import qc  # noqa: E402


class LikelyNonSpeechTests(unittest.TestCase):
    """qc.is_likely_non_speech: the drop decision on its own."""

    def test_both_signals_over_threshold_drop_the_cue(self):
        self.assertTrue(qc.is_likely_non_speech(
            {"no_speech_prob": 0.65, "avg_logprob": -0.9}))

    def test_the_thresholds_are_inclusive_at_the_documented_edges(self):
        # no_speech_prob must be strictly above 0.60, avg_logprob at or below -0.80.
        self.assertTrue(qc.is_likely_non_speech(
            {"no_speech_prob": 1.0, "avg_logprob": -0.8}))
        self.assertFalse(qc.is_likely_non_speech(
            {"no_speech_prob": 0.60, "avg_logprob": -0.9}))
        self.assertFalse(qc.is_likely_non_speech(
            {"no_speech_prob": 0.65, "avg_logprob": -0.79}))

    def test_a_confident_decode_keeps_the_cue_even_when_no_speech_is_high(self):
        # This is the pair that the simpler rule would have dropped: no_speech_prob
        # alone is over 0.45, but the decode is confident, so it is kept.
        self.assertFalse(qc.is_likely_non_speech(
            {"no_speech_prob": 0.4998, "avg_logprob": -0.3445}))

    def test_missing_evidence_is_not_treated_as_silence(self):
        self.assertFalse(qc.is_likely_non_speech({"avg_logprob": -0.9}))
        self.assertFalse(qc.is_likely_non_speech({"no_speech_prob": 0.9}))
        self.assertFalse(qc.is_likely_non_speech({}))

    def test_a_non_finite_signal_is_not_evidence(self):
        self.assertFalse(qc.is_likely_non_speech(
            {"no_speech_prob": float("nan"), "avg_logprob": -0.9}))
        self.assertFalse(qc.is_likely_non_speech(
            {"no_speech_prob": 0.9, "avg_logprob": float("inf")}))


class NeedsOriginalVoiceCheckTests(unittest.TestCase):
    """qc.needs_original_voice_check: which cues get corroborated."""

    def test_an_ambiguous_cue_asks_the_original_track(self):
        self.assertTrue(qc.needs_original_voice_check({"no_speech_prob": 0.45}))
        self.assertTrue(qc.needs_original_voice_check(
            {"no_speech_prob": 0.44, "avg_logprob": -0.85}))

    def test_weak_decode_corroboration_includes_exact_point_35(self):
        for no_speech, logprob, expected in (
                (0.349999, -0.81, False), (0.35, -0.80, True),
                (0.35, -0.799999, False)):
            with self.subTest(no_speech=no_speech, logprob=logprob):
                self.assertEqual(qc.needs_original_voice_check(
                    {"no_speech_prob": no_speech, "avg_logprob": logprob}), expected)

    def test_a_clear_cue_does_not(self):
        self.assertFalse(qc.needs_original_voice_check({"no_speech_prob": 0.10}))
        self.assertFalse(qc.needs_original_voice_check(
            {"no_speech_prob": 0.44, "avg_logprob": -0.5}))

    def test_missing_no_speech_evidence_asks_for_nothing(self):
        self.assertFalse(qc.needs_original_voice_check({"avg_logprob": -0.9}))
        self.assertFalse(qc.needs_original_voice_check({}))

    def test_the_two_functions_are_not_the_same_decision(self):
        # A cue can need corroboration without being dropped outright, and that
        # separation is the point: dropping on the weaker signal is what deleted
        # quiet speakers.
        ambiguous = {"no_speech_prob": 0.45, "avg_logprob": -0.5}
        self.assertTrue(qc.needs_original_voice_check(ambiguous))
        self.assertFalse(qc.is_likely_non_speech(ambiguous))


if __name__ == "__main__":
    unittest.main()
