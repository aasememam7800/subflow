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
BUILD = "requirements-win-build.txt"


def workflow(name):
    path = os.path.join(ROOT, ".github", "workflows", name)
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TheBuildInstallsThePinnedSet(unittest.TestCase):

    def install_lines(self, name, which=None):
        wanted = (PINNED, BUILD) if which is None else (which,)
        return [line.strip() for line in workflow(name).splitlines()
                if "pip install" in line and any(f in line for f in wanted)]

    def test_every_install_of_a_hashed_file_requires_its_hashes(self):
        # الملفين الاتنين: الـruntime والبناء. الأول كان بيغطي الأول بس، فسطر
        # بيinstall الـbuild file من غير --require-hashes كان بيعدّي.
        for name in ("build-windows.yml", "upgrade-over-old-install.yml"):
            for which in (PINNED, BUILD):
                lines = self.install_lines(name, which)
                if which == BUILD and name != "build-windows.yml":
                    continue  # upgrade job does not build the exe
                self.assertTrue(lines, "%s never installs %s" % (name, which))
                for line in lines:
                    self.assertIn("--require-hashes", line,
                                  "%s installs %s without its hashes: %s"
                                  % (name, which, line))

    def test_the_build_file_holds_nothing_without_a_hash(self):
        path = os.path.join(ROOT, BUILD)
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        entries = [line for line in text.splitlines()
                   if line.strip() and not line.strip().startswith("#")]
        # السطور بتيجي على شكل "اسم==نسخة \\" وبعدها سطر البصمة
        joined = " ".join(part.strip().rstrip("\\") for part in entries)
        blocks = [block for block in joined.split("  ") if block.strip()]
        pins = re.findall(r"([A-Za-z0-9_.\-]+)==([0-9][^\s\\]*)", joined)
        hashes = re.findall(r"--hash=sha256:([0-9a-f]{64})", joined)
        self.assertTrue(pins, "the build file pins nothing")
        self.assertEqual(len(pins), len(hashes),
                         "%d pins but %d hashes: every package needs its own"
                         % (len(pins), len(hashes)))
        for line in workflow("build-windows.yml").splitlines():
            if "pip install" in line:
                self.assertNotIn("requirements-qt.txt", line,
                                 "the build still installs the unpinned UI set: " + line.strip())
                self.assertNotIn("requirements-build.txt", line,
                                 "the build still installs the unpinned build set: " + line.strip())

    def test_every_package_the_build_needed_before_is_still_pinned(self):
        pinned = set()
        with open(os.path.join(ROOT, BUILD), encoding="utf-8") as handle:
            for name, _version in re.findall(r"([A-Za-z0-9_.\-]+)==([^\s\\]+)",
                                             handle.read()):
                pinned.add(name.lower().replace("_", "-"))
        for old in ("requirements-qt.txt", "requirements-build.txt"):
            with open(os.path.join(ROOT, old), encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line or line.startswith("#") or line.startswith("-"):
                        continue
                    name = re.split(r"[=\[<>! ]", line)[0].lower().replace("_", "-")
                    self.assertIn(name, pinned,
                                  "%s is in %s but not pinned for the build"
                                  % (name, old))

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

class TheEndToEndBurnsArabic(unittest.TestCase):
    """الجولة الأولى بتحرق الإنجليزي، فلازم جولة تانية تحرق عربي على الـexe.

    البند 14: E2E_SRC=ar وE2E_DST=en، يعني اللي بيترجم إنجليزي واللي بيتحرق
    إنجليزي. الحرق العربي على الباينري المثبّت ماكانش متجرب. الاختبار بيمنع
    رجوع الجولة التانية، وبيمنع كاش الموديلات إنه ينسى اتجاه en->ar.
    """

    def test_a_second_pass_translates_into_arabic(self):
        text = workflow("build-windows.yml")
        self.assertIn("--src en --dst ar", text,
                      "no end-to-end pass translates into Arabic")
        self.assertIn("7b translation is Arabic", text,
                      "the Arabic pass does not check that its text is Arabic")
        self.assertIn("e2e_arabic_burn=passed", text,
                      "the Arabic pass has no line the log can be read for")

    def test_the_model_cache_names_both_directions(self):
        text = workflow("build-windows.yml")
        keys = [line for line in text.splitlines() if "subflow-e2e-models-" in line]
        self.assertTrue(keys, "the e2e model cache has no key")
        key = keys[0]
        self.assertIn("ar-en", key, "the first pass's direction is not in the key")
        self.assertIn("en-ar", key, "the Arabic burn pass's direction is not in the key")
