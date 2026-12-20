# -*- coding: utf-8 -*-
"""حراسة تسليم الحكم: الملف اللي الجوبات بتقرا منه لازم يقول الحقيقة.

الحكمين بقوا job checks، والجوب اللي بيقرر بيسلّم نتيجته في ملف JSON. الملف ده
هو الحد الوحيد بين «الحكم اتحسب» و«الفحص اللي الناس بتشوفه». لو اتصاغ غلط —
طبقة مقلوبة، أو `passed` مأخوذة من الطبقة التانية، أو مفتاح ناقص — الفحص هيبقى
أخضر على حكم فاشل، وده أسوأ من فحص فاشل.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import verdict_gate  # noqa: E402


def result(code_passed, readiness_passed):
    return {
        "head_sha": "3630aa55f46ca2ca811d187fe0067ad7511b80ce",
        "passed": bool(code_passed and readiness_passed),
        "layers": {
            "code": {"passed": code_passed, "reason": "code reason"},
            "readiness": {"passed": readiness_passed, "reason": "readiness reason"},
        },
    }


class DecisionFile(unittest.TestCase):
    def write(self, code_passed, readiness_passed):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "verdict-decision.json")
        verdict_gate.write_decision(path, 220, "3630aa55f46c", result(code_passed, readiness_passed))
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_each_layer_keeps_its_own_result(self):
        """الطبقتين مختلفتين: الكود عدّى والجاهزية لأ — والملف لازم يقول كده."""
        decision = self.write(True, False)
        self.assertTrue(decision["layers"]["code"]["passed"])
        self.assertFalse(decision["layers"]["readiness"]["passed"])
        self.assertFalse(decision["passed"])

    def test_the_check_names_are_the_ones_the_ruleset_requires(self):
        """الاسم في الملف هو اللي بيتحط في الـruleset، فلازم يكون بالحرف."""
        decision = self.write(True, True)
        self.assertEqual(decision["layers"]["code"]["check"], "verdict/code")
        self.assertEqual(decision["layers"]["readiness"]["check"], "verdict/readiness")

    def test_the_head_is_carried_so_a_stale_decision_is_visible(self):
        decision = self.write(True, True)
        self.assertEqual(decision["head_sha"], "3630aa55f46c")
        self.assertEqual(decision["pull_request"], 220)

    def test_the_reasons_survive_the_hand_off(self):
        decision = self.write(False, False)
        self.assertEqual(decision["layers"]["code"]["reason"], "code reason")
        self.assertEqual(decision["layers"]["readiness"]["reason"], "readiness reason")


if __name__ == "__main__":
    unittest.main()
