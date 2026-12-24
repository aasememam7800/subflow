"""Exercise the real process_one/worker wiring without model, media or FFmpeg."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import engine
import video_clean as vc
from subflow_qt.worker import TranscribeWorker, set_renderer


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text,
                                 no_speech_prob=0.35, avg_logprob=-0.80)


class NoSpeechWiringTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "input.wav"
        self.video.write_bytes(b"input")
        # كل تشغيل ليه فولدره: الاختبار بيثبّت الفولدر ده عشان يعرف يتوقع
        # المسارات اللي المحرك هيسلّمها للمولّد، بدل ما يفترض إنها في جذر work
        self.run_dir = str(self.root / "work" / "runs" / "run-test")
        self.raw = os.path.join(self.run_dir, "audio.wav")
        self.processed = os.path.join(self.run_dir, "speech_clean.wav")
        self.out = self.root / "out"
        self.settings = dict(quality="small", device="cpu", language="auto", word_times=True,
                             denoise=True, demucs=False, auto_flow=True, auto_translate_to="ar")
        self.outputs = {}
        self.calls = []

        def fake_ffmpeg(args, *unused, **kwargs):
            out = Path(args[-1])
            out.write_bytes(b"processed" * 160 if "-af" in args else b"original" * 160)

        def patch(target, **replacements):
            patcher = mock.patch.multiple(target, **replacements)
            patcher.start()
            self.addCleanup(patcher.stop)

        def fixed_run_work():
            os.makedirs(self.run_dir, exist_ok=True)
            return self.run_dir

        patch(vc, WORK_DIR=str(self.root / "work"), OUT_DIR=str(self.out),
              new_run_work=fixed_run_work,
              RUN_LOG=str(self.root / "run.log"),
              tool_path=lambda name: name, probe_audio_offset=lambda path: (0, "test"),
              probe_video=lambda path: (0, ""), has_video_stream=lambda path: False,
              run_cmd=fake_ffmpeg)
        whisper = types.ModuleType("faster_whisper")
        whisper.__path__ = []
        whisper.WhisperModel = lambda *args, **kwargs: types.SimpleNamespace(transcribe=self._transcribe)
        audio = types.ModuleType("faster_whisper.audio")
        audio.decode_audio = mock.Mock(side_effect=lambda path: Path(path).read_bytes())
        vad = types.ModuleType("faster_whisper.vad")
        vad.get_speech_timestamps = mock.Mock(return_value=[])
        sys_modules = mock.patch.dict(sys.modules, {whisper.__name__: whisper,
                                                   audio.__name__: audio, vad.__name__: vad})
        sys_modules.start()
        self.addCleanup(sys_modules.stop)
        self.decode_audio, self.vad = audio.decode_audio, vad.get_speech_timestamps

    def _transcribe(self, path, **kwargs):
        self.calls.append((path, kwargs))
        retained, rows = self.outputs[path]
        return iter(rows), types.SimpleNamespace(duration=8, duration_after_vad=retained,
                                                  language="en", language_probability=0.8)

    def test_processed_cues_need_overlapping_original_voice(self):
        self.outputs[self.processed] = (4, [segment(0, 1, "Unsupported"), segment(6, 7, "Spoken")])
        self.vad.return_value = [{"start": 5 * 16000, "end": 8 * 16000}]
        srt, _, _, count = engine.process_one(str(self.video), self.settings, engine.new_job(),
                                              lambda *args: None, lambda *args: None)
        self.assertEqual(count, 1)
        saved = Path(srt).read_text(encoding="utf-8")
        self.assertIn("Spoken", saved)
        self.assertNotIn("Unsupported", saved)
        self.decode_audio.assert_called_once_with(self.raw)
        self.vad.assert_called_once_with(b"original" * 160)
        self.assertEqual([path for path, _ in self.calls], [self.processed])

    def test_empty_corroboration_blocks_automatic_translation(self):
        self.outputs[self.processed] = (2, [segment(1, 2, "Unsupported")])
        set_renderer(engine.render)
        self.addCleanup(set_renderer, None)
        worker = TranscribeWorker(engine, [str(self.video)], self.settings)
        done, failed = [], []
        worker.file_done.connect(lambda *args: done.append(args))
        worker.file_failed.connect(lambda *args: failed.append(args))
        with mock.patch.object(engine, "auto_after",
                               side_effect=AssertionError("unexpected translation")) as auto:
            worker.run()
        auto.assert_not_called()
        self.assertEqual(failed, [])
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0][1:4], ("", "", 0))
        self.assertEqual(done[0][4]["state"], "no_speech")
        self.assertEqual(list(self.out.iterdir()), [])
        self.decode_audio.assert_called_once_with(self.raw)

    def test_a_dropped_middle_cue_does_not_make_a_complete_file_look_truncated(self):
        """الحكم على اكتمال التفريغ بيتقاس على كل صف المولّد فرّغه، مش طرفيه.

        المولّد فرّغ الملف كله ثانية ورا ثانية، والفلتر رمى كارت واحد في النص.
        لو الحكم اتقاس على أول وآخر كارت بس، الفراغ بينهم بيبان فراغ حقيقي
        والكشف بيلاقي كلام فيه، فملف متفرّغ من أوله لآخره يتحسب مبتور
        ويرمي RuntimeError. ده اللي حصل في اختبار الحرق الشامل بعد دمج main.
        """
        rows = [segment(index, index + 1, "line %d" % index) for index in range(8)]
        rows[3].no_speech_prob, rows[3].avg_logprob = 0.95, -1.60    # بيتمسح
        self.outputs[self.processed] = (8, rows)
        self.vad.return_value = [{"start": 0, "end": 8 * 16000}]
        # الكشف بيلاقي كلام في أي فراغ يعرض عليه: أسوأ حالة للفلتر
        with mock.patch.object(vc.qc, "model_speech_seconds", return_value=6.0):
            srt, _, _, count = engine.process_one(
                str(self.video), self.settings, engine.new_job(),
                lambda *args: None, lambda *args: None)
        self.assertEqual(count, 7)
        saved = Path(srt).read_text(encoding="utf-8")
        self.assertNotIn("line 3", saved)
        self.assertIn("line 7", saved)

    def test_unavailable_raw_voice_evidence_does_not_drop_the_cue(self):
        self.outputs[self.processed] = (2, [segment(1, 2, "Unverified speech")])
        self.decode_audio.side_effect = OSError("cannot read original")
        srt, _, _, count = engine.process_one(str(self.video), self.settings, engine.new_job(),
                                              lambda *args: None, lambda *args: None)
        self.assertEqual(count, 1)
        self.assertIn("Unverified speech", Path(srt).read_text(encoding="utf-8"))
        self.decode_audio.assert_called_once_with(self.raw)
        self.vad.assert_not_called()

    def test_empty_processed_vad_retries_once_on_original_input(self):
        self.outputs[self.processed] = (0, [])
        self.outputs[self.raw] = (1, [segment(6, 7, "Quiet speech")])
        srt, _, _, count = engine.process_one(str(self.video), self.settings, engine.new_job(),
                                              lambda *args: None, lambda *args: None)
        self.assertEqual(count, 1)
        self.assertIn("Quiet speech", Path(srt).read_text(encoding="utf-8"))
        self.assertEqual([path for path, _ in self.calls], [self.processed, self.raw])
        self.assertEqual(self.calls[0][1], self.calls[1][1])
        self.assertTrue(self.calls[1][1]["vad_filter"])
        self.decode_audio.assert_not_called()


class AcousticEntryPointTests(unittest.TestCase):
    def test_no_acoustic_fixtures_exits_nonzero_and_says_nothing_ran(self):
        env = dict(os.environ)
        env.pop("SUBFLOW_ASR_FIXTURES", None)
        result = subprocess.run([sys.executable, str(ROOT / "tests/asr_no_speech_e2e.py")],
                                env=env, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No acoustic tests ran", result.stderr)

    def test_all_skipped_acoustic_cases_are_not_a_success(self):
        import contextlib
        import io

        spec = importlib.util.spec_from_file_location("asr_no_speech_e2e_selftest",
                                                     ROOT / "tests/asr_no_speech_e2e.py")
        suite = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(suite)

        class SkippedCase(unittest.TestCase):
            def selected(self):
                self.skipTest("deliberately skipped")

        SkippedCase.test_selected = SkippedCase.selected
        stderr = io.StringIO()
        with mock.patch.object(suite, "NoSpeechPipelineTests", SkippedCase),                 mock.patch.dict(os.environ, {"SUBFLOW_ASR_FIXTURES": "unused",
                                             "SUBFLOW_ASR_EXPECT_CASES": "1"}),                 contextlib.redirect_stderr(stderr):
            self.assertEqual(suite.main(["test_selected"]), 1)
        self.assertIn("No acoustic tests ran", stderr.getvalue())
