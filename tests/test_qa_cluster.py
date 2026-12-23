# -*- coding: utf-8 -*-
"""انحدار لبندات QA على النسخة المثبتة 4.0.0 (من غير واجهة).

اللي بيتغطى هنا:
١) المحركات: «تلقائي» بيظهر مرة واحدة، والأونلاين مقفول غير بتفعيل صريح،
   والمحرك الأونلاين بيرفض يشتغل (مش بيبعت حاجة) وهو مقفول.
٢) «رتّب السطور»: بيعلن اللي هيتغير (لمّ/توقيتات) قبل التطبيق، ومش بيغيّر
   حاجة من غير إعلان.
٣) التصدير: TXT وSSA بيتكتبوا بالشكل الصح، والعربي في TXT بياخد علامة RTL.
"""
import io
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import exports  # noqa: E402
import i18n  # noqa: E402
import langs  # noqa: E402
import translate  # noqa: E402

def load_engine():
    """المحرك بيستورد واجهة Tk، ومش موجودة في كل بيئة. بنحمّله وقت الحاجة بس."""
    try:
        import engine as module
    except BaseException:      # tkinter ناقص = SystemExit من video_clean
        return None
    return module


class EngineChoicesTest(unittest.TestCase):
    """صفحة الترجمة: «تلقائي» مرة واحدة، والأونلاين مش بيظهر لوحده."""

    def setUp(self):
        self._saved = translate.online_allowed()
        translate.set_online_allowed(False)

    def tearDown(self):
        translate.set_online_allowed(self._saved)

    def codes(self, settings=None):
        return [code for _label, code in translate.engine_choices(settings or {})]

    def test_auto_appears_exactly_once(self):
        codes = self.codes()
        self.assertEqual(codes.count("auto"), 1, codes)
        labels = [label for label, _code in translate.engine_choices({})]
        self.assertEqual(len(labels), len(set(labels)), "two engines share a label")

    def test_default_choices_list_every_engine_and_run_none_online(self):
        # القايمة فيها المحلي والأونلاين مع بعض؛ اللي بيتغيّر مع التفعيل هو
        # التشغيل (engine_blocker) مش الاختيار.
        codes = self.codes()
        for name in translate.ONLINE_ENGINES:
            self.assertIn(name, codes)
            self.assertEqual(translate.engine_blocker(name, {}), "online_off")
        self.assertIn("argos", codes)
        for name in translate.ONLINE_ENGINES:
            self.assertIn(name, codes, "engine %r is hidden from the list" % name)
            self.assertTrue(translate.engine_note(name, {}),
                            "engine %r is listed with no reason beside it" % name)
        self.assertEqual(translate.engine_note("argos", {}), "")   # المحلي مالوش سبب

    def test_the_switch_does_not_change_the_list(self):
        codes = self.codes({"online_engines": True})
        for name in translate.ONLINE_ENGINES:
            self.assertIn(name, codes)
        self.assertEqual(codes.count("auto"), 1)

    def test_a_key_alone_does_not_turn_an_engine_on(self):
        # المفتاح بيفكّ حاجة واحدة بس: إن المحرك يبقى جاهز بعد التفعيل. المحرك
        # فاضل في القايمة قبل المفتاح وبعده، ومش بيشتغل من غير التفعيل.
        self.assertIn("deepl", self.codes({"deepl_key": "secret"}))
        self.assertEqual(translate.engine_blocker("deepl", {"deepl_key": "secret"}), "online_off")
        both = {"online_engines": True, "deepl_key": "secret",
                "google_cloud_key": "secret"}
        self.assertIn("deepl", self.codes(both))
        self.assertIn("google_cloud", self.codes(both))
        self.assertEqual(translate.engine_note("deepl", both), "keyed")
        self.assertEqual(translate.engine_blocker("deepl", both), "")
        self.assertEqual(translate.engine_blocker("google_cloud", both), "")

    def test_the_offline_list_never_contains_an_online_engine(self):
        self.assertEqual(set(translate.ENGINES) & set(translate.ONLINE_ENGINES), set())


class OnlineEngineRefusedTest(unittest.TestCase):
    """قاعدة المنتج: مفيش تحويل صامت لأونلاين. المحرك المقفول بيفشل بصوت عالي."""

    ROWS = [[0.0, 1.0, "hello"], [1.0, 2.0, "world"]]

    def setUp(self):
        self._saved = translate.online_allowed()
        translate.set_online_allowed(False)
        i18n.load()
        self._language = i18n.language()
        i18n.set_language("en")          # الرسالة تتقري بالإنجليزي في الاختبار

    def tearDown(self):
        translate.set_online_allowed(self._saved)
        if self._language:
            i18n.set_language(self._language)

    def test_every_online_engine_is_refused_while_off(self):
        for name in list(translate.ONLINE_ENGINES) + list(translate.CLOUD_ENGINES):
            with self.assertRaises(translate.EngineError) as caught:
                translate.translate_rows(tempfile.mkdtemp(), "en", "ar", self.ROWS,
                                         engine=name)
            message = str(caught.exception)
            self.assertIn("Settings", message)
            self.assertIn("nothing was sent", message)

    def test_the_auto_chain_stays_offline_even_when_an_online_engine_is_ready(self):
        """لو كل المحلي فشل، السلسلة بتفشل — مش بتكمّل على MyMemory."""
        real_rows = translate.translate_rows
        calls = []

        def fake_rows(models_dir, src, dst, rows, engine="auto", **kwargs):
            calls.append(engine)
            if engine in ("hy-mt3", "argos"):
                raise RuntimeError("no local model")
            return [[row[0], row[1], engine + ":" + row[2]] for row in rows]

        translate.translate_rows = fake_rows
        try:
            with self.assertRaises(translate.EngineError):
                translate.translate_rows_with_fallback(
                    tempfile.mkdtemp(), "en", "ar", self.ROWS, engine="auto")
        finally:
            translate.translate_rows = real_rows
        for name in translate.ONLINE_ENGINES:
            self.assertNotIn(name, calls)


class TidyPlanTest(unittest.TestCase):
    """«رتّب السطور» بيعلن اللي هيتغيّر قبل ما يتغيّر."""

    def test_a_merge_is_declared_before_it_happens(self):
        rows = [[0.0, 0.3, "a"], [0.35, 0.6, "b"], [0.65, 0.9, "c"]]
        plan = langs.tidy_plan(rows)
        self.assertTrue(plan["changed"])
        self.assertEqual(plan["before"], 3)
        self.assertEqual(plan["after"], len(plan["rows"]))
        self.assertEqual(plan["merged"], plan["before"] - plan["after"])
        self.assertGreaterEqual(plan["retimed"], 1)

    def test_rows_that_are_already_tidy_change_nothing(self):
        rows = [[0.0, 3.0, "line one that is fine"], [4.0, 7.0, "line two that is fine"]]
        plan = langs.tidy_plan(rows)
        self.assertFalse(plan["changed"])
        self.assertEqual(plan["rows"], [[0.0, 3.0, "line one that is fine"],
                                        [4.0, 7.0, "line two that is fine"]])

    def test_a_pure_reorder_is_reported_as_a_reorder_only(self):
        rows = [[4.0, 7.0, "second line here"], [0.0, 3.0, "first line here"]]
        plan = langs.tidy_plan(rows)
        self.assertTrue(plan["changed"])
        self.assertTrue(plan["sorted"])
        self.assertEqual(plan["retimed"], 0)
        self.assertEqual(plan["merged"], 0)
        self.assertEqual(plan["split"], 0)


class ExportTxtTest(unittest.TestCase):
    def test_one_line_per_cue_and_no_timings(self):
        rows = [[0.0, 2.0, "first line"], [2.0, 4.0, "  second\nline  "],
                [4.0, 5.0, "   "]]
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "out.txt")
        exports.write_txt(path, rows)
        with io.open(path, encoding="utf-8", newline="") as handle:
            text = handle.read()
        self.assertEqual(text, "first line\r\nsecond line\r\n")

    def test_arabic_line_that_ends_in_a_number_takes_an_rtl_mark(self):
        lines = exports.txt_lines([[0.0, 2.0, "الإصدار 4.0.1 (2026)"],
                                   [2.0, 3.0, "سطر عادي"],
                                   [3.0, 4.0, "plain english"]])
        self.assertTrue(lines[0].endswith("\u200f"))
        self.assertEqual(lines[1], "سطر عادي")
        self.assertEqual(lines[2], "plain english")


class ExportSsaTest(unittest.TestCase):
    def test_ssa_header_style_and_dialogue(self):
        rows = [[0.0, 2.0, "سطر عربي"], [2.5, 4.0, "line two"]]
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "out.ssa")
        exports.write_ssa(path, rows, font="Tahoma", size=24, color="#FFE066",
                          outline=2, position="Top")
        with io.open(path, encoding="utf-8-sig", newline="") as handle:
            text = handle.read()
        self.assertIn("ScriptType: v4.00\r\n", text)
        self.assertIn("[V4 Styles]", text)
        self.assertIn("TertiaryColour", text)
        self.assertIn("Style: Default,Tahoma,24,&H0066E0FF", text)
        # المحاذاة في v4: 6 = فوق (مش 8 زي ASS)
        self.assertIn(",0,0,1,2,0,6,30,30,30,0,1", text)
        self.assertIn("Dialogue: Marked=0,0:00:00.00,0:00:02.00,Default,,0,0,0,,سطر عربي", text)
        self.assertIn("Dialogue: Marked=0,0:00:02.50,0:00:04.00,Default,,0,0,0,,line two", text)


class EngineExportKindsTest(unittest.TestCase):
    """المحرك بيصدّر الصيغتين الجديدتين فعلًا، مش بس بيعرض زراير."""

    def test_txt_and_ssa_are_exported_from_a_real_srt(self):
        engine = load_engine()
        if engine is None:
            self.skipTest("the engine needs Tk, not installed here")
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "clip.srt")
        with io.open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:01,000 --> 00:00:02,500\nمرحبا بالعالم\n")
        saved = engine._vc.OUT_DIR
        engine._vc.OUT_DIR = os.path.join(folder, "out")
        try:
            self.assertIn("txt", engine.EXPORT_KINDS)
            self.assertIn("ssa", engine.EXPORT_KINDS)
            txt_path, count = engine.export_subs(srt, "txt")
            ssa_path, _ = engine.export_subs(srt, "ssa")
        finally:
            engine._vc.OUT_DIR = saved
        self.assertEqual(count, 1)
        self.assertTrue(txt_path.endswith(".txt") and os.path.isfile(txt_path))
        self.assertTrue(ssa_path.endswith(".ssa") and os.path.isfile(ssa_path))
        with io.open(ssa_path, encoding="utf-8-sig") as handle:
            self.assertIn("ScriptType: v4.00", handle.read())


class SsaOutlineTest(unittest.TestCase):
    """سمك الحدود 0 («بدون حدود») لازم يوصل للستايل في SSA زي ما الحرق بيعمله."""

    def ssa_outline(self, text):
        """خانة Outline من سطر Style في SSA (ترتيب [V4 Styles])."""
        line = next(row for row in text.splitlines() if row.startswith("Style:"))
        return line.split(",")[10]

    def test_a_zero_outline_survives_to_the_ssa_style(self):
        engine = load_engine()
        if engine is None:
            self.skipTest("the engine needs Tk, not installed here")
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "clip.srt")
        with io.open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:01,000 --> 00:00:02,500\nمرحبا بالعالم\n")
        saved_out = engine._vc.OUT_DIR
        real_settings = engine._vc.load_settings
        engine._vc.OUT_DIR = os.path.join(folder, "out")
        try:
            engine._vc.load_settings = lambda: {"outline": 0, "font_size": 24,
                                               "font_color": "White", "position": "Bottom"}
            zero_path, _ = engine.export_subs(srt, "ssa")
            with io.open(zero_path, encoding="utf-8-sig") as handle:
                zero = handle.read()
            # الغياب لسه معناه الافتراضي، مش صفر
            engine._vc.load_settings = lambda: {"font_size": 24}
            default_path, _ = engine.export_subs(srt, "ssa")
            with io.open(default_path, encoding="utf-8-sig") as handle:
                default = handle.read()
        finally:
            engine._vc.OUT_DIR = saved_out
            engine._vc.load_settings = real_settings
        self.assertEqual(self.ssa_outline(zero), "0",
                         "the export style has an outline the burn does not use")
        self.assertEqual(self.ssa_outline(default), "2")


class AssOutlineTest(unittest.TestCase):
    """سمك الحدود 0 لازم يوصل لملف ass كمان، مش لـssa بس.

    الخانة بتتقري من سطر Format نفسه: ترتيب خانات ass مش هو ترتيب ssa، ورقم
    ثابت كان هيعدّي على خانة غلط من غير ما حد ياخد باله.
    """

    def ass_style(self, text):
        """ستايل الملف كقاموس باسم الخانة، من سطر Format بتاع [V4+ Styles]."""
        format_line = next(row for row in text.splitlines()
                           if row.startswith("Format:") and "Outline" in row)
        names = [name.strip() for name in format_line.split(":", 1)[1].split(",")]
        style_line = next(row for row in text.splitlines()
                          if row.startswith("Style: Default,"))
        values = [value.strip() for value in style_line.split(":", 1)[1].split(",")]
        return dict(zip(names, values))

    def export_with(self, engine, srt, settings):
        saved = engine._vc.load_settings
        engine._vc.load_settings = lambda: settings
        try:
            path, _count = engine.export_subs(srt, "ass")
        finally:
            engine._vc.load_settings = saved
        with io.open(path, encoding="utf-8-sig") as handle:
            return self.ass_style(handle.read())

    def test_a_zero_outline_survives_to_the_ass_style(self):
        engine = load_engine()
        if engine is None:
            self.skipTest("the engine needs Tk, not installed here")
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "clip.srt")
        with io.open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:01,000 --> 00:00:02,500\nمرحبا بالعالم\n")
        saved_out = engine._vc.OUT_DIR
        engine._vc.OUT_DIR = os.path.join(folder, "out")
        try:
            zero = self.export_with(engine, srt, {"outline": 0, "font_size": 24,
                                                 "font_color": "White", "position": "Bottom"})
            # والغياب لسه معناه الافتراضي، مش صفر
            default = self.export_with(engine, srt, {"font_size": 24})
        finally:
            engine._vc.OUT_DIR = saved_out
        self.assertEqual(zero["Outline"], "0",
                         "the exported ass has an outline the burn does not use")
        self.assertEqual(default["Outline"], "2")


if __name__ == "__main__":
    unittest.main()
