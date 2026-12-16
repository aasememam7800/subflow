# -*- coding: utf-8 -*-
"""إشارات ثقة faster-whisper: استخراج، حكم مراجعة، محاذاة، تقرير، ProjectStore."""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import qc  # noqa: E402


def seg(avg=None, no_speech=None, compression=None):
    return types.SimpleNamespace(avg_logprob=avg, no_speech_prob=no_speech,
                                 compression_ratio=compression)


class SignalTests(unittest.TestCase):
    def test_extracts_real_signals(self):
        signal = qc.confidence_signal(seg(-0.42, 0.03, 1.4))
        self.assertEqual(signal, {"avg_logprob": -0.42, "no_speech_prob": 0.03,
                                  "compression_ratio": 1.4})

    def test_missing_or_garbage_is_none_not_zero(self):
        signal = qc.confidence_signal(seg("x", float("nan"), None))
        self.assertEqual(signal, {"avg_logprob": None, "no_speech_prob": None,
                                  "compression_ratio": None})
        self.assertEqual(qc.confidence_signal(None)["avg_logprob"], None)

    def test_dict_segment(self):
        self.assertEqual(qc.confidence_signal({"avg_logprob": -2.0})["avg_logprob"], -2.0)


class ReviewTests(unittest.TestCase):
    def test_weak_avg_logprob_flagged(self):
        self.assertTrue(qc.needs_review(qc.confidence_signal(seg(-1.5, 0.0, 1.0))))

    def test_no_speech_and_compression_flagged(self):
        self.assertTrue(qc.needs_review(qc.confidence_signal(seg(-0.2, 0.9, 1.0))))
        self.assertTrue(qc.needs_review(qc.confidence_signal(seg(-0.2, 0.0, 3.1))))

    def test_healthy_and_unknown_not_flagged(self):
        self.assertFalse(qc.needs_review(qc.confidence_signal(seg(-0.2, 0.1, 1.2))))
        self.assertFalse(qc.needs_review(qc.confidence_signal(None)))
        self.assertFalse(qc.needs_review(None))


class AlignTests(unittest.TestCase):
    def test_alignment_after_drop_with_duplicates(self):
        rows = [(0.0, 1.0, "أ"), (1.0, 2.0, "أ"), (2.0, 3.0, "أ"), (3.0, 4.0, "ب")]
        signals = [qc.confidence_signal(seg(v)) for v in (-0.1, -0.2, -0.3, -0.4)]
        kept = [[0.0, 1.0, "أ"], [1.0, 2.0, "أ"], [3.0, 4.0, "ب"]]
        aligned = qc.align_signals(rows, kept, signals)
        self.assertEqual([s["avg_logprob"] for s in aligned], [-0.1, -0.2, -0.4])


class ReportTests(unittest.TestCase):
    def test_report_counts_and_no_invented_percent(self):
        rows = [(0.0, 1.0, "أ"), (1.0, 2.0, "ب")]
        signals = [qc.confidence_signal(seg(-0.2, 0.0, 1.0)),
                   qc.confidence_signal(seg(-2.0, 0.0, 1.0))]
        report = qc.confidence_report(rows, signals)
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["needs_review"], 1)
        self.assertEqual(report["segments"][1]["avg_logprob"], -2.0)
        self.assertTrue(report["segments"][1]["needs_review"])
        self.assertNotIn("percent", str(report).lower())


class ProjectStoreBridgeTests(unittest.TestCase):
    def test_apply_confidence_sets_avg_logprob(self):
        segments = [types.SimpleNamespace(confidence=None),
                    types.SimpleNamespace(confidence=None)]
        applied = qc.apply_confidence(
            segments, [qc.confidence_signal(seg(-0.7)), qc.confidence_signal(None)])
        self.assertEqual(applied, 1)
        self.assertEqual(segments[0].confidence, -0.7)
        self.assertIsNone(segments[1].confidence)


if __name__ == "__main__":
    unittest.main()
