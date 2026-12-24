# -*- coding: utf-8 -*-
"""Offline checks for the fixed-set release-gate runner and result writer."""
import hashlib
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASR = os.path.join(ROOT, "tests", "asr-eval")
if ASR not in sys.path:
    sys.path.insert(0, ASR)

import build_set  # noqa: E402
import release_gate  # noqa: E402


class SlotPlanTests(unittest.TestCase):
    SHA = "50d0c354ffa2f1cc599c12adbe1ee7fb13ae851b"

    def test_selected_slots_are_independent_and_model_pins_are_fixed(self):
        jobs = release_gate.plan_matrix("msa,long", self.SHA, "refs/heads/fix/eval")
        self.assertEqual([(job["slot"], job["model"]) for job in jobs],
                         [("msa", "small"), ("long", "small")])
        self.assertEqual(jobs[0]["revision"],
                         "536b0662742c02347bc0e980a01041f333bce120")

    def test_egyptian_keeps_the_existing_model_size_rows(self):
        jobs = release_gate.plan_matrix("egyptian", self.SHA, "refs/heads/fix/eval")
        self.assertEqual([(job["slot"], job["model"]) for job in jobs], [
            ("egyptian", "small"), ("egyptian", "medium"),
            ("egyptian", "large-v3")])

    def test_invalid_target_slots_and_main_write_branch_are_refused(self):
        with self.assertRaises(release_gate.GateError):
            release_gate.plan_matrix("msa", "50d0c", "refs/heads/fix/eval")
        with self.assertRaises(release_gate.GateError):
            release_gate.plan_matrix("msa,other", self.SHA, "refs/heads/fix/eval")
        with self.assertRaisesRegex(release_gate.GateError,
                                    "results must not be written to main; dispatch from the evaluation branch"):
            release_gate.plan_matrix("msa", self.SHA, "refs/heads/main")


class SetValidationTests(unittest.TestCase):
    def _make_locked_fixture(self, folder):
        os.makedirs(os.path.join(folder, "audio"))
        os.makedirs(os.path.join(folder, "refs"))
        groups = {"egyptian": 30, "msa": 40, "english": 20, "noise": 4, "long": 1}
        words = {"egyptian": 2293, "msa": 378, "english": 458, "noise": 201, "long": 893}
        clips = []
        files = {}
        sequence = 0
        for group, count in groups.items():
            for position in range(count):
                sequence += 1
                clip_id = "%s-%03d" % (group, position + 1)
                audio_rel = "audio/%s.wav" % clip_id
                ref_rel = "refs/%s.txt" % clip_id
                payloads = {
                    audio_rel: ("audio-" + clip_id).encode("ascii"),
                    ref_rel: ("0\t1000\tref-" + clip_id + "\n").encode("utf-8"),
                }
                for relative, data in payloads.items():
                    path = os.path.join(folder, *relative.split("/"))
                    with open(path, "wb") as handle:
                        handle.write(data)
                    files[relative] = {"sha256": hashlib.sha256(data).hexdigest(),
                                       "bytes": len(data)}
                clips.append({"id": clip_id, "group": group, "audio": audio_rel,
                              "ref": ref_rel,
                              "words": words[group] if position == 0 else 0})
        lock = {"set": "v1", "totals": {"clips": 95,
                 "groups": {name: {"clips": count} for name, count in groups.items()}},
                "files": files, "rules": {"long_gap_seconds": 0.30}}
        with open(os.path.join(folder, "set-v1.lock.json"), "w", encoding="utf-8") as handle:
            json.dump(lock, handle, sort_keys=True)
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as handle:
            json.dump({"set": "v1", "clips": clips}, handle)
        canonical = os.path.join(folder, "canonical-lock.json")
        with open(canonical, "w", encoding="utf-8") as handle:
            json.dump(lock, handle, sort_keys=True)
        return canonical

    def test_full_set_requires_the_tracked_lock_and_all_files(self):
        with tempfile.TemporaryDirectory() as folder:
            canonical = self._make_locked_fixture(folder)
            info = release_gate.verify_generated_set(folder, canonical)
            self.assertEqual(info["set_version"], "v1")
            self.assertEqual(info["total_clips"], 95)
            self.assertEqual(info["group_counts"]["msa"], 40)
            with open(os.path.join(folder, "audio", "msa-001.wav"), "ab") as handle:
                handle.write(b"changed")
            with self.assertRaises(release_gate.GateError):
                release_gate.verify_generated_set(folder, canonical)

    def test_slot_output_must_have_every_expected_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = {"set": "v1", "clips": [{"id": "long-001", "group": "long",
                                                   "words": 893}]}
            path = os.path.join(folder, "manifest.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)
            out = os.path.join(folder, "srt")
            os.makedirs(out)
            with self.assertRaises(release_gate.GateError):
                release_gate.verify_slot_outputs(folder, "long", out)
            with open(os.path.join(out, "long-001.srt"), "w", encoding="utf-8") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
            checked = release_gate.verify_slot_outputs(folder, "long", out)
            self.assertEqual(checked["expected_clips"], 1)
            self.assertEqual(checked["expected_words"], 893)

    def test_an_srt_with_no_cues_is_refused_even_though_the_file_is_there(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = {"set": "v1", "clips": [{"id": "long-001", "group": "long",
                                                   "words": 893}]}
            with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)
            out = os.path.join(folder, "srt")
            os.makedirs(out)
            path = os.path.join(out, "long-001.srt")
            open(path, "w", encoding="utf-8").close()
            self.assertTrue(os.path.exists(path), "the file is present, and that is the point")
            with self.assertRaises(release_gate.GateError) as caught:
                release_gate.verify_slot_outputs(folder, "long", out)
            message = str(caught.exception)
            self.assertIn("carries no cues", message)
            self.assertIn("exists and is not a transcript", message)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
            self.assertEqual(
                release_gate.verify_slot_outputs(folder, "long", out)["expected_clips"], 1)
    def test_a_clip_with_only_a_suffixed_srt_is_not_complete(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = {"set": "v1", "clips": [{"id": "long-001", "group": "long",
                                                   "words": 893}]}
            with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)
            out = os.path.join(folder, "srt")
            os.makedirs(out)
            with open(os.path.join(out, "long-001_2.srt"), "w", encoding="utf-8") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
            with self.assertRaises(release_gate.GateError) as caught:
                release_gate.verify_slot_outputs(folder, "long", out)
            self.assertIn("long-001_2.srt", str(caught.exception))

    def test_two_srt_files_for_one_clip_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = {"set": "v1", "clips": [{"id": "long-001", "group": "long",
                                                   "words": 893}]}
            with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as handle:
                json.dump(manifest, handle)
            out = os.path.join(folder, "srt")
            os.makedirs(out)
            for name in ("long-001.srt", "long-001_2.srt"):
                with open(os.path.join(out, name), "w", encoding="utf-8") as handle:
                    handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
            with self.assertRaisesRegex(release_gate.GateError, "more than one SRT"):
                release_gate.verify_slot_outputs(folder, "long", out)


class MetadataGateTests(unittest.TestCase):
    def test_metadata_refuses_a_slot_with_one_srt_missing_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            canonical = SetValidationTests()._make_locked_fixture(folder)
            manifest_path = os.path.join(folder, "manifest.json")
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
            egyptian = [clip for clip in manifest["clips"]
                        if clip["group"] == "egyptian"]
            srt_dir = os.path.join(folder, "srts")
            os.makedirs(srt_dir)
            for clip in egyptian[:-1]:
                with open(os.path.join(srt_dir, clip["id"] + ".srt"), "w",
                          encoding="utf-8") as handle:
                    handle.write("")

            results_path = os.path.join(folder, "results.json")
            with open(results_path, "w", encoding="utf-8") as handle:
                json.dump({"missing": [], "summary": {"clips": 30, "ref_words": 2293},
                           "clips": [{} for _ in range(30)]}, handle)
            metadata_path = os.path.join(folder, "run.json")
            faster_whisper = types.ModuleType("faster_whisper")
            faster_whisper.__version__ = "1.2.1"
            ctranslate2 = types.ModuleType("ctranslate2")
            ctranslate2.__version__ = "4.9.3"
            with mock.patch.dict("sys.modules", {
                    "faster_whisper": faster_whisper, "ctranslate2": ctranslate2}):
                result = release_gate.main([
                    "write-metadata",
                    "--results-json", results_path,
                    "--set-dir", folder,
                    "--canonical-lock", canonical,
                    "--srt-dir", srt_dir,
                    "--slot", "egyptian",
                    "--model", "small",
                    "--target-sha", self._sha(),
                    "--target-tree", "5aa4262df5897d320eaaadd53cf88966f17067a2",
                    "--run-id", "123",
                    "--run-attempt", "1",
                    "--output-json", metadata_path,
                ])
            self.assertEqual(result, 2)
            self.assertFalse(os.path.exists(metadata_path))

    @staticmethod
    def _sha():
        return "50d0c354ffa2f1cc599c12adbe1ee7fb13ae851b"


class ResultsRecordTests(unittest.TestCase):
    def setUp(self):
        self.meta = {
            "complete": True, "set_verified": True, "set_version": "v1",
            "set_lock_sha256": "a" * 64, "slot": "msa", "model": "small",
            "model_repository": "Systran/faster-whisper-small",
            "model_revision": release_gate.MODEL_REVISIONS["small"],
            "target_sha": "50d0c354ffa2f1cc599c12adbe1ee7fb13ae851b",
            "target_tree": "5aa4262df5897d320eaaadd53cf88966f17067a2",
            "run_id": "123", "run_attempt": 1, "measured_at_utc": "2026-12-23T21:00:00Z",
            "python_version": "3.11.9", "faster_whisper_version": "1.2.1",
            "ctranslate2_version": "4.9.3",
        }
        self.results = {
            "missing": [],
            "summary": {"clips": 40, "ref_words": 360, "wer": 0.2, "cer": 0.1,
                        "start_bias": -0.02, "start_mae": 0.15, "coverage": 0.99,
                        "merged_cues": 2, "dropped_segments": 1, "split_segments": 3},
            "clips": [{"id": "msa-%02d" % position, "ref_words": 9}
                      for position in range(40)],
        }

    def test_only_complete_verified_pinned_results_can_be_rendered(self):
        row = release_gate.render_result_row(self.results, self.meta)
        self.assertIn("50d0c354ffa2f1cc599c12adbe1ee7fb13ae851b", row)
        self.assertIn("a" * 64, row)
        self.assertIn(release_gate.MODEL_REVISIONS["small"], row)
        self.assertIn("Python 3.11.9", row)
        incomplete = dict(self.results, missing=["msa-01"])
        with self.assertRaises(release_gate.GateError):
            release_gate.render_result_row(incomplete, self.meta)
        unverified = dict(self.meta, set_verified=False)
        with self.assertRaises(release_gate.GateError):
            release_gate.render_result_row(self.results, unverified)

    def test_result_rows_are_upserted_by_run_slot_and_model(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "RESULTS.md")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("before\n" + release_gate.RESULTS_START + "\n"
                             "| Run/slot/model | Date | Head | Tree | Set | Lock | Model | Runtime | Slot / model | Clips / words | WER / CER / timing / coverage | Merge / drop / split |\n"
                             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
                             + release_gate.RESULTS_END + "\nafter\n")
            row = release_gate.render_result_row(self.results, self.meta)
            release_gate.update_results_file(path, [row])
            release_gate.update_results_file(path, [row])
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertEqual(text.count(row), 1)
            self.assertTrue(text.startswith("before\n"))
            self.assertTrue(text.endswith("after\n"))


class TheStatusTableFollowsTheRows(unittest.TestCase):
    """The door: update_results_file, the function the record job calls.

    The table at the top of the results file was written by hand, so it still said
    "msa | 0 of 40 | not measured yet" hours after a row proving otherwise had
    been added below it. These cases hold the fix: the table is derived from the
    rows, so a slot cannot read as unmeasured while its row is in the file.
    """

    def file(self, folder):
        path = os.path.join(folder, "RESULTS.md")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("# results\n\n" + release_gate.STATUS_START + "\n"
                         + release_gate.STATUS_END + "\n\n"
                         + release_gate.RESULTS_START + "\n"
                         "| Run/slot/model | Date | Head | Tree | Set | Lock | Model | Runtime | Slot / model | Clips / words | WER / CER / timing / coverage | Merge / drop / split |\n"
                         "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
                         + release_gate.RESULTS_END + "\n")
        return path

    def status(self, path):
        text = open(path, encoding="utf-8").read()
        return text.split(release_gate.STATUS_START, 1)[1].split(release_gate.STATUS_END, 1)[0]

    def results(self, clips):
        base = ResultsRecordTests()
        base.setUp()
        results = dict(base.results)
        results["clips"] = [{"id": "msa-%02d" % position, "ref_words": 9}
                            for position in range(40)]
        results["summary"] = dict(base.results["summary"])
        if clips is not None:
            results["summary"]["clips"] = clips
        return results, base.meta

    def test_a_row_the_job_wrote_shows_up_as_measured(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.file(folder)
            results, meta = self.results(40)
            release_gate.update_results_file(path, [release_gate.render_result_row(results, meta)])
            status = self.status(path)
            self.assertIn("| `msa` | 40 of 40 | complete |", status)

    def test_with_no_rows_every_slot_reads_as_unmeasured(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.file(folder)
            release_gate.update_results_file(path, [])
            self.assertIn("| `msa` | 0 of 40 | not measured yet |", self.status(path))

    def test_a_partial_row_reads_as_partial(self):
        # A partial run is refused before a row is written, so this is the table's
        # own reading of a row: the derivation must still call 12 of 40 partial
        # rather than complete, because the table is what a reader trusts.
        row = ("| run | date | `head` | `tree` | v1 | `lock` | rev | runtime "
               "| msa / small | 12 / 100 | metrics | diagnostics |")
        self.assertIn("| `msa` | 12 of 40 | partial |",
                      release_gate.render_status_table([row]))


class FfmpegProvenanceTests(unittest.TestCase):
    LINE = ("ffmpeg version 9.1.0-full_build-www.gyan.dev Copyright (c) 2000-2025 "
            "the FFmpeg developers")

    def test_the_version_line_is_read_from_ffmpeg(self):
        self.assertEqual(release_gate.parse_ffmpeg_version(self.LINE),
                         "9.1.0-full_build-www.gyan.dev")
        with self.assertRaises(release_gate.GateError):
            release_gate.parse_ffmpeg_version("")
        with self.assertRaises(release_gate.GateError):
            release_gate.parse_ffmpeg_version("ffmpeg 9.1.0")

    def test_the_runner_provenance_names_the_binary_it_ran(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = os.path.join(folder, "ffmpeg")
            with open(binary, "wb") as handle:
                handle.write(b"not really ffmpeg")
            finished = types.SimpleNamespace(returncode=0, stdout=self.LINE + "\n", stderr="")
            with mock.patch.object(release_gate.subprocess, "run", return_value=finished):
                provenance = release_gate.read_ffmpeg_provenance(binary)
            self.assertEqual(provenance["version"], "9.1.0-full_build-www.gyan.dev")
            self.assertEqual(provenance["sha256"],
                             hashlib.sha256(b"not really ffmpeg").hexdigest())

    def test_a_different_ffmpeg_fails_as_an_environment_problem(self):
        lock = {"ffmpeg": {"version": "9.1.0", "sha256": "a" * 64}}
        runner = {"version": "7.1.1", "sha256": "b" * 64}
        with self.assertRaises(release_gate.GateError) as caught:
            release_gate.check_ffmpeg_provenance(lock, runner)
        message = str(caught.exception)
        self.assertIn("environment problem, not content drift", message)
        self.assertIn("9.1.0", message)
        self.assertIn("7.1.1", message)
        self.assertTrue(release_gate.check_ffmpeg_provenance(lock, dict(lock["ffmpeg"])))

    def test_the_same_version_with_different_bytes_is_refused(self):
        # The version string is a label; the hash is the identity. A republished
        # 9.1.0 with different bytes has to fail, or the field is decoration.
        lock = {"ffmpeg": {"version": "9.1.0", "sha256": "a" * 64}}
        runner = {"version": "9.1.0", "sha256": "b" * 64}
        with self.assertRaises(release_gate.GateError) as caught:
            release_gate.check_ffmpeg_provenance(lock, runner)
        message = str(caught.exception)
        self.assertIn("environment problem, not content drift", message)
        self.assertIn("a" * 64, message)
        self.assertIn("b" * 64, message)

    def test_a_lock_with_no_ffmpeg_build_is_refused(self):
        with self.assertRaisesRegex(release_gate.GateError, "names no ffmpeg build"):
            release_gate.check_ffmpeg_provenance(
                {"set": "v1"}, {"version": "9.1.0", "sha256": "a" * 64})

    def test_stamping_names_the_build_and_verify_accepts_it(self):
        with tempfile.TemporaryDirectory() as folder:
            canonical = SetValidationTests()._make_locked_fixture(folder)
            provenance = {"version": "9.1.0", "sha256": "c" * 64}
            release_gate.stamp_lock_provenance(canonical, provenance)
            generated = os.path.join(folder, "set-v1.lock.json")
            with open(canonical, "rb") as source, open(generated, "wb") as target:
                target.write(source.read())
            info = release_gate.verify_generated_set(folder, canonical, provenance)
            self.assertEqual(info["total_clips"], 95)
            with self.assertRaisesRegex(release_gate.GateError,
                                        "environment problem, not content drift"):
                release_gate.verify_generated_set(
                    folder, canonical, {"version": "9.1.0", "sha256": "d" * 64})


class TheBuilderWritesTheLockTheGateCompares(unittest.TestCase):
    """The door: `build_set.write_lock` writes the lock, `verify_generated_set` compares it.

    The gate compares the generated lock to the checked-in one as whole objects.
    That comparison is only honest if both sides are written in one shape, so the
    builder has to emit the decoder field itself. The test therefore generates the
    lock through the builder and hands it to the gate, rather than copying the
    canonical lock into place - copying was what let the two shapes drift apart
    and made every slot refuse with "differs from the checked-in lock".
    """

    PROVENANCE = {"version": "9.1-essentials_build-www.gyan.dev", "sha256": "e" * 64}

    def _builder_lock(self, folder):
        canonical = SetValidationTests()._make_locked_fixture(folder)
        manifest_path = os.path.join(folder, "manifest.json")
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)["clips"]
        for clip in manifest:
            # the builder sums each clip's length into the group totals; the
            # fixture manifest carries the selection, not the durations
            clip["seconds"] = 1.0
        written = os.path.join(folder, "set-v1.lock.json")
        lock = build_set.write_lock(folder, manifest, written,
                                    provenance=self.PROVENANCE)
        return canonical, lock

    def test_the_builder_writes_the_decoder_into_the_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            _canonical, lock = self._builder_lock(folder)
            self.assertEqual(lock["ffmpeg"], self.PROVENANCE)
            with open(os.path.join(ASR, "set-v1.lock.json"), encoding="utf-8") as handle:
                checked_in = json.load(handle)
            self.assertEqual(set(lock), set(checked_in),
                             "the builder's lock and the checked-in lock have "
                             "different shapes, so the gate cannot compare them")

    def test_a_lock_the_builder_wrote_passes_the_gate_without_being_patched(self):
        with tempfile.TemporaryDirectory() as folder:
            _canonical, lock = self._builder_lock(folder)
            canonical = os.path.join(folder, "canonical-lock.json")
            with open(canonical, "w", encoding="utf-8") as handle:
                json.dump(lock, handle, sort_keys=True)
            info = release_gate.verify_generated_set(folder, canonical, self.PROVENANCE)
            self.assertEqual(info["total_clips"], 95)

            with open(os.path.join(folder, "audio", "msa-001.wav"), "ab") as handle:
                handle.write(b"changed")
            # a changed byte is still content drift, whichever check catches it
            with self.assertRaises(release_gate.GateError) as caught:
                release_gate.verify_generated_set(folder, canonical, self.PROVENANCE)
            self.assertIn("msa-001.wav", str(caught.exception))

    def test_the_builder_reads_the_provenance_from_the_binary_it_uses(self):
        with tempfile.TemporaryDirectory() as folder:
            canonical = SetValidationTests()._make_locked_fixture(folder)
            with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as handle:
                manifest = json.load(handle)["clips"]
            for clip in manifest:
                clip["seconds"] = 1.0
            seen = {}

            def fake_provenance(binary):
                seen["binary"] = binary
                return dict(self.PROVENANCE)

            with mock.patch.object(build_set, "ffmpeg_exe", return_value="the-pinned-ffmpeg"), \
                    mock.patch.object(release_gate, "read_ffmpeg_provenance",
                                      side_effect=fake_provenance):
                lock = build_set.write_lock(
                    folder, manifest, os.path.join(folder, "set-v1.lock.json"))
            self.assertEqual(seen["binary"], "the-pinned-ffmpeg",
                             "the builder did not ask the binary it decodes with")
            self.assertEqual(lock["ffmpeg"], self.PROVENANCE)
            self.assertTrue(os.path.exists(canonical))


class TheScoreMustAccountForItsClips(unittest.TestCase):
    """The door: validate_result_record, the check that runs before a row is written.

    The gate used to compare the score's reference words to a constant counted by
    a different tokenizer than the scorer uses. A real MSA run scored 353 tokens
    against the set's 378 words and was refused, so no MSA number could ever be
    recorded. These cases hold the replacement: the summary has to be the sum of
    the clips it claims, and every clip has to carry reference words.
    """

    def setUp(self):
        self.meta = {
            "complete": True, "set_verified": True, "set_version": "v1",
            "set_lock_sha256": "a" * 64, "slot": "msa", "model": "small",
            "model_repository": "Systran/faster-whisper-small",
            "model_revision": release_gate.MODEL_REVISIONS["small"],
            "target_sha": "50d0c354ffa2f1cc599c12adbe1ee7fb13ae851b",
            "target_tree": "5aa4262df5897d320eaaadd53cf88966f17067a2",
            "run_id": "123", "run_attempt": 1, "measured_at_utc": "2026-12-23T21:00:00Z",
            "python_version": "3.11.9", "faster_whisper_version": "1.2.1",
            "ctranslate2_version": "4.9.3",
        }

    def results(self, per_clip, summary_words=None):
        return {
            "missing": [],
            "summary": {"clips": 40,
                        "ref_words": summary_words if summary_words is not None else sum(per_clip),
                        "wer": 0.2, "cer": 0.1, "start_bias": -0.02, "start_mae": 0.15,
                        "coverage": 0.99, "merged_cues": 2, "dropped_segments": 1,
                        "split_segments": 3},
            "clips": [{"id": "msa-%02d" % position, "ref_words": words}
                      for position, words in enumerate(per_clip)],
        }

    def test_a_score_that_adds_up_passes_even_when_the_sets_own_count_differs(self):
        # 353 is what the real MSA run scored: the scorer's tokens, not the set's
        # whitespace words (378). The gate must not refuse it for that difference.
        per_clip = [9] * 39 + [2]
        self.assertEqual(353, sum(per_clip))
        row = release_gate.render_result_row(self.results(per_clip), self.meta)
        self.assertIn("353", row)

    def test_a_summary_that_does_not_match_its_clips_is_refused_with_both_numbers(self):
        per_clip = [9] * 40
        with self.assertRaises(release_gate.GateError) as caught:
            release_gate.validate_result_record(self.results(per_clip, summary_words=400), self.meta)
        message = str(caught.exception)
        self.assertIn("400", message)
        self.assertIn("360", message)

    def test_a_clip_with_no_reference_words_is_refused(self):
        per_clip = [9] * 39 + [0]
        with self.assertRaisesRegex(release_gate.GateError, "scored no reference words"):
            release_gate.validate_result_record(self.results(per_clip), self.meta)


if __name__ == "__main__":
    unittest.main()
