# -*- coding: utf-8 -*-
"""عدد فحوص الـe2e هو الرقم اللي التشغيل بيعمله، ومصدره واحد.

الـworkflow كان بيقارن `-lt` مع رقم 17 والتشغيل بيعمل 25، فأي فحص يختفي -
اتشال، أو اتخطّى لأن الشرط اللي بيشغّله اتغيّر - بيسيب الرقم فوق الحد
والبيلد بيفضل أخضر. الحد الأدنى تحت رقم حقيقي مش حماية، هو نفس الفحص اللي
مش بيقدر يفشل.

الاختبارات دي بتقيس تلات حاجات: إن الرقم في الـworkflow هو رقم `e2e_smoke`
نفسه، وإن المقارنة مساواة مش حد أدنى، وإن التشغيل بيفشل لما الفحوص تقل -
وإنه ما بيفشلش تشغيل محلي بإعدادات مختلفة، لأن ده مش نفس التشغيل.
"""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import e2e_smoke  # noqa: E402

WORKFLOW = os.path.join(ROOT, ".github", "workflows", "build-windows.yml")


def _workflow_text():
    with open(WORKFLOW, encoding="utf-8") as handle:
        return handle.read()


def _ci_args(**overrides):
    """وسائط تشغيل الـCI نفسها، بالظبط زي build-windows.yml."""
    class Args(object):
        negative_control = "control.mp4"
        defaults_run = True
        model = None
        engine = None
        device = None
        demucs = None
        denoise = None
        clean_video = None
        auto_flow = None
        auto_burn = None
        json = False
        media_source = "committed sample"
        src = "ar"
        dst = "en"
    args = Args()
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def _report(count):
    report = e2e_smoke.Report()
    for index in range(count):
        report.add("check %d" % index, True, "")
    return report


def _finish(report, args):
    folder = tempfile.mkdtemp()
    payload = {"checks": report.checks}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        e2e_smoke._finish(report, payload, folder, args)
    return out.getvalue(), payload, folder


class OneSourceForTheNumber(unittest.TestCase):
    def test_the_workflow_expects_the_number_the_e2e_declares(self):
        found = re.findall(r"E2E_EXPECTED_CHECKS=(\d+)", _workflow_text())
        self.assertEqual(1, len(found), "the workflow sets E2E_EXPECTED_CHECKS %d times" % len(found))
        self.assertEqual(str(e2e_smoke.EXPECTED_CHECKS), found[0],
                         "the workflow expects %s checks; e2e_smoke declares %d"
                         % (found[0], e2e_smoke.EXPECTED_CHECKS))

    def test_the_workflow_compares_for_equality_not_a_floor(self):
        text = _workflow_text()
        self.assertIn("$checks -ne [int]$env:E2E_EXPECTED_CHECKS", text)
        self.assertNotIn("$checks -lt [int]$env:E2E_EXPECTED_CHECKS", text,
                         "a floor under a real number lets a check disappear quietly")

    def test_the_declared_number_is_the_run_the_ci_makes(self):
        self.assertEqual(e2e_smoke.EXPECTED_CHECKS,
                         e2e_smoke.expected_checks_for(_ci_args(), dict(e2e_smoke.BASELINE_SETTINGS)))

    def test_a_local_run_with_different_settings_is_not_graded_against_it(self):
        # تشغيل محلي بإعداد متجاوز أو بوسائط أقل بيعمل فحوص مختلفة، ومقارنته
        # بالرقم ده بتفشّل تشغيل سليم - فالتشغيل ده مش داخل المقارنة أصلًا.
        self.assertIsNone(e2e_smoke.expected_checks_for(
            _ci_args(), dict(e2e_smoke.BASELINE_SETTINGS, demucs=True)))
        self.assertIsNone(e2e_smoke.expected_checks_for(_ci_args(defaults_run=False),
                                                        dict(e2e_smoke.BASELINE_SETTINGS)))
        self.assertIsNone(e2e_smoke.expected_checks_for(_ci_args(engine="argos"),
                                                        dict(e2e_smoke.BASELINE_SETTINGS)))


class ACheckThatDisappearsFailsTheRun(unittest.TestCase):
    def test_one_check_missing_turns_the_summary_red(self):
        expected = e2e_smoke.EXPECTED_CHECKS
        output, payload, _ = _finish(_report(expected - 1), _ci_args())
        self.assertFalse(payload["ok"], output)
        self.assertIn("result: FAIL", output)
        self.assertIn("expected %d" % expected, output)

    def test_the_full_run_passes_and_says_how_many(self):
        expected = e2e_smoke.EXPECTED_CHECKS
        output, payload, _ = _finish(_report(expected), _ci_args())
        self.assertTrue(payload["ok"], output)
        self.assertIn("result: PASS (%d checks, 0 failed)" % expected, output)
        self.assertEqual(expected, payload["expected_checks"])

    def test_a_local_run_is_not_graded_against_the_ci_number(self):
        output, payload, _ = _finish(_report(3), _ci_args(defaults_run=False))
        self.assertTrue(payload["ok"], output)
        self.assertIn("result: PASS (3 checks, 0 failed)", output)


if __name__ == "__main__":
    unittest.main()


class ACheckThatDisappearsMustSayWhy(unittest.TestCase):
    """الرقم وكيل؛ الضمانة إن كل فحص إما اتعمل أو قال ليه مااتعملش.

    فحص مشروط جديد بيكسر الرقم، لكنه ما بيكسرش القاعدة دي: طول ما الفحص
    بيسجّل نفسه مخطّى بسبب، والتقرير ما بيسيبش فحص يختفي في صمت.
    """

    def _run(self, checks, skipped=()):
        report = e2e_smoke.Report()
        for name in checks:
            report.add(name, True, "")
        for name in skipped:
            report.skip(name, "not applicable to this run")
        folder = tempfile.mkdtemp()
        payload = {"real_run": True, "checks": report.checks}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            e2e_smoke._finish(report, payload, folder, _ci_args())
        return out.getvalue(), payload

    def test_a_check_that_neither_runs_nor_says_why_fails_the_run(self):
        names = e2e_smoke.emittable_checks()
        output, payload = self._run(names[1:])
        self.assertIn("no check disappeared without a reason", output)
        self.assertEqual([names[0]], payload["checks_missing_without_reason"])

    def test_a_non_arabic_source_declares_the_arabic_checks_skipped(self):
        report = e2e_smoke.Report()
        e2e_smoke.declare_source_skips(report, _ci_args(src="en", dst="ar"))
        names = [item["check"] for item in report.checks if item.get("skipped")]
        self.assertIn("5a detected language is Arabic", names)
        self.assertIn("5b transcript is Arabic script", names)
        self.assertIn("5c control: English clip is English", names)

    def test_an_arabic_source_declares_nothing_skipped(self):
        report = e2e_smoke.Report()
        e2e_smoke.declare_source_skips(report, _ci_args(src="ar", dst="en"))
        self.assertEqual([], report.checks)

    def test_the_burn_check_does_not_use_a_byte_floor(self):
        import inspect
        source = inspect.getsource(e2e_smoke)
        self.assertNotIn("getsize(burned) > 100000", source,
                         "a byte floor describes one sample, not the guarantee")

    def test_the_same_check_skipped_with_a_reason_passes(self):
        names = e2e_smoke.emittable_checks()
        output, payload = self._run(names[1:], skipped=[names[0]])
        self.assertEqual([], payload["checks_missing_without_reason"])
        self.assertNotIn("no check disappeared", output)
