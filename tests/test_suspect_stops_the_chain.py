"""A transcript that stops early is not translated and not burned.

The completeness verdict is the engine's own reading of the transcript against
the file's duration. "suspect" means the last line ends well before the end: the
transcript is usable for inspection but it is not the whole file. Chaining a
translation and a burn onto it means the person gets a finished-looking video in
another language that stops part way, and the state then said "check the tail"
about work that had already been done on top of the gap.

This drives the real worker over a real process_one run whose transcript stops
early, and asks the two questions that matter: was the chain asked to start, and
what does the person see.
"""
import os
import sys
import tempfile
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
import filestate  # noqa: E402
from subflow_qt.worker import TranscribeWorker, set_renderer  # noqa: E402


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text,
                                 no_speech_prob=0.1, avg_logprob=-0.4)


class SuspectStopsTheChainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "input.wav"
        self.video.write_bytes(b"input")
        self.raw = str(self.root / "work" / "audio.wav")
        self.processed = str(self.root / "work" / "speech_clean.wav")
        self.out = self.root / "out"
        self.settings = dict(quality="small", device="cpu", language="auto", word_times=True,
                             denoise=True, demucs=False, auto_flow=True, auto_translate_to="ar")

        def fake_ffmpeg(args, *unused, **kwargs):
            out = Path(args[-1])
            out.write_bytes(b"processed" * 160 if "-af" in args else b"original" * 160)

        patcher = mock.patch.multiple(
            vc, WORK_DIR=str(self.root / "work"), OUT_DIR=str(self.out),
            RUN_LOG=str(self.root / "run.log"), tool_path=lambda name: name,
            probe_audio_offset=lambda path: (0, "test"), probe_video=lambda path: (0, ""),
            has_video_stream=lambda path: False, run_cmd=fake_ffmpeg)
        patcher.start()
        self.addCleanup(patcher.stop)

        whisper = types.ModuleType("faster_whisper")
        whisper.__path__ = []
        # A file eight seconds long whose transcript stops after the first second.
        whisper.WhisperModel = lambda *args, **kwargs: types.SimpleNamespace(
            transcribe=lambda path, **opts: (
                iter([segment(0, 1, "the only line")]),
                types.SimpleNamespace(duration=8, duration_after_vad=8,
                                      language="en", language_probability=0.9)))
        audio = types.ModuleType("faster_whisper.audio")
        audio.decode_audio = mock.Mock(side_effect=lambda path: Path(path).read_bytes())
        vad = types.ModuleType("faster_whisper.vad")
        vad.get_speech_timestamps = mock.Mock(return_value=[])
        patcher = mock.patch.dict(sys.modules, {whisper.__name__: whisper,
                                                audio.__name__: audio,
                                                vad.__name__: vad})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_worker(self, auto_result=None):
        set_renderer(engine.render)
        self.addCleanup(set_renderer, None)
        worker = TranscribeWorker(engine, [str(self.video)], self.settings)
        done, failed = [], []
        worker.file_done.connect(lambda *args: done.append(args))
        worker.file_failed.connect(lambda *args: failed.append(args))
        if auto_result is None:
            auto = mock.patch.object(
                engine, "auto_after",
                side_effect=AssertionError("the chain ran on a suspect transcript"))
        else:
            auto = mock.patch.object(engine, "auto_after", return_value=auto_result)
        with auto as chain:
            worker.run()
        return done, failed, chain

    def test_a_suspect_transcript_is_not_translated_and_not_burned(self):
        done, failed, auto = self.run_worker()

        auto.assert_not_called()
        self.assertEqual(failed, [], "the file was reported failed; it was only short")
        self.assertEqual(len(done), 1)
        info = done[0][4]
        self.assertEqual(info["state"], filestate.DONE_CHECK_TAIL)
        self.assertIsNone(info["auto"], "the automatic chain ran anyway")
        self.assertTrue(info.get("tail"), "the tail numbers did not reach the person")
        self.assertGreater(info["tail"]["tail_gap"], 0)
        written = sorted(path.name for path in self.out.iterdir())
        self.assertEqual(written, ["input.confidence.json", "input.srt", "input.txt"],
                         "the chain wrote something for a suspect transcript: %r" % (written,))

    def test_a_complete_transcript_still_takes_the_chain(self):
        # نفس التشغيل، بس التفريغ بيغطي الملف: السلسلة بتمشي زي ما هي
        done, failed, auto = self.run_worker_complete()

        auto.assert_called_once()
        self.assertEqual(failed, [])
        self.assertEqual(done[0][4]["state"], filestate.DONE)

    def run_worker_complete(self):
        whisper = sys.modules["faster_whisper"]
        whisper.WhisperModel = lambda *args, **kwargs: types.SimpleNamespace(
            transcribe=lambda path, **opts: (
                iter([segment(0, 7.9, "the whole file")]),
                types.SimpleNamespace(duration=8, duration_after_vad=8,
                                      language="en", language_probability=0.9)))
        return self.run_worker({"state": filestate.DONE, "srt": None, "errors": []})


if __name__ == "__main__":
    unittest.main()
