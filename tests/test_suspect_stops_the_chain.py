"""A transcript that stops early is not translated and not burned.

The completeness verdict is the engine's own reading of the transcript against
the file's duration. "suspect" means the last line ends well before the end: the
transcript is usable for inspection but it is not the whole file. Chaining a
translation and a burn onto it means the person gets a finished-looking video in
another language that stops part way, and the state then said "check the tail"
about work that had already been done on top of the gap.

Both front ends run the same chain, so both are tested here against the same
report: the Qt worker drives process_one itself, and the Tk batch calls
process_one and then the chain entry it uses. The questions are the same in
both: was the chain asked to start, and what does the person see.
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
import filestate  # noqa: E402
import qc  # noqa: E402
from subflow_qt.worker import TranscribeWorker, set_renderer  # noqa: E402


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text,
                                 no_speech_prob=0.1, avg_logprob=-0.4)


SUSPECT_SENTENCE = ("The transcript ends well before the end of the file; "
                    "check the tail before translating or burning")
SKIPPED_SUMMARY = ("Done. The files are ready in the output folder. Translation and "
                   "burning were skipped: the transcript ends well before the end "
                   "of the file.")


class _ChainFixture(unittest.TestCase):
    """A real process_one run over a file whose transcript stops early.

    A file eight seconds long whose transcript stops after the first second, with
    real ffmpeg calls replaced and a fake whisper that reports the duration. The
    confidence report process_one writes next to the subtitle is the thing both
    front ends read, so both cases start from this same run.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "input.wav"
        self.video.write_bytes(b"input")
        self.raw = str(self.root / "work" / "audio.wav")
        self.processed = str(self.root / "work" / "speech_clean.wav")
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

        self.use_suspect_transcript()
        patcher = mock.patch.dict(sys.modules, self._whisper_modules())
        patcher.start()
        self.addCleanup(patcher.stop)

    def _whisper_modules(self):
        whisper = types.ModuleType("faster_whisper")
        whisper.__path__ = []
        whisper.WhisperModel = self._model
        audio = types.ModuleType("faster_whisper.audio")
        audio.decode_audio = mock.Mock(side_effect=lambda path: Path(path).read_bytes())
        vad = types.ModuleType("faster_whisper.vad")
        vad.get_speech_timestamps = mock.Mock(return_value=[])
        return {whisper.__name__: whisper, audio.__name__: audio, vad.__name__: vad}

    def use_suspect_transcript(self):
        self._model = lambda *args, **kwargs: types.SimpleNamespace(
            transcribe=lambda path, **opts: (
                iter([segment(0, 1, "the only line")]),
                types.SimpleNamespace(duration=8, duration_after_vad=8,
                                      language="en", language_probability=0.9)))

    def use_complete_transcript(self):
        self._model = lambda *args, **kwargs: types.SimpleNamespace(
            transcribe=lambda path, **opts: (
                iter([segment(0, 7.9, "the whole file")]),
                types.SimpleNamespace(duration=8, duration_after_vad=8,
                                      language="en", language_probability=0.9)))
        module = sys.modules.get("faster_whisper")
        if module is not None:
            module.WhisperModel = self._model

    def transcribe(self):
        """The real engine run the Tk batch does before it calls the chain."""
        job = {"cancel": threading.Event(), "proc": None}
        return vc.process_one(str(self.video), self.settings, job,
                              lambda text: None, lambda *args, **kwargs: None)


class SuspectStopsTheChainTests(_ChainFixture):
    """The Qt worker, over the same run."""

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
        self.use_complete_transcript()
        done, failed, auto = self.run_worker(
            {"state": filestate.DONE, "srt": None, "errors": []})

        auto.assert_called_once()
        self.assertEqual(failed, [])
        self.assertEqual(done[0][4]["state"], filestate.DONE)


class _Detail(object):
    """سطر التفاصيل تحت الشريط: التست بيسجّل اللي كان هيتكتب فيه."""

    def __init__(self, sink):
        self.sink = sink

    def configure(self, text=None):
        self.sink.append(str(text))


class _TkApp(object):
    """اللي after_transcribe وfinish بيقروا من التطبيق، من غير نافذة Tk."""

    after_transcribe = vc.App.after_transcribe
    current_family = vc.App.current_family
    finish = vc.App.finish

    def __init__(self, settings):
        self.settings = settings
        self.job = {"cancel": threading.Event()}
        self.root = None
        self.statuses = []
        self.panels = []
        self.details = []
        self.detail = _Detail(self.details)
        self.busy = True
        self.cancelled = False
        self.failures = 0
        self._empty_files = 0
        self._transcribed_files = 1
        self.burned_any = False
        self.burn_failed = False
        self.burn_skipped_audio = False
        self.translation_skipped_language = False
        self.tail_skipped = False

    def ui(self, function):
        """النافذة بتحط الدالة في طابور بيتفضّى على الخيط الرئيسي؛ هنا فورًا."""
        function()

    def set_status(self, text, color=None):
        try:
            text = vc.render(text)
        except Exception:
            text = str(text)
        self.statuses.append(str(text))

    def reset_panel(self, text, color=None):
        self.panels.append(vc.render(text))

    def sync_translate_pair(self, language):
        pass

    def auto_style(self, srt_path):
        return ""

    def start_auto_burn(self):
        pass

    def stop_auto_burn(self):
        pass

    def on_burned_file(self, path):
        self.burned_any = True

    def _stop_clock(self):
        pass

    def maybe_open_output(self):
        pass


class TkSuspectStopsTheChainTests(_ChainFixture):
    """واجهة Tk: نفس الحكم، من نفس التقرير، على نفس المسار اللي بيشتغل فعلًا."""

    def app(self, **overrides):
        settings = dict(self.settings)
        settings.update(overrides)
        return _TkApp(settings)

    def chain_calls(self):
        calls = []

        def translate_rows(*args, **kwargs):
            calls.append("translate")
            return []

        def burn_subs(*args, **kwargs):
            calls.append("burn")
            return str(self.out / "burned.mp4")

        patcher = mock.patch.multiple(
            vc, has_video_stream=lambda path: True, beep=lambda *args: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.multiple(
            vc.translate, translate_rows=translate_rows,
            route=lambda source, target: ["direct"],
            missing=lambda *args: [])
        patcher.start()
        self.addCleanup(patcher.stop)
        burn = mock.patch.object(vc, "burn_subs", burn_subs)
        burn.start()
        self.addCleanup(burn.stop)
        return calls

    def test_the_tk_chain_does_not_run_on_a_suspect_transcript(self):
        srt, txt, extras, lines = self.transcribe()
        self.assertEqual(qc.completeness_for(srt).get("verdict"), "suspect",
                         "the run this test starts from is not a suspect one")
        calls = self.chain_calls()
        app = self.app(auto_burn=True)

        returned = app.after_transcribe(str(self.video), srt)

        self.assertEqual(calls, [],
                         "the Tk chain ran on a suspect transcript: %r" % (calls,))
        self.assertEqual(os.path.abspath(returned), os.path.abspath(srt))
        self.assertTrue(app.tail_skipped, "the run did not record why it stopped")
        # الجملة بتوصل مترجمة للغة الواجهة الحالية، فالمقارنة بالترجمة مش بالنص الإنجليزي
        self.assertIn(vc.render(vc.msg(SUSPECT_SENTENCE)), app.statuses,
                      "the person was told nothing: %r" % (app.statuses,))
        self.assertTrue(any("Automatic next steps skipped" in line for line in self.logs),
                        self.logs)
        # ومفيش ملف مترجم جنب التفريغ
        self.assertEqual(sorted(path.name for path in self.out.iterdir()),
                         ["input.confidence.json", "input.srt", "input.txt"])
        # وآخر سطر في التشغيل ما بيقولش «تم» كأن الخطوات اتعملت
        app.finish()
        self.assertTrue(app.panels, "the run ended without a summary")
        self.assertIn(vc.render(vc.msg(SKIPPED_SUMMARY)), app.panels[-1])

    def test_the_tk_chain_still_runs_on_a_complete_transcript(self):
        self.use_complete_transcript()
        srt, txt, extras, lines = self.transcribe()
        self.assertEqual(qc.completeness_for(srt).get("verdict"), "ok",
                         "the run this test starts from is not a complete one")
        calls = self.chain_calls()
        app = self.app(auto_burn=True)

        app.after_transcribe(str(self.video), srt)

        self.assertEqual(calls, ["translate", "burn"],
                         "the chain did not run on a complete transcript: %r" % (calls,))
        self.assertFalse(app.tail_skipped)


if __name__ == "__main__":
    unittest.main()
