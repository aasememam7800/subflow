# -*- coding: utf-8 -*-
"""إشارات ثقة faster-whisper: استخراج، حكم مراجعة، محاذاة، تقرير، ProjectStore."""
import glob
import os
import re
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


class NoSpeechGuardTests(unittest.TestCase):
    def test_both_signals_are_required(self):
        for no_speech, logprob, expected in (
                (0.703, -0.920, True), (0.61, -0.80, True),
                (0.60, -0.95, False), (0.306, -0.952, False),
                (0.85, -0.79, False), (None, -0.95, False),
                (0.85, None, False), (float("nan"), -1.1, False)):
            with self.subTest(no_speech=no_speech, logprob=logprob):
                self.assertEqual(qc.is_likely_non_speech({
                    "no_speech_prob": no_speech, "avg_logprob": logprob}), expected)

    def test_processed_cue_corroboration_requires_ambiguous_whisper_evidence(self):
        for no_speech, logprob, check in (
                (0.4998, -0.3445, True), (0.4413, -0.9128, True),
                (0.4413, -0.79, False), (0.306, -0.952, False),
                (0.115, -0.479, False), (None, -0.91, False)):
            with self.subTest(no_speech=no_speech, logprob=logprob):
                self.assertEqual(qc.needs_original_voice_check({
                    "no_speech_prob": no_speech, "avg_logprob": logprob}), check)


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



class UiNeverPrintsTheNumberTests(unittest.TestCase):
    """الرقم ما يرجعش للواجهة: البيانات تفضل، والعرض يفضل لون وكلمة.

    القرار: قيمة الثقة مش معايَرة، فأي رقم بيتعرض بيتقري كأنه حكم دقيق وهو مش
    كده. الاختبار ده بيفشل لو حد وصّل القيمة لأي نص المستخدم شايفه — واجهة Tk
    (ui.py)، واجهة Qt (subflow_qt)، أو تقرير مصدَّر (exports.py، report.py).
    """

    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # القيمة نفسها، مش اسم الملف اللي جنب الترجمة (.confidence.json)
    VALUE = re.compile(r"""\.confidence\b(?!\.json)|\[\s*['"]confidence['"]\s*\]""")
    # أي حاجة بتحوّل قيمة لنص: %s، %d، format، f-string، str()
    FORMAT = re.compile(r"""%\s*[\(\"'\w]|\.format\(|\bf["']|str\(""")
    NAMES = ("ui.py", "exports.py", "report.py")

    def _files(self):
        found = [os.path.join(self.ROOT, name) for name in self.NAMES]
        found += sorted(glob.glob(os.path.join(self.ROOT, "subflow_qt", "*.py")))
        return [path for path in found if os.path.isfile(path)]

    def test_no_user_facing_module_turns_a_confidence_value_into_text(self):
        offenders = []
        for path in self._files():
            with open(path, encoding="utf-8") as handle:
                for number, line in enumerate(handle.read().splitlines(), 1):
                    if self.VALUE.search(line) and self.FORMAT.search(line):
                        offenders.append("%s:%d: %s" % (os.path.relpath(path, self.ROOT),
                                                        number, line.strip()))
        self.assertEqual([], offenders,
                         "قيمة الثقة مش معايَرة، فمينفعش تتحوّل لنص المستخدم شايفه؛ "
                         "سيب اللون أو العدّاد يقول إن السطر محتاج مراجعة:\n"
                         + "\n".join(offenders))

    def test_the_data_behind_the_hint_is_still_there(self):
        """الرقم اتشال من العرض بس: الإشارة والتقرير والملف الجانبي زي ما هم."""
        report = qc.confidence_report(
            [(0.0, 1.0, "أ")],
            [qc.confidence_signal(seg(-1.5, 0.0, 1.0))])
        self.assertEqual(report["segments"][0]["avg_logprob"], -1.5)
        self.assertTrue(report["segments"][0]["needs_review"])
        self.assertTrue(qc.needs_review(qc.confidence_signal(seg(-1.5, 0.0, 1.0))))


if __name__ == "__main__":
    unittest.main()
