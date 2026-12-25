# -*- coding: utf-8 -*-
"""A batch of files loads the transcription model once, and lets go of it at the end.

Two doors here, because the defect has two halves. The first is engine.process_one
called the way the worker calls it, with the batch the worker opens: two files,
one model. The second is the worker itself, whose run() is what a person's
"transcribe these ten files" turns into: every file has to get the same batch,
and the batch has to be closed when the queue ends rather than when someone
remembers.
"""
import os
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import engine  # noqa: E402
import video_clean as vc  # noqa: E402
from subflow_qt.worker import TranscribeWorker, set_renderer  # noqa: E402


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text,
                                 no_speech_prob=0.05, avg_logprob=-0.30)


class CountingWhisper(object):
    """A WhisperModel that counts how many times the app built one."""

    built = []

    def __init__(self, name, **kwargs):
        CountingWhisper.built.append((name, dict(kwargs)))

    def transcribe(self, path, **kwargs):
        return iter([segment(0, 1, "one"), segment(1, 2, "two")]), types.SimpleNamespace(
            duration=2.0, duration_after_vad=2.0, language="en", language_probability=0.9)


class BatchModelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / "work"
        self.out = self.root / "out"
        self.settings = dict(quality="small", device="cpu", language="en",
                             word_times=True, denoise=False, demucs=False,
                             clean_video=False, skip_silence=False,
                             model_by_language=False, timing="fast")
        CountingWhisper.built = []
        patcher = mock.patch.multiple(
            vc, WORK_DIR=str(self.work), OUT_DIR=str(self.out),
            RUN_LOG=str(self.root / "run.log"),
            tool_path=lambda name: name,
            probe_audio_offset=lambda path: (0, "test"),
            probe_video=lambda path: (0, "00:00:02"),
            has_video_stream=lambda path: False,
            run_cmd=lambda *args, **kwargs: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        whisper = types.ModuleType("faster_whisper")
        whisper.WhisperModel = CountingWhisper
        patcher = mock.patch.dict(sys.modules, {"faster_whisper": whisper})
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(vc.qc, "model_speech_seconds", return_value=0.0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _file(self, name):
        path = self.root / name
        path.write_bytes(b"input")
        return str(path)

    def _run(self, video, batch=None):
        return engine.process_one(video, self.settings, engine.new_job(),
                                  lambda *args: None, lambda *args: None,
                                  batch=batch)

    def test_two_files_in_one_batch_build_the_model_once(self):
        batch = engine.begin_batch()
        self.addCleanup(batch.close)
        self._run(self._file("one.wav"), batch=batch)
        self._run(self._file("two.wav"), batch=batch)
        self.assertEqual(len(CountingWhisper.built), 1,
                         "the model was built %d times for two files"
                         % len(CountingWhisper.built))

    def test_closing_the_batch_lets_the_model_go(self):
        """الموديل بيتحرر لما الدفعة تقفل، والملف اللي بعدها بيبني واحد جديد."""
        batch = engine.begin_batch()
        self._run(self._file("one.wav"), batch=batch)
        self.assertIsNotNone(batch.cached("small", {"device": "cpu", "compute_type": "int8"}),
                             "the batch did not keep the model it built")
        batch.close()
        self.assertIsNone(batch.cached("small", {"device": "cpu", "compute_type": "int8"}),
                          "closing the batch kept the model")
        self._run(self._file("two.wav"), batch=batch)
        self.assertEqual(len(CountingWhisper.built), 2)

    def test_without_a_batch_every_file_builds_its_own(self):
        """النداء المفرد زي ما كان: ملف واحد، موديل واحد."""
        self._run(self._file("one.wav"))
        self._run(self._file("two.wav"))
        self.assertEqual(len(CountingWhisper.built), 2)


class RecordingEngine(object):
    """Stand-in for the engine whose process_one only records the batch it got."""

    Cancelled = vc.Cancelled

    def __init__(self):
        self.batches = []

    def new_job(self):
        return {"cancel": threading.Event(), "proc": None}

    def begin_batch(self):
        return engine.begin_batch()

    def process_one(self, video, settings, job, on_status, on_progress,
                    on_cue=None, batch=None):
        self.batches.append(batch)
        on_status("Working on " + os.path.basename(video))
        return video + ".srt", video + ".txt", [], 2

    def output_dir(self):
        return ""

    def log(self, *args):
        pass

    def log_exception(self, *args):
        pass

    def friendly_error(self, error):
        return str(error)

    def completeness_for(self, srt):
        return {}


class WorkerBatchTests(unittest.TestCase):
    """العامل هو اللي بيفتح الدفعة: كل ملف في القايمة بياخد نفسها، وبتتقفل في الآخر."""

    def test_every_file_gets_the_same_batch_and_the_queue_closes_it(self):
        fake = RecordingEngine()
        set_renderer(engine.render)
        self.addCleanup(set_renderer, None)
        worker = TranscribeWorker(fake, ["one.mp4", "two.mp4", "three.mp4"], {})
        done = []
        worker.file_done.connect(lambda *args: done.append(args))

        worker.run()

        self.assertEqual(3, len(fake.batches), "not every file went through process_one")
        self.assertEqual(1, len({id(batch) for batch in fake.batches}),
                         "the files in one queue were handed different batches")
        self.assertIsNotNone(fake.batches[0], "the worker passed no batch at all")
        self.assertIsNone(fake.batches[0].cached("small", {}),
                          "the batch still holds a model after the queue ended")
        self.assertEqual(3, len(done))


if __name__ == "__main__":
    unittest.main()
