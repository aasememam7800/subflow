# -*- coding: utf-8 -*-
"""The set, the measurement and the checks that keep them honest.

These are unit tests over synthetic rows, not over real audio: the audio and the
reference text live outside the repository and the tests must pass without them.
What they pin down is the arithmetic that the numbers depend on - coverage, the
lock, the translation pre-screen - plus the one copied function in run_main.py,
which is compared byte for byte against the app's own.
"""
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests", "asr-eval")):
    if path not in sys.path:
        sys.path.insert(0, path)

import measure  # noqa: E402
import run_main  # noqa: E402
import calibrate  # noqa: E402
import build_set  # noqa: E402
import compare_models  # noqa: E402
import release_gate  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "tests", "asr-eval", "translation"))
import check_translation  # noqa: E402


class CoverageTests(unittest.TestCase):
    def test_a_dropped_tail_shows_up_as_coverage_not_only_as_wer(self):
        reference = [(0.0, 2.0, "one two three"), (2.0, 4.0, "four five six"),
                     (4.0, 6.0, "seven eight nine")]
        hypothesis = [(0.0, 2.0, "one two three")]      # the rest never arrived
        result = measure.measure_clip(reference, hypothesis)
        self.assertAlmostEqual(result["coverage"], 1 / 3.0, places=4)
        self.assertEqual(result["dropped_segments"], 2)
        self.assertAlmostEqual(result["speech_seconds"], 6.0, places=4)
        self.assertAlmostEqual(result["covered_seconds"], 2.0, places=4)

    def test_full_coverage_with_bad_words_still_reports_full_coverage(self):
        reference = [(0.0, 2.0, "one two")]
        hypothesis = [(0.0, 2.0, "un deux")]
        result = measure.measure_clip(reference, hypothesis)
        self.assertEqual(result["coverage"], 1.0)
        self.assertEqual(result["wer"], 1.0)

    def test_pooling_adds_seconds_instead_of_averaging_clips(self):
        short = {"ref_words": 2, "ref_chars": 6, "substitutions": 0, "deletions": 0,
                 "insertions": 0, "wer": 0.0, "cer": 0.0, "ref_segments": 1, "cues": 1,
                 "merged_cues": 0, "dropped_segments": 0, "split_segments": 0,
                 "timed_segments": 1, "start_bias": 0.0, "start_mae": 0.0,
                 "end_bias": 0.0, "end_mae": 0.0,
                 "speech_seconds": 1.0, "covered_seconds": 1.0, "coverage": 1.0}
        long = dict(short, speech_seconds=9.0, covered_seconds=0.0, coverage=0.0)
        pooled = measure.pool([short, long])
        self.assertAlmostEqual(pooled["coverage"], 0.1, places=4)


class LockTests(unittest.TestCase):
    def _folder(self):
        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "refs"))
        path = os.path.join(folder, "refs", "clip-01.txt")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("0\t1000\tone two\n")
        lock = {"set": "v1", "files": {"refs/clip-01.txt": {
            "sha256": build_set.sha256_file(path), "bytes": os.path.getsize(path)}}}
        lock_path = os.path.join(folder, "set-v1.lock.json")
        with open(lock_path, "w", encoding="utf-8") as handle:
            json.dump(lock, handle)
        return folder, lock_path

    def test_unchanged_set_verifies(self):
        folder, lock_path = self._folder()
        problems, _lock = measure.verify_lock(lock_path, os.path.join(folder, "refs"))
        self.assertEqual(problems, [])

    def test_a_corrected_reference_line_is_caught(self):
        folder, lock_path = self._folder()
        with open(os.path.join(folder, "refs", "clip-01.txt"), "a", encoding="utf-8") as handle:
            handle.write("1000\t2000\tthree\n")
        problems, _lock = measure.verify_lock(lock_path, os.path.join(folder, "refs"))
        self.assertEqual(len(problems), 1)
        self.assertIn("changed", problems[0])


class TranslationCheckTests(unittest.TestCase):
    def _sample(self, source, machine, protected=None, reference=""):
        return {"id": "tr-01", "source": source, "machine": machine,
                "target_lang": "en", "protected": protected or [], "reference": reference}

    def test_a_changed_number_fails(self):
        finding = check_translation.check_sample(
            self._sample("عندي ٣٥ سنة", "I am 53 years old"))
        names = {check["check"]: check for check in finding["checks"]}
        self.assertFalse(names["numbers survive"]["ok"])
        self.assertFalse(finding["ok"])

    def test_latin_letters_are_not_evidence_of_translation(self):
        finding = check_translation.check_sample(
            self._sample("أنا رايح البيت", "ana raye7 el beit b3d el shoghl"))
        names = {check["check"]: check for check in finding["checks"]}
        self.assertFalse(names["reads as prose, not soup"]["ok"])

    def test_real_english_passes_the_soup_check(self):
        finding = check_translation.check_sample(
            self._sample("أنا رايح البيت بعد الشغل", "I am going home after work"))
        names = {check["check"]: check for check in finding["checks"]}
        self.assertTrue(names["reads as prose, not soup"]["ok"])
        self.assertTrue(finding["ok"])

    def test_no_output_is_not_a_pass(self):
        finding = check_translation.check_sample(self._sample("كلام", ""))
        self.assertFalse(finding["ok"])


class CalibrationTests(unittest.TestCase):
    def test_a_separating_signal_is_found(self):
        rows = ([(True, {"avg_logprob": -1.4})] * 10 + [(False, {"avg_logprob": -0.3})] * 10)
        threshold, summary = calibrate.best_threshold(rows)
        self.assertLessEqual(threshold, -0.25)
        self.assertGreater(threshold, -1.4)
        self.assertEqual(summary["recall"], 1.0)
        self.assertEqual(summary["false_flag_rate"], 0.0)

    def test_the_shipped_threshold_measures_what_it_misses(self):
        rows = ([(True, {"avg_logprob": -0.9})] * 10 + [(False, {"avg_logprob": -0.2})] * 10)
        summary = calibrate.rates(calibrate.score(rows, calibrate.CURRENT["avg_logprob"]))
        self.assertEqual(summary["recall"], 0.0)      # bad lines it never flags
        self.assertEqual(summary["false_flag_rate"], 0.0)

    def test_labels_follow_the_alignment(self):
        reference = [(0.0, 1.0, "one two")]
        hypothesis = [(0.0, 1.0, "one two"), (1.0, 2.0, "zzz"), (2.0, 3.0, "")]
        labels = calibrate.cue_labels(reference, hypothesis)
        self.assertEqual(labels[0], False)          # every word matches
        self.assertEqual(labels[1], True)           # a word the reference does not have
        self.assertIsNone(labels[2])                # no words at all: no label


class CopiedFunctionTests(unittest.TestCase):
    def test_build_srt_matches_the_app(self):
        rows = [(0.0, 1.234, "hello  world"), (1.234, 2.0, "second line"),
                (2.0, 3.0, "   "), (3.0, 65.5, "minute")]
        import importlib.util
        if importlib.util.find_spec("tkinter") is None:
            self.skipTest("no tkinter here, and video_clean imports it at module level")
        try:
            import video_clean
        except Exception as error:                      # Windows-only imports
            self.skipTest("video_clean cannot be imported here: %s" % error)
        self.assertEqual(run_main.build_srt(rows), video_clean.build_srt(rows))


class ReleaseGateWorkflowTests(unittest.TestCase):
    def workflow(self):
        with open(os.path.join(ROOT, ".github", "workflows",
                               "asr-eval-models.yml"), encoding="utf-8") as handle:
            return handle.read()

    def test_dispatch_names_target_and_rerunnable_slot_selection(self):
        text = self.workflow()
        self.assertIn("target_sha:", text)
        self.assertIn("slots:", text)
        self.assertIn("ref: ${{ inputs.target_sha }}", text)
        self.assertIn("include: ${{ fromJSON(needs.plan.outputs.matrix) }}", text)
        self.assertIn("cancel-in-progress: false", text)
        self.assertIn("push_probe:", text)
        self.assertIn("if: inputs.push_probe != true", text)
        self.assertIn('if [ "$PUSH_PROBE" = "true" ]; then', text)
        self.assertIn("PUSH PROBE ONLY: testing whether the workflow token can push to this evaluation branch; this measures nothing.", text)
        self.assertIn("git -C workflow commit --allow-empty", text)
        self.assertIn("git -C workflow push origin \"HEAD:$branch\"", text)

    def test_set_and_output_gates_precede_scoring(self):
        text = self.workflow()
        lock_check = text.index("release_gate.py verify-set")
        full_verify = text.index("build_set.py --verify")
        transcribe = text.index("compare_models.py")
        complete = text.index("release_gate.py verify-output")
        score = text.index("tools/measure.py")
        self.assertLess(lock_check, full_verify)
        self.assertLess(full_verify, transcribe)
        self.assertLess(transcribe, complete)
        self.assertLess(complete, score)
        self.assertIn("--require-complete", text)
        self.assertIn("--canonical-lock", text)
        self.assertIn("--srt-dir", text)

    def test_completed_slot_artifacts_survive_another_slot_failure(self):
        text = self.workflow()
        self.assertIn("fail-fast: false", text)
        record = text.index("record-results:")
        self.assertIn("if: always() && needs.plan.result == 'success'", text[record:])
        self.assertIn("actions/download-artifact@v4", text[record:])
        self.assertIn("release_gate.py record-results", text[record:])
        self.assertIn("Preserve the result table if the branch update is refused", text[record:])
        self.assertIn("if: always()", text[record:])
        self.assertIn("path: workflow/tests/asr-eval/RESULTS-v1.md", text[record:])
        self.assertIn("retention-days: 7", text[record:])
        upload = text.index("actions/upload-artifact@v4")
        next_job = text.index("\n  record-results:", upload)
        upload_block = text[upload:next_job]
        self.assertIn("path: metrics-${{ matrix.slot }}-${{ matrix.model }}/", upload_block)
        self.assertNotIn(".srt", upload_block)
        self.assertNotIn("audio/", upload_block)
        self.assertNotIn("refs/", upload_block)

    def test_one_pinned_ffmpeg_version_is_used_by_install_build_and_verify(self):
        text = self.workflow()
        self.assertIn("FFMPEG_VERSION: '9.1.0'", text)
        self.assertNotIn("choco install ffmpeg --yes --no-progress", text)
        self.assertIn('choco install ffmpeg --version="$FFMPEG_VERSION"', text)
        self.assertIn('--ffmpeg-binary "$FFMPEG_BIN"', text)
        install = text.index("Install the pinned ffmpeg")
        build = text.index("Build set v1 from its prescribed sources")
        stamp = text.index("stamp-lock")
        verify = text.index("verify-set")
        self.assertLess(install, build)
        self.assertLess(build, stamp)
        self.assertLess(stamp, verify)
        self.assertIn("name: asr-eval-lock-", text)

    def test_the_lock_build_path_is_conditional_and_stops_before_scoring(self):
        text = self.workflow()
        stamp = text.index("Stamp the lock with the pinned ffmpeg and upload it")
        self.assertIn("if: inputs.build_lock == true", text[stamp:stamp + 140])
        for step in ("Verify the complete set against the checked-in lock",
                     "Transcribe the selected full slot",
                     "Require every selected clip before scoring",
                     "Score only the selected complete slot",
                     "Record head, set, model and runtime metadata",
                     "Show the measured numbers"):
            start = text.index(step)
            self.assertIn("if: inputs.build_lock != true", text[start:start + 140], step)

    def test_the_push_probe_reaches_the_push_it_tests(self):
        text = self.workflow()
        record = text.index("record-results:")
        block = text[record:]
        identity = block.index("git -C workflow config user.name")
        probe_commit = block.index("git -C workflow commit --allow-empty")
        self.assertLess(identity, probe_commit,
                        "the probe commits, so the runner identity has to be set before "
                        "that commit; without it the probe dies at the commit with an "
                        "empty ident and never tests the push it exists to test")

    def test_local_slot_plan_has_small_for_all_three_release_slots(self):
        target = "50d0c354ffa2f1cc599c12adbe1ee7fb13ae851b"
        jobs = release_gate.plan_matrix("msa,egyptian,long", target, "refs/heads/fix/eval")
        gate_jobs = [job for job in jobs if job["model"] == "small"]
        self.assertEqual({job["slot"] for job in gate_jobs},
                         {"msa", "egyptian", "long"})
        self.assertTrue(all(job["revision"] ==
                            "536b0662742c02347bc0e980a01041f333bce120"
                            for job in gate_jobs))


class FailedClipTests(unittest.TestCase):
    def test_a_clip_with_no_cues_writes_no_srt_and_the_run_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            set_dir = os.path.join(folder, "set")
            out = os.path.join(folder, "out")
            os.makedirs(set_dir)
            with open(os.path.join(set_dir, "manifest.json"), "w", encoding="utf-8") as handle:
                json.dump({"set": "v1", "clips": [{"id": "long-001", "group": "long",
                                                       "audio": "audio/long-001.wav",
                                                       "seconds": 10.0}]}, handle)
            faster_whisper = types.ModuleType("faster_whisper")
            faster_whisper.WhisperModel = lambda *args, **kwargs: object()
            info = types.SimpleNamespace(language="ar", duration=10.0)
            with mock.patch.dict("sys.modules", {"faster_whisper": faster_whisper}), \
                    mock.patch.object(compare_models.run_main, "extract_audio",
                                      lambda *args, **kwargs: None), \
                    mock.patch.object(compare_models.run_main, "transcribe_one",
                                      lambda *args, **kwargs: ([], [], info, 0, 10.0)):
                code = compare_models.main(["--set", set_dir, "--out", out,
                                            "--slot", "long", "--model", "small"])
            self.assertEqual(code, 1)
            self.assertFalse(os.path.exists(os.path.join(out, "long-001.srt")),
                             "a clip with no cues must not leave an SRT behind: an empty "
                             "file satisfies the completeness check")
            with open(os.path.join(out, "timing.jsonl"), encoding="utf-8") as handle:
                row = json.loads(handle.readline())
            self.assertEqual(row["cues"], 0)


class BuilderTests(unittest.TestCase):
    def test_selection_rules_are_in_the_lock_and_change_the_version(self):
        self.assertEqual(build_set.VERSION, "v1")
        self.assertGreater(build_set.MSA_CLIPS, 0)
        self.assertGreater(build_set.EN_CLIPS, 0)

    def test_digits_and_latin_are_counted_from_the_same_rule(self):
        self.assertEqual(build_set.latin_words("hello يا جماعة"), 1)
        self.assertEqual(build_set.latin_words("لا إله"), 0)


if __name__ == "__main__":
    unittest.main()
