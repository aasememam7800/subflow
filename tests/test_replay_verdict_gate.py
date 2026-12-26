# -*- coding: utf-8 -*-
"""حراسة المقارنة: الفحص اللي على الـhead لازم يقول نفس اللي القرار بيقوله.

في 2026-12-26 دمج حصل على head فيه رفض، والفحص اللي كان عليه أخضر. مافيش حاجة
في المستودع كانت بتقارن الاتنين: الناس هي اللي لاحظت. الملف ده بيحرس المقارنة
نفسها - الحالة اللي فيها اتفاق، والحالة اللي فيها خلاف، والحالة اللي فيها
context مش موجود، واللي مافيش فيها مقارنة أصلًا.
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))

import replay_verdict_gate as rg  # noqa: E402


def decision(code, readiness, code_reason="code reason"):
    return {
        "passed": bool(code and readiness),
        "layers": {
            "code": {"passed": code, "reason": code_reason},
            "readiness": {"passed": readiness, "reason": "readiness reason"},
        },
    }


class TheComparison(unittest.TestCase):
    def test_agreement_is_silence(self):
        self.assertEqual([], rg.disagreements(
            decision(True, True),
            {"verdict/code": "success", "verdict/readiness": "success"}))

    def test_a_green_check_over_a_blocked_decision_is_named(self):
        """#532 بالظبط: القرار محجوب والفحص أخضر."""
        found = rg.disagreements(
            decision(False, False),
            {"verdict/code": "success", "verdict/readiness": "success"})
        self.assertEqual(2, len(found))
        self.assertIn("published success", found[0])
        self.assertIn("reject", rg.disagreements(
            decision(False, True, code_reason="reject from aasememam7800"),
            {"verdict/code": "success", "verdict/readiness": "success"})[0])

    def test_a_red_check_over_a_passing_decision_is_named(self):
        found = rg.disagreements(
            decision(True, True),
            {"verdict/code": "failure", "verdict/readiness": "success"})
        self.assertEqual(1, len(found))
        self.assertIn("published failure", found[0])

    def test_a_missing_context_is_not_agreement(self):
        found = rg.disagreements(
            decision(True, True), {"verdict/code": "success"})
        self.assertEqual(1, len(found))
        self.assertIn("no run of this context", found[0])

    def test_a_skipped_context_does_not_satisfy_a_blocked_decision(self):
        found = rg.disagreements(
            decision(False, True),
            {"verdict/code": "skipped", "verdict/readiness": "success"})
        self.assertEqual(1, len(found))


class TheLastRunIsTheOneThatCounts(unittest.TestCase):
    class Api(object):
        repo = "aasememam7800/sardoon"

        def __init__(self, runs):
            self.runs = runs

        def get(self, path):
            return {"check_runs": self.runs}

    def test_the_last_run_of_the_context_wins(self):
        api = self.Api([{"name": "verdict/code", "conclusion": "failure"},
                        {"name": "verdict/code", "conclusion": "success"}])
        self.assertEqual("success",
                         rg.last_conclusion(api, "a" * 40, "verdict/code"))

    def test_a_context_the_head_does_not_carry_is_none(self):
        api = self.Api([{"name": "build", "conclusion": "success"}])
        self.assertIsNone(rg.last_conclusion(api, "a" * 40, "verdict/code"))


class AComparisonThatCannotBeMade(unittest.TestCase):
    def test_no_token_is_not_agreement(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "", "GH_TOKEN": ""}):
            self.assertEqual(2, rg.main(["--repo", "aasememam7800/sardoon",
                                         "--pr", "532"]))


if __name__ == "__main__":
    unittest.main()
