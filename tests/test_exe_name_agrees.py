# -*- coding: utf-8 -*-
"""الـexe اللي البناء بيطلّعه هو نفسه اللي التسطيب والتحديث بينادوا عليه.

مش بحث عن اسم: الاختبار بيقرا الاسم من كل مكان، وبيتأكد إن الأماكن بتقول نفس
الحاجة. الاسم نفسه مش مهم هنا - عشان كده الاختبار بيفضل صح بعد أي إعادة تسمية،
وبيحمرّ أول ما واحد من الأماكن دي يفارق الباقي.
"""
import io
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import subflow_update  # noqa: E402

SPEC = os.path.join(ROOT, "subflow_qt.spec")
INSTALLER = os.path.join(ROOT, "installer_qt.iss")
BUILD = os.path.join(ROOT, ".github", "workflows", "build-windows.yml")

EXE_IN_ISS = re.compile(r'\{app\}\\([A-Za-z0-9_.-]+\.exe)')


def expand(body):
    """`{#ProductName}` هو اسم المنتج في الـiss: بيتحوّل قبل أي مطابقة."""
    import brand
    return body.replace("{#ProductName}", brand.PRODUCT_NAME)


def read(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def spec_exe_name():
    """الاسم اللي PyInstaller بيطلّعه، من السطر اللي بيعرّف الـexe.

    الـspec بياخد الاسم من brand بدل ما يكتبه، فالقارئ بيحلّ التعبيرين
    (`exe_name="X"` أو `exe_name=brand.PRODUCT_NAME`) بنفس الطريقة.
    """
    body = read(SPEC)
    match = re.search(r'exe_name="([A-Za-z0-9_.-]+)"', body)
    if match:
        return match.group(1)
    if re.search(r"exe_name=brand\.PRODUCT_NAME", body):
        import brand
        return brand.PRODUCT_NAME
    raise AssertionError("subflow_qt.spec no longer names its exe with exe_name=")


class TheExeNameAgreesEverywhere(unittest.TestCase):
    def test_the_spec_and_the_installer_name_the_same_exe(self):
        name = spec_exe_name()
        iss = expand(read(INSTALLER))
        named = set(EXE_IN_ISS.findall(iss))
        # [InstallDelete] بيمسح الاسم القديم عن قصد وقت الترقية: ده مش تناقض،
        # ده بالظبط اللي بيخلي الترقية تنضّف اللي قبله.
        deleted = set(re.findall(r'Type: files; Name: "\{app\}\\([A-Za-z0-9_.-]+\.exe)"', iss))
        used = named - deleted
        self.assertEqual(used, {name + ".exe"},
                         "the installer launches %r but the build produces %r"
                         % (sorted(used), name + ".exe"))

    def test_every_shortcut_and_shell_call_uses_that_exe(self):
        name = spec_exe_name() + ".exe"
        iss = expand(read(INSTALLER))
        launched = re.findall(r'Filename: "\{app\}\\([A-Za-z0-9_.-]+\.exe)"', iss)
        self.assertTrue(launched, "the installer launches nothing; the pattern is stale")
        self.assertEqual(set(launched), {name},
                         "the installer launches %r, the build produces %r"
                         % (sorted(set(launched)), name))

    def test_the_updater_looks_for_the_installer_of_this_product(self):
        """اسم ملف التسطيب اللي التحديث بيدوّر عليه، واسم الـexe اللي جواه."""
        name = spec_exe_name()
        self.assertTrue(subflow_update.ASSET_NAME.startswith(name),
                        "the updater looks for %r, the build produces %r"
                        % (subflow_update.ASSET_NAME, name))
        self.assertFalse(hasattr(subflow_update, "LEGACY_ASSET_NAMES"),
                         "the updater still accepts a second installer name")

    def test_the_windows_build_runs_the_exe_it_produced(self):
        name = spec_exe_name()
        body = read(BUILD)
        self.assertIn("dist\\%s\\%s.exe" % (name, name), body,
                      "the Windows build does not run the exe the spec produces")


if __name__ == "__main__":
    unittest.main()
