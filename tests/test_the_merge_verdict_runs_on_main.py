# -*- coding: utf-8 -*-
"""حكم الدمج بيتشغّل على main، مش على فرع تجربة.

الملف اللي اتحط على main كان شغّال على فرع تجربة: التجربة عدّلت الـtrigger
عشان تشوف الشكل، والتعديل ده وصل مع الدمج. النتيجة إن الشغل اللي موجود عشان
main يبقى عليه حكم ما بيشتغلش على main خالص. التست ده بيقرا الـtrigger من نص
الملف - من غير مكتبة YAML، عشان التست ما يعتمدش على حاجة مش في المستودع.
"""
import io
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "verdict-on-merge.yml")


def push_branches(text):
    """الفروع اللي الـpush بيشغّل عليها الملف ده."""
    lines = text.split("\n")
    inside_push = False
    for line in lines:
        stripped = line.strip()
        if stripped == "push:" and not line.startswith("    "):
            inside_push = True
            continue
        if inside_push:
            if line.strip() and not line.startswith("    "):
                break
            if stripped.startswith("branches:"):
                value = stripped.split(":", 1)[1].strip()
                if value.startswith("["):
                    return [item.strip() for item in value.strip("[]").split(",") if item.strip()]
                return [value.strip()]
    return []


class TheTriggerIsMain(unittest.TestCase):
    def setUp(self):
        self.text = io.open(WORKFLOW, encoding="utf-8").read()

    def test_the_only_push_branch_is_main(self):
        self.assertEqual(["main"], push_branches(self.text),
                         "the merge verdict must run on a push to main")

    def test_it_has_no_pull_request_trigger(self):
        """الملف ده مسار الدمج. مسار الـPR هو verdict-gate.yml."""
        self.assertNotIn("pull_request_target:", self.text)
        self.assertNotIn("issue_comment:", self.text)

    def test_the_parser_reads_a_scratch_branch_as_not_main(self):
        """الحارس نفسه: لو الفرع اتغيّر، الدالة بترجّع حاجة تانية."""
        scratch = self.text.replace("    branches: [ main ]",
                                    "    branches: [ scratch/prove-on-merge ]", 1)
        self.assertEqual(["scratch/prove-on-merge"], push_branches(scratch))


if __name__ == "__main__":
    unittest.main()
