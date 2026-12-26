# -*- coding: utf-8 -*-
"""اسم المنتج واحد، ومفيش موديول بيكتبه كنص.

القاعدة اللي الحجم اتبني عليها: القيمة في مكان واحد، والكود بيقراها. التست ده
مش بيسأل «الاسم الجديد مكتوب صح» - ده هيعدّي لو حد كتبه في عشرين مكان. بيسأل
إن محدش كتبه كنص بره الهوية اللي مش بتتغيّر.

الهوية اللي مش بتتغيّر (اسم الـexe والمثبّت، الـAppId، فولدر البيانات، مفاتيح
إزالة التثبيت، الـmutex، `.subflow`، اسم المستودع) عناوين على جهاز الشخص،
فتغييرها بيكسر الترقية - فدي المسموح بيها، وكل حاجة تانية لازم تقرا الاسم من
`brand.PRODUCT_NAME`.
"""
import io
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import brand  # noqa: E402

OLD = "Mihbar"
SUFFIXES = (".py", ".iss", ".nsi")
SKIP_DIRS = {".git", "__pycache__", "build", "dist", "node_modules"}

# الهوية اللي مش بتتغيّر: السطور اللي فيها الاسم القديم لأن ده اسم ملف على
# الجهاز أو مفتاح في الريجستري، مش اسم بيقراه الشخص.
IDENTITY = re.compile(
    r"Mihbar\.exe|Mihbar4|Mihbar4\.bat|Mihbar_Setup|dist\\Mihbar|Mihbar\.lnk|"
    r'exe_name="Mihbar"|_generated_version_resource\("Mihbar"|'
    r'"subflow.spec", "Mihbar"|SubFlow|aasememam7800/subflow|\.subflow')

SKIP_FILES = {"tests/test_the_product_name_is_one_constant.py"}


def files(root):
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            if name.endswith(SUFFIXES):
                yield os.path.join(folder, name)


def census(root):
    """كل سطر فيه الاسم القديم، ومش من الهوية اللي مش بتتغيّر."""
    found = []
    for path in files(root):
        relative = os.path.relpath(path, root).replace(os.sep, "/")
        if relative in SKIP_FILES:
            continue
        try:
            text = io.open(path, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if OLD not in line:
                continue
            # السطر ممكن يكون Python string فيه بكسلة مضاعفة (dist\\Mihbar)
            # أو نص عادي (dist\Mihbar): الاتنين نفس الاسم على الجهاز.
            if IDENTITY.search(line.replace("\\\\", "\\")):
                continue
            found.append("%s:%d: %s" % (relative, number, line.strip()[:90]))
    return found


class TheNameIsOneConstant(unittest.TestCase):
    def test_the_constant_is_the_new_name(self):
        self.assertEqual("Sardoon", brand.PRODUCT_NAME)
        self.assertEqual("سَردون", brand.PRODUCT_NAME_AR)

    def test_no_module_writes_the_old_name_as_text(self):
        found = census(ROOT)
        self.assertEqual([], found,
                         "%d line(s) still write the old name as text:\n%s"
                         % (len(found), "\n".join(found[:40])))

    def test_the_census_sees_a_literal_reintroduced_in_one_place(self):
        # الطفرة اللي لازم تعض: نص قديم في ملف واحد بس، بره الهوية.
        import shutil
        import tempfile
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        io.open(os.path.join(scratch, "surface.py"), "w",
                encoding="utf-8").write('TITLE = "Mihbar"\n')
        found = census(scratch)
        self.assertEqual(1, len(found), "the census missed a reintroduced literal: %r" % (found,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
