# -*- coding: utf-8 -*-
"""الفحص والتسطيب على نفس الجهاز لازم يقولوا نفس الكلام.

الباب هنا هو اللي الشخص بيشغّله فعلًا: `bootstrap.py --check`، وهو السطر
اللي جوه check-tools.bat اللي بيتنسخ مع البرنامج، و`bootstrap.py
--packages-only` اللي setup.bat بينده.

العيب اللي الاختبارات دي بتقف عليه: uharfbuzz حزمة اختيارية (OPTIONAL_PACKAGES)،
وinstall_packages() وcore_packages_available() بيتخطوها عن قصد. لكن الفحص كان
بيحسبها بـ`all(have_module(...) for ... in PACKAGES)` فيقول FAILED ويرجّع 1،
وبعدها يقول "صلّحها وشغّل setup.bat تاني" — وsetup.bat مش بيثبتها أصلًا، لأنها
اختيارية. شخص بيجرّب يعمل اللي التقرير بيقوله بيفضل مكانه.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import bootstrap  # noqa: E402

ALL_GOOD = "كله تمام"
SOMETHING_MISSING = "فيه حاجة ناقصة"


def run_bootstrap(flags, have):
    """بيشغّل bootstrap.py بالأعلام دي على جهاز حالته `have`، وبيرجّع
    (كود الخروج, اللي اتطبع)."""
    real = (bootstrap.have_module, bootstrap.have_python, bootstrap.have_ffmpeg,
            bootstrap.subtitle_edit, bootstrap.model_state, bootstrap.LOG_PATH,
            bootstrap.run, sys.argv)
    handle, log_path = tempfile.mkstemp()
    os.close(handle)
    calls = []

    def fake_run(command, timeout=1800):
        calls.append(list(command))
        return 0, ""

    bootstrap.have_module = have
    bootstrap.have_python = lambda: True
    bootstrap.have_ffmpeg = lambda: True
    bootstrap.subtitle_edit = lambda: ""
    bootstrap.model_state = lambda: ""
    bootstrap.LOG_PATH = log_path
    bootstrap.run = fake_run
    sys.argv = ["bootstrap.py"] + list(flags)
    printed = io.StringIO()
    try:
        with contextlib.redirect_stdout(printed):
            code = bootstrap.main()
    finally:
        (bootstrap.have_module, bootstrap.have_python, bootstrap.have_ffmpeg,
         bootstrap.subtitle_edit, bootstrap.model_state, bootstrap.LOG_PATH,
         bootstrap.run, sys.argv) = real
        try:
            os.remove(log_path)
        except OSError:
            pass
    return code, printed.getvalue(), calls


def everything_but(missing):
    return lambda module: module != missing


def report_section(text):
    """آخر جزء من المخرجات: التقرير النهائي، مش سطور المراحل اللي فوقه."""
    marker = "التقرير النهائي"
    return text[text.index(marker):] if marker in text else ""


class CheckReportTest(unittest.TestCase):
    def test_a_missing_optional_package_is_not_a_failure(self):
        """الباب: `bootstrap.py --check`، اللي check-tools.bat بينده.

        uharfbuzz ناقصة والباقي موجود: الفحص لازم يعدّي (0)، ويسمّيها
        OPTIONAL مش FAILED، ويقول كله تمام — نفس الحكم اللي التسطيب بيوصل له.
        """
        code, text, _calls = run_bootstrap(["--check"], everything_but("uharfbuzz"))
        self.assertNotIn("FAILED  uharfbuzz", text,
                         "an optional package is reported as a failure:\n" + text)
        self.assertIn("OPTIONAL  uharfbuzz", text,
                      "the report does not say the package is optional:\n" + text)
        self.assertEqual(0, code, "the check refused a machine the installer calls ready")
        self.assertIn(ALL_GOOD, text)
        self.assertNotIn(SOMETHING_MISSING, text,
                         "the check sends the person to re-run setup.bat for a package "
                         "setup.bat does not install:\n" + text)

    def test_a_missing_required_package_still_fails_the_check(self):
        """الباب: نفس الفحص، وحزمة أساسية ناقصة. الفحص مالوش حق يبقى أعمى."""
        code, text, _calls = run_bootstrap(["--check"], everything_but("pysubs2"))
        self.assertEqual(1, code)
        self.assertIn("FAILED  pysubs2", text)
        self.assertIn(SOMETHING_MISSING, text)

    def test_the_check_and_the_install_reach_the_same_verdict(self):
        """البابين: `--check` و`--packages-only` على نفس الجهاز.

        دي الحاجة اللي العيب كان بيكسرها: نفس الحالة، إجابتين مختلفتين.
        """
        checked, checked_text, _a = run_bootstrap(["--check"], everything_but("uharfbuzz"))
        installed, installed_text, calls = run_bootstrap(
            ["--packages-only"], everything_but("uharfbuzz"))
        self.assertEqual(checked, installed,
                         "the check says %d and the install says %d for the same machine:\n"
                         "--check:\n%s\n--packages-only:\n%s"
                         % (checked, installed, checked_text, installed_text))
        self.assertEqual(0, checked, "an optional package alone must not stop setup")
        self.assertEqual([], [c for c in calls if "install" in c],
                         "setup tried to install a package it calls optional")

    def test_the_final_report_names_every_package_the_installer_installs(self):
        """الباب: `bootstrap.py --check`، وقسم التقرير النهائي جواه.

        السطور المكتوبة بالإيد كانت بتسيب fpdf2 وarabic-reshaper وpython-bidi
        وuharfbuzz بره التقرير، فالشخص ما كانش يعرف من التقرير إذا كان تصدير
        PDF (اللي بيعتمد على fpdf2) هيشتغل. التقرير بيتولد من PACKAGES دلوقتي.
        """
        _code, text, _calls = run_bootstrap(["--check"], lambda module: True)
        # القايمة نفسها مش فاضية، وإلا الاختبار ده بيعدّي من غير ما يقارن حاجة.
        self.assertGreaterEqual(len(bootstrap.PACKAGES), 9,
                                "PACKAGES is empty or short, so the loop below proves "
                                "nothing")
        section = report_section(text)
        self.assertTrue(section, "there is no final report at all:\n" + text)
        missing = [package for _module, package in bootstrap.PACKAGES
                   if package not in section]
        self.assertEqual([], missing,
                         "the final report does not name: " + ", ".join(missing))

    def test_the_report_names_the_package_and_not_its_import_name(self):
        """`fpdf` هو اسم الاستيراد، و`fpdf2` هو الحزمة اللي بتتسطّب.

        شخص بيقرا FAILED على `fpdf` مش هيلاقي الحزمة دي في pip. التقرير
        لازم يقول الاسمين اللي بيحتاجهم: اللي بيتسطّب.
        """
        _code, text, _calls = run_bootstrap(["--check"], everything_but("fpdf"))
        self.assertIn("fpdf2", report_section(text))
        self.assertIn("FAILED  fpdf2", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
