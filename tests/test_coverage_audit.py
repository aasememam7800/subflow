# -*- coding: utf-8 -*-
"""القياس لازم يقول اللي قاسه بس: النسبة جنبها جملة، والفحوصات باسمها.

المرجع اللي الأداة دي بتختبر ضده: ملف 20 دقيقة ضاع منه مقطع 20 ثانية واتغطّى
بنص سلس، فطلع 98.8% وفجوات فاضية. الأرقام دي مش غلط في الحساب، هي بس بتقيس
حاجة تانية غير اللي القارئ فاهمها.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import coverage_audit as audit  # noqa: E402


def srt(rows):
    def stamp(seconds):
        millis = int(round(float(seconds) * 1000))
        hours, millis = divmod(millis, 3600000)
        minutes, millis = divmod(millis, 60000)
        secs, millis = divmod(millis, 1000)
        return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)
    text = ""
    for index, (start, end, body) in enumerate(rows, 1):
        text += "%d\n%s --> %s\n%s\n\n" % (index, stamp(start), stamp(end), body)
    return text


def write(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)
    return path


class MeasureTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def stage(self, rows, duration=1200.0, gap=2.0):
        path = write(self.folder, "a.srt", srt(rows))
        return audit.measure(path, duration, gap)

    def test_the_field_is_named_for_what_it_measures(self):
        stage = self.stage([(0.0, 5.0, "hello"), (5.0, 10.0, "world")])
        self.assertIn("timeline_coverage_pct", stage)
        self.assertNotIn("coverage", stage)
        self.assertIn("says nothing about whether the words are present",
                      stage["timeline_coverage_note"])

    def test_a_full_timeline_is_not_reported_as_a_clean_file(self):
        # المقطع الضايع اتغطّى بنص سلس: التغطية كاملة، والفجوات فاضية،
        # والجملتين لازم يقولوا إن ده مش دليل على إن مفيش حاجة ضاعت
        rows = [(float(t), float(t) + 5.0, "line %d" % t) for t in range(0, 1200, 5)]
        stage = self.stage(rows)
        self.assertGreaterEqual(stage["timeline_coverage_pct"], 99.0)
        self.assertEqual(stage["gaps"], [])
        self.assertIn("not proof that nothing was lost", stage["gaps_note"])
        self.assertIn("not by itself evidence", stage["uncovered_end_note"])

    def test_uncovered_end_is_labelled_too(self):
        stage = self.stage([(0.0, 5.0, "only line")], duration=600.0)
        self.assertGreater(stage["uncovered_end"], 0.0)
        self.assertIn("Silence, music or credits", stage["uncovered_end_note"])


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_a_quiet_window_is_flagged_against_the_files_own_median(self):
        rows = [(float(t), float(t) + 4.0, "كلمة كلمة كلمة كلمة") for t in range(0, 300, 5)]
        rows.append((300.0, 304.0, "قصير"))
        path = write(self.folder, "q.srt", srt(rows))
        report = audit.char_rate(audit.read_cues(path), 320.0)
        self.assertTrue(report["measured"])
        self.assertTrue(report["flagged"])
        self.assertLess(report["flagged"][-1]["share_of_median"], 0.6)
        self.assertIn("does not flag a window where the model filled a hole",
                      report["note"])

    def test_repetition_fires_on_a_loop_and_says_it_is_only_that(self):
        rows = [(0.0, 2.0, "the the the same"), (2.0, 4.0, "the the the same")]
        path = write(self.folder, "r.srt", srt(rows))
        report = audit.repetition(audit.read_cues(path))
        self.assertTrue(report["repeated_tokens"])
        self.assertTrue(report["duplicate_cues"])
        self.assertIn("does not fire where text was lost", report["note"])

    def test_a_heading_read_aloud_trips_it_and_the_note_says_so(self):
        """حالة حقيقية: عنوان مكتوب بـ= قُرئ بصوته في TTS، فطلع تكرار مش عيب.

        ده مش تخمين: قياس على ملف TTS عربي لقى 22 عنوان في 40 دقيقة، 4 منهم في
        أول 20 دقيقة، وهو نفس عدد "الحلقات" اللي كانت منسوبة للموديل.
        """
        rows = [(0.0, 2.0, "يساوي يساوي يساوي"),
                (2.0, 4.0, "التاريخ يساوي يساوي")]
        path = write(self.folder, "tts.srt", srt(rows))
        report = audit.repetition(audit.read_cues(path))
        self.assertTrue(report["repeated_tokens"])
        self.assertIn("legitimate content", report["note"])
        self.assertIn("TTS file", report["note"])
        self.assertIn("No field evidence yet", report["note"])

    def test_the_confidence_sidecar_is_read_not_invented(self):
        path = write(self.folder, "c.srt", srt([(0.0, 2.0, "one")]))
        sidecar = os.path.splitext(path)[0] + ".confidence.json"
        with open(sidecar, "w", encoding="utf-8") as handle:
            json.dump({"total": 10, "needs_review": 3, "needs_review_ratio": 0.3,
                       "segments": [{"index": 2, "start": 1.0, "needs_review": True},
                                    {"index": 3, "start": 2.0, "needs_review": False}]},
                      handle)
        report = audit.confidence(path)
        self.assertTrue(report["found"])
        self.assertEqual(report["needs_review"], 3)
        self.assertEqual(report["flagged"], [{"index": 2, "start": 1.0}])
        self.assertIn("confident and wrong", report["note"])

    def test_no_sidecar_is_reported_as_no_sidecar(self):
        path = write(self.folder, "n.srt", srt([(0.0, 2.0, "one")]))
        report = audit.confidence(path)
        self.assertFalse(report["found"])
        self.assertNotIn("needs_review", report)

    def test_cross_run_flags_the_window_that_differs(self):
        first = write(self.folder, "run1.srt", srt(
            [(0.0, 10.0, "alpha beta gamma"), (40.0, 50.0, "delta epsilon")]))
        second = write(self.folder, "run2.srt", srt(
            [(0.0, 10.0, "alpha beta gamma"), (40.0, 50.0, "zulu yankee xray")]))
        report = audit.cross_run(audit.read_cues(first), audit.read_cues(second), 60.0)
        self.assertEqual(report["windows_compared"], 2)
        self.assertEqual(len(report["disagreements"]), 1)
        self.assertEqual(report["disagreements"][0]["at"], 30.0)
        self.assertIn("suspicion, not proof", report["note"])

    def test_cross_run_is_quiet_when_the_two_runs_agree(self):
        body = srt([(0.0, 10.0, "alpha beta"), (40.0, 50.0, "gamma")])
        first = write(self.folder, "a1.srt", body)
        second = write(self.folder, "a2.srt", body)
        report = audit.cross_run(audit.read_cues(first), audit.read_cues(second), 60.0)
        self.assertEqual(report["disagreements"], [])
        self.assertIn("agreement is not proof either", report["note"])


class ReportTests(unittest.TestCase):
    def test_every_percentage_in_the_report_has_its_sentence(self):
        folder = tempfile.mkdtemp()
        path = write(folder, "a.srt", srt([(0.0, 5.0, "hello")]))
        report = audit.audit(path, [path])
        stage = report["stages"][0]
        self.assertIn("timeline_coverage_note", stage)
        self.assertIn("uncovered_end_note", stage)
        self.assertIn("gaps_note", stage)
        for key in ("char_rate", "repetition", "confidence"):
            self.assertIn("note", stage["diagnostics"][key], key)


if __name__ == "__main__":
    unittest.main()
