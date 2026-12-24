# -*- coding: utf-8 -*-
"""كل باب بيكتب ملف ترجمة بيسأل القاعدة، أو مكتوب هنا ليه لأ.

العيب اللي الباب ده اتقفل عشانه كان باب تصدير بيكتب على ملف الترجمة اللي قرا
منه، من غير ما يسأل. الحارس اللي اتضاف في `_export_srt` بيمنع الباب ده؛ اللي
ما بيمنعوش هو باب جديد يتكتب الشهر الجاي بنفس الشكل. الاختبار ده بيقرا الشجرة
بـast، وبيوصل كل نداء لـ`save_subs` بالدالة اللي فيه وبعدد: دالة مسموح لها
بتزيد نداء تاني = الاختبار بيسقط، وده اللي بحث نصي في الملف ما بيشوفهوش.

نفس فكرة `test_atomic_writes_are_the_only_way.py`: الجرد هو الحاجة اللي بتلقط
الكاتب الجديد، مش الحاجة اللي بتلقط طريقة كتابة معينة.

الاستثناءات اللي تحت مش «باب تاني للتصدير»، وكل واحد مكتوب جنبه السبب: حفظ
المحرر في المستند اللي فاتحه، والحفظ باسم اللي المستخدم اختار مساره بنفسه.
"""
import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import export_destination  # noqa: E402

# (file, function) -> (number of save_subs calls, why this one does not ask the rule)
ALLOWED = {
    ("subflow_qt/state.py", "save"): (
        1, "the editor saving the document it opened; that file is the document"),
    ("subflow_qt/state.py", "save_as"): (
        1, "Save As: the person picked this path in a dialog and asked for the write"),
    ("subflow_qt/pages_editor.py", "save"): (
        1, "the editor page saving the document it opened"),
    ("subflow_qt/pages_tools.py", "run"): (
        1, "writes document.target_file, the file the open document belongs to"),
    ("engine.py", "tidy_document"): (
        1, "writes document.target_file, the file the open document belongs to"),
    ("engine.py", "merge_kept_edits"): (
        1, "merges the engine's new translation into the person's own edited document, "
           "which is the file that document belongs to"),
    ("subflow_qt/pages_editor.py", "_write"): (
        1, "the editor page writing the document it opened"),
    ("subflow_qt/pages_tools.py", "_merge_edits"): (
        1, "the merge writing the document's own file, not a destination anyone picked"),
}

RULE = "export_destination.check"


def _source_files():
    files = []
    for folder, _dirs, names in os.walk(ROOT):
        if any(part in folder for part in (".git", "__pycache__", "tests", "bench", "e2e")):
            continue
        for name in names:
            if name.endswith(".py"):
                files.append(os.path.relpath(os.path.join(folder, name), ROOT))
    return sorted(files)


def _calls(function):
    """كل نداء save_subs جوه الدالة، وهل جوه نفس الدالة نداء للقاعدة."""
    asks = False
    writes = 0
    for node in ast.walk(function):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name == "save_subs":
            writes += 1
        if name == "check":
            # النداء الكامل: export_destination.check
            owner = getattr(node.func, "value", None)
            if getattr(owner, "id", "") == "export_destination":
                asks = True
    return writes, asks


class EveryExportDoorAsksTheRule(unittest.TestCase):
    def test_the_census_sees_the_doors_that_exist(self):
        """الجرد نفسه: لو ما شافش ولا باب، ما بيثبتش حاجة."""
        found = self.census()
        self.assertTrue(found, "the census found no save_subs call at all")
        self.assertIn(("subflow_qt/window.py", "_export_srt"), found)

    def census(self):
        found = {}
        for name in _source_files():
            with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
                tree = ast.parse(handle.read(), name)
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                writes, asks = _calls(node)
                if writes:
                    found[(name, node.name)] = (writes, asks)
        return found

    def test_every_door_either_asks_the_rule_or_is_named_here(self):
        problems = []
        for (name, function), (writes, asks) in sorted(self.census().items()):
            if asks:
                continue
            allowed = ALLOWED.get((name, function))
            if allowed is None:
                problems.append("%s::%s writes a subtitle destination and never asks %s"
                                % (name, function, RULE))
            elif allowed[0] != writes:
                problems.append("%s::%s now has %d writes, the census allows %d (%s)"
                                % (name, function, writes, allowed[0], allowed[1]))
        self.assertEqual([], problems, "\n".join(problems))

    def test_the_export_door_is_the_one_that_asks(self):
        census = self.census()
        self.assertTrue(census[("subflow_qt/window.py", "_export_srt")][1],
                        "the export door stopped asking the rule")

    def test_the_rule_is_still_the_one_thing(self):
        """القاعدة نفسها موجودة ومابتتحلّش هنا: نداء واحد بيسأل، والباقي بيسمح."""
        self.assertTrue(callable(export_destination.check))


if __name__ == "__main__":
    unittest.main(verbosity=2)
