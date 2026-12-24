# -*- coding: utf-8 -*-
"""نافذة أول تشغيل بتقول كل اللي فشل، مش آخر اسم بس.

الباب: نافذة أول تشغيل (firstrun.run). لما الحزم ما تتسطّبش، التفصيل اللي
الشخص بيقراه سطر واحد (ui.Label واحد بيتبدّل)، فالحدث كان بيتعمل لكل حزمة على
حدة، يعني آخر اسم هو اللي بيفضل على الشاشة. جهاز من غير نت وتسع حزم ناقصة كان
بيقول اسم واحدة، والشخص ما يعرفش إن فيه تمانية غيرها.
"""
import ast
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import firstrun  # noqa: E402

NOT_INSTALLED = "could not be installed"


def read(name):
    with io.open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as handle:
        return handle.read()


def function_source(name, function):
    text = read(name)
    for node in ast.walk(ast.parse(text, name)):
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return ast.get_source_segment(text, node) or ""
    return ""


def window_line(packages):
    """السطر اللي النافذة بتركّبه من حدث الفشل: نص الحدث + "could not be installed"."""
    return firstrun.failed_note(packages) + " - " + NOT_INSTALLED


class FailureLineTest(unittest.TestCase):
    def test_every_failed_package_is_named_in_the_one_line(self):
        """الباب: سطر الفشل في النافذة. كل اسم فشل لازم يظهر فيه."""
        packages = ["faster-whisper", "pysubs2", "fpdf2"]
        line = window_line(packages)
        for package in packages:
            self.assertIn(package, line, "the line does not name " + package)

    def test_an_offline_machine_names_all_nine_packages(self):
        """الباب: نفس السطر، وكل حزم firstrun ناقصة مرة واحدة (جهاز من غير نت)."""
        packages = [package for _module, package, _needed in firstrun.REQUIRED]
        self.assertGreaterEqual(len(packages), 9)
        line = window_line(packages)
        missing = [package for package in packages if package not in line]
        self.assertEqual([], missing, "the line hides: " + ", ".join(missing))
        self.assertEqual(1, line.count(NOT_INSTALLED))

    def test_the_window_puts_the_failures_in_one_event(self):
        """الباب: مصدر run(). حدث فشل واحد بياخد القايمة كلها.

        من غير الفحص ده، الـworker ممكن يرجع لحلقة حدث لكل حزمة، والسطر فوق
        يفضل صح لأنه بيتفحص لوحده.
        """
        source = function_source("firstrun.py", "run")
        self.assertTrue(source, "firstrun.py has no run()")
        self.assertIn("failed_note(", source,
                      "the failure line is not built from the whole list:\n" + source)
        errors = source.count('("error"')
        self.assertEqual(1, errors,
                         "the window emits %d error events; the detail label shows one "
                         "line, so all but the last are lost" % errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
