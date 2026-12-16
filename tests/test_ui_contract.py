# -*- coding: utf-8 -*-
"""عقد المحرك: الواجهة، الـdouble، والمحرك الحقيقي لازم يقولوا نفس الكلام.

الاختبارات دي بتقفل نوع الغلط اللي وقّف البيلد: الواجهة بتنادي عضو في المحرك،
الـdouble ميعرفهوش، والاختبار بيفشل جوّه الصفحة برسالة AttributeError مبهمة.
هنا بقى بيفشل على سطر واحد وباسم العضو الناقص.
"""

import ast
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import engine_api  # noqa: E402

UI_DIR = os.path.join(ROOT, "subflow_qt")


def _fake_engine_class():
    """كلاس FakeEngine من غير استيراد PySide6: بنقرا المصدر بـAST."""
    path = os.path.join(ROOT, "tests", "test_qt.py")
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), path)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "FakeEngine":
            return node
    raise AssertionError("tests/test_qt.py has no FakeEngine class")


def _members(node):
    names = set()
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(item.name)
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            names.add(item.target.id)
    return names


class TheContract(unittest.TestCase):
    def test_the_ui_contract_is_not_empty(self):
        self.assertGreater(len(engine_api.ui_members()), 20)

    def test_the_fake_engine_covers_every_member_the_ui_calls(self):
        missing = sorted(set(engine_api.ui_members()) - _members(_fake_engine_class()))
        self.assertEqual(missing, [], "tests/test_qt.py FakeEngine is missing: "
                                      + ", ".join(missing))

    def test_the_real_engine_covers_every_member_the_ui_calls(self):
        import engine
        self.assertEqual(engine_api.missing_from(engine), [],
                         engine_api.problems(engine, "engine.py"))

    def test_an_autospec_double_also_covers_the_contract(self):
        """الطريقة الموصى بيها لأي mock عرضي: create_autospec مش mock.Mock()."""
        import engine
        spec = mock.create_autospec(engine, instance=True)
        self.assertEqual(engine_api.missing_from(spec), [],
                         engine_api.problems(spec, "create_autospec(engine)"))

    def test_a_stale_double_is_named_in_one_line(self):
        class Stale:
            APP_VERSION = "0"
        message = engine_api.problems(Stale, "Stale")
        self.assertIn("Stale is missing", message)
        self.assertIn("translate_offline_available", message)


class WidgetFactoriesAreNotShadowed(unittest.TestCase):
    """اسم مصنع ويدجت (label/button/card) ميتحولش لمتغير محلي في نفس الدالة.

    ده اللي وقّع التطبيق: `for label, code in ...` جوّه SettingsPage خلّى label
    متغير محلي للدالة كلها، فأول نداء label("", "H1") رمى UnboundLocalError
    والنافذة ما فتحتش.
    """

    def test_no_page_shadows_a_widget_factory(self):
        problems = []
        for name in sorted(os.listdir(UI_DIR)):
            if not name.endswith(".py"):
                continue
            path = os.path.join(UI_DIR, name)
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read(), path)
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        imported.add(alias.asname or alias.name)
            if not imported:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                bound = set()
                called = set()
                for sub in ast.walk(node):
                    if isinstance(sub, (ast.For, ast.comprehension)):
                        bound |= {item.id for item in ast.walk(sub.target)
                                  if isinstance(item, ast.Name)}
                    elif isinstance(sub, ast.Assign):
                        for target in sub.targets:
                            bound |= {item.id for item in ast.walk(target)
                                      if isinstance(item, ast.Name)}
                    elif isinstance(sub, ast.withitem) and sub.optional_vars is not None:
                        bound |= {item.id for item in ast.walk(sub.optional_vars)
                                  if isinstance(item, ast.Name)}
                    elif isinstance(sub, ast.ExceptHandler) and sub.name:
                        bound.add(sub.name)
                    elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                        called.add(sub.func.id)
                clash = sorted((bound & imported) & called)
                if clash:
                    problems.append("%s: %s() rebinds %s"
                                    % (name, node.name, ", ".join(clash)))
        self.assertEqual(problems, [], "; ".join(problems))


if __name__ == "__main__":
    unittest.main()
