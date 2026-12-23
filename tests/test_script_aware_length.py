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
import re
import shutil
import sys
import tempfile
import unittest
from threading import Event
from unittest.mock import Mock, patch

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
        self.assertIn(("compact_omission_review", "warning"),
                      [(item["code"], item["severity"]) for item in issues])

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
                self.assertTrue(os.path.exists(target), code)
                self.assertEqual(count, 1)
                written = engine._subtitles.read_subs(target)
                self.assertEqual(written[0][2], japanese, code)
        finally:
            engine._translate.translate_rows = real_rows
            engine._vc.OUT_DIR = old_out
            engine.memory_path = old_memory
            engine._TM_HANDLE.clear()
            shutil.rmtree(folder, ignore_errors=True)

    def run_file(self, rows, target_texts, dst="ja", refusal=None, source="en", selection="auto", cached=None):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "source.srt")
            output = os.path.join(folder, "output")
            engine._subtitles.write_srt(path, rows)
            calls = []
            cached = cached or {}
            pending = [text for row, text in zip(rows, target_texts) if row[2] not in cached]

            def model_boundary(_models, src, target, batch, engine=None, **_kwargs):
                self.assertEqual((src, target), (source, dst))
                calls.append(len(batch))
                self.assertEqual(len(batch), len(pending))
                return [[row[0], row[1], text] for row, text in zip(batch, pending)]

            descriptor = translate.engine_resilience.EngineDescriptor("hy-mt3")
            memory = Mock()
            # الذاكرة بقت بتتسأل بالزوج كمان، فالمزدوج لازم يقبل الكلمات المفتاحية
            memory.get.side_effect = lambda text, *_args, **_kwargs: cached.get(text)
            memory.put.return_value = True
            with patch.object(engine._vc, "OUT_DIR", output), \
                    patch.object(engine, "tm_memory", return_value=memory), \
                    patch.object(translate, "_RESILIENCE", None), \
                    patch.object(translate, "_engine_descriptors", return_value=[descriptor]), \
                    patch.object(translate, "translate_rows", side_effect=model_boundary):
                if refusal:
                    with self.assertRaisesRegex(translate.EngineError, refusal):
                        engine.translate_file(path, source, dst, selection, lambda *_: None, Event())
                    self.assertFalse(os.path.exists(output) and os.listdir(output),
                                     "the refused translation must not write a success file")
                    memory.put.assert_not_called()
                else:
                    target = engine.translate_file(path, source, dst, selection, lambda *_: None, Event())[0]
                    self.assertTrue(os.path.isfile(target))
                    self.assertEqual([row[2] for row in engine._subtitles.read_subs(target)], target_texts)
            self.assertEqual(calls, [len(pending)])

    def test_two_deleted_cues_refuse_the_real_srt_without_a_success_file(self):
        rows = [[0, 4, "Please bring the signed papers to the station before noon."],
                [5, 9, "We need to collect the remaining boxes there before the doors close."]]
        self.run_file(rows, ["はい。", "はい。"], refusal="deletion_rate 100.0%")

    def test_explicit_hy_mt3_also_refuses_two_deleted_cues_without_a_success_file(self):
        rows = [[0, 4, "Please bring the signed papers to the station before noon."],
                [5, 9, "We need to collect the remaining boxes there before the doors close."]]
        self.run_file(rows, ["はい。", "はい。"], selection="hy-mt3", refusal="deletion_rate 100.0%")

    def test_explicit_full_result_with_a_cache_hit_is_validated_before_new_tm_writes(self):
        rows = [[0, 4, "Please bring the signed papers to the station before noon."],
                [5, 9, "We need to collect the remaining boxes there before the doors close."]]
        self.run_file(rows, ["はい。", "はい。"], selection="hy-mt3", refusal="deletion_rate 100.0%",
                      cached={rows[0][2]: "はい。"})

    def test_distinct_short_dialogue_still_writes_both_cues_in_auto_and_explicit(self):
        rows = [[0, 4, "Would you please keep your voice down?"],
                [5, 9, "We really should get going now."]]
        short_lines = ["静かに。", "行こう。"]
        for row, target in zip(rows, short_lines):
            self.assertLess(len(target) / len(row[2]), translation_qa.SPACELESS_CHAR_LIMIT)
        for selection in ("auto", "hy-mt3"):
            with self.subTest(engine=selection):
                self.run_file(rows, short_lines, selection=selection)

    def test_repeated_short_acknowledgments_are_not_a_collapse(self):
        rows = [[0, 4, "Yes, of course I agree completely with what you just said."],
                [5, 9, "Yeah, that is absolutely what I was thinking too."]]
        for selection in ("auto", "hy-mt3"):
            with self.subTest(engine=selection):
                self.run_file(rows, ["はい。", "はい。"], selection=selection)

    def test_cleaning_three_cues_down_to_two_does_not_restore_the_exemption(self):
        sound = "[The sound of distant voices coming from the other side of the hallway]"
        rows = [[0, 4, sound], [5, 9, sound],
                [10, 14, "We need to collect the remaining boxes there before the doors close."]]
        self.run_file(rows, ["はい。", "はい。"], refusal="deletion_rate 100.0%")

    def test_single_valid_compact_japanese_cue_still_writes_the_file(self):
        self.run_file([[0, 4, "The very end of the program has already been postponed."]],
                           ["終了は延期されました。"])

    def test_japanese_output_for_english_is_refused_in_real_auto(self):
        self.run_file([[0, 4, "Le courrier arrive demain matin."]],
                           ["郵便は明日の朝届きます。"], dst="en", source="fr", refusal="wrong_script")

    def test_unverifiable_han_only_output_needs_review_not_a_language_guess(self):
        rows = [[0, 4, "The letters are waiting at the station."],
                [5, 9, "We will collect them tomorrow."]]
        needs_review = translate.t("Han-only output under a Japanese target needs review: Japanese and Chinese share Han")
        self.run_file(rows, ["信件在车站等候。", "明天领取。"], refusal=re.escape(needs_review))
        correct, _error = translate.validate_output(rows, ["郵便局", "明日受け取ります。"], "en", "ja")
        self.assertTrue(correct, "legitimate Han-only cue alongside Kana is not a wrong-language verdict")

    def test_length_warning_does_not_claim_a_correct_script_proves_completeness(self):
        source = ("We cannot open the doors today. Tomorrow morning, please bring a signed letter "
                  "from the manager to the west entrance before eight.")
        partial = "本日は開けられません。"
        codes = {item["code"]: item["severity"] for item in
                 translation_qa.check_line(source, partial, src="en", dst="ja")}
        self.assertNotIn("too_short", codes)
        self.assertEqual(codes.get("length_ratio"), "warning")


    def test_long_source_legitimately_compressed_in_japanese_is_not_hard_blocked(self):
        source = ("To be absolutely clear, as I mentioned a moment ago, we have called off "
                  "tomorrow's meeting and it will not take place.")
        target = "明日の会議は中止です。"
        self.assertLess(len(target) / len(source), translation_qa.SPACELESS_CHAR_LIMIT)
        codes = {issue["code"] for issue in translation_qa.check_line(source, target, src="en", dst="ja")}
        self.assertNotIn("too_short", codes)
        self.assertIn("length_ratio", codes)

    def test_repair_cannot_clear_a_cue_using_an_incompatible_script(self):
        rows = [[0, 4, "Le courrier arrive demain matin."]]
        wrong = [[0, 4, "郵便は明日の朝届きます。"]]
        descriptors = [translate.engine_resilience.EngineDescriptor(name)
                       for name in ("hy-mt3", "argos")]
        with patch.object(translate, "_RESILIENCE", None), \
                patch.object(translate, "translate_rows", return_value=wrong) as repair:
            result, remaining = translate._repair_blocked_lines(
                "", "fr", "en", rows, wrong, "hy-mt3", descriptors,
                translate.engine_resilience.Policy())
        repair.assert_called_once()
        self.assertEqual(remaining, [0])
        self.assertEqual(result, wrong)


if __name__ == "__main__":
    unittest.main()
