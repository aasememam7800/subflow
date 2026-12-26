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



ASS_HEADER_MARKS = ("ScriptType: v4.00+", "[V4+ Styles]")


def _constant_text(node):
    """النص اللي العقدة بتمثله لو كانت ثابتة، أو None.

    بتفكّ `+` على ثوابت: `"ScriptType: " + "v4.00+"` تبقى وحدة واحدة، لأن
    الهيدر المتجمّع من جزئين هو نفس الهيدر.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _constant_text(node.left)
        right = _constant_text(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def _header_builders(root):
    """(ملف:سطر) لكل ثابت نصي في الشجرة بيكتب هيدر ASS، و`ass_writer.py` مستثنى.

    الشجرة كلها - الجذر وكل مجلد جواه - ما عدا `.git` والمجلدات المخفية،
    وما عدا `tests/`: الاختبارات بتبني هيدرات وهمية عشان تجرّب قارئ، وده مش
    كاتب في البرنامج. اللي بيمنع العيب هو إن كود التطبيق ما بيكتبش هيدر.
    """
    found = []
    for base, folders, files in os.walk(root):
        folders[:] = sorted(folder for folder in folders if not folder.startswith("."))
        for name in sorted(files):
            if not name.endswith(".py") or name == "ass_writer.py":
                continue
            path = os.path.join(base, name)
            relative = os.path.relpath(path, root).replace(os.sep, "/")
            if relative.split("/")[0] == "tests":
                continue
            try:
                with open(path, encoding="utf-8") as handle:
                    tree = ast.parse(handle.read(), path)
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                text = _constant_text(node)
                if text is None:
                    continue
                if any(mark in text for mark in ASS_HEADER_MARKS):
                    found.append("%s:%d" % (os.path.relpath(path, root), node.lineno))
    return found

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
    def test_every_writer_in_the_tree_escapes_the_cue_text(self):
        """كل باب بيكتب ASS بيهرّب الأقواس، بالملف اللي بيكتبه مش بالنص اللي فيه.

        الفحص القديم كان بيدوّر على `literal=True` في كل نداء `write_ass` في
        الشجرة. المفتاح ده اتشال مع التفويض: الكاتب الوحيد بيهرّب دايمًا، فما
        بقاش فيه مفتاح ينساه حد - والفحص بقى بيسأل الأسئلة اللي بتفرق: كل باب
        بيكتب ملف، والملف اللي كتبه فيه `\\{hello\\}` ولا لأ.
        """
        cases = [
            ("video_clean.write_ass_file", self._through_the_export),
            ("subtitles.write_ass", self._through_the_writer),
            ("ass_writer.write_ass", self._through_the_burn_writer),
        ]
        for label, writer in cases:
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "escaped.ass")
                writer(path)
                with open(path, encoding="utf-8-sig") as handle:
                    text = handle.read()
            unescaped = text.replace("\\{hello\\}", "").replace("\\{world\\}", "")
            self.assertIn("\\{hello\\}", text, "%s lost the braces: %r" % (label, text[-200:]))
            self.assertNotIn("{", unescaped, "%s wrote a bare brace: %r" % (label, text[-200:]))

    def test_no_module_builds_its_own_ass_header(self):
        """كاتب تاني ما يقدرش يظهر: هيدر ASS ما بيتكتبش بره الكاتب الوحيد.

        الفحص القديم كان بيدوّر على مفتاح `literal=True` في كل نداء. المفتاح
        مش موجود دلوقتي، واللي بيخلي الأقواس تفضل مهرّبة هو إن مفيش هيدر تاني
        أصلًا - فالسؤال بقى: مين في الشجرة بيكتب هيدر ASS؟

        الشجرة كلها، مش الجذر بس: الموديول اللي في `tools/` أو `subflow_qt/`
        أو `tests/` بيتشاف زيه زي اللي في الجذر.

        وبيتشاف النص المتجمّع من ثوابت: `"ScriptType: " + "v4.00+"` بيتقرا
        كوحدة واحدة قبل المطابقة.

        حدود الفحص، مكتوبة عشان اللي يقرا الأخضر يعرف هو بيثبت إيه: نص بيتجمّع
        وقت التشغيل (من متغيّر، أو `join`، أو `format`، أو قراءة من ملف) مش
        داخلreach الفحص ده. الفحص بيمنع الهيدر المكتوب، مش الهيدر المتعمّد
        إخفاؤه - وده مكتوب هنا بدل ما يتساب للقارئ يفترضه.
        """
        offenders = _header_builders(ROOT)
        self.assertEqual([], offenders,
                         "these build an ASS header of their own instead of the writer: %s"
                         % offenders)

    def test_the_header_scan_walks_subdirectories_and_joined_constants(self):
        """الفحص نفسه بيتقاس: هيدر في مجلد جوه مجلد، ونص متجمّع من ثوابت."""
        with tempfile.TemporaryDirectory() as folder:
            nested = os.path.join(folder, "tools", "deeper")
            os.makedirs(nested)
            with open(os.path.join(nested, "writer.py"), "w", encoding="utf-8") as handle:
                handle.write('HEADER = "[Script Info]\\nScriptType: v4.00+"\n')
            with open(os.path.join(folder, "joined.py"), "w", encoding="utf-8") as handle:
                handle.write('HEADER = "ScriptType: " + "v4.00+"\n')
            found = _header_builders(folder)
        self.assertEqual(2, len(found), found)
        self.assertTrue(any("deeper" in item for item in found), found)
        self.assertTrue(any("joined" in item for item in found), found)

    def _through_the_export(self, path):
        video_clean.write_ass_file(path, [[1.0, 2.0, "{hello} {world}"]],
                                   {"font_name": "Arial", "font_size": 28,
                                    "font_color": "White", "outline": 2,
                                    "position": "Bottom"})

    def _through_the_writer(self, path):
        import subtitles
        subtitles.write_ass(path, [[1.0, 2.0, "{hello} {world}"]])

    def _through_the_burn_writer(self, path):
        import ass_writer
        ass_writer.write_ass(path, [[1.0, 2.0, "{hello} {world}"]])


if __name__ == "__main__":
    unittest.main()
