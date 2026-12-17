# -*- coding: utf-8 -*-
"""اختبارات بسيطة للأجزاء اللي مش بتحتاج واجهة: python -m unittest discover -s tests -v"""
import ast
import json
import os
import sys
import tempfile
import unittest
import warnings
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SOURCES = ["video_clean.py", "ui.py", "i18n.py", "exports.py", "subtitles.py",
           "translate.py", "firstrun.py", "bootstrap.py", "musicpack.py", "lastrun.py"]


def read(name):
    with open(os.path.join(ROOT, name), "rb") as handle:
        return handle.read().decode("utf-8-sig")


class SourceHealth(unittest.TestCase):
    def test_compiles_without_warnings(self):
        """كان في SyntaxWarning (invalid escape '\\S') في video_clean.py."""
        for name in SOURCES:
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                compile(read(name), name, "exec")

    def test_lang_json_is_valid(self):
        data = json.loads(read("lang.json"))
        self.assertTrue(data)

    def test_version_is_single_source(self):
        text = read("video_clean.py").replace("\r\n", "\n")
        self.assertEqual(text.count("\nAPP_VERSION = "), 1)

    def test_pdf_dependencies_declared_in_firstrun(self):
        text = read("firstrun.py")
        for package in ("fpdf2", "arabic-reshaper", "python-bidi"):
            self.assertIn(package, text)


class Subtitles(unittest.TestCase):
    def setUp(self):
        import subtitles
        self.sub = subtitles

    def test_time_roundtrip(self):
        for value in (0.0, 1.5, 61.25, 3599.999):
            text = self.sub.srt_time(value)
            self.assertAlmostEqual(self.sub.parse_time(text), value, places=2)

    def test_srt_roundtrip_keeps_arabic(self):
        rows = [[0.0, 2.0, "أهلاً بيك في البرنامج"], [2.5, 4.0, "Hello world"]]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.srt")
            self.sub.write_srt(path, rows)
            back = self.sub.read_subs(path)
        self.assertEqual([r[2] for r in back], [r[2] for r in rows])

    def test_reflow_never_drops_words(self):
        text = " ".join("كلمة%d" % i for i in range(40))
        rows = [[0.0, 20.0, text]]
        family = self.sub.family_from_text(text)
        out = self.sub.reflow(rows, family)
        joined = " ".join(" ".join(str(r[2]).split()) for r in out)
        self.assertEqual(joined.split(), text.split())

    def test_fix_timings_removes_overlap(self):
        rows = [[0.0, 3.0, "a"], [2.0, 5.0, "b"]]
        out = self.sub.fix_timings(rows)
        for first, second in zip(out, out[1:]):
            self.assertLessEqual(first[1], second[0] + 1e-6)


class Exports(unittest.TestCase):
    ROWS = [[0.0, 2.0, "مرحبا بالعالم"], [2.0, 4.0, "Second line"]]

    def test_vtt(self):
        import exports
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.vtt")
            exports.write_vtt(path, self.ROWS)
            with open(path, encoding="utf-8") as handle:
                body = handle.read()
        self.assertTrue(body.startswith("WEBVTT"))
        self.assertIn("مرحبا بالعالم", body)

    def test_docx_is_valid_zip_with_text(self):
        import exports
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.docx")
            exports.write_docx(path, self.ROWS, title="عنوان")
            with zipfile.ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                xml = archive.read("word/document.xml").decode("utf-8")
        self.assertIn("مرحبا بالعالم", xml)
        self.assertIn("Second line", xml)


class Translate(unittest.TestCase):
    def test_keep_format_is_stable(self):
        import translate
        self.assertEqual(translate._keep_format("hello", "مرحبا"), "مرحبا")

    def test_route_returns_pairs(self):
        import translate
        self.assertTrue(translate.route("en", "ar"))


def load_cli_function(frozen=True):
    """بنسحب run_cli_mode من video_clean.py من غير ما نستورد الملف (مفيش tkinter هنا)."""
    tree = ast.parse(read("video_clean.py"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_cli_mode")
    module = ast.Module(body=[node], type_ignores=[])
    scope = {"os": os, "sys": sys, "traceback": __import__("traceback"),
             "EXTRA_DIR": os.path.join(tempfile.gettempdir(), "subflow-no-such-dir")}
    exec(compile(module, "run_cli_mode", "exec"), scope)
    return scope["run_cli_mode"]


class FrozenCliModes(unittest.TestCase):
    """جوّه الـexe: --pip و --demucs و --ffsubsync لازم يتعالجوا مش يفتحوا نافذة تانية."""

    def setUp(self):
        self.run = load_cli_function()
        self._argv = list(sys.argv)
        self._mods = dict(sys.modules)

    def tearDown(self):
        sys.argv = self._argv
        for name in list(sys.modules):
            if name not in self._mods:
                del sys.modules[name]
        sys.modules.update(self._mods)

    def test_normal_launch_is_untouched(self):
        self.assertFalse(self.run(["SubFlow.exe"]))
        self.assertFalse(self.run(["SubFlow.exe", "C:\\video.mp4"]))

    def _fake(self, dotted, **attrs):
        parts = dotted.split(".")
        for i in range(1, len(parts) + 1):
            name = ".".join(parts[:i])
            if name not in sys.modules:
                import types
                sys.modules[name] = types.ModuleType(name)
            if i > 1:
                setattr(sys.modules[".".join(parts[:i - 1])], parts[i - 1], sys.modules[name])
        for key, value in attrs.items():
            setattr(sys.modules[dotted], key, value)

    def test_pip_mode_forwards_args_and_exit_code(self):
        seen = {}
        self._fake("pip._internal.cli.main", main=lambda args: seen.setdefault("a", args) and 3)
        with self.assertRaises(SystemExit) as stop:
            self.run(["SubFlow.exe", "--pip", "install", "x"])
        self.assertEqual(seen["a"], ["install", "x"])
        self.assertEqual(stop.exception.code, 3)

    def test_ffsubsync_mode(self):
        self._fake("ffsubsync.ffsubsync", main=lambda: 0)
        with self.assertRaises(SystemExit) as stop:
            self.run(["SubFlow.exe", "--ffsubsync", "a.mp4", "-i", "a.srt"])
        self.assertEqual(stop.exception.code, 0)
        self.assertEqual(sys.argv[:2], ["ffsubsync", "a.mp4"])

    def test_missing_module_exits_nonzero(self):
        sys.modules["ffsubsync"] = None  # بيخلي الاستيراد يفشل
        sys.modules["ffsubsync.ffsubsync"] = None
        with self.assertRaises(SystemExit) as stop:
            self.run(["SubFlow.exe", "--ffsubsync", "a"])
        self.assertEqual(stop.exception.code, 1)


class GoogleEngineOption(unittest.TestCase):
    """جوجل معروف للتطبيق، وأونلاين: بيظهر في قايمة صفحة الترجمة، ومش بيشتغل
    غير بعد تفعيل المستخدم. القاعدة الحاكمة: مفيش تحويل صامت لأونلاين."""

    def test_google_is_known_but_not_on_by_default(self):
        import translate
        self.assertIn("google", translate.ENGINE_LABEL)
        self.assertIn("google", translate.ONLINE_ENGINES)
        self.assertNotIn("google", translate.ENGINES)
        self.assertEqual(translate.DEFAULT_ENGINE, "auto")
        codes = [code for _label, code in translate.engine_choices({"online_engines": True})]
        self.assertIn("google", codes)

    def test_google_rows_are_routed_to_google_after_the_opt_in(self):
        import translate
        seen = []
        original = translate.google_translate
        translate.google_translate = lambda texts, src, dst, **kw: seen.append(list(texts)) or ["x" for _ in texts]
        translate.set_online_allowed(True)
        try:
            rows = translate.translate_rows("models", "en", "ar", [[0.0, 1.0, "hello"]], engine="google")
        finally:
            translate.google_translate = original
            translate.set_online_allowed(False)
        self.assertEqual(seen, [["hello"]])
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()
