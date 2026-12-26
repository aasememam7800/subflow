# -*- coding: utf-8 -*-
"""الـexe لازم يقول نسخته، والرقم من مكان واحد لا يتفرّق عن تاج الإصدار.

النسخة المثبتة اللي اتجرّبت على ويندوز كان FileVersion وProductVersion فيها
فاضيين، فمفيش حد يعرف أي بناء شغال على الجهاز. الاختبارات دي بتفشل على الكود
القديم: مفيش tools/version_stamp.py، ومفيش version= في أي spec.
"""
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import version_stamp


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def _load(text):
    """ينفّذ ملف النسخة بأسماء PyInstaller الوهمية ويسجّل اللي اتطلب كتابته."""
    seen = {}

    class FixedFileInfo(object):
        def __init__(self, **fields):
            seen["fixed"] = fields

    class StringStruct(object):
        def __init__(self, key, value):
            seen.setdefault("strings", {})[key] = value

    class StringTable(object):
        def __init__(self, language, strings):
            seen["table"] = (language, strings)

    class StringFileInfo(object):
        def __init__(self, tables):
            seen["string_file_info"] = tables

    class VarStruct(object):
        def __init__(self, key, value):
            seen["var"] = (key, value)

    class VarFileInfo(object):
        def __init__(self, entries):
            seen["var_file_info"] = entries

    class VSVersionInfo(object):
        def __init__(self, ffi=None, kids=None):
            seen["ffi"] = ffi
            seen["kids"] = kids

    namespace = {"VSVersionInfo": VSVersionInfo, "FixedFileInfo": FixedFileInfo,
                 "StringFileInfo": StringFileInfo, "StringTable": StringTable,
                 "StringStruct": StringStruct, "VarFileInfo": VarFileInfo,
                 "VarStruct": VarStruct, "__builtins__": __builtins__}
    exec(compile(text, "<version file>", "exec"), namespace)
    return seen


class TheStamp(unittest.TestCase):
    def test_the_stamp_carries_the_version_twice(self):
        # filevers/prodvers هما اللي ويندوز بيقراهم في Properties، والنصين
        # FileVersion/ProductVersion هما اللي بيقروا في التفاصيل
        seen = _load(version_stamp.version_file_text("4.0.0", "SubFlow4", "SubFlow 4"))
        self.assertEqual(seen["fixed"]["filevers"], (4, 0, 0, 0))
        self.assertEqual(seen["fixed"]["prodvers"], (4, 0, 0, 0))
        self.assertEqual(seen["strings"]["FileVersion"], "4.0.0")
        self.assertEqual(seen["strings"]["ProductVersion"], "4.0.0")

    def test_the_stamp_names_the_exe_it_belongs_to(self):
        seen = _load(version_stamp.version_file_text("4.0.0", "SubFlow4", "SubFlow 4"))
        self.assertEqual(seen["strings"]["OriginalFilename"], "SubFlow4.exe")
        self.assertEqual(seen["strings"]["InternalName"], "SubFlow4")
        self.assertEqual(seen["strings"]["ProductName"], "SubFlow 4")

    def test_the_version_has_four_numbers(self):
        self.assertEqual(version_stamp.version_tuple("4.0.0"), (4, 0, 0, 0))
        self.assertEqual(version_stamp.version_tuple("4.2.13"), (4, 2, 13, 0))
        with self.assertRaises(SystemExit):
            version_stamp.version_tuple("4.0")


class TheSingleSource(unittest.TestCase):
    def test_the_number_is_app_version(self):
        written = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', _read("video_clean.py")).group(1)
        self.assertEqual(version_stamp.app_version(ROOT), written)

    def test_an_untagged_build_is_stamped_with_app_version(self):
        self.assertEqual(version_stamp.stamp_version(ROOT, tags=[]),
                         version_stamp.app_version(ROOT))

    def test_a_release_tag_that_disagrees_stops_the_build(self):
        # ده بالظبط اللي بيخلي الرقم مايتفرّقش عن التاج
        self.assertIsNotNone(version_stamp.tag_problem("4.0.0", ["v3.4.35"]))
        self.assertIsNone(version_stamp.tag_problem("4.0.0", ["v4.0.0"]))
        self.assertIsNone(version_stamp.tag_problem("4.0.0", []))
        with self.assertRaises(SystemExit):
            version_stamp.stamp_version(ROOT, tags=["v3.4.35"])

    def test_a_ci_tag_ref_is_checked_too(self):
        self.assertEqual(version_stamp.ref_tag("refs/tags/v4.0.0"), "v4.0.0")
        self.assertEqual(version_stamp.ref_tag("refs/heads/main"), "")
        with self.assertRaises(SystemExit):
            version_stamp.stamp_version(ROOT, ref="refs/tags/v3.4.35",
                                        tags=["v3.4.35"])
        self.assertEqual(version_stamp.stamp_version(ROOT, ref="refs/heads/main", tags=[]),
                         version_stamp.app_version(ROOT))


class TheSpecs(unittest.TestCase):
    def test_both_specs_stamp_the_exe(self):
        for name in ("subflow_qt.spec", "subflow.spec"):
            text = _read(name)
            self.assertEqual(version_stamp.spec_problems(text, name), [], name)
            self.assertIn(version_stamp.STAMP_CALL, text, name)

    def test_no_spec_hardcodes_a_version(self):
        # رقم مكتوب بالإيد في الـspec بيتفرّق عن التاج من غير ما حد ياخد باله
        for name in ("subflow_qt.spec", "subflow.spec"):
            self.assertIsNone(version_stamp.LITERAL_VERSION.search(_read(name)), name)

    def test_each_spec_stamps_its_own_exe(self):
        self.assertIn("exe_name=brand.PRODUCT_NAME", _read("subflow_qt.spec"))
        self.assertIn('exe_name="Mihbar"', _read("subflow.spec"))

    def test_a_spec_without_the_stamp_is_refused(self):
        problems = version_stamp.spec_problems('EXE(pyz, a.scripts, name="SubFlow")\n',
                                               "subflow.spec")
        self.assertTrue(problems)
        self.assertIn("version_stamp.build", problems[0])
        # بيبني الملف وماناولهوش لـEXE: برضه مفيش نسخة جوّه الـexe
        problems = version_stamp.spec_problems(
            'VERSION_FILE = version_stamp.build("x")\nEXE(pyz, name="SubFlow")\n', "x.spec")
        self.assertTrue(any("version=" in text for text in problems), problems)
        problems = version_stamp.spec_problems('EXE(pyz, version="4.0.0")\n', "x.spec")
        self.assertTrue(any("drifts" in text for text in problems))

    def test_the_spec_can_write_the_file_it_passes(self):
        folder = tempfile.mkdtemp()
        path = version_stamp.build(os.path.join(folder, "build", "version_info.txt"),
                                   "SubFlow4", "SubFlow 4", root=ROOT, tags=[])
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as handle:
            seen = _load(handle.read())
        self.assertEqual(seen["strings"]["FileVersion"], version_stamp.app_version(ROOT))


class TheReleaseGate(unittest.TestCase):
    def test_the_gate_passes_on_this_tree(self):
        import check_release
        before = len(check_release.FAILS)
        check_release.rule_stamp()
        self.assertEqual(check_release.FAILS[before:], [])


if __name__ == "__main__":
    unittest.main()
