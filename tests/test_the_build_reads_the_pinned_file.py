# -*- coding: utf-8 -*-
"""البناء بيقرا نفس الملف المثبّت اللي الجهاز النضيف بيقراه.

العيب اللي الملف ده اتكتب عشانه (بند 15 في فحص ما قبل التجريبية): الـexe
بيتبني من requirements-qt.txt وrequirements-build.txt من غير تثبيت، والملف
المثبّت بالبصمات بيتثبت على جهاز نضيف تاني - يعني اللي اتبنى واللي اتجرّب
مالهمش نفس المجموعة. التثبيت المثبّت بقى آخر خطوة في مسار البناء، والاختبار
ده بيمنع رجوعه.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PINNED = "requirements-win-py311.txt"


def workflow(name):
    path = os.path.join(ROOT, ".github", "workflows", name)
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TheBuildInstallsThePinnedSet(unittest.TestCase):

    def install_lines(self, name):
        return [line.strip() for line in workflow(name).splitlines()
                if "pip install" in line and PINNED in line]

    def test_every_install_of_the_pinned_file_requires_its_hashes(self):
        for name in ("build-windows.yml", "upgrade-over-old-install.yml"):
            lines = self.install_lines(name)
            self.assertTrue(lines, name + " never installs " + PINNED)
            for line in lines:
                self.assertIn("--require-hashes", line,
                              "%s installs %s without its hashes: %s"
                              % (name, PINNED, line))

    def test_the_exe_build_installs_it_after_the_ui_and_build_packages(self):
        text = workflow("build-windows.yml")
        build = [i for i, line in enumerate(text.splitlines())
                 if "pyinstaller" in line.lower() and "install" in line.lower()]
        pinned = [i for i, line in enumerate(text.splitlines())
                  if "pip install" in line and PINNED in line]
        self.assertTrue(build, "no step installs the build packages")
        self.assertTrue(pinned, "no step installs the pinned set")
        # آخر تثبيت مثبّت لازم يكون بعد تثبيت حزم البناء، وإلا اللي بيفضل
        # في البيئة هو نسخة غير مثبّتة.
        self.assertGreater(max(pinned), min(build),
                           "the pinned set is installed before the build packages")
