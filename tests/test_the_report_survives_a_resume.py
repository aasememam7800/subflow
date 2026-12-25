# -*- coding: utf-8 -*-
"""تقرير الثقة بيفضل موجود بعد محاولة مكمّلة، والصف اللي محدش قاسه مش «سليم».

العيب (متكرر على fb39314b): qc.confidence_report كان بياخد إشارة الصف كـ
`signals[index] if ... else confidence_signal(None)`، فصف إشاراته None -
وده بالظبط اللي محاولة مكمّلة بتنتجه، `signals = [None] * len(saved_rows) + signals`
في video_clean.py - كان بيوصل لـ`signal.get(...)` وبيرمي AttributeError.
الاستثناء اللي حوالين بلوك التقرير كان بيبلعه ويكتب في السجل بس، فمافيش
.confidence.json خالص: تحذير الثقة وعلامات الثقة بيختفوا، والشخص بياخد سطور
مش عارف إنها ضعيفة.

المطلوب: الصف اللي محدش قاسه يتقال عنه «مش مقاس» مش «سليم»، والعلامة تحمل
الإشارات مع السطور فالمحاولة المكمّلة تحتفظ بالقياس، والعلامة القديمة اللي
مفيهاش إشارات تاخد نفس الحكم مع عدد على الشاشة، والاستثناء لو فضل يسمّي
اللي اتمسك في التقرير نفسه مش في السجل بس.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import qc            # noqa: E402
import resume_marker  # noqa: E402

ROWS = [[0.0, 1.0, "one"], [1.0, 2.0, "two"]]
MEASURED = {"avg_logprob": -0.2, "no_speech_prob": 0.1, "compression_ratio": 1.1}


class AReportSurvivesAResume(unittest.TestCase):
    def test_a_none_signal_is_unmeasured_and_does_not_crash(self):
        report = qc.confidence_report(ROWS, [None, dict(MEASURED)])
        self.assertEqual(report["total"], 2)
        self.assertFalse(report["segments"][0]["measured"],
                         "a row nobody measured was reported as measured")
        self.assertTrue(report["segments"][1]["measured"])
        self.assertEqual(report["unmeasured"], 1,
                         "the report does not say how many rows were never measured")

    def test_an_unmeasured_row_is_not_reported_clean(self):
        report = qc.confidence_report(ROWS, [None, dict(MEASURED)])
        self.assertIsNone(report["segments"][0]["needs_review"],
                          "an unmeasured row reads as clean")

    def test_a_missing_entry_is_unmeasured_too(self):
        report = qc.confidence_report(ROWS, [dict(MEASURED)])
        self.assertFalse(report["segments"][1]["measured"])
        self.assertEqual(report["unmeasured"], 1)

    def test_a_fully_measured_report_has_no_unmeasured_rows(self):
        report = qc.confidence_report(ROWS, [dict(MEASURED), dict(MEASURED)])
        self.assertEqual(report["unmeasured"], 0)
        self.assertTrue(all(entry["measured"] for entry in report["segments"]))

    def test_a_measured_weak_row_is_still_flagged(self):
        report = qc.confidence_report(ROWS, [dict(MEASURED, avg_logprob=-2.0),
                                             dict(MEASURED)])
        self.assertTrue(report["segments"][0]["needs_review"])
        self.assertEqual(report["needs_review"], 1)


class TheCheckpointCarriesTheMeasurement(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.state, True)
        self.identity = resume_marker.fingerprint(__file__)

    def test_the_signals_come_back_out_of_the_marker(self):
        resume_marker.mark(self.state, "out.srt", self.identity, 2,
                           rows=[(0.0, 1.0, "a"), (1.0, 2.0, "b")],
                           signals=[dict(MEASURED), None])
        marker = resume_marker.read(self.state, "out.srt")
        self.assertEqual(resume_marker.signals(marker), [dict(MEASURED), None],
                         "the checkpoint did not carry the measurement")

    def test_a_marker_written_before_signals_reads_as_unmeasured(self):
        resume_marker.mark(self.state, "out.srt", self.identity, 2,
                           rows=[(0.0, 1.0, "a"), (1.0, 2.0, "b")])
        marker = resume_marker.read(self.state, "out.srt")
        self.assertEqual(resume_marker.signals(marker), [],
                         "an old marker claimed measurements it never had")

    def test_a_corrupt_signal_list_is_not_trusted(self):
        resume_marker.mark(self.state, "out.srt", self.identity, 1,
                           rows=[(0.0, 1.0, "a")], signals=[dict(MEASURED)])
        marker = resume_marker.read(self.state, "out.srt")
        marker["signals"] = ["nonsense"]
        self.assertEqual(resume_marker.signals(marker), [])


class ACatchThatSwallowsIsNamedInTheReport(unittest.TestCase):
    def test_the_catch_writes_a_report_naming_what_it_caught(self):
        source = open(os.path.join(ROOT, "video_clean.py"), encoding="utf-8").read()
        block = source.split("confidence_data = qc.confidence_report", 1)[1][:5000]
        self.assertIn("report_error", block,
                      "the catch around the confidence report still hides what it caught")


if __name__ == "__main__":
    unittest.main(verbosity=2)
