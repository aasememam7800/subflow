# -*- coding: utf-8 -*-
"""اختبار أداة القياس: التطبيع العربي، المحاذاة، وتوقيتات الكروت."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import measure  # noqa: E402


class TestNormalize(unittest.TestCase):
    def test_folds_letter_variants(self):
        self.assertEqual(measure.normalize("أحمد"), measure.normalize("احمد"))
        self.assertEqual(measure.normalize("إزيك"), measure.normalize("ازيك"))
        self.assertEqual(measure.normalize("على"), measure.normalize("علي"))
        self.assertEqual(measure.normalize("حاجة"), measure.normalize("حاجه"))

    def test_drops_diacritics_and_tatweel(self):
        self.assertEqual(measure.normalize("رَتِّب"), measure.normalize("رتب"))
        self.assertEqual(measure.normalize("كتـــاب"), measure.normalize("كتاب"))

    def test_arabic_indic_digits_become_ascii(self):
        self.assertEqual(measure.normalize("٢٠٢٦"), "2026")
        self.assertEqual(measure.normalize("۴۲"), "42")

    def test_punctuation_and_bidi_marks_go_away(self):
        self.assertEqual(measure.normalize("طيب، ماشي!"), "طيب ماشي")
        self.assertEqual(measure.normalize("طيب\u200f"), "طيب")

    def test_latin_is_case_folded(self):
        self.assertEqual(measure.normalize("Okay أنا"), "okay انا")


class TestAlignment(unittest.TestCase):
    def test_identical_text_has_no_errors(self):
        ops = measure.align(["a", "b"], ["a", "b"])
        self.assertEqual([op for op, _i, _j in ops], ["=", "="])

    def test_substitution_delete_insert(self):
        ops = measure.align(["a", "b", "c"], ["a", "x", "c", "d"])
        kinds = [op for op, _i, _j in ops]
        self.assertEqual(kinds.count("="), 2)
        self.assertEqual(kinds.count("S"), 1)
        self.assertEqual(kinds.count("I"), 1)

    def test_char_distance(self):
        self.assertEqual(measure.char_distance("كتاب", "كتاب"), 0)
        self.assertEqual(measure.char_distance("كتاب", "كتب"), 1)
        self.assertEqual(measure.char_distance("", "abc"), 3)


class TestMeasureClip(unittest.TestCase):
    REFERENCE = [(0.0, 2.0, "السلام عليكم ورحمة الله"),
                 (2.3, 4.5, "إزيك يا محمد عامل إيه النهاردة")]

    def test_one_deleted_word_and_a_late_start(self):
        hypothesis = [(0.1, 1.9, "السلام عليكم ورحمه الله"),
                      (2.6, 4.4, "ازيك يا محمد عامل ايه")]
        result = measure.measure_clip(self.REFERENCE, hypothesis)
        self.assertEqual(result["ref_words"], 10)
        self.assertAlmostEqual(result["wer"], 0.1)
        self.assertEqual((result["substitutions"], result["deletions"],
                          result["insertions"]), (0, 1, 0))
        self.assertAlmostEqual(result["start_bias"], 0.2, places=6)
        self.assertAlmostEqual(result["start_mae"], 0.2, places=6)
        self.assertAlmostEqual(result["end_bias"], -0.1, places=6)
        self.assertAlmostEqual(result["end_mae"], 0.1, places=6)
        self.assertEqual(result["merged_cues"], 0)
        self.assertEqual(result["dropped_segments"], 0)

    def test_one_cue_covering_two_segments_is_merged_and_not_timed(self):
        hypothesis = [(0.1, 4.4, "السلام عليكم ورحمه الله ازيك يا محمد عامل ايه النهاردة")]
        result = measure.measure_clip(self.REFERENCE, hypothesis)
        self.assertEqual(result["merged_cues"], 1)
        self.assertEqual(result["dropped_segments"], 0)
        self.assertEqual(result["timed_segments"], 0)
        self.assertIsNone(result["start_bias"])

    def test_a_missing_cue_is_a_dropped_segment(self):
        hypothesis = [(0.1, 1.9, "السلام عليكم ورحمه الله")]
        result = measure.measure_clip(self.REFERENCE, hypothesis)
        self.assertEqual(result["dropped_segments"], 1)
        self.assertEqual(result["deletions"], 6)
        self.assertEqual(result["timed_segments"], 1)


class TestSrtAndReferences(unittest.TestCase):
    def test_parser_does_not_need_blank_lines_between_cues(self):
        text = ("1\n00:00:00,100 --> 00:00:01,900\nالسلام عليكم\n"
                "2\n00:00:02,600 --> 00:00:04,400\nازيك\n")
        rows = measure.parse_srt(text)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(rows[1][0], 2.6)
        # The next cue's number must not be swallowed as this cue's text.
        self.assertEqual(rows[0][2], "السلام عليكم")
        self.assertEqual(rows[1][2], "ازيك")

    def test_parser_keeps_numbered_cues_with_blank_lines_intact(self):
        text = ("1\n00:00:01,000 --> 00:00:02,000\nHello\n\n"
                "2\n00:00:03,000 --> 00:00:04,000\nWorld\n\n"
                "3\n00:00:05,000 --> 00:00:06,500\nThird cue\n")
        rows = measure.parse_srt(text)
        self.assertEqual([row[2] for row in rows], ["Hello", "World", "Third cue"])
        self.assertEqual([row[0] for row in rows], [1.0, 3.0, 5.0])

    def test_parser_keeps_a_numeric_cue_text(self):
        text = ("1\n00:00:01,000 --> 00:00:02,000\n42\n\n"
                "2\n00:00:03,000 --> 00:00:04,000\nNext\n")
        rows = measure.parse_srt(text)
        self.assertEqual([row[2] for row in rows], ["42", "Next"])

    def test_reference_file_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "clip.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("0\t2000\tالسلام عليكم\n2300\t4500\tازيك يا محمد\n")
            rows = measure.read_reference(path)
            self.assertEqual(len(rows), 2)
            self.assertAlmostEqual(rows[1][0], 2.3)
            self.assertEqual(rows[1][2], "ازيك يا محمد")

    def test_missing_srt_is_reported_not_scored(self):
        with tempfile.TemporaryDirectory() as refs:
            with open(os.path.join(refs, "clip.txt"), "w", encoding="utf-8") as handle:
                handle.write("0\t2000\tالسلام عليكم\n")
            empty = os.path.join(refs, "srt")
            os.makedirs(empty)
            code = measure.main(["--refs", refs, "--srt", empty])
            self.assertEqual(code, 2)

    def test_require_complete_writes_no_partial_score_json(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as folder:
            refs = os.path.join(folder, "refs")
            srts = os.path.join(folder, "srts")
            os.makedirs(refs)
            os.makedirs(srts)
            ref_path = os.path.join(refs, "msa-01.txt")
            with open(ref_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("0\t1000\tone two\n")
            manifest_path = os.path.join(folder, "manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as handle:
                json.dump({"set": "v1", "clips": [{"id": "msa-01", "group": "msa"}]}, handle)
            lock_path = os.path.join(folder, "set-v1.lock.json")
            with open(ref_path, "rb") as handle:
                digest = hashlib.sha256(handle.read()).hexdigest()
            with open(lock_path, "w", encoding="utf-8") as handle:
                json.dump({"set": "v1", "files": {"refs/msa-01.txt":
                                                       {"sha256": digest}}}, handle)
            result_path = os.path.join(folder, "result.json")
            code = measure.main(["--set", folder, "--srt", srts,
                                 "--group", "msa", "--require-complete",
                                 "--json", result_path])
            self.assertEqual(code, 4)
            self.assertFalse(os.path.exists(result_path))

    def test_group_score_uses_only_the_selected_complete_slot(self):
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as folder:
            refs = os.path.join(folder, "refs")
            srts = os.path.join(folder, "srts")
            os.makedirs(refs)
            os.makedirs(srts)
            clips = [
                {"id": "msa-01", "group": "msa"},
                {"id": "eg-01", "group": "egyptian"},
            ]
            lock_files = {}
            for clip in clips:
                ref_path = os.path.join(refs, clip["id"] + ".txt")
                with open(ref_path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write("0\t1000\thello\n")
                with open(ref_path, "rb") as handle:
                    lock_files["refs/" + clip["id"] + ".txt"] = {
                        "sha256": hashlib.sha256(handle.read()).hexdigest()}
            manifest_path = os.path.join(folder, "manifest.json")
            with open(manifest_path, "w", encoding="utf-8") as handle:
                json.dump({"set": "v1", "clips": clips}, handle)
            lock_path = os.path.join(folder, "set-v1.lock.json")
            with open(lock_path, "w", encoding="utf-8") as handle:
                json.dump({"set": "v1", "files": lock_files}, handle)
            with open(os.path.join(srts, "msa-01.srt"), "w", encoding="utf-8") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
            result_path = os.path.join(folder, "msa-result.json")
            code = measure.main(["--set", folder, "--srt", srts, "--group", "msa",
                                 "--require-complete", "--json", result_path])
            self.assertEqual(code, 0)
            with open(result_path, encoding="utf-8") as handle:
                result = json.load(handle)
            self.assertEqual(result["summary"]["clips"], 1)
            self.assertEqual(result["missing"], [])
            self.assertEqual(list(result["groups"]), ["msa"])


if __name__ == "__main__":
    unittest.main()
