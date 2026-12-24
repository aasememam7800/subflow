# -*- coding: utf-8 -*-
"""The audio formats the app offers, end to end through its own process_one.

video_clean.AUDIO_EXTS offers eight extensions and the drop gate accepts every
one of them, but only .wav had ever been run through the pipeline. A container
ffmpeg cannot open fails at the extraction step, and a user reads that as "the
app does not work" rather than as "this format was never tried".

These tests call the real process_one. The only stand-in is the transcriber,
because a shard must not download a model: what is proven here is the path a
format takes (extension gate -> ffmpeg extraction -> the audio the transcriber
is handed -> SRT and TXT), not the model's accuracy. The speech is two seconds
cut from e2e/arabic-sample.mp3, the recording the Windows e2e job already uses,
so the input is real speech rather than a tone.
"""
import os
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import video_clean as vc

SPEECH = ROOT / "e2e" / "arabic-sample.mp3"
CLIP_SECONDS = 2

# Each format with the encoder it needs and the settings a user's own file
# would have: 128 kbit/s for the lossy pair, lossless for flac.
FORMATS = {
    ".mp3": ("libmp3lame", ["-c:a", "libmp3lame", "-b:a", "128k"]),
    ".m4a": ("aac", ["-c:a", "aac", "-b:a", "128k"]),
    ".flac": ("flac", ["-c:a", "flac"]),
}

# The extension list the drop gate, the picker and the folder watch all read.
OFFERED = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma")


def _exe(name):
    return vc.tool_path(name) or ""


def _run(command):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError("command failed: %s\n%s"
                             % (" ".join(command), done.stdout[-2000:]))
    return done.stdout


def encoder_names():
    """The encoders this ffmpeg can write; empty when there is no ffmpeg."""
    ffmpeg = _exe("ffmpeg")
    if not ffmpeg:
        return set()
    names = set()
    for line in _run([ffmpeg, "-hide_banner", "-encoders"]).splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 6 and parts[0][0] in "VAS":
            names.add(parts[1])
    return names


def duration(path):
    probe = _exe("ffprobe")
    if not probe:
        return 0.0
    text = _run([probe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", str(path)])
    return float(text.strip().splitlines()[0])


class _Segment:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text
        self.no_speech_prob = 0.20
        self.avg_logprob = -0.40
        self.compression_ratio = 1.20


class AudioInputFormats(unittest.TestCase):
    """One test per format, so a missing encoder skips by name and not silently."""

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        (self.home / "work").mkdir()
        (self.home / "output").mkdir()
        self.log = []
        self.handed = []
        patcher = mock.patch.multiple(
            vc, APP_DATA=str(self.home), WORK_DIR=str(self.home / "work"),
            OUT_DIR=str(self.home / "output"), RUN_LOG=str(self.home / "run.log"),
            log=self.log.append)
        patcher.start()
        self.addCleanup(patcher.stop)
        whisper = types.ModuleType("faster_whisper")
        whisper.WhisperModel = self._model
        modules = mock.patch.dict(sys.modules, {"faster_whisper": whisper})
        modules.start()
        self.addCleanup(modules.stop)
        self.settings = dict(quality="small", device="cpu", language="auto",
                             demucs=False, timing="fast", word_times=True,
                             clean_video=False, audio_only=False, denoise=False,
                             skip_silence=False, model_by_language=False)
        self.job = {"cancel": threading.Event(), "proc": None}

    # ---------------------------------------------------------- the stand-in
    def _model(self, name, **kwargs):
        return types.SimpleNamespace(transcribe=self._transcribe)

    def _transcribe(self, path, **kwargs):
        """Record the audio the app decoded, and how long it turned out to be."""
        self.handed.append((str(path), duration(path)))
        info = types.SimpleNamespace(duration=CLIP_SECONDS,
                                     duration_after_vad=CLIP_SECONDS,
                                     language="ar", language_probability=0.90)
        return iter([_Segment(0.2, 1.6, "اختبار الصيغ")]), info

    # ------------------------------------------------------------- the media
    def _require(self, ext):
        if not _exe("ffmpeg"):
            self.skipTest("needs ffmpeg")
        encoder = FORMATS[ext][0]
        if encoder not in encoder_names():
            self.skipTest("this ffmpeg has no %s encoder" % encoder)

    def _master(self):
        """Two seconds of speech as PCM: the one source every format comes from."""
        target = self.home / "speech.wav"
        _run([_exe("ffmpeg"), "-y", "-loglevel", "error", "-ss", "2",
              "-t", str(CLIP_SECONDS), "-i", str(SPEECH), "-ac", "1", "-ar", "44100",
              "-c:a", "pcm_s16le", str(target)])
        return target

    def _clip(self, ext):
        target = self.home / ("clip" + ext)
        _run([_exe("ffmpeg"), "-y", "-loglevel", "error", "-i", str(self._master())]
             + FORMATS[ext][1] + [str(target)])
        return target

    # -------------------------------------------------------- the real path
    def _through_process_one(self, ext):
        self._require(ext)
        source = self._clip(ext)
        self.assertIn(ext, vc.INPUT_EXTS, "the drop gate would refuse %s" % ext)
        self.assertTrue(vc.is_audio(str(source)))
        input_seconds = duration(source)
        self.assertAlmostEqual(input_seconds, CLIP_SECONDS, delta=0.10)

        srt, txt, extras, rows = vc.process_one(
            str(source), self.settings, self.job,
            lambda text: None, lambda *args, **kwargs: None)

        self.assertTrue(srt and os.path.exists(srt), "no subtitle file for %s" % ext)
        subtitle = Path(srt).read_text(encoding="utf-8")
        self.assertRegex(subtitle, r"\A1\n\d\d:\d\d:\d\d,\d\d\d --> \d\d:\d\d:\d\d,\d\d\d\n",
                         "the subtitle for %s is not an SRT cue" % ext)
        self.assertTrue(txt and os.path.exists(txt), "no transcript file for %s" % ext)
        self.assertIn("اختبار", Path(txt).read_text(encoding="utf-8"))
        self.assertGreaterEqual(rows, 1)

        # The transcriber is handed the audio ffmpeg decoded from this
        # container, and it is the whole clip rather than its first moment.
        self.assertEqual(len(self.handed), 1, "the transcriber was called %d times"
                         % len(self.handed))
        decoded, decoded_seconds = self.handed[0]
        self.assertEqual(os.path.basename(decoded), "audio.wav")
        # كل تشغيل بقى ليه فولدره جوّه work، فالمكان الثابت اللي بيتأكد هنا هو
        # إن الصوت جوّه فولدر التشغيل بتاعه، مش إنه في جذر work
        work = str(self.home / "work")
        self.assertTrue(decoded.startswith(work + os.sep),
                        "the transcriber was handed a file outside the work folder: %s" % decoded)
        self.assertEqual(os.path.dirname(os.path.dirname(decoded)),
                         os.path.join(work, vc.RUNS_DIR_NAME))
        self.assertAlmostEqual(decoded_seconds, input_seconds, delta=0.15,
                               msg="%s decoded to %.2f s of %.2f s"
                                   % (ext, decoded_seconds, input_seconds))

        failures = [line for line in self.log
                    if "failed" in line.lower() or "did not produce" in line.lower()]
        self.assertEqual(failures, [], "a step reported a failure for %s: %s"
                                       % (ext, failures))

    def test_mp3_goes_end_to_end(self):
        self._through_process_one(".mp3")

    def test_m4a_goes_end_to_end(self):
        self._through_process_one(".m4a")

    def test_flac_goes_end_to_end(self):
        self._through_process_one(".flac")

    def test_the_gate_accepts_every_extension_the_app_offers(self):
        """The gate, the picker and the folder watch all read INPUT_EXTS."""
        for ext in OFFERED:
            self.assertIn(ext, vc.INPUT_EXTS)
            self.assertTrue(vc.is_audio("clip" + ext), ext)
