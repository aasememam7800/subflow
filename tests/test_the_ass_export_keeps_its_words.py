# -*- coding: utf-8 -*-
"""الـass المصدَّر بيحتفظ بكلامه، ومفيش كاتب يقدر يبطّل يهرّب من غير ما حد ياخد باله.

الحرق بيهرّب نص الكارت من يوم ما اتلقى إن وسوم الـASS هي سبب كلمة اختفت من
فيديو محروق. `subtitles.write_ass` خد نفس المفتاح، بس الافتراضي بتاعه
`literal=False`، فاللي بينسى المفتاح بيكتب ملف `{hello}` بيتفتح على لا حاجة،
و`C:\\temp\\New` بيتفتح على سطر جديد وحرف ضايع. `video_clean.write_ass_file` -
الباب اللي ورا تصدير ASS - كان هو اللي ناسي.

اختبارين، وكل واحد بيجاوب سؤال مختلف:

* الأول بيفتح الملف المصدَّر ويسأل إذا الكلام لسه جواه، وده اللي الإنسان
  بيخسره لما المفتاح يغيب؛
* والتاني بيسأل إذا كان أي كاتب في الشجرة ممكن يتضاف من غير المفتاح، وده سبب
  إن الأول بينجح النهارده وممكن يبطّل ينجح بكرة.
"""
import ast
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import video_clean  # noqa: E402

ZERO_WIDTH_SPACE = "\u200b"


def _dialogue_bodies(path):
    """عمود النص في كل سطر Dialogue، زي ما المشغّل هيقراه."""
    bodies = []
    with open(path, encoding="utf-8-sig") as handle:
        for line in handle:
            if line.startswith("Dialogue:"):
                # Layer, Start, End, Style, Name, MarginL, MarginR, MarginV,
                # Effect, Text - تسع فواصل، وبعدها النص نفسه.
                bodies.append(line.rstrip("\r\n").split(",", 9)[9])
    return bodies


def _as_the_player_reads_it(body):
    """نفكّ التهريبين اللي الكاتب بيعملهم، ومش أي حاجة تانية."""
    # A real line break was written as "\\N" with nothing inside it; a
    # backslash the author typed carries the zero-width separator, so the
    # line-break escape has to be undone before the separator comes out.
    return (body.replace("\\N", "\n")
                .replace("\\" + ZERO_WIDTH_SPACE, "\\")
                .replace("\\{", "{")
                .replace("\\}", "}"))


def _what_the_player_shows(body):
    """اللي المشغّل بيرسمه: أي `{...}` مش مهرّب بيتشال كبلوك أوامر، والباقي بيتفك."""
    return _as_the_player_reads_it(re.sub(r"(?<!\\)\{[^}]*\}", "", body))


class TheExportKeepsItsWords(unittest.TestCase):
    def _export(self, text):
        folder = tempfile.mkdtemp()
        target = os.path.join(folder, "exported.ass")
        video_clean.write_ass_file(target, [(0.0, 1.5, text)], {})
        bodies = _dialogue_bodies(target)
        self.assertEqual(1, len(bodies), bodies)
        return bodies[0]

    def test_a_brace_survives_the_export(self):
        body = self._export("{hello} world")
        # الملف ممكن يبقى فيه `{hello}` وبالرغم كده المشغّل يرسم " world"؛
        # السؤال هو اللي المشغّل بيوريه، مش اللي الملف بيحتفظ بيه.
        self.assertEqual("{hello} world", _what_the_player_shows(body))

    def test_a_backslash_survives_the_export(self):
        self.assertEqual("C:\\temp\\New", _as_the_player_reads_it(self._export("C:\\temp\\New")))

    def test_an_override_that_never_worked_stays_visible(self):
        # الوسم ده مكانش بيشتغل في الحرق أصلًا، فالتصدير بيوريه زي ما الحرق
        # بيعمله بدل ما يبلعه.
        self.assertEqual("{\\an8}top line",
                         _as_the_player_reads_it(self._export("{\\an8}top line")))

    def test_no_bare_brace_reaches_the_file(self):
        body = self._export("{hello} {world}")
        unescaped = body.replace("\\{", "").replace("\\}", "")
        self.assertNotIn("{", unescaped, body)
        self.assertNotIn("}", unescaped, body)


class NoWriterCanForgetTheFlag(unittest.TestCase):
    def test_every_write_ass_call_in_the_tree_passes_literal_true(self):
        """كاتب جديد بينسى `literal=True` بيقع هنا، مش في مشغّل عند إنسان."""
        offenders = []
        calls = 0
        for name in sorted(os.listdir(ROOT)):
            if not name.endswith(".py") or name.startswith("test_"):
                continue
            path = os.path.join(ROOT, name)
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read(), path)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
                if called != "write_ass":
                    continue
                calls += 1
                keyword = [k for k in node.keywords if k.arg == "literal"]
                if not keyword or not (isinstance(keyword[0].value, ast.Constant)
                                       and keyword[0].value.value is True):
                    offenders.append("%s:%d" % (name, node.lineno))
        # لو الفحص مالقاش حاجة يبقى الفحص نفسه باظ، مش الشجرة نظيفة.
        self.assertGreaterEqual(calls, 4, "the scan found %d write_ass calls; it used to find 4" % calls)
        self.assertEqual([], offenders, "these write ASS without escaping the cue text: %s" % offenders)


if __name__ == "__main__":
    unittest.main()
