# -*- coding: utf-8 -*-
"""سجل الإصلاحات: كل عطل اتصلح قبل كده لازم يفضل في الشجرة.

السبب: أكتر من حزمة طلعت وفيها اختبار رجع للنسخة القديمة، فكل بناء على ويندوز
كان بيفشل في نفس المكان. الاختبار ده بيقرا الملفات نفسها ويتأكد إن كل إصلاح
لسه موجود — قبل أي حزمة، مش بعد ما الـCI يفشل.
"""
import io
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def read(*parts):
    with io.open(os.path.join(HERE, *parts), encoding="utf-8") as handle:
        return handle.read()


class TestCiFixes(unittest.TestCase):
    """التلات اختبارات اللي فشلت في أول بناء على GitHub."""

    def test_burn_isolation_waits_and_skips_instead_of_failing(self):
        source = read("tests", "test_burn_isolation.py")
        self.assertIn("skipTest", source)
        self.assertIn("thread.is_alive()", source)
        # الخطأ الحقيقي لازم يفضل بيفشل، مش بيتخطى
        self.assertIn('if seen.get("error")', source)
        self.assertIn('self.fail(', source)

    def test_a_stubbed_diag_cannot_turn_a_broken_file_into_an_attribute_error(self):
        """الستاب الفاضي في sys.modules كان بيخلّي قراءة ملف تالف ترمي AttributeError."""
        import diagstub
        import subtitles
        import sys
        saved = sys.modules.get("diag")
        self.addCleanup(lambda: sys.modules.__setitem__("diag", saved) if saved else None)
        import types
        sys.modules["diag"] = types.ModuleType("diag")     # ستاب فاضي زي اللي كان
        module = diagstub.install()
        self.assertTrue(callable(getattr(module, "swallowed", None)))
        empty = os.path.join(tempfile.mkdtemp(), "empty.srt")
        with open(empty, "w", encoding="utf-8"):
            pass
        # كان بيرمي AttributeError من جوه except، وده اللي وقّع الشارد في CI
        self.assertEqual(subtitles.read_subs(empty), [])

    def test_check_status_accepts_a_missing_ffmpeg(self):
        source = read("tests", "test_qt_real_engine.py")
        self.assertIn('self.assertIn(ffmpeg["state"], ("ok", "missing"))', source)
        self.assertIn('self.assertEqual(ffmpeg["state"], "missing")', source)
        self.assertIn("skipTest", source)

    def test_quality_note_keys_on_the_number_not_an_english_word(self):
        source = read("tests", "test_qt_real_engine.py")
        self.assertIn('"464"', source)
        self.assertNotIn('assertIn("about", cached)', source)


class TestQtFixes(unittest.TestCase):
    """الستايل والخيوط: أعطال حقيقية اتصلحت بعد ما Qt اشتغل فعلاً."""

    def test_scale_css_keeps_the_semicolon(self):
        source = read("subflow_qt", "theme.py")
        self.assertIn('return "%s: %s;" % (prop, " ".join(parts))', source)

    def test_the_padding_regex_has_a_name_boundary(self):
        source = read("subflow_qt", "theme.py")
        self.assertIn('r"(?<![\\w-])(padding|margin):', source)

    def test_a_missing_arrow_file_does_not_break_the_style(self):
        source = read("subflow_qt", "theme.py")
        self.assertIn('text.replace(\'image: url("");\', "")', source)

    def test_the_worker_never_imports_the_engine(self):
        source = read("subflow_qt", "worker.py")
        code = [line.split("#")[0].strip() for line in source.splitlines()]
        self.assertNotIn("import engine", code)
        self.assertIn("def set_renderer(", source)
        self.assertIn("except BaseException:", source)

    def test_the_window_registers_the_renderer(self):
        self.assertIn("worker.set_renderer(", read("subflow_qt", "window.py"))


class TestPackagingFixes(unittest.TestCase):
    """النسخة المركّبة كانت بتقف في أول import."""

    def test_setup_copies_the_new_modules(self):
        setup = read("setup.bat")
        for name in ("qc.py", "report.py", "tm.py"):
            self.assertIn(name, setup, "setup.bat does not copy " + name)
        self.assertIn("qc.py", read("uninstall.bat"))
        self.assertIn("qc.py", read("installer.nsi"))
        self.assertIn('"qc.py"', read("video_clean.py"))
        self.assertIn('"qc"', read("subflow_qt.spec"))
        self.assertIn('"qc"', read("subflow.spec"))

    def test_the_stray_file_rule_is_wired(self):
        source = read("check_release.py")
        self.assertIn("def rule_no_stray_files(", source)
        # القواعد بقت في run_rules، والـmain بيناديها: النداء بيتشال في أي
        # مكان منهم، فالفحص بيدوّر عليه في الاتنين.
        self.assertIn("rule_no_stray_files()", source.split("def run_rules()")[1])
        self.assertIn("run_rules()", source.split("def main()")[1])

    def test_a_github_folder_is_not_a_stray_file(self):
        """الريبو فيه .github/workflows: القاعدة ما ينفعش تعتبره أثر تشغيل."""
        import check_release
        entries = [(".github", True), (".git", True), ("tests", True), ("docs", True),
                   ("build", True), ("dist", True), ("qc.py", False)]
        self.assertEqual(check_release.stray_names(entries), [])
        self.assertIn(".github", check_release.ALLOWED_DIRS)

    def test_a_leaked_windows_path_is_still_caught(self):
        """اللي القاعدة اتعملت عشانه أصلاً: مجلد C: اللي دخل حزمة."""
        import check_release
        self.assertEqual(check_release.stray_names([("C:", True), ("tests", True)]), ["C:/"])
        self.assertEqual(check_release.stray_names([("Users", True)]), ["Users/"])
        self.assertEqual(check_release.stray_names([("AppData", True)]), ["AppData/"])
        self.assertEqual(check_release.stray_names([("x:y.txt", False)]), ["x:y.txt"])
        self.assertEqual(check_release.stray_names([("~$lock.docx", False)]), ["~$lock.docx"])


class TestTestDoubleFixes(unittest.TestCase):
    """الـFakeEngine لازم يطابق توقيع المحرك، وإلا النداء بيفشل جوه الخيط."""

    def test_the_fake_engine_accepts_the_engine_keywords(self):
        source = read("tests", "test_qt.py")
        self.assertIn("def translate_file(self, path, src, dst, engine, progress, cancel, **kwargs)",
                      source)
        for name in ("def save_key(", "def parse_glossary(", "def parse_corrections(",
                     "def tm_stats(", "def memory_path(", "def quality_pass("):
            self.assertIn(name, source, "FakeEngine is missing " + name)

    def test_the_real_engine_test_fakes_accept_keywords(self):
        source = read("tests", "test_qt_real_engine.py")
        self.assertIn("def fake_translate(srt, src, dst, name, progress, cancel, **kwargs)",
                      source)


class TestDetectedLanguageIsolation(unittest.TestCase):
    """اللغة المكتشفة عالمية: من غير تثبيت، الاختبار بيعتمد على ترتيب التشغيل."""

    def setUp(self):
        self.source = read("tests", "test_qt_real_engine.py")

    def test_setup_resets_the_detected_language(self):
        self.assertIn("LAST_DETECTED", self.source)
        self.assertIn("def setUp(self):", self.source)

    def test_both_auto_after_tests_pin_the_language(self):
        self.assertEqual(self.source.count('engine.detected_language = lambda: "ar"'), 2)
        # الشكلين مقبولين: addCleanup(setattr, ...) و setattr(...) جوه lambda
        self.assertEqual(self.source.count('"detected_language", real_detected'), 2)


class TestThemeTestItself(unittest.TestCase):
    """اختبار الستايل لازم يقبل مسار ويندوز (حرف القرص)."""

    def test_the_colon_check_ignores_urls_and_quotes(self):
        source = read("tests", "test_theme.py")
        self.assertIn("def _colons(", source)
        self.assertIn(r'url\([^)]*\)', source)
        self.assertIn(r'"[^"]*"', source)
        self.assertNotIn('declaration.split(":")', source)


class TestRtlBurn(unittest.TestCase):
    def test_the_burn_copy_is_marked(self):
        """العلامة في النسخة اللي الحرق بيقراها، مش في نص الكود.

        الاختبار ده كان بيقيس سطر في المصدر ("rows = subtitles.mark_rtl(rows)")،
        فأي تغيير في الشكل كان بيكسره من غير عيب، وأي عيب في السلوك كان بيعدّي
        ما دام السطر لسه مكتوب. دلوقتي بيتبني من الباب نفسه: نسخة الحرق بتتكتب،
        والسطر اللي محتاج علامة بيتقرا منها.
        """
        import shutil
        import tempfile

        import video_clean

        home = tempfile.mkdtemp(prefix="rtl-burn-")
        self.addCleanup(shutil.rmtree, home, True)
        source = os.path.join(home, "subs.srt")
        target = os.path.join(home, "burn.srt")
        with io.open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,500\n"
                         "\u0646\u0633\u062e\u0629 4.0.1 (2026)\n\n")
        video_clean.write_burnable_srt(source, target)
        with io.open(target, encoding="utf-8-sig") as handle:
            written = handle.read()
        self.assertIn("\u200f", written,
                      "the burn copy has no RLM on a line that ends in a number: %r" % written)


class TestTranslationMemorySurvivesFaults(unittest.TestCase):
    """الذاكرة بتتشارك بين خيط الواجهة وخيط الشغل، وعطلها ما يوقفش الترجمة.

    العطل الأصلي: اختيار Argos صراحة كان بيرمي
    ProgrammingError: SQLite objects created in a thread can only be used in
    that same thread، والترجمة كانت بتفشل كلها من غير أي سطر في السجل.
    """

    def test_the_connection_is_opened_for_every_thread(self):
        source = read("tm.py")
        self.assertIn("check_same_thread=False", source)
        self.assertIn("threading.RLock()", source)

    def test_a_failed_memory_read_is_logged_and_skipped(self):
        source = read("engine.py")
        self.assertIn("translation memory read failed", source)
        call = source.index("known = memory.get(row[2], engine")
        before = source[:call]
        # النداء لازم يكون جوه try: أقرب try قبل السطر هو اللي بيحميه
        self.assertGreater(before.rindex("try:"), before.rindex("def translate_file("))


if __name__ == "__main__":
    unittest.main(verbosity=2)
