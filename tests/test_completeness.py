# -*- coding: utf-8 -*-
"""Completeness: a silently truncated transcript must not pass as complete.

The faster-whisper segment generator can end early without raising; before
this gate process_one wrote the partial SRT and reported done. Verdicts are
conservative so a legitimate silent/music/credits tail only warns.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import qc  # noqa: E402


def _fake_model(seconds):
    """موديل وهمي بيرد على نداء الـVAD بمدة كلام محددة."""
    class _Segment(object):
        def __init__(self, start, end):
            self.start = start
            self.end = end

    class _Model(object):
        def __init__(self):
            self.calls = []

        def transcribe(self, path, **kwargs):
            self.calls.append(dict(kwargs))
            if kwargs.get("without_timestamps") and seconds > 0:
                return ([_Segment(0.0, seconds)],
                        types.SimpleNamespace(duration=seconds))
            return [], types.SimpleNamespace(duration=0.0)

    return _Model()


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

    def test_a_short_file_stopping_early_is_truncated(self):
        """الاختبار ده كان بيثبّت العيب: على ملف 90 ثانية كان بيشترط إن
        «مفيش اقتطاع»، والعتبات المطلقة (120ث/60ث) ما كانتش تتحقق على أي
        ملف قصير أبدًا، فكليب 40 ثانية بسطر واحد كان بيطلع سليم."""
        result = qc.transcription_completeness(rows_ending_at(10.0), 90.0)
        self.assertEqual(result["verdict"], "truncated")
        self.assertLess(result["coverage"], 0.5)

    def _wav(self, seconds, tone=False, folder=None):
        """ملف ويف صغير: صامت أو نغمة، عشان نقيس الكلام في الفراغ."""
        import subprocess, tempfile, os, shutil
        ffmpeg = None
        try:
            import sys as _sys
            _sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            import video_clean
            ffmpeg = video_clean.tool_path("ffmpeg")
        except Exception:
            ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("needs ffmpeg")
        folder = folder or tempfile.mkdtemp()
        path = os.path.join(folder, "tone.wav" if tone else "silence.wav")
        source = "sine=frequency=440:duration=%s" % seconds if tone else "anullsrc=r=16000:cl=mono"
        command = [ffmpeg, "-y", "-loglevel", "error"]
        if not tone:
            command += ["-t", str(seconds)]
        command += ["-f", "lavfi", "-i", source, "-ar", "16000", "-ac", "1", path]
        subprocess.run(command, check=True)
        return path

    def test_speech_in_the_gap_means_truncated_even_with_full_coverage(self):
        # سطر مهلوس في الآخر: التغطية 100%، والفراغ اللي في النص فيه كلام
        audio = self._wav(12, tone=True)
        rows = [[0.0, 1.0, "a"], [11.0, 12.0, "b"]]
        result = qc.transcription_completeness(rows, 12.0, audio=audio)
        self.assertEqual(result["verdict"], "truncated")
        self.assertIn("speech_gap", result)

    def slice(self):
        """بديل slice_audio: مجلد الاختبار بيعمله ويمسحه، مش /tmp.

        النسخة القديمة كانت بترجّع "/tmp/clip.wav"، والدالة كانت بتمسح
        `os.path.dirname(clip)` - يعني /tmp نفسه. أي تشغيل للاختبارات دي
        كان بيمسح مجلد temp بتاع الجهاز اللي بيشغّلها.
        """
        folder = tempfile.mkdtemp(prefix="qc-slice-test-")
        # المجلد بقى مسجّل عند qc: الدالة بترفض تمسح أي مجلد مش في السجل،
        # فالـstub لازم يعمل اللي slice_audio بتعمله بالظبط.
        qc.register_slice_folder(folder)
        self.addCleanup(shutil.rmtree, folder, True)
        self.addCleanup(qc._OWNED_SLICES.discard, qc._ownership_key(folder))
        clip = os.path.join(folder, "slice.wav")
        open(clip, "wb").write(b"RIFF")
        return mock.patch.object(qc, "slice_audio", lambda *a, **k: (folder, clip))

    def test_the_owned_folder_is_removed_and_an_unowned_one_is_refused(self):
        """مجلدين: واحد مسجّل عند slice_audio وواحد برّه السجل.

        المسجّل بيتمسح. اللي برّه السجل بيترفض بخطأ - مش بيتخطى في صمت -
        والملفات اللي جوّه بتفضل زي ما هي. ده الاختبار اللي بيدي التغيير
        قيمته: الملكية بتتنفّذ جوه دالة المسح، مش بس عند النداء.
        """
        owned = tempfile.mkdtemp(prefix="qc-owned-")
        outside = tempfile.mkdtemp(prefix="qc-outside-")
        qc.register_slice_folder(owned)
        self.addCleanup(shutil.rmtree, owned, True)
        self.addCleanup(shutil.rmtree, outside, True)
        self.addCleanup(qc._OWNED_SLICES.discard, qc._ownership_key(owned))
        keep = os.path.join(outside, "user-videos.mkv")
        open(keep, "wb").write(b"precious")
        outside_clip = os.path.join(outside, "slice.wav")
        open(outside_clip, "wb").write(b"RIFF")
        model = _fake_model(20.0)
        # الـstub بيرجّع المجلد اللي برّه السجل، زي نداء غلط بيرجّع مسار تاني.
        with mock.patch.object(qc, "slice_audio",
                               lambda *a, **k: (outside, outside_clip)):
            with self.assertRaises(qc.SliceOwnershipError):
                qc.transcription_completeness([[0.0, 4.0, "a"], [5.0, 9.0, "b"]],
                                              60.0, audio="a.wav", model=model)
        self.assertTrue(os.path.isfile(keep),
                        "a folder outside the registry was touched")
        self.assertTrue(os.path.isfile(outside_clip),
                        "the outside folder's contents were not left alone")
        self.assertTrue(os.path.isdir(owned),
                        "the registered folder was removed by a refused call")

    def test_the_owned_folder_is_removed_on_the_normal_path(self):
        """نفس الحالة بس بالمسار الصح: المجلد المسجّل بيتشال بعد الشغل."""
        owned = tempfile.mkdtemp(prefix="qc-owned-ok-")
        qc.register_slice_folder(owned)
        self.addCleanup(shutil.rmtree, owned, True)
        self.addCleanup(qc._OWNED_SLICES.discard, qc._ownership_key(owned))
        clip = os.path.join(owned, "slice.wav")
        open(clip, "wb").write(b"RIFF")
        model = _fake_model(20.0)
        with mock.patch.object(qc, "slice_audio", lambda *a, **k: (owned, clip)):
            qc.transcription_completeness([[0.0, 4.0, "a"], [5.0, 9.0, "b"]],
                                          60.0, audio="a.wav", model=model)
        self.assertFalse(os.path.isdir(owned),
                         "the folder slice_audio made was not removed")

    def test_remove_slice_folder_refuses_a_folder_it_did_not_make(self):
        """المسح بيرفض أي مجلد مش في السجل، حتى لو النداء مباشر."""
        outside = tempfile.mkdtemp(prefix="qc-direct-")
        self.addCleanup(shutil.rmtree, outside, True)
        with self.assertRaises(qc.SliceOwnershipError):
            qc.remove_slice_folder(outside)
        self.assertTrue(os.path.isdir(outside),
                        "the refused folder was removed anyway")

    def test_a_silent_gap_stays_ok(self):
        audio = self._wav(12, tone=False)
        rows = [[0.0, 1.0, "a"], [11.0, 12.0, "b"]]
        result = qc.transcription_completeness(rows, 12.0, audio=audio)
        self.assertEqual(result["verdict"], "ok")
        self.assertNotIn("speech_gap", result)

    def test_the_model_vad_over_the_uncovered_tail_means_truncated(self):
        """ذيل طويل: النسبة تقول suspect، والـVAD اللي فيه كلام يقلبها مبتور."""
        rows = [[0.0, 4.0, "a"], [5.0, 9.0, "b"]]
        model = _fake_model(20.0)
        with self.slice():
            result = qc.transcription_completeness(rows, 60.0, audio="a.wav",
                                                   model=model)
        self.assertEqual(result["verdict"], "truncated")
        self.assertGreaterEqual(result["speech_gap"]["seconds"], 3.0)
        self.assertEqual(model.calls[0]["without_timestamps"], True)

    def test_the_model_vad_hearing_nothing_in_a_music_tail_stays_suspect(self):
        rows = [[0.0, 4.0, "a"], [36.0, 40.0, "b"]]
        model = _fake_model(0.0)
        with self.slice():
            result = qc.transcription_completeness(rows, 60.0, audio="a.wav",
                                                   model=model)
        self.assertEqual(result["verdict"], "suspect")
        self.assertNotIn("speech_gap", result)

    def test_a_hallucinated_last_cue_does_not_hide_the_gap_before_it(self):
        """سطر مهلوس في آخر الملف: التغطية 100% والكلام اللي في النص ضايع."""
        rows = [[0.0, 3.0, "a"], [57.0, 60.0, "b"]]
        model = _fake_model(40.0)
        with self.slice():
            result = qc.transcription_completeness(rows, 60.0, audio="a.wav",
                                                   model=model)
        self.assertEqual(result["verdict"], "truncated")
        self.assertEqual(result["speech_gap"]["start"], 3.0)
        self.assertEqual(result["speech_gap"]["end"], 57.0)

    def test_a_gap_shorter_than_the_threshold_is_never_probed(self):
        rows = [[0.0, 4.0, "a"], [5.0, 9.0, "b"]]
        model = _fake_model(9.0)
        with self.slice():
            result = qc.transcription_completeness(rows, 11.0, audio="a.wav",
                                                   model=model)
        self.assertEqual(model.calls, [])
        self.assertEqual(result["verdict"], "ok")

    def test_without_a_model_the_energy_scan_still_answers(self):
        audio = self._wav(12, tone=True)
        rows = [[0.0, 1.0, "a"], [11.0, 12.0, "b"]]
        result = qc.transcription_completeness(rows, 12.0, audio=audio)
        self.assertEqual(result["verdict"], "truncated")

    def test_without_audio_the_fraction_rule_still_applies(self):
        rows = rows_ending_at(10.0)
        self.assertEqual(qc.transcription_completeness(rows, 90.0)["verdict"], "truncated")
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
                # نداء فحص الفراغ (without_timestamps=True، على مقطع مقصوص):
                # الموديل الوهمي مش سامع حاجة فبيرجّع ولا سطر. لو رجّع نفس
                # السطور الكانسة، كل ملف كان هيطلع مبتور.
                if kwargs.get("without_timestamps"):
                    return [], types.SimpleNamespace(duration=0.0)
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
