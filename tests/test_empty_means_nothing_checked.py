# -*- coding: utf-8 -*-
"""all()/any() على مجموعة فاضية: «مفيش حاجة تتفحص» مش «كله تمام».

الفئة دي أنتجت تلات عيوب في يوم واحد: صفحة الترجمة، وواصفات المحركات، والحكم
على التسليم. الاختبارات هنا بتحمي المكانين اللي اتفضلوا.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import delivery_qa
import e2e_smoke


def test_a_delivery_verdict_over_no_checks_is_unverified_not_pass():
    # ملف ما اتعملش عليه ولا فحص ما ينفعش يطلع «جاهز للتسليم»
    assert delivery_qa.verdict([]) == delivery_qa.VERDICT_UNVERIFIED


def test_a_verdict_with_one_hard_pass_is_still_a_pass():
    checks = [delivery_qa._result("burned", delivery_qa.HARD, delivery_qa.PASS, 0, (), 1.0)]
    assert delivery_qa.verdict(checks) == delivery_qa.VERDICT_PASS


def test_an_e2e_report_with_no_checks_is_not_ok():
    # تشغيل ما عملش ولا فحص كان بيقول «نجح» لأن all() على قايمة فاضية True
    report = e2e_smoke.Report()
    assert report.ok is False


def test_an_e2e_report_with_one_failing_check_is_not_ok():
    report = e2e_smoke.Report()
    report.add("probe", False, "detail")
    assert report.ok is False


def test_an_e2e_report_with_a_passing_check_is_ok():
    report = e2e_smoke.Report()
    report.add("probe", True, "")
    assert report.ok is True
