# -*- coding: utf-8 -*-
"""الرقم اللي جوّه الـexe بيتقرا من الملف المبني، ومقارنته بتفصل إصدار عن إصدار.

tools/version_stamp.py بيكتب المورد، وده بيثبت إن المورد مكتوب. إن ويندوز يقراه
من الـexe اللي بنشحنه ده ادعاء تاني، والخطوة اللي في CI هي اللي بتفحصه.

والمقارنة نفسها لازم تكون بالأرقام مش بالبادئة: 4.0.10 بتبدأ بـ4.0.1 وهي بناء
تاني. الاختبارات دي بتفشل على الكود القديم: مفيش خطوة في الوركفلو، ومفيش
version_stamp.readback_problems ولا stamp_mismatch.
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


def _verifier(expected, file_version, product_version, raw_file_version):
    return version_stamp.main(["--verify-stamp", "--expected", expected,
                               "--file-version", file_version,
                               "--product-version", product_version,
                               "--raw-file-version", raw_file_version])


class TheReadBack(unittest.TestCase):
    def test_the_workflow_reads_the_version_back(self):
        self.assertEqual(version_stamp.readback_problems(_read(WORKFLOW)), [])

    def test_the_step_opens_the_exe_it_is_shipping(self):
        block = version_stamp.step_block(_read(WORKFLOW), version_stamp.READBACK_STEP)
        self.assertTrue(block)
        self.assertIn(r"dist\SubFlow4\SubFlow4.exe", block)
        self.assertIn("VersionInfo", block)

    def test_the_step_asks_the_tested_comparison(self):
        # الخطوة بتقرا الحقول وبتبعتهم للمقارنة المختبرة، مش بتطبعهم وخلاص
        block = version_stamp.step_block(_read(WORKFLOW), version_stamp.READBACK_STEP)
        self.assertIn("--verify-stamp", block)
        for field in ("FileVersion", "ProductVersion", "FileVersionRaw"):
            self.assertIn("$($info.%s)" % field, block, field)
        self.assertIn("LASTEXITCODE", block)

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
        self.assertTrue(any("FileVersionRaw" in text for text in problems), problems)
        self.assertTrue(any("--verify-stamp" in text for text in problems), problems)
        self.assertTrue(any("cannot fail" in text for text in problems), problems)

    def test_a_step_that_prints_without_comparing_is_refused(self):
        # الشكل القديم: بيطبع الحقول وبيتأكد إنها مش فاضية، وبس
        workflow = "\n".join([
            "      - name: %s" % version_stamp.READBACK_STEP,
            "        run: |",
            "          $info = (Get-Item $exe).VersionInfo",
            '          "file_version=$($info.FileVersion)"',
            '          if ([string]::IsNullOrWhiteSpace("$($info.FileVersion)")) { exit 1 }',
            "      - name: Build the installer",
            "        run: x",
        ])
        problems = version_stamp.readback_problems(workflow)
        self.assertTrue(any("--verify-stamp" in text for text in problems), problems)

    def test_the_gate_passes_on_this_tree(self):
        import check_release
        before = len(check_release.FAILS)
        check_release.rule_version_readback()
        self.assertEqual(check_release.FAILS[before:], [])


class TheComparison(unittest.TestCase):
    def test_a_padded_version_is_the_same_version(self):
        # 4.0.1 و4.0.1.0 نفس البناء
        self.assertIsNone(version_stamp.stamp_mismatch("4.0.1", "4.0.1", "4.0.1", "4.0.1.0"))
        self.assertIsNone(version_stamp.stamp_mismatch("4.0.0", "4.0.0.0", "4.0.0", "4.0.0.0"))
        self.assertEqual(_verifier("4.0.1", "4.0.1", "4.0.1", "4.0.1.0"), 0)

    def test_a_longer_version_is_not_a_prefix_match(self):
        # ده الباج اللي اتقال: 4.0.10 بتبدأ بـ4.0.1
        problem = version_stamp.stamp_mismatch("4.0.1", "4.0.10", "4.0.1", "4.0.1.0")
        self.assertIsNotNone(problem)
        self.assertIn("4.0.10", problem)
        self.assertEqual(_verifier("4.0.1", "4.0.10", "4.0.10", "4.0.10.0"), 1)

    def test_every_field_is_compared(self):
        self.assertIn("ProductVersion",
                      version_stamp.stamp_mismatch("4.0.1", "4.0.1", "3.9.0", "4.0.1.0"))
        self.assertIn("FileVersionRaw",
                      version_stamp.stamp_mismatch("4.0.1", "4.0.1", "4.0.1", "4.0.0.0"))

    def test_a_missing_field_fails_and_says_which(self):
        for field in version_stamp.STAMP_FIELDS:
            values = {"FileVersion": "4.0.1", "ProductVersion": "4.0.1",
                      "FileVersionRaw": "4.0.1.0"}
            values[field] = ""
            problem = version_stamp.stamp_mismatch("4.0.1", values["FileVersion"],
                                                   values["ProductVersion"],
                                                   values["FileVersionRaw"])
            self.assertIn(field, problem, field)
        self.assertEqual(_verifier("4.0.1", "", "4.0.1", "4.0.1.0"), 1)

    def test_the_verifier_runs_as_a_command(self):
        # الاختبارات بتنادي main(argv)، وده مش بيمشي على مسار sys.argv خالص:
        # الاسم الناقص في الملف بيبان أول مرة يتشغّل كأمر، وده بالظبط اللي CI بيعمله
        import subprocess

        def run(*args):
            return subprocess.run(
                [sys.executable, os.path.join("tools", "version_stamp.py"), "--verify-stamp"]
                + list(args), cwd=ROOT, capture_output=True, text=True)

        version = version_stamp.app_version(ROOT)
        good = run("--file-version", version, "--product-version", version,
                   "--raw-file-version", version + ".0")
        self.assertEqual(good.returncode, 0, good.stderr)
        bad = run("--file-version", "9.9.9", "--product-version", "9.9.9",
                  "--raw-file-version", "9.9.9.0")
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertIn("9.9.9", bad.stdout)

    def test_the_expected_version_is_app_version_when_not_given(self):
        self.assertEqual(_verifier(version_stamp.app_version(ROOT), "4.0.0", "4.0.0", "4.0.0.0"), 0)
        self.assertEqual(_verifier(version_stamp.app_version(ROOT), "4.0.10", "4.0.10", "4.0.10.0"), 1)


if __name__ == "__main__":
    unittest.main()
