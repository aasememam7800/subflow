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
                self.assertTrue(lines, "%s never installs %s" % (name, which))
                for line in lines:
                    self.assertIn("--require-hashes", line,
                                  "%s installs %s without its hashes: %s"
                                  % (name, which, line))

    def offences(self, text):
        """السطور اللي بتثبّت من ملف في وظيفة بتبني مثبّت، من غير بصمات.

        الأعلام بتتقري كـtokens مش كنص: `-rrequirements-qt.txt` صيغة pip صحيحة،
        و`\` في آخر السطر بيكمّل الأمر على السطر اللي بعده. الاتنين كانوا
        بيعدّوا من غير ما الحارس يشوفهم.

        الحدود المعروفة، ومقصودة هنا: الحارس بيعرف الوظيفة اللي بتبني مثبّت من
        إنها بتذكر PyInstaller أو ISCC في الملف، فبناء بيمرّ من سكربت .bat أو
        .ps1 اسمه في خطوة مش هيبان - ده البند الهيكلي المنفصل. والملفين
        asr-no-speech.yml وwindows-qt-tests.yml بيثبّتوا من غير بصمات وبيشغّلوا
        البرنامج بس وما بيبنوش حاجة، فبره القاعدة دي عن قصد: المستودع مش
        «مبصوم بالكامل» بعد التغيير ده.
        """
        joined = []
        buffer = ""
        for line in text.splitlines():
            stripped = line.rstrip()
            if stripped.endswith("\\"):
                buffer += stripped[:-1] + " "
                continue
            joined.append(buffer + stripped)
            buffer = ""
        if buffer:
            joined.append(buffer)
        found = []
        for line in joined:
            tokens = line.split()
            if "pip" not in tokens or "install" not in tokens:
                continue
            files = []
            for index, token in enumerate(tokens):
                if token == "-r" and index + 1 < len(tokens):
                    files.append(tokens[index + 1])
                elif token.startswith("-r") and token != "-r":
                    files.append(token[2:])
            if not files:
                continue
            hashed = "--require-hashes" in tokens
            unpinned = [name for name in files
                        if name.endswith("requirements-qt.txt")
                        or name.endswith("requirements-build.txt")]
            if not hashed or unpinned:
                found.append(line.strip())
        return found

    def test_every_job_that_builds_an_installer_installs_from_a_hashed_file(self):
        """الوظيفة اللي بتبني exe أو مثبّت ما بتثبّتش من غير بصمات.

        ده العيب اللي عاش بعد ما البناء اتصلح: الحارس كان بيدوّر على سطور
        بتسمّي الملفين المبصومين بس، فسطر `pip install -r requirements-qt.txt`
        في وظيفة بتبني exe كان بيعدّي من غير ما حد يشوفه.
        """
        builds = {}
        for name in sorted(os.listdir(os.path.join(ROOT, ".github", "workflows"))):
            if not name.endswith(".yml"):
                continue
            text = workflow(name)
            if "PyInstaller" in text or "ISCC" in text or "iscc" in text:
                builds[name] = text
        self.assertTrue(builds, "no workflow was found that builds an installer")
        for name, text in builds.items():
            self.assertEqual(self.offences(text), [],
                             "%s installs without hashes in a job that builds an "
                             "installer" % name)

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
