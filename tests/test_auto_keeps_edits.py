# -*- coding: utf-8 -*-
"""الخطوات التلقائية بعد التفريغ بتحمي السطور اللي المستخدم عدّلها بإيده.

الفرق بين المسار ده ومسار صفحة الترجمة: هنا الترجمة والحرق بيحصلوا جوّه
المحرك (engine.auto_after)، فالحماية لازم تكون في المحرك نفسه وإلا إعادة
تشغيل الفيديو كله كانت بترجع ترجمة كلها من المحرك.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import editor_document as ed
import engine


def write_srt(path, lines):
    with open(path, "w", encoding="utf-8") as handle:
        for position, text in enumerate(lines):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, text))
    return path


class MergeKeptEditsTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.out = tempfile.mkdtemp()
        self.old_out = engine._vc.OUT_DIR
        engine._vc.OUT_DIR = self.out
        # اللغة المكتشفة عالم في video_clean، واختبار تفريغ قبله في نفس
        # العملية بيسيبها بلغة تانية؛ لو طلعت نفس لغة الهدف الكود بيعتبر
        # الترجمة مش محتاجة ويتخطاها، فالاختبار كان بيتوقف على ترتيب الملفات.
        self.old_detected = engine.detected_language
        engine.detected_language = lambda: ""
        self.addCleanup(setattr, engine, "detected_language", self.old_detected)
        self.source = write_srt(os.path.join(self.folder, "movie.srt"),
                                ["Hello there", "World now", "Third line"])
        self.target = write_srt(os.path.join(self.out, "movie_ar.srt"),
                                ["واحد", "اتنين بإيدي", "تلاتة"])
        document = ed.record_translation(
            [[0.0, 1.0, "واحد"], [1.0, 2.0, "اتنين"], [2.0, 3.0, "تلاتة"]],
            [[0.0, 1.0, "Hello there"], [1.0, 2.0, "World now"], [2.0, 3.0, "Third line"]],
            source_file=self.source, target_lang="ar", target_file=self.target)
        document.set_text(1, "اتنين بإيدي")
        ed.save_sidecar(document, self.target)
        self.machine = write_srt(os.path.join(self.out, "movie_ar_2.srt"),
                                 ["new one", "new two", "new three"])

    def tearDown(self):
        engine._vc.OUT_DIR = self.old_out
        shutil.rmtree(self.folder, ignore_errors=True)
        shutil.rmtree(self.out, ignore_errors=True)

    def test_the_automatic_translation_sends_the_glossary_and_the_corrections(self):
        """auto_after بيبعت القاموس والتصحيحات، زي الترجمة التفاعلية بالظبط."""
        seen = {}
        original_translate = engine.translate_file
        original_stream = engine.has_video_stream

        def fake_translate(path, src, dst, name, progress, cancel, **options):
            seen.update(options)
            return path, 1

        engine.translate_file = fake_translate
        engine.has_video_stream = lambda path: False      # ملف صوت: مفيش حرق
        self.addCleanup(setattr, engine, "translate_file", original_translate)
        self.addCleanup(setattr, engine, "has_video_stream", original_stream)
        settings = {"auto_flow": True, "auto_burn": False,
                    "language": "ar", "auto_translate_to": "en",
                    # محرك محلي: المحرك الأونلاين المقفول بقى يوقف التشغيل
                    # بدل ما يتخطى الترجمة، والاختبار ده مش عن اختيار المحرك
                    "translate_engine": "auto",
                    "glossary_text": "Ahmed=أحمد", "corrections_text": "a=b"}
        engine.auto_after(self.source, self.source, settings, lambda text: None)
        self.assertEqual(seen.get("glossary"), {"Ahmed": "أحمد"})
        self.assertEqual(seen.get("corrections"), [("a", "b")])

    def test_the_batch_run_keeps_the_edited_line(self):
        result = engine.merge_kept_edits(self.machine, self.source, "ar")
        self.assertEqual(os.path.abspath(result), os.path.abspath(self.target))
        rows = engine._subtitles.read_subs(self.target)
        self.assertEqual([row[2] for row in rows], ["new one", "اتنين بإيدي", "new three"])
        # النسخة الخام اتمسحت: مفيش ملف تاني بيدوّر المستخدم
        self.assertFalse(os.path.exists(self.machine))

    def test_untouched_lines_keep_their_text_and_timings_exactly(self):
        """السطور اللي المستخدم ما لمسهاش بتفضل زي ما هي بالظبط (نص وتوقيت)."""
        before = engine._subtitles.read_subs(self.target)
        # ترجمة المحرك جديدة مطابقة للسطرين اللي ما اتعدلوش، والمعدّل مختلف
        write_srt(self.machine, ["واحد", "new two", "تلاتة"])
        result = engine.merge_kept_edits(self.machine, self.source, "ar")
        after = engine._subtitles.read_subs(self.target)
        self.assertEqual(os.path.abspath(result), os.path.abspath(self.target))
        self.assertEqual(after[0], before[0])          # نص وتوقيت زي ما هما
        self.assertEqual(after[2], before[2])
        self.assertEqual(after[1][2], "اتنين بإيدي")   # التعديل زي ما هو
        self.assertEqual(after[1][:2], before[1][:2])  # وتوقيته ما اتغيّرش
        self.assertEqual(len(after), len(before))      # مفيش سطر اتقسم أو اتلم

    def test_a_different_line_count_keeps_both_files(self):
        write_srt(self.machine, ["one", "two", "three", "four"])
        result = engine.merge_kept_edits(self.machine, self.source, "ar")
        self.assertEqual(os.path.abspath(result), os.path.abspath(self.machine))
        rows = engine._subtitles.read_subs(self.target)
        self.assertEqual(rows[1][2], "اتنين بإيدي")

    def test_no_edited_file_means_the_plain_machine_output(self):
        os.remove(self.target)
        os.remove(ed.sidecar_path(self.target))
        result = engine.merge_kept_edits(self.machine, self.source, "ar")
        self.assertEqual(os.path.abspath(result), os.path.abspath(self.machine))

    def test_a_file_without_edits_is_not_touched(self):
        document = ed.attach(self.target, engine._subtitles.read_subs(self.target))
        document.release([1])
        ed.save_sidecar(document, self.target)
        result = engine.merge_kept_edits(self.machine, self.source, "ar")
        self.assertEqual(os.path.abspath(result), os.path.abspath(self.machine))

    def test_a_broken_file_does_not_stop_the_run(self):
        with open(ed.sidecar_path(self.target), "w", encoding="utf-8") as handle:
            handle.write("{broken")
        result = engine.merge_kept_edits(self.machine, self.source, "ar")
        self.assertEqual(os.path.abspath(result), os.path.abspath(self.machine))


class NoCycleTest(unittest.TestCase):
    def test_the_document_module_imports_nothing_from_the_app(self):
        """القرار كله في موديول مستقل: مكتبة قياسية بس، فمفيش استيراد دائري."""
        import re
        path = os.path.join(ROOT, "editor_document.py")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        imported = set(re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][\w.]*)",
                                  source, re.MULTILINE))
        # atomic_write is allowed because it imports the standard library only:
        # the rule the test enforces is "no import that reaches the app", and a
        # helper made of os, shutil, tempfile and contextlib does not.
        self.assertEqual(imported - {"hashlib", "json", "os", "atomic_write"}, set())


class AutoAfterTest(unittest.TestCase):
    """auto_after نفسه: الترجمة التلقائية بترجّع الملف المعدّل بعد الدمج."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.out = tempfile.mkdtemp()
        self.old_out = engine._vc.OUT_DIR
        engine._vc.OUT_DIR = self.out
        self.source = write_srt(os.path.join(self.folder, "movie.srt"),
                                ["Hello there", "World now", "Third line"])
        self.target = write_srt(os.path.join(self.out, "movie_ar.srt"),
                                ["واحد", "اتنين بإيدي", "تلاتة"])
        document = ed.record_translation(
            [[0.0, 1.0, "واحد"], [1.0, 2.0, "اتنين"], [2.0, 3.0, "تلاتة"]],
            [[0.0, 1.0, "Hello there"], [1.0, 2.0, "World now"], [2.0, 3.0, "Third line"]],
            source_file=self.source, target_lang="ar", target_file=self.target)
        document.set_text(1, "اتنين بإيدي")
        ed.save_sidecar(document, self.target)
        self.real = engine.translate_file
        # اللغة المكتشفة بتفضل من اختبار تاني في نفس العملية (ويندوز)، ولو طلعت
        # نفس لغة الهدف الكود بيعتبر الترجمة مش محتاجة ويتخطاها، فالاختبار
        # بيثبّتها هنا زي ما اتعمل في test_qt_real_engine.
        self.real_detected = engine.detected_language
        engine.detected_language = lambda: "en"
        # من غير الرجوع ده كان الـlambda بيفضل شغال لكل ملف بعده في نفس العملية.
        self.addCleanup(setattr, engine, "detected_language", self.real_detected)
        self.machine = os.path.join(self.out, "movie_ar_2.srt")

        def fake_translate(path, src, dst, name, progress, cancel, **kwargs):
            # زي المحرك الحقيقي: المسار، عدد السطور، عدد المحجوب
            write_srt(self.machine, ["new one", "new two", "new three"])
            return self.machine, 3, 0

        engine.translate_file = fake_translate

    def tearDown(self):
        engine.translate_file = self.real
        engine.detected_language = self.real_detected
        engine._vc.OUT_DIR = self.old_out
        shutil.rmtree(self.folder, ignore_errors=True)
        shutil.rmtree(self.out, ignore_errors=True)

    def test_the_automatic_translation_returns_the_merged_file(self):
        settings = {"auto_flow": True, "auto_translate_to": "ar",
                    # محرك محلي: نفس السبب، الاختبار ده عن دمج التعديلات
                    "translate_engine": "auto", "auto_burn": False,
                    "language": "en"}
        result = engine.auto_after(os.path.join(self.folder, "movie.mp4"), self.source,
                                   settings, lambda text: None)
        self.assertEqual(os.path.abspath(result["translated"]),
                         os.path.abspath(self.target))
        self.assertEqual(os.path.abspath(result["srt"]), os.path.abspath(self.target))
        rows = engine._subtitles.read_subs(self.target)
        self.assertEqual([row[2] for row in rows], ["new one", "اتنين بإيدي", "new three"])

    def test_the_target_that_matches_the_transcript_is_recorded_not_silent(self):
        """اللغة المطلوبة = لغة الملف: مفيش ترجمة، والسبب مكتوب في notes والسجل.

        الفرع ده كان ساكت خالص: لا ملاحظة ولا سطر في السجل، والصف يطلع «–» من
        غير كلمة، والملف «تم» مع إن حد قال له يترجم.
        """
        import filestate
        lines = []
        real_log = engine._vc.log
        engine._vc.log = lambda message: lines.append(str(message))
        self.addCleanup(setattr, engine._vc, "log", real_log)
        calls = []
        engine.translate_file = lambda *args, **kwargs: calls.append(args) or (args[0], 0, 0)
        settings = {"auto_flow": True, "auto_translate_to": "en",
                    "translate_engine": "argos", "auto_burn": False, "language": "auto"}
        result = engine.auto_after(os.path.join(self.folder, "movie.mp4"), self.source,
                                   settings, lambda text: None)
        self.assertEqual(calls, [])                          # مفيش ترجمة اتعملت
        self.assertEqual(result["translated"], "")
        self.assertEqual(result["state"], filestate.DONE)     # المخرج فعلًا بالإنجليزي
        self.assertTrue(any("already en" in line for line in lines), lines)
        self.assertIn("already", result["notes"])             # السبب مكتوب مع الملف
        self.assertIn(filestate.NOTE_ALREADY, result["notes"])
        self.assertEqual(result["already_in"], "en")

    def test_an_unknown_source_is_not_reported_as_already_in_the_target(self):
        """مفيش لغة معروفة: الكود ما بيقولش «أصلًا بالعربي».

        `detected_language` بيرجع فاضي والإعداد "auto"، فالكود كان بيرجع للـ"ar"
        الافتراضية ولو الهدف عربي كان بيدّعي إن الملف أصلًا عربي ويقفل الترجمة
        من غير ما حد يعرف لغة الملف. الصمت القديم كان غلط، والادعاء أسوأ.
        """
        import filestate
        engine.detected_language = lambda: ""
        self.addCleanup(setattr, engine, "detected_language", engine.detected_language)
        lines = []
        real_log = engine._vc.log
        engine._vc.log = lambda message: lines.append(str(message))
        self.addCleanup(setattr, engine._vc, "log", real_log)
        calls = []
        engine.translate_file = lambda *args, **kwargs: calls.append(args) or (args[0], 0, 0)
        self.addCleanup(setattr, engine, "translate_file", self.real)
        settings = {"auto_flow": True, "auto_translate_to": "ar",
                    "translate_engine": "argos", "auto_burn": False, "language": "auto"}
        result = engine.auto_after(os.path.join(self.folder, "movie.mp4"), self.source,
                                   settings, lambda text: None)
        self.assertNotIn(filestate.NOTE_ALREADY, result["notes"])   # مفيش ادعاء
        self.assertEqual(result["already_in"], "")
        self.assertIn(filestate.NOTE_TRANSLATE, result["notes"])    # السبب اتقال
        self.assertTrue(any("not detected" in line for line in lines), lines)
        self.assertFalse(any("already" in line for line in lines), lines)
        self.assertEqual(calls, [])

    def test_an_unknown_source_is_not_translated_as_arabic(self):
        """الاكتشاف رجع فاضي مع محرك مش argos: مفيش تخمين إن الملف عربي.

        الاحتياطي `established or "ar"` كان بيخلّي أي محرك يترجم الملف من
        العربي، والملاحظة «اللغة مااتعرفتش» كانت بتتكتب في مسار argos بس.
        """
        import filestate
        self.addCleanup(setattr, engine, "detected_language", engine.detected_language)
        engine.detected_language = lambda: ""
        lines = []
        real_log = engine._vc.log
        self.addCleanup(setattr, engine._vc, "log", real_log)
        engine._vc.log = lambda message: lines.append(str(message))
        calls = []
        self.addCleanup(setattr, engine, "translate_file", self.real)
        engine.translate_file = lambda *args, **kwargs: calls.append(args) or (args[0], 0, 0)
        settings = {"auto_flow": True, "auto_translate_to": "en",
                    "translate_engine": "google", "auto_burn": False, "language": "auto"}
        result = engine.auto_after(os.path.join(self.folder, "movie.mp4"), self.source,
                                   settings, lambda text: None)
        # مفيش ترجمة من لغة متخمّنة، والملف اللي بيتسلّم هو التفريغ نفسه
        self.assertEqual(calls, [], "the file was translated from a guessed language")
        self.assertEqual(result["translated"], "")
        self.assertEqual(os.path.abspath(result["srt"]), os.path.abspath(self.source))
        self.assertEqual(result["already_in"], "")
        self.assertNotIn(filestate.NOTE_ALREADY, result["notes"])
        self.assertIn(filestate.NOTE_TRANSLATE, result["notes"])
        self.assertEqual(result["state"], filestate.DONE_WITHOUT_TRANSLATION)
        self.assertTrue(any("not detected" in line for line in lines), lines)
        # والسبب المنشور للمستخدم بيقول اللي حصل بدل التخمين
        messages = [error.get("message") for error in result["errors"]]
        self.assertTrue(any("stay as transcribed" in (message or "")
                            for message in messages), messages)


if __name__ == "__main__":
    unittest.main()
