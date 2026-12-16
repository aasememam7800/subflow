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
           "ass_writer.py", "translate.py", "firstrun.py", "bootstrap.py",
           "musicpack.py", "lastrun.py"]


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
    """محرك جوجل غير الرسمي: مقفول افتراضيًا، وبيتفعّل باختيار صريح بس.

    نص الترجمة بيتبعت لجوجل في الحالة دي، فقرار DECISIONS.md (Argos افتراضي)
    محتاج اختبار يمسكه لو حد رجّع الافتراضي بالغلط.
    """

    def test_google_is_off_by_default(self):
        import translate
        self.assertNotIn("google", translate.ENGINES)
        # أول محرك بتجربه السلسلة هو الأعلى جودةً في القياس (Hy-MT3)، مش
        # الافتراضي المحفوظ: ده أرجوس لأنه بيشتغل من غير تنزيل، وهو آخر
        # السلسلة كضمان. الاتنين مجانيين، ومفيش محرك مدفوع في أي مكان فيها.
        self.assertEqual(translate.AUTO_ORDER[0], "hymt")
        self.assertEqual(translate.DEFAULT_ENGINE, "argos")
        self.assertEqual(list(translate.AUTO_ORDER)[-1], "argos")
        self.assertNotIn(translate.DEFAULT_ENGINE, translate.PAID_ENGINES)
        for name in translate.AUTO_ORDER:
            self.assertNotIn(name, translate.PAID_ENGINES)
        self.assertIn("google", translate.ENGINE_LABEL)
        self.assertFalse(translate.engine_ready("google", "models", "en", "ar"))

    def test_google_comes_back_with_an_explicit_opt_in(self):
        import translate
        try:
            translate.set_unofficial_allowed(True)
            self.assertIn("google", translate.ENGINES)
            self.assertTrue(translate.engine_ready("google", "models", "en", "ar"))
        finally:
            translate.set_unofficial_allowed(False)
        self.assertNotIn("google", translate.ENGINES)
        self.assertFalse(translate.engine_ready("google", "models", "en", "ar"))

    def test_google_rows_are_routed_to_google(self):
        import translate
        seen = []
        original = translate.google_translate
        translate.google_translate = lambda texts, src, dst, **kw: seen.append(list(texts)) or ["x" for _ in texts]
        try:
            translate.set_unofficial_allowed(True)
            rows = translate.translate_rows("models", "en", "ar", [[0.0, 1.0, "hello"]], engine="google")
        finally:
            translate.google_translate = original
            translate.set_unofficial_allowed(False)
        self.assertEqual(seen, [["hello"]])
        self.assertEqual(len(rows), 1)


class LanguageLayer(unittest.TestCase):
    """طبقة اللغات: جدول واحد، وأي كود لغة معروف بيتقبل، وكل هدف ترجمة له عائلة."""

    def test_language_table_is_the_only_source(self):
        import i18n
        codes = [item["code"] for item in i18n.LANGUAGE_TABLE]
        self.assertTrue(codes)
        self.assertEqual(i18n.LANGS, tuple(codes))
        self.assertEqual([code for _label, code in i18n.language_choices()], codes)
        self.assertEqual(i18n.normalize_language("English"), "en")
        self.assertEqual(i18n.normalize_language("xx"), codes[0])
        self.assertEqual(i18n.language_label(codes[0]), i18n.LANGUAGE_TABLE[0]["label"])

    def test_every_language_in_lang_json_is_in_the_table(self):
        # لغة في lang.json من غير سطر في الجدول مش هتظهر في القايمة، والعكس صحيح
        import json
        import i18n
        with open(i18n.LANG_PATH, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(sorted(data), sorted(i18n.LANGS))
        for item in i18n.LANGUAGE_TABLE:
            self.assertIn(item["code"], data)

    def test_new_languages_are_ltr(self):
        import i18n
        for code in ("tr", "fr", "es", "ru"):
            self.assertIn(code, i18n.LANGS)
            self.assertNotIn(code, i18n.RTL_LANGS)
        self.assertEqual(i18n.RTL_LANGS, ("ar",))

    def test_rtl_follows_the_table(self):
        import i18n
        original = i18n.language()
        try:
            for item in i18n.LANGUAGE_TABLE:
                i18n.set_language(item["code"])
                self.assertEqual(i18n.is_rtl(), bool(item["rtl"]), item["code"])
        finally:
            i18n.set_language(original)

    def test_persian_and_urdu_use_the_arabic_subtitle_family(self):
        import subtitles
        for code in ("ar", "fa", "ur"):
            self.assertEqual(subtitles.family_for(code), "arabic", code)
        for code in ("ru", "es", "pt", "id"):
            self.assertEqual(subtitles.family_for(code), "latin", code)

    def test_every_translate_target_has_a_subtitle_family(self):
        # video_clean بيستورد tkinter، فبنقرا القايمة من المصدر بدل الاستيراد.
        import ast as _ast
        import subtitles
        tree = _ast.parse(read("video_clean.py"))
        codes = []
        for node in tree.body:
            if isinstance(node, _ast.Assign) and any(
                    isinstance(target, _ast.Name) and target.id == "TRANSLATE_LANGS"
                    for target in node.targets):
                codes = [code for _label, code in _ast.literal_eval(node.value)]
        self.assertTrue(codes, "TRANSLATE_LANGS not found")
        for code in codes:
            self.assertIn(code, subtitles.FAMILY_OF_LANG,
                          "%s is a translate target with no subtitle family" % code)


if __name__ == "__main__":
    unittest.main()
