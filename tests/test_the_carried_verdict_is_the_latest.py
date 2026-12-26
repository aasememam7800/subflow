# -*- coding: utf-8 -*-
"""الحكم اللي بيتنقل هو آخر حكم خلص، مش آخر صف في مصفوفة الـAPI.

`verdict-on-merge` بيقرا شيكات الـhead اللي ادمج. الـAPI بيرجّع محاولة لكل
صف، فصفين بنفس الاسم معناهم حكمين. اختيار «آخر صف» بيخلّي اللي يعدّي يتوقف
على ترتيب المصفوفة، والترتيب مش الزمن - والشيك اللي موجود عشان يمنع حكم
قديم يعدّي بيبقى هو اللي بيقرا القديم.
"""
import io
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import carried_verdict  # noqa: E402


def run(identifier, conclusion, completed):
    return {"id": identifier, "name": "verdict/code",
            "conclusion": conclusion, "completed_at": completed}


class TheLatestCompletedWins(unittest.TestCase):
    def test_a_failure_then_a_later_success_carries_the_success(self):
        payload = {"check_runs": [run(1, "failure", "2026-12-26T00:10:00Z"),
                                  run(2, "success", "2026-12-26T00:20:00Z")]}
        self.assertEqual(("success", 2, "2026-12-26T00:20:00Z"),
                         carried_verdict.latest(payload["check_runs"], "verdict/code"))

    def test_a_success_then_a_later_failure_carries_the_failure(self):
        payload = {"check_runs": [run(1, "success", "2026-12-26T00:10:00Z"),
                                  run(2, "failure", "2026-12-26T00:20:00Z")]}
        self.assertEqual(("failure", 2, "2026-12-26T00:20:00Z"),
                         carried_verdict.latest(payload["check_runs"], "verdict/code"))

    def test_the_order_in_the_array_does_not_decide(self):
        """نفس الحكمين بترتيب مقلوب: نفس الإجابة."""
        early = run(1, "failure", "2026-12-26T00:10:00Z")
        late = run(2, "success", "2026-12-26T00:20:00Z")
        self.assertEqual(carried_verdict.latest([early, late], "verdict/code"),
                         carried_verdict.latest([late, early], "verdict/code"))

    def test_a_row_that_never_completed_is_not_evidence(self):
        payload = {"check_runs": [run(1, "success", "2026-12-26T00:10:00Z"),
                                  {"id": 2, "name": "verdict/code", "conclusion": None,
                                   "completed_at": None}]}
        self.assertEqual(("success", 1, "2026-12-26T00:10:00Z"),
                         carried_verdict.latest(payload["check_runs"], "verdict/code"))

    def test_no_row_for_that_name_is_none(self):
        payload = {"check_runs": [run(1, "success", "2026-12-26T00:10:00Z")]}
        self.assertEqual(("none", None, None),
                         carried_verdict.latest(payload["check_runs"], "verdict/readiness"))

    def test_the_command_prints_the_id_it_read(self):
        payload = {"check_runs": [run(7, "failure", "2026-12-26T00:10:00Z"),
                                  run(9, "success", "2026-12-26T00:20:00Z")]}
        path = os.path.join(ROOT, "tests", "_carried_payload.json")
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        try:
            import contextlib
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                carried_verdict.main(["--name", "verdict/code", "--payload", path])
            self.assertEqual("success 9 2026-12-26T00:20:00Z", out.getvalue().strip())
        finally:
            os.remove(path)


class ASkippedRowIsNotAVerdict(unittest.TestCase):
    """صف محجوز على نفس الـcommit مش حكم - وهو اللي بيلخبط القراءة.

    البوابة القديمة بتسيب صفوف محجوزة على main: تشغيل تعليق بيخلّي الجوبين
    محجوزين، فبقى على الـmerge commit صف نجاح من الوركفلو الجديد وصف محجوز
    أحدث منه من القديم. اللي بياخد «آخر صف» بياخد المحجوز، واللي بياخد آخر
    حكم اتقال فعلًا بياخد النجاح.
    """

    def test_the_newer_skipped_row_does_not_beat_the_success(self):
        rows = [{"id": 1, "name": "verdict/code", "conclusion": "success",
                 "completed_at": "2026-12-26T01:18:24Z"},
                {"id": 2, "name": "verdict/code", "conclusion": "skipped",
                 "completed_at": "2026-12-26T01:19:59Z"}]
        self.assertEqual(("success", 1, "2026-12-26T01:18:24Z"),
                         carried_verdict.latest(rows, "verdict/code"))

    def test_a_skipped_row_alone_is_no_evidence(self):
        rows = [{"id": 2, "name": "verdict/code", "conclusion": "skipped",
                 "completed_at": "2026-12-26T01:19:59Z"}]
        self.assertEqual(("none", None, None), carried_verdict.latest(rows, "verdict/code"))

    def test_the_latest_real_verdict_still_wins_among_its_own(self):
        rows = [{"id": 1, "name": "verdict/readiness", "conclusion": "failure",
                 "completed_at": "2026-12-26T01:10:00Z"},
                {"id": 2, "name": "verdict/readiness", "conclusion": "skipped",
                 "completed_at": "2026-12-26T01:15:00Z"},
                {"id": 3, "name": "verdict/readiness", "conclusion": "success",
                 "completed_at": "2026-12-26T01:20:00Z"}]
        self.assertEqual("success", carried_verdict.latest(rows, "verdict/readiness")[0])


class TheProducerIsNamed(unittest.TestCase):
    """صفين على نفس الكوميت من منتجين: القراءة لازم تقول مين اللي اتاخد.

    البوابة (نجاح، سويت أ) والبوابة القديمة (محجوز، سويت ب) بيسيبوا صفين على
    نفس الاسم على نفس الكوميت. الحقل اللي بيفرّقهم في البيانات هو
    `check_suite.id`، مش الترتيب ولا الذاكرة - فالقراءة اللي مش بتقوله مش
    بتثبت إنها خدت الصح.
    """

    rows = [
        {"id": 160385497053, "name": "verdict/code", "conclusion": "success",
         "completed_at": "2026-12-26T01:18:24Z", "check_suite": {"id": 140221202067}},
        {"id": 160386092389, "name": "verdict/code", "conclusion": "skipped",
         "completed_at": "2026-12-26T01:19:59Z", "check_suite": {"id": 140221692299}},
    ]

    def test_the_row_it_takes_is_the_one_from_the_gate(self):
        newest = carried_verdict.latest_run(self.rows, "verdict/code")
        self.assertEqual(160385497053, newest["id"])
        self.assertEqual(140221202067, carried_verdict.suite_of(newest),
                         "the reader took the row the old gate wrote")

    def test_the_command_prints_the_suite_it_took(self):
        path = os.path.join(ROOT, "tests", "_carried_payload_suites.json")
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump({"check_runs": self.rows}, handle)
        try:
            import contextlib
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                carried_verdict.main(["--name", "verdict/code", "--payload", path])
            self.assertEqual("success 160385497053 2026-12-26T01:18:24Z "
                             "suite=140221202067", out.getvalue().strip())
        finally:
            os.remove(path)

    def test_a_row_without_a_suite_still_prints_the_verdict(self):
        """الصفوف القديمة في الـAPI مالهاش سويت، والسطر ما يصحّش يبقى فاضي."""
        payload = {"check_runs": [run(9, "success", "2026-12-26T00:20:00Z")]}
        path = os.path.join(ROOT, "tests", "_carried_payload_nosuite.json")
        with io.open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        try:
            import contextlib
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                carried_verdict.main(["--name", "verdict/code", "--payload", path])
            self.assertEqual("success 9 2026-12-26T00:20:00Z", out.getvalue().strip())
        finally:
            os.remove(path)


class TheWorkflowAsksThatQuestion(unittest.TestCase):
    def test_the_workflow_uses_the_tool_rather_than_the_last_row(self):
        path = os.path.join(ROOT, ".github", "workflows", "verdict-on-merge.yml")
        text = io.open(path, encoding="utf-8").read()
        self.assertIn("tools/carried_verdict.py", text,
                      "the workflow must ask for the latest completed verdict")
        self.assertNotIn("| last", text,
                         "taking the last row of the API array is the defect")


if __name__ == "__main__":
    unittest.main()
