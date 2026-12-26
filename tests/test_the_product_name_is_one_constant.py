# -*- coding: utf-8 -*-
"""اسم المنتج واحد، ومفيش موديول بيكتبه كنص - بالعربي ولا باللاتيني.

القاعدة اللي الحجم اتبني عليها: القيمة في مكان واحد، والكود بيقراها. التست ده
مش بيسأل «الاسم الجديد مكتوب صح» - ده هيعدّي لو حد كتبه في عشرين مكان. بيسأل
إن محدش كتبه كنص بره `brand.py`، وبره الهوية اللي مش بتتغيّر.

وبيسأل الاتنين: لو كان بيدوّر على الاسم القديم بس، موديول جديد بيكتب الاسم
الجديد كنص بيعدّي، والضمانة بتبقى «مفيش الاسم القديم» مش «الاسم في مكان واحد».

الهوية اللي مش بتتغيّر (اسم الـexe والمثبّت والمشغّل، الـAppId، فولدر البيانات،
مفاتيح إزالة التثبيت، الـmutex، `.subflow`، اسم المستودع) عناوين على جهاز
الشخص، فتغييرها بيكسر الترقية - فدي المسموح بيها، وكل سطر مسموح بيقول السبب.
"""
import ast
import io
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import brand  # noqa: E402

OLD = "Mihbar"
NEW = brand.PRODUCT_NAME
NEW_AR = brand.PRODUCT_NAME_AR
SUFFIXES = (".py", ".iss", ".nsi", ".spec", ".bat", ".vbs", ".json")
SKIP_DIRS = {".git", "__pycache__", "build", "dist", "node_modules"}
# الملف الوحيد اللي مسموح له يكتب الاسم: هو مصدره.
SKIP_FILES = {"brand.py", "tests/test_the_product_name_is_one_constant.py"}

# الهوية اللي مش بتتغيّر: السطر فيه الاسم القديم لأن ده اسم ملف على الجهاز أو
# مفتاح في الريجستري، مش اسم بيقراه الشخص. كل بديل هنا سببه مكتوب جنبه.
IDENTITY = re.compile(
    r"Mihbar\.exe"          # اسم الـexe اللي الترقية بتعرفه
    r"|Mihbar4"             # مجلد ومشغّل نسخة Qt
    r"|Mihbar_Setup"        # اسم ملف المثبّت
    r"|dist\\Mihbar"        # مجلد البناء
    r"|Sardoon_Setup"       # اسم ملف المثبّت الجديد: عنوان بيتنزّل بالاسم ده
    r"|Programs\\Sardoon"   # فولدر التسطيب: عنوان على الجهاز، والترقية بتعرفه بيه
    r"|Sardoon\.exe"         # اسم الـexe الجديد: taskkill والمسح بينادوا عليه
    r"|dist\\Sardoon"       # مجلد البناء الجديد
    r"|Mihbar\.lnk"         # الاختصار القديم اللي بيتشال بالاسم القديم
    r"|Mihbar 4\.lnk"       # واختصار نسخة Qt، بيتشال عند التركيب برضه
    r"|Mihbar4\.bat"        # مشغّل النسخة
    r'|exe_name="Mihbar"'   # الستامب في الـspec
    r'|_generated_version_resource\("Mihbar"'  # التست بيبني الستامب بنفس الاسم
    r'|name="Mihbar"'                           # اسم الـexe في الـspec
    "|subflow\\.spec\", '\"Mihbar\"'"          # الـexe اسمه في جدول التست
    r"|Sardoon\.bat"        # اسم ملف مشغّل بيتسلّم: عنوان على الجهاز
    r"|Sardoon\.vbs"        # واسم السكربت اللي الاختصار بينادي عليه
    r"|APP_DATA = "         # فولدر بيانات البرنامج: عنوان على الجهاز، واتنقل مرة واحدة
    r"|SubFlow"             # الـAppId وفولدر البيانات والمفاتيح
    r"|aasememam7800/sardoon"
    r"|\.subflow")


def files(root):
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            if name.endswith(SUFFIXES):
                yield os.path.join(folder, name)


def literals(path, text):
    """النصوص اللي الكود بيكتبها فعلًا، مع رقم السطر.

    في بايثون: نصوص الكود، مش الـdocstrings - الـdocstring كلام عن الكود، مش
    نص بيوصل لشخص. وفي ملفات التسطيب والبناء: كل سطر مش تعليق.
    """
    if not path.endswith(".py"):
        for number, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith((";", "#", "//")):
                continue
            yield number, line, line
        return
    try:
        tree = ast.parse(text)
    except SyntaxError as error:
        yield 0, "does not parse: %s" % error, ""
        return
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
               and isinstance(body[0].value.value, str):
                skip.add(id(body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            yield node.lineno, node.value, text.splitlines()[node.lineno - 1]


def census(root):
    """كل نص فيه اسم المنتج بأي خط، ومش من الهوية اللي مش بتتغيّر."""
    found = []
    for path in files(root):
        relative = os.path.relpath(path, root).replace(os.sep, "/")
        if relative in SKIP_FILES:
            continue
        try:
            text = io.open(path, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        for number, value, line in literals(path, text):
            if not any(name in value for name in (OLD, NEW, NEW_AR)):
                continue
            flat = (value + " " + line).replace("\\\\", "\\")
            if IDENTITY.search(flat):
                continue
            found.append("%s:%d: %s" % (relative, number, value.strip()[:90]))
    return found


class TheNameIsOneConstant(unittest.TestCase):
    def test_the_constant_is_the_new_name(self):
        self.assertEqual("Sardoon", brand.PRODUCT_NAME)
        self.assertEqual("سَردون", brand.PRODUCT_NAME_AR)

    def test_no_module_writes_the_name_as_text(self):
        found = census(ROOT)
        self.assertEqual([], found,
                         "%d place(s) still write the name as text:\n%s"
                         % (len(found), "\n".join(found[:40])))

    def test_the_census_sees_the_old_name_reintroduced_in_one_place(self):
        import shutil
        import tempfile
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        io.open(os.path.join(scratch, "surface.py"), "w",
                encoding="utf-8").write('TITLE = "%s"\n' % OLD)
        self.assertEqual(1, len(census(scratch)),
                         "the census missed the old name: %r" % (census(scratch),))

    def test_the_census_sees_the_new_name_reintroduced_in_one_place(self):
        # الضمانة «الاسم في مكان واحد»، مش «الاسم القديم مش مكتوب».
        import shutil
        import tempfile
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        io.open(os.path.join(scratch, "surface.py"), "w",
                encoding="utf-8").write('TITLE = "%s"\n' % NEW)
        self.assertEqual(1, len(census(scratch)),
                         "the census missed the new name written as text: %r"
                         % (census(scratch),))

    def test_the_census_reads_the_translations(self):
        # lang.json هو المكان اللي الدفعة دي لقيته فيه تسع مفاتيح قديمة.
        import shutil
        import tempfile
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        io.open(os.path.join(scratch, "lang.json"), "w", encoding="utf-8").write(
            '{"Open %s": "افتح %s"}\n' % (OLD, OLD))
        self.assertEqual(1, len(census(scratch)),
                         "the census did not read the translation file: %r"
                         % (census(scratch),))


if __name__ == "__main__":
    unittest.main(verbosity=2)
