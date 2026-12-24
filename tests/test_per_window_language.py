"""A file that changes language is transcribed in each language it is spoken in.

The model decides one language per call, so a file that starts in Arabic and
continues in English was transcribed in whichever language won the whole file.
Now the audio is cut into windows and each window's language is probed. Under
Auto, a file of 45 s or more is probed with a beam-1 transcription of every 30 s
window before the language decision is made, and that probe runs whether or not
the file turns out to be monolingual; only when it finds more than one language
is the file transcribed per window. Short inputs and an explicit language keep
the old path and pay nothing extra.

This drives the real `process_one`, with ffmpeg and the model stubbed: the model
answers Arabic in the first window and English in the second, and repeats the
tail of the first window at the head of the second, the way an overlapping cut
does.
"""
import os
import re
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import tkstub  # noqa: E402

tkstub.install()

import video_clean as vc  # noqa: E402
import qc  # noqa: E402


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text,
                                 no_speech_prob=0.05, avg_logprob=-0.3,
                                 compression_ratio=1.2)


def window_start(path):
    """بداية النافذة من اسم المقطع اللي fake_slice عمله."""
    name = os.path.basename(str(path))
    if not name.startswith("slice_"):
        return 0.0
    return float(name[len("slice_"):].split(".")[0])


class MixedFileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "mixed.wav"
        self.video.write_bytes(b"input")
        self.out = self.root / "out"
        self.logs = []
        self.settings = dict(quality="small", device="cpu", language="auto", word_times=False,
                             denoise=False, demucs=False, auto_flow=False, auto_translate_to="off")

        def fake_ffmpeg(args, *unused, **kwargs):
            Path(args[-1]).write_bytes(b"audio" * 100)

        patcher = mock.patch.multiple(
            vc, WORK_DIR=str(self.root / "work"), OUT_DIR=str(self.out),
            RUN_LOG=str(self.root / "run.log"), tool_path=lambda name: name,
            probe_audio_offset=lambda path: (0, "test"),
            probe_video=lambda path: (0, "00:01:00"),
            duration_seconds=lambda text: 60.0,
            has_video_stream=lambda path: False, run_cmd=fake_ffmpeg,
            log=lambda text: self.logs.append(str(text)))
        patcher.start()
        self.addCleanup(patcher.stop)

        self.calls = []
        patcher = mock.patch.object(qc, "slice_audio", self.fake_slice)
        patcher.start()
        self.addCleanup(patcher.stop)

        whisper = types.ModuleType("faster_whisper")
        whisper.__path__ = []
        whisper.WhisperModel = self.model
        audio = types.ModuleType("faster_whisper.audio")
        audio.decode_audio = mock.Mock(side_effect=lambda path: Path(path).read_bytes())
        vad = types.ModuleType("faster_whisper.vad")
        vad.get_speech_timestamps = mock.Mock(return_value=[])
        patcher = mock.patch.dict(sys.modules, {whisper.__name__: whisper,
                                                audio.__name__: audio,
                                                vad.__name__: vad})
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_slice(self, path, start, end, ffmpeg=None):
        # نفس عقد slice_audio: المجلد بيتسجل عند الإنشاء، واللي بياخده بيمسحه
        folder = tempfile.mkdtemp(prefix="subflow-slice-")
        qc.register_slice_folder(folder)
        clip = os.path.join(folder, "slice_%05.1f.wav" % start)
        Path(clip).write_bytes(b"slice")
        return folder, clip

    def model(self, *args, **kwargs):
        return types.SimpleNamespace(transcribe=self.transcribe)

    def transcribe(self, path, **options):
        start = window_start(path)
        language = "ar" if start < 20 else "en"
        self.calls.append((start, bool(options.get("without_timestamps"))))
        info = types.SimpleNamespace(language=language, language_probability=0.9,
                                     duration=31.0, duration_after_vad=31.0)
        if options.get("without_timestamps"):
            return iter([]), info
        if language == "ar":
            found = [segment(0.0, 5.0, "مرحبا بالعالم"),
                     segment(5.0, 9.0, "the end of one")]
        else:
            found = [segment(0.0, 4.0, "the end of one and then we left"),
                     segment(4.0, 8.0, "second line here")]
        return iter(found), info

    def run_once(self):
        job = {"cancel": threading.Event(), "proc": None}
        return vc.process_one(str(self.video), self.settings, job,
                              lambda text: None, lambda *args, **kwargs: None)

    def srt_text(self):
        written = sorted(self.out.glob("*.srt"))
        self.assertTrue(written, "no subtitle was written")
        return written[0].read_text(encoding="utf-8")

    def test_a_file_that_changes_language_is_transcribed_in_both(self):
        self.run_once()

        text = self.srt_text()
        self.assertIn("مرحبا بالعالم", text, "the Arabic window was lost")
        self.assertIn("second line here", text, "the English window was lost")
        # الأوقات مطلقة: مقاطع النافذة التانية بتبدأ عند ٣٠ ثانية
        self.assertIn("00:00:30,000", text,
                      "the second window's times were not moved to the file's clock")
        # والتكرار على الحد اتشال، مش سطر مكرر
        self.assertEqual(text.count("the end of one"), 1,
                         "the repeated words at the seam were kept: %r" % (text,))
        self.assertIn("and then we left", text)
        self.assertTrue(any("changes language across 2 window" in line for line in self.logs),
                        self.logs)

    def test_a_cue_that_runs_past_the_boundary_does_not_overlap_the_next_window(self):
        """النافذتين بيتداخلوا ثانية، والسطر اللي بيعدي الحد ما بيعملش تراكب في SRT."""

        def overlapping(path, **options):
            start = window_start(path)
            language = "ar" if start < 20 else "en"
            self.calls.append((start, bool(options.get("without_timestamps"))))
            info = types.SimpleNamespace(language=language, language_probability=0.9,
                                         duration=31.0, duration_after_vad=31.0)
            if options.get("without_timestamps"):
                return iter([]), info
            if language == "ar":
                return iter([segment(0.0, 10.0, "مرحبا بالعالم"),
                             segment(20.0, 31.0, "the end of one")]), info
            return iter([segment(0.0, 4.0, "the end of one and then we left"),
                         segment(4.0, 20.0, "second line here")]), info

        self.transcribe = overlapping
        self.run_once()

        cues = re.findall(r"(\d\d):(\d\d):(\d\d),(\d\d\d) --> (\d\d):(\d\d):(\d\d),(\d\d\d)",
                          self.srt_text())
        self.assertGreaterEqual(len(cues), 3, "the run wrote too few cues to judge: %r" % (cues,))

        def seconds(parts):
            hours, minutes, secs, millis = (int(part) for part in parts)
            return hours * 3600 + minutes * 60 + secs + millis / 1000.0

        spans = [(seconds(cue[0:4]), seconds(cue[4:8])) for cue in cues]
        for (start, end), (next_start, next_end) in zip(spans, spans[1:]):
            self.assertLessEqual(end, next_start + 0.001,
                                 "two cues overlap in the subtitle: %r" % (spans,))

    def test_the_language_of_each_line_is_written_beside_the_subtitle(self):
        """الترجمة بعدين بتقرا لغات السطور من التقرير، فلازم تتكتب فيه."""
        self.run_once()

        srt = str(sorted(self.out.glob("*.srt"))[0])
        pairs = qc.cue_languages(srt)
        self.assertEqual([language for _start, language in pairs], ["ar", "ar", "en", "en"],
                         "the per-line languages did not reach the confidence report")
        rows = [[0.0, 5.0, "a"], [5.0, 9.0, "b"], [30.0, 34.0, "c"], [34.0, 38.0, "d"]]
        self.assertEqual(qc.languages_for_rows(rows, pairs), ["ar", "ar", "en", "en"])
        # نفس العدد بترتيب مختلف: الربط ببداية السطر ما بيغلطش لغة سطر بسطر
        self.assertEqual(qc.languages_for_rows(list(reversed(rows)), pairs),
                         ["en", "en", "ar", "ar"],
                         "the languages were paired by position, not by the cue's own start")

    def test_the_dominant_language_is_the_one_translation_and_burn_still_use(self):
        self.run_once()

        self.assertIn(vc.LAST_DETECTED, ("ar", "en"))
        self.assertTrue(any("Dominant language for translation and burn" in line
                            for line in self.logs), self.logs)

    def test_a_single_language_file_still_takes_the_old_path(self):
        """التفريغ نداء واحد زي الأول، لكن الفحص نفسه مش مجاني.

        كل نافذة بتتفشّر مرة زيادة للفحص، حتى لو الملف طلع بلغة واحدة:
        ملف ٦٠ ثانية = فحصين + تفريغ واحد. التكلفة دي مكتوبة هنا عشان
        ما تتوهش تاني.
        """
        original = self.transcribe

        def one_language(path, **options):
            start = window_start(path)
            language = "ar"
            self.calls.append((start, bool(options.get("without_timestamps"))))
            info = types.SimpleNamespace(language=language, language_probability=0.9,
                                         duration=60.0, duration_after_vad=60.0)
            if options.get("without_timestamps"):
                return iter([]), info
            # ملف 60 ثانية مغطى لآخره: التفريغ كامل، مش مبتور
            return iter([segment(0.0, 5.0, "مرحبا بالعالم"),
                         segment(5.0, 59.0, "كلام كتير لحد آخر الملف")]), info

        self.transcribe = one_language
        self.addCleanup(setattr, self, "transcribe", original)
        self.run_once()

        probes = [call for call in self.calls if call[1]]
        full_calls = [call for call in self.calls if not call[1]]
        self.assertEqual(len(full_calls), 1,
                         "a single-language file was transcribed more than once: %r"
                         % (self.calls,))
        self.assertEqual(full_calls[0][0], 0.0, "the one call was not the whole file")
        # والفحص اشتغل على كل نافذة: التكلفة الحقيقية، مش صفر
        self.assertEqual(len(probes), 2,
                         "the probe count does not match the two windows: %r" % (self.calls,))
        self.assertEqual(vc.LAST_DETECTED, "ar")

    def test_a_failed_probe_slice_stops_the_file_instead_of_guessing(self):
        """لو نافذة الفحص مش اتقصت، الملف بيفشل بدل ما يطلع بلغة واحدة."""

        def failing_slice(path, start, end, ffmpeg=None):
            if start >= 20:
                return None
            return self.fake_slice(path, start, end, ffmpeg=ffmpeg)

        with mock.patch.object(qc, "slice_audio", failing_slice):
            with self.assertRaises(RuntimeError) as caught:
                self.run_once()

        key = ("Could not cut the audio at %.0f s to check its language; "
               "the file was not transcribed.")
        self.assertIn((vc.t(key) % 30).strip(), str(caught.exception).strip())
        self.assertFalse(sorted(self.out.glob("*.srt")),
                         "a transcript was written for a file whose language check failed")


if __name__ == "__main__":
    unittest.main()
