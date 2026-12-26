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
