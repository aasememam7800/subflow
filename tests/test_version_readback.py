# -*- coding: utf-8 -*-
"""الرقم اللي جوّه الـexe بيتقرا من الملف المبني، مش من المصدر.

tools/version_stamp.py بيكتب المورد، وده بيثبت إن المورد مكتوب. إن ويندوز يقراه
من الـexe اللي بنشحنه ده ادعاء تاني، والخطوة اللي في CI هي اللي بتفحصه. من
غيرها الادعاء بيفضل نوتة محدش بيقراها.

الاختبارات دي بتفشل على الكود القديم: مفيش خطوة في الوركفلو، ومفيش
version_stamp.readback_problems.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import version_stamp

WORKFLOW = os.path.join(".github", "workflows", "build-windows.yml")


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


class TheReadBack(unittest.TestCase):
    def test_the_workflow_reads_the_version_back(self):
        self.assertEqual(version_stamp.readback_problems(_read(WORKFLOW)), [])

    def test_the_step_opens_the_exe_it_is_shipping(self):
        block = version_stamp.step_block(_read(WORKFLOW), version_stamp.READBACK_STEP)
        self.assertTrue(block)
        self.assertIn(r"dist\SubFlow4\SubFlow4.exe", block)
        self.assertIn("VersionInfo", block)

    def test_a_workflow_without_the_step_is_refused(self):
        problems = version_stamp.readback_problems("      - name: Build\n        run: x\n")
        self.assertTrue(problems)
        self.assertIn(version_stamp.READBACK_STEP, problems[0])

    def test_a_step_that_cannot_fail_is_refused(self):
        workflow = "\n".join([
            "      - name: %s" % version_stamp.READBACK_STEP,
            "        run: |",
            "          Get-Item 'dist\\SubFlow4\\SubFlow4.exe'",
            "      - name: Build the installer",
            "        run: x",
        ])
        problems = version_stamp.readback_problems(workflow)
        self.assertTrue(any("VersionInfo" in text for text in problems), problems)
        self.assertTrue(any("FileVersion" in text for text in problems), problems)
        self.assertTrue(any("APP_VERSION" in text for text in problems), problems)
        self.assertTrue(any("cannot fail" in text for text in problems), problems)

    def test_the_gate_passes_on_this_tree(self):
        import check_release
        before = len(check_release.FAILS)
        check_release.rule_version_readback()
        self.assertEqual(check_release.FAILS[before:], [])


if __name__ == "__main__":
    unittest.main()
