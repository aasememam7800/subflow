# -*- coding: utf-8 -*-
"""التركيب بيوصّل البيان اللي المحرك بيقرا منه، مش البرنامج بس.

الباب: setup.bat — قايمة النسخ اللي بتعمل المجلد اللي الشخص بيشغّل منه
البرنامج. الملف hymt3.json هو بيان نموذج Hy-MT3 (url وحجم وبصمة). الكود
بيقراه من جانب hymt3.py، والـexe المجمّع بيشيله (subflow.spec). التركيب من
المصدر ما كانش بينسخه، فالنسخة المركّبة ما كانش عندها بيان: المحرك ما يقدرش
ينزّل النموذج ولا يتحقق منه، وبيقول "Hy-MT3 manifest incomplete".
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import re

MANIFEST = "hymt3.json"


def setup_lists():
    """قوايم النسخ والتحقق في setup.bat، بنفس الشكل اللي tests/test_install.py بيقرا بيه."""
    with open(os.path.join(ROOT, "setup.bat"), encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    return [[name.strip() for name in item.split() if name.strip()]
            for item in re.findall(r"for %%F in \(([^)]*)\) do \(", text)]


def build_install_folder():
    """مجلد تركيب حقيقي: الملفات اللي setup.bat بينسخها، مفيش غيرها."""
    dest = tempfile.mkdtemp()
    for name in setup_lists()[0]:
        source = os.path.join(ROOT, name)
        if os.path.isfile(source):
            shutil.copy2(source, os.path.join(dest, name))
    return dest


class InstalledCopyTest(unittest.TestCase):
    def test_the_install_carries_the_hy_mt3_manifest(self):
        """الباب: قايمة النسخ في setup.bat.

        الملف لازم يكون في القايمة، وإلا المجلد المركّب بيفضل من غيره مهما
        كان الكود صح.
        """
        self.assertIn(MANIFEST, setup_lists()[0],
                      "setup.bat does not copy %s, so an installed copy has no "
                      "Hy-MT3 manifest" % MANIFEST)

    def test_the_installed_copy_can_configure_hy_mt3(self):
        """الباب: نفس القايمة، لكن بنشوف النتيجة من جوّه المجلد المركّب.

        بنستورد hymt3 من المجلد ده بالظبط (مش من الشجرة)، ونسأله عن البيان.
        من غير البيان spec.configured بيرجع False، والتنزيل بيرفض بـ
        "manifest incomplete".
        """
        dest = build_install_folder()
        self.addCleanup(shutil.rmtree, dest, True)
        self.assertTrue(os.path.isfile(os.path.join(dest, MANIFEST)),
                        "the install folder has no " + MANIFEST)
        code = ("import sys\n"
                "sys.path.insert(0, %r)\n"
                "import hymt3\n"
                "spec = hymt3.load_spec(%r)\n"
                "print(spec.configured, spec.size, len(spec.sha256), bool(spec.url))\n"
                % (dest, dest))
        done = subprocess.run([sys.executable, "-c", code], cwd=dest,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=60)
        self.assertEqual(0, done.returncode,
                         "the installed copy cannot read its own manifest:\n" + done.stdout)
        fields = done.stdout.split()
        self.assertGreaterEqual(len(fields), 4, done.stdout)
        configured, size, digest_length, has_url = fields[:4]
        self.assertEqual("True", configured,
                         "the installed copy has no usable Hy-MT3 manifest: %s" % done.stdout)
        self.assertGreater(int(size), 0)
        self.assertEqual(64, int(digest_length))
        self.assertEqual("True", has_url)

    def test_the_uninstall_removes_the_manifest(self):
        """الباب: uninstall.bat. ملف بيفضل بعد الإزالة = مجلد مش فاضي ورسالة
        تحذير على مجلد التركيب."""
        with open(os.path.join(ROOT, "uninstall.bat"), encoding="utf-8",
                  errors="replace") as handle:
            text = handle.read()
        found = re.search(r"for %%F in \(([^)]*)\) do", text)
        self.assertIsNotNone(found, "uninstall.bat has no delete list")
        deleted = {name.strip() for name in found.group(1).split() if name.strip()}
        self.assertIn(MANIFEST, deleted, "uninstall.bat does not delete " + MANIFEST)


if __name__ == "__main__":
    unittest.main(verbosity=2)
