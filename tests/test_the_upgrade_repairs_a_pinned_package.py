# -*- coding: utf-8 -*-
"""الـbootstrap بيصلّح جهاز ناقصه حزمة، والخطوة في الـupgrade بتوصل للحالة دي فعلًا.

P1-20 غيّر مسار التسطيب في أول تشغيل: ملف الحزم المثبّتة بالبصمة (#302) وصل
النهارده، والتسطيب اللي قبله بيقابله أول مرة في الـupgrade. صف الـupgrade نفسه
مش بيوصل للحالة - بيسطّب exe مجمّد ويقارن ملفات، فالـbootstrap ما بيتشغّلش فيه
أصلًا - فالحالة بتتجاب بخطوة بتعمل بيئة ناقصة حزمة واحدة.

الاختبارات دي بتحرس الاتنين: إن الخطوة لسه في الـworkflow وبتعمل الحاجات
التلاتة اللي بتخلّيها دليل (تشيل حزمة، تتأكد إنها ناقصة فعلًا، تشغّل
bootstrap)، وإن `install_packages` بتثبت من الملف المثبّت بـ--require-hashes
وترجع فشل لو الحزمة لسه ناقصة بعد كده.
"""
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import bootstrap  # noqa: E402

WORKFLOW = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")


def _workflow_text():
    with open(WORKFLOW, encoding="utf-8") as handle:
        return handle.read()


class BootstrapRepairsFromThePinnedFile(unittest.TestCase):
    def setUp(self):
        self._run = bootstrap.run
        self._have = bootstrap.have_module
        self._path = bootstrap.pinned_requirements
        self.commands = []
        self.present = {"faster_whisper": True, "fpdf": True, "pysubs2": False}

    def tearDown(self):
        bootstrap.run = self._run
        bootstrap.have_module = self._have
        bootstrap.pinned_requirements = self._path

    def _install(self, installs=True):
        """bootstrap.run وهمي: بيسجّل الأمر، وبيسطّب لو installs=True."""
        def run(command, timeout=1800):
            self.commands.append(list(command))
            if installs:
                self.present["pysubs2"] = True
            return 0, ""

        bootstrap.run = run
        bootstrap.have_module = lambda name: self.present.get(name, True)
        bootstrap.pinned_requirements = lambda: "C:\\app\\requirements-win-py311.txt"

    def test_a_missing_core_package_is_installed_from_the_pinned_file(self):
        self._install()
        self.assertTrue(bootstrap.install_packages())
        self.assertEqual(1, len(self.commands), self.commands)
        command = self.commands[0]
        self.assertIn("--require-hashes", command)
        self.assertIn("-r", command)
        self.assertTrue(command[-1].endswith("requirements-win-py311.txt"), command)

    def test_a_package_still_missing_after_the_install_is_a_failure(self):
        # الحالة اللي بتحصل لو سطر الحزمة اتشال من الملف: pip بينجح، والحزمة
        # لسه ناقصة. الفشل بيتقرا بالاستيراد بعد التسطيب، مش بكود خروج pip.
        self._install(installs=False)
        self.assertFalse(bootstrap.install_packages())

    def test_no_install_runs_when_nothing_core_is_missing(self):
        self._install()
        self.present["pysubs2"] = True
        self.assertTrue(bootstrap.install_packages())
        self.assertEqual([], self.commands)


class TheUpgradeRowReachesTheCondition(unittest.TestCase):
    def test_the_step_is_there_and_does_the_three_things(self):
        text = _workflow_text()
        self.assertIn("Bootstrap repairs a machine that is missing a pinned package", text)
        start = text.index("Bootstrap repairs a machine that is missing a pinned package")
        step = text[start:start + 2600]
        # 1. تشيل حزمة من قايمة bootstrap.PACKAGES
        self.assertIn("pip uninstall -y pysubs2", step)
        # 2. تتأكد إنها ناقصة فعلًا، وإلا الخطوة مش بتثبت حاجة
        self.assertIn('import pysubs2', step)
        self.assertIn("is still importable", step)
        # 3. تشغّل bootstrap وتتأكد إنه رجّع صفر، وبعدها الحزمة موجودة
        self.assertIn("bootstrap.py --packages-only", step)
        self.assertIn("did not repair the missing package", step)

    def test_the_package_the_step_removes_is_one_bootstrap_knows_about(self):
        # لو الحزمة مش في PACKAGES، install_packages مش هتحاول تثبتها أصلًا
        # والخطوة هتنجح من غير ما تختبر حاجة.
        modules = [module for module, _ in bootstrap.PACKAGES]
        self.assertIn("pysubs2", modules)


if __name__ == "__main__":
    unittest.main()
