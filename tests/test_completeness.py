# -*- coding: utf-8 -*-
"""Completeness: a silently truncated transcript must not pass as complete.

The faster-whisper segment generator can end early without raising; before
this gate process_one wrote the partial SRT and reported done. Verdicts are
conservative so a legitimate silent/music/credits tail only warns.
"""
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import qc  # noqa: E402


def rows_ending_at(end):
    return [(0.0, 5.0, "a"), (end - 5.0, end, "b")]


class CompletenessVerdictTests(unittest.TestCase):
    def test_full_coverage_is_ok(self):
        result = qc.transcription_completeness(rows_ending_at(598.0), 600.0)
        self.assertEqual(result["verdict"], "ok")
        self.assertEqual(result["tail_gap"], 2.0)

    def test_long_silent_tail_is_suspect_not_failed(self):
        # Dialogue ending 200 s before a 20-minute file: warn only.
        result = qc.transcription_completeness(rows_ending_at(1000.0), 1200.0)
        self.assertEqual(result["verdict"], "suspect")

    def test_stopping_before_halfway_is_truncated(self):
        result = qc.transcription_completeness(rows_ending_at(240.0), 1200.0)
        self.assertEqual(result["verdict"], "truncated")
        self.assertLess(result["coverage"], 0.5)

    def test_exactly_halfway_is_suspect_not_truncated(self):
        result = qc.transcription_completeness(rows_ending_at(600.0), 1200.0)
        self.assertEqual(result["verdict"], "suspect")

    def test_short_file_never_truncated(self):
        result = qc.transcription_completeness(rows_ending_at(10.0), 90.0)
        self.assertNotEqual(result["verdict"], "truncated")

    def test_unknown_without_duration_or_rows(self):
        self.assertEqual(
            qc.transcription_completeness(rows_ending_at(10.0), 0)["verdict"],
            "unknown")
        self.assertEqual(
            qc.transcription_completeness(rows_ending_at(10.0), "x")["verdict"],
            "unknown")
        self.assertEqual(
            qc.transcription_completeness([], 600.0)["verdict"], "unknown")

    def test_unsorted_rows_use_max_end(self):
        rows = [(500.0, 598.0, "b"), (0.0, 5.0, "a")]
        result = qc.transcription_completeness(rows, 600.0)
        self.assertEqual(result["verdict"], "ok")
        self.assertEqual(result["last_end"], 598.0)


def _segment(start, end, text):
    return types.SimpleNamespace(
        start=start, end=end, text=text, avg_logprob=-0.1,
        no_speech_prob=0.01, compression_ratio=1.0)


class ProcessOneCompletenessTests(unittest.TestCase):
    """process_one with a fake WhisperModel whose generator stops early."""

    def setUp(self):
        import video_clean
        self.vc = video_clean
        self.home = tempfile.mkdtemp()
        self.video = os.path.join(self.home, "clip.mp4")
        with open(self.video, "wb") as handle:
            handle.write(b"not a real video; every probe is stubbed")
        self.statuses = []
        self.progress = []
        patches = {
            "APP_DATA": self.home,
            "WORK_DIR": os.path.join(self.home, "work"),
            "OUT_DIR": os.path.join(self.home, "output"),
            "RUN_LOG": "",
            "tool_path": lambda name: "ffmpeg",
            "probe_audio_offset": lambda path: (0.0, "test"),
            "probe_video": lambda path: (1.0, "0:20:00"),
            "has_video_stream": lambda path: True,
            "is_audio": lambda path: False,
            "run_cmd": lambda *args, **kwargs: None,
            "model_args": lambda settings: {},
            "fingerprint": lambda *args, **kwargs: None,
        }
        for name, value in patches.items():
            patcher = mock.patch.object(video_clean, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run(self, last_end, duration=1200.0, segments=None):
        if segments is None:
            segments = [_segment(0.0, 5.0, "hello"),
                        _segment(last_end - 5.0, last_end, "world")]
        info = types.SimpleNamespace(
            duration=duration, language="en", language_probability=0.99)

        class FakeWhisperModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, speech, **kwargs):
                # A generator that simply ends: the silent-truncation case.
                return (item for item in segments), info

        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = FakeWhisperModel
        settings = {"quality": "tiny", "language": "en", "demucs": False}
        job = {"cancel": threading.Event(), "proc": None}
        with mock.patch.dict(sys.modules, {"faster_whisper": fake}):
            return self.vc.process_one(
                self.video, settings, job,
                self.statuses.append,
                lambda percent, eta, note, busy: self.progress.append(percent))

    def _confidence(self):
        path = os.path.join(self.vc.OUT_DIR, "clip.confidence.json")
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_rejected_tail_stays_out_of_srt_and_signals_but_not_coverage(self):
        music = _segment(1193.0, 1198.0, "invented")
        music.no_speech_prob, music.avg_logprob = 0.703, -0.920
        speech = _segment(0.0, 5.0, "spoken")
        srt_path, _, _, count = self._run(1198.0, segments=[speech, music])
        self.assertEqual(count, 1)
        with open(srt_path, encoding="utf-8") as handle:
            srt = handle.read()
        self.assertIn("spoken", srt)
        self.assertNotIn("invented", srt)
        confidence = self._confidence()
        self.assertEqual(confidence["total"], 1)
        self.assertEqual(confidence["segments"][0]["no_speech_prob"], 0.01)
        self.assertEqual(confidence["completeness"]["last_end"], 1198.0)
        self.assertEqual(self.statuses[-1], ("Skipped %d likely non-speech cue(s)", (1,)))

    def test_complete_transcript_returns_and_reports_100(self):
        srt_path, txt_path, extras, count = self._run(1198.0)
        self.assertTrue(os.path.exists(srt_path))
        self.assertEqual(count, 2)
        self.assertIn(100, self.progress)
        self.assertEqual(self._confidence()["completeness"]["verdict"], "ok")
        # Successful run clears its own work cache as before.
        self.assertFalse(os.path.exists(
            os.path.join(self.vc.WORK_DIR, "cache.json")))

    def test_truncated_transcript_fails_but_keeps_partial_files(self):
        with self.assertRaises(RuntimeError):
            self._run(240.0)
        # Partial SRT/TXT/confidence stay for inspection...
        self.assertTrue(os.path.exists(
            os.path.join(self.vc.OUT_DIR, "clip.srt")))
        self.assertEqual(
            self._confidence()["completeness"]["verdict"], "truncated")
        # ...but the job never reports done and the work cache survives
        # so a retry does not re-extract the audio from scratch.
        self.assertNotIn(100, self.progress)
        self.assertTrue(os.path.exists(
            os.path.join(self.vc.WORK_DIR, "cache.json")))

    def test_suspect_tail_warns_and_still_returns(self):
        srt_path, txt_path, extras, count = self._run(1000.0)
        self.assertIn(100, self.progress)
        self.assertEqual(
            self._confidence()["completeness"]["verdict"], "suspect")
        keys = [status[0] for status in self.statuses
                if isinstance(status, tuple)]
        self.assertTrue(any(key.startswith("The transcript ends well before")
                            for key in keys))


if __name__ == "__main__":
    unittest.main()
