# -*- coding: utf-8 -*-
"""اللي بيقرر إن كارت فاضي بيسأل، مش بيختبر النص بنفسه.

العيب اللي الباب ده اتقفل عشانه: الكارت الفاضي كان بيتشال من الملف، وكل مستهلك
كان بيقرر لوحده إيه يعمل بسطر فاضي - بعضهم باختبار النص، وبعضهم بالصدفة. القرار
بقى في `subtitles.is_blank`؛ اللي ما بيمنعوش هو مستهلك جديد يقرر بنفسه الشهر
الجاي، والقاعدة ترجع تتكتب في مكان تاني.

الاختبار بيقرا الشجرة بـast: أي دالة بتقرا نص الكارت (من تفكيك `for start, end,
text` أو من `row[2]`) وبتستخدمه في شرط، لازم تنادي `is_blank` أو تكون مكتوبة
هنا بسببها. الاستثناء لازم سبب مكتوب، وإلا القايمة بتبقى قايمة كل حاجة.

شيل `is_blank` من `subtitles.write_edited_vtt` والاختبار بيسقط ويسمّيها.

اللي الجرد ده ما بيمسكوش، ومكتوب هنا عشان ما حدش يقرا منه أكتر من اللي فيه:
مستهلك بيقرا `row[2]` على طول جوه الشرط (`if not row[2].strip()`) من غير ما
يحطه في اسم - مفيش اسم يتتبع، فالدالة ما بتتحسبش أصلًا. كل مستهلك في الشجرة
دلوقتي بينادي الاسم الأول (أو بينضّفه في متغير) فالجرد بيشوفهم؛ اللي جاي على
الشكل التاني بيعدي.
"""
import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import subtitles  # noqa: E402

# (file, function) -> why this one may decide about a row's text without asking
ALLOWED = {
    ("video_clean.py", "build_srt"): (
        "writes the transcription's own SRT from ASR cues, which are speech the "
        "engine heard and never a blank cue a person's file carried; it is the "
        "writer of a new file, not a re-write of one the person brought"),
    ("engine.py", "translate_file"): (
        "uses the line's text as the key it asks the translation memory about, "
        "and whether the engine's answer is the same line back; it never decides "
        "the row is blank"),
}

# الوحدات اللي بتستهلك سطور الترجمة. الملفات اللي مش هنا ما بتشوفش سطور.
CONSUMERS = [
    "subtitles.py", "exports.py", "translate.py", "engine.py", "video_clean.py",
    "qc.py", "ass_writer.py", "project.py", "project_writer.py",
    "subflow_qt/state.py", "subflow_qt/lines.py", "subflow_qt/pages_editor.py",
    "subflow_qt/pages_export.py", "subflow_qt/pages_tools.py", "subflow_qt/queue.py",
    "subflow_qt/window.py", "subflow_qt/workspace.py",
]


def _row_text_names(function):
    """أسماء المتغيرات اللي جاية من نص الكارت جوه الدالة.

    """
    names = set()
    for node in ast.walk(function):
        if isinstance(node, ast.For) and isinstance(node.target, ast.Tuple) \
                and len(node.target.elts) == 3:
            last = node.target.elts[2]
            if isinstance(last, ast.Name):
                names.add(last.id)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Subscript):
            index = node.value.slice
            if isinstance(index, ast.Constant) and index.value == 2:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        names.add(target.id)
    return names


def _derived_names(function, names):
    """أسماء اتحسبت من نص الكارت: `value = " ".join(text.split())` وبعدها `if not value`.

    من غير الخطوة دي، مستهلك بينضّف النص في متغير تاني ويختبره هو، بيعدّي من
    الجرد - وده بالظبط شكل الكود القديم في `txt_lines`. خطوة واحدة بس: مش
    بنتبع السلسلة كلها، وإلا أي متغير اتحسب في الآخر من النص بيتحوّل لقرار
    وهو مش قرار.
    """
    derived = set()
    for node in ast.walk(function):
        if not isinstance(node, ast.Assign) or not _mentions(node.value, names):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                derived.add(target.id)
    return derived


def _mentions(node, names):
    for inner in ast.walk(node):
        if isinstance(inner, ast.Name) and inner.id in names:
            return True
    return False


def _decides_about_the_text(function, names):
    """فيه شرط على نص الكارت؟ (if / while / not / and / or / مقارنة)"""
    for node in ast.walk(function):
        if isinstance(node, (ast.If, ast.While, ast.IfExp, ast.Assert)) \
                and _mentions(node.test, names):
            return True
        if isinstance(node, ast.BoolOp) and _mentions(node, names):
            return True
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) \
                and _mentions(node, names):
            return True
        if isinstance(node, ast.Compare) and _mentions(node, names):
            return True
    return False


def _asks(function):
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "is_blank":
            return True
    return False


def census():
    found = {}
    for name in CONSUMERS:
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), name)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = _row_text_names(node)
            derived = _derived_names(node, names)
            if not names and not derived:
                continue
            names = names | derived
            if not _decides_about_the_text(node, names):
                continue
            found[(name, node.name)] = _asks(node)
    return found


class EveryBlankDecisionAsksTheRule(unittest.TestCase):
    def test_the_census_sees_the_decisions_that_exist(self):
        """الجرد نفسه: لو ما شافش ولا قرار، ما بيثبتش حاجة."""
        self.assertTrue(census(), "the census found no decision about a row's text")
        # قرار حقيقي بيسأل: حفظ VTT كان بيرفض كارت فاضي قبل ما يسأل
        self.assertIn(("subtitles.py", "write_edited_vtt"), census())
        self.assertTrue(census()[("subtitles.py", "write_edited_vtt")],
                        "the vtt save stopped asking about a blank row")

    def test_every_decision_asks_or_is_named_here(self):
        problems = []
        for (name, function), asks in sorted(census().items()):
            if asks:
                continue
            if (name, function) not in ALLOWED:
                problems.append("%s::%s decides about a row's text without asking "
                                "subtitles.is_blank" % (name, function))
        self.assertEqual([], problems, "\n".join(problems))

    def test_every_exemption_has_a_reason(self):
        for key, reason in ALLOWED.items():
            self.assertTrue(str(reason).strip(), "%r is exempt with no reason" % (key,))

    def test_the_predicate_is_the_one_place(self):
        self.assertTrue(callable(subtitles.is_blank))
        self.assertTrue(subtitles.is_blank([0.0, 1.0, ""]))
        self.assertFalse(subtitles.is_blank([0.0, 1.0, "x"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
