# -*- coding: utf-8 -*-
"""سطر واحد ياباني سليم ما يترميش: الطول بيتقاس حروف، والنسبة على سطر مش حكم.

العيب اللي اتقاس على main: مدخل إنجليزي أو فرنسي أو ألماني أو تركي من كيوه واحد،
مترجم للياباني، بيرجع جملة يابانية كاملة ومقروءة. مع محرك Hy-MT3 صريح الملف
بيتكتب، ومع Auto مفيش ملف خالص. السبب بوابة النسخ/الحذف:

1. `too_short` بتقيس الكلمات بتقسيم على المسافات. الياباني مش بيفصل كلمات، فجملة
   كاملة بتطلع «كلمة واحدة»، والنسبة للحروف كمان واطية لأن الياباني أكثف. فالسطر
   السليم بيتعلّم محجوب.
2. `assess_project` بتشوف سطر محجوب واحد في ملف من كيوه واحد = نسبة حذف 100%،
   فترفض المحرك كله، والملف ما بيتكتبش.

الاتنين افتراض لاتيني بيحكم على ترجمة سليمة. الاختبار هنا بيثبت الحالتين: البوابة
ما بتحجبش جملة يابانية كاملة، والملف بيتكتب، ومحرك واحد ما بيترفضش عشان سطر واحد.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402
import translation_qa  # noqa: E402
import translate  # noqa: E402

# جملة كاملة ومقروءة لكل مصدر، مع النسب اللي كانت بتوقّع البوابة القديمة:
# الحروف تحت 0.45 والكلمات تحت 0.5 في الأربعة، فالحكم القديم كان «محذوف».
ONE_CUE = [
    ("en", "Thank you very much for your help.", "手伝ってくれてありがとう。"),
    ("fr", "Je vous remercie pour votre aide.", "ご協力ありがとうございます。"),
    ("de", "Vielen Dank, das war sehr freundlich von Ihnen.", "ご親切にありがとうございました。"),
    ("tr", "Yardımınız için çok teşekkür ederim.", "ご協力ありがとうございます。"),
]


class ScriptAwareLengthTests(unittest.TestCase):
    def test_a_complete_japanese_sentence_is_not_too_short(self):
        for code, source, japanese in ONE_CUE:
            with self.subTest(language=code):
                # الحساب اللي كان بيحجب: ده اللي بيخلي الحالة حقيقية مش نظرية
                char_ratio = len(japanese) / float(len(source))
                word_ratio = len(japanese.split()) / float(len(source.split()))
                self.assertLess(char_ratio, 0.45, "the old gate would not have fired")
                self.assertLess(word_ratio, 0.50, "the old gate would not have fired")
                issues = translation_qa.check_line(source, japanese, src=code, dst="ja")
                codes = [item["code"] for item in issues]
                self.assertNotIn("too_short", codes)
                self.assertNotIn("untranslated_copy", codes)

    def test_a_truly_truncated_japanese_line_is_still_flagged(self):
        # الفحص ما بقاش أعمى: نص ياباني أقصر بكتير من الأصل لسه بيتحجب
        source = "Thank you very much for your help and for the time you spent."
        issues = translation_qa.check_line(source, "はい。", src="en", dst="ja")
        self.assertIn("too_short", [item["code"] for item in issues])

    def test_one_blocked_cue_in_a_one_cue_file_is_not_a_project_failure(self):
        report = translation_qa.check_rows(
            [[0.0, 2.0, "Thank you very much for your help."]],
            [[0.0, 2.0, ""]], src="en", dst="ja")
        self.assertEqual(translation_qa.viewer_blocked_lines(report), [0])
        verdict = translation_qa.assess_project(report)
        self.assertFalse(verdict["reject_engine"], verdict["reasons"])
        self.assertEqual(verdict["reasons"], [])

    def test_a_pattern_of_blocked_lines_still_rejects_the_engine(self):
        # 20 سطر، كلهم رجعوا كلمة واحدة: ده نمط، مش سطر عابر
        rows = [[float(i), float(i) + 1.0, "this is line number %d" % i]
                for i in range(20)]
        result = [[row[0], row[1], "ن"] for row in rows]
        report = translation_qa.check_rows(rows, result, src="en", dst="ar")
        verdict = translation_qa.assess_project(report)
        self.assertTrue(verdict["reject_engine"])
        self.assertTrue(any("deletion_rate" in reason for reason in verdict["reasons"]))

    def test_the_auto_path_accepts_a_single_japanese_line(self):
        for code, source, japanese in ONE_CUE:
            with self.subTest(language=code):
                ok, reason = translate.validate_output(
                    [[0.0, 2.0, source]], [japanese], code, "ja")
                self.assertTrue(ok, reason)

    def test_the_file_is_written_for_every_source_language(self):
        folder = tempfile.mkdtemp()
        old_out = engine._vc.OUT_DIR
        old_memory = engine.memory_path
        engine._vc.OUT_DIR = folder
        engine.memory_path = lambda: os.path.join(folder, "tm.sqlite")
        engine._TM_HANDLE.clear()
        real_rows = engine._translate.translate_rows
        try:
            for code, source, japanese in ONE_CUE:
                path = os.path.join(folder, "%s.srt" % code)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write("1\n00:00:00,000 --> 00:00:02,000\n%s\n" % source)
                engine._translate.translate_rows = (
                    lambda models, src, dst, batch, engine=None, progress=None,
                    cancel=None, log=None, _text=japanese: [
                        [row[0], row[1], _text] for row in batch])
                # المحرك بيرجّع (المسار، العدد) في النسخ اللي قبل إصلاح السطر
                # المحجوب، و(المسار، العدد، المحجوب) بعده: الاختبار بيقرا الاتنين
                result = engine.translate_file(
                    path, code, "ja", "hy-mt3", lambda *a: None, lambda: False)
                target, count = result[:2]
                blocked = result[2] if len(result) > 2 else 0
                self.assertTrue(os.path.exists(target), code)
                self.assertEqual(count, 1)
                self.assertEqual(blocked, 0, code)
                written = engine._subtitles.read_subs(target)
                self.assertEqual(written[0][2], japanese, code)
        finally:
            engine._translate.translate_rows = real_rows
            engine._vc.OUT_DIR = old_out
            engine.memory_path = old_memory
            engine._TM_HANDLE.clear()
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
