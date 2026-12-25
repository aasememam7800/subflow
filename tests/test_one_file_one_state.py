# -*- coding: utf-8 -*-
"""ملف واحد، حالة واحدة: محرك مش قادر يشتغل ما يتعدّش نجاح وفشل مع بعض.

العيب: في subflow_qt/worker.py العدّاد `successes += 1` بيزيد قبل خطوات
auto_after، فلما auto_after يرمي EngineNotAvailable الملف بياخد `failures += 1`
كمان. ملف واحد، وall_done بيقول (نجاح ١، فشل ١) - يعني ملخّص الدفعة بيقول
حاجتين متضادتين عن ملف واحد، ومافيش جواب لسؤال «إيه اللي حصل».

والنص اللي اتفرّغ فعلًا مش مذكور في الفشل: الصف بيتقال له إن المحرك مش قادر
يشتغل، وما بيتقالوش إن ملف الترجمة موجود.

المطلوب: ملف واحد بيوصل لحالة واحدة. نجاح بس لو وصل لآخر السلسلة، وفشل واحد
لو المحرك وقف - والفشل بيقول إن النص مكتوب (partial_srt).
"""
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import video_clean as vc  # noqa: E402
from subflow_qt.worker import TranscribeWorker, set_renderer  # noqa: E402


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text,
                                 no_speech_prob=0.1, avg_logprob=-0.4)


class _OneFileFixture(unittest.TestCase):
    """A real process_one run over one file, driven through the Qt worker."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "input.wav"
        self.video.write_bytes(b"input")
        self.out = self.root / "out"
        self.logs = []
        self.settings = dict(quality="small", device="cpu", language="auto", word_times=True,
                             denoise=True, demucs=False, auto_flow=True, auto_translate_to="ar")

        def fake_ffmpeg(args, *unused, **kwargs):
            out = Path(args[-1])
            out.write_bytes(b"processed" * 160 if "-af" in args else b"original" * 160)

        patcher = mock.patch.multiple(
            vc, WORK_DIR=str(self.root / "work"), OUT_DIR=str(self.out),
            RUN_LOG=str(self.root / "run.log"), tool_path=lambda name: name,
            probe_audio_offset=lambda path: (0, "test"), probe_video=lambda path: (0, ""),
            has_video_stream=lambda path: False, run_cmd=fake_ffmpeg,
            LAST_DETECTED="en", log=lambda text: self.logs.append(str(text)))
        patcher.start()
        self.addCleanup(patcher.stop)

        model = lambda *args, **kwargs: types.SimpleNamespace(
            transcribe=lambda path, **opts: (
                iter([segment(0, 7.9, "the whole file")]),
                types.SimpleNamespace(duration=8, duration_after_vad=8,
                                      language="en", language_probability=0.9)))
        whisper = types.ModuleType("faster_whisper")
        whisper.__path__ = []
        whisper.WhisperModel = model
        audio = types.ModuleType("faster_whisper.audio")
        audio.decode_audio = mock.Mock(side_effect=lambda path: Path(path).read_bytes())
        vad = types.ModuleType("faster_whisper.vad")
        vad.get_speech_timestamps = mock.Mock(return_value=[])
        patcher = mock.patch.dict(sys.modules, {whisper.__name__: whisper,
                                                audio.__name__: audio, vad.__name__: vad})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_worker(self, auto):
        set_renderer(engine.render)
        self.addCleanup(set_renderer, None)
        worker = TranscribeWorker(engine, [str(self.video)], self.settings)
        done, failed, totals = [], [], []
        worker.file_done.connect(lambda *args: done.append(args))
        worker.file_failed.connect(lambda *args: failed.append(args))
        worker.all_done.connect(lambda *args: totals.append(args))
        with mock.patch.object(engine, "auto_after", **auto):
            worker.run()
        return done, failed, totals


class OneFileOneStateTests(_OneFileFixture):
    def test_a_file_whose_engine_cannot_run_is_counted_once(self):
        done, failed, totals = self.run_worker(
            {"side_effect": engine.EngineNotAvailable("the engine cannot run here")})
        self.assertEqual(len(totals), 1, "the batch never reported a total")
        cancelled, failures, successes = totals[0]
        self.assertEqual((successes, failures), (0, 1),
                         "one file was counted as %d successes and %d failures"
                         % (successes, failures))
        self.assertEqual(done, [], "a file that never finished its chain was reported done")

    def test_the_failure_says_the_transcript_exists(self):
        _done, failed, _totals = self.run_worker(
            {"side_effect": engine.EngineNotAvailable("the engine cannot run here")})
        self.assertEqual(len(failed), 1, "the file was reported %d times as failed" % len(failed))
        info = failed[0][2]
        self.assertTrue(info.get("engine_stopped"), "the row does not say the engine stopped")
        self.assertTrue(info.get("partial_srt"),
                        "the row does not say the transcript that exists: %r" % (info,))

    def test_a_normal_run_is_still_one_success(self):
        done, failed, totals = self.run_worker({"return_value": {"srt": None, "state": None,
                                                                 "errors": []}})
        self.assertEqual(len(done), 1, "the file was reported %d times as done" % len(done))
        self.assertEqual(failed, [])
        cancelled, failures, successes = totals[0]
        self.assertEqual((successes, failures), (1, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
