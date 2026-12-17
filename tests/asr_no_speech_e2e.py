"""Opt-in real Whisper small + FFmpeg regression. See tests/asr-no-speech.md."""
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Exact bytes from the acceptance run's checkout, not local re-encodes.
ACCEPTANCE_SHA256 = {
    "music_only": "cb72b7896ff07a26619e2ec8a67f785c87f7dce40bc2d8311adf3348bfd9a30d",
    "sports": "b93338b0732da3111fc8e6d96222515d43996c1a96d894c46036c52770d15f6a",
    "silence": "b7280c08ee812bf0b8dc8553c8fbbb5062d610feb059bd1a6de3926ef92209f4",
    "applause": "2d0d869c44029eab405868ff3ab3d219f314cfe997ec8a546e78eb6f0e2616ad",
    "beat": "f9dbfa511730bd12269bf7a4a336d7f71c9e6070d48900158607d34f450e269e",
    "noise": "bb115a5788298a66e3f7a8deaa294d5e084eb9a5ac32bc81ec20c52f89178463",
}


class NoSpeechPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import video_clean as vc
        import engine
        import i18n
        import subtitles
        cls.vc, cls.engine, cls.i18n, cls.subtitles = vc, engine, i18n, subtitles
        cls.sources = Path(os.environ["SUBFLOW_ASR_FIXTURES"]).resolve()
        cls.model = os.environ.get("SUBFLOW_ASR_SMALL_MODEL", "small")
        cls.demucs = os.environ.get("SUBFLOW_ASR_DEMUCS") == "1"
        cls.ffmpeg = vc.tool_path("ffmpeg")
        if not cls.ffmpeg or not vc.tool_path("ffprobe"):
            raise RuntimeError("The opted-in ASR regression needs FFmpeg and ffprobe")
        if cls.demucs and not vc.demucs_available():
            raise RuntimeError("Demucs was requested but is not installed")
        if not importlib.util.find_spec("faster_whisper"):
            raise RuntimeError("The opted-in ASR regression needs faster-whisper")
        folder = tempfile.TemporaryDirectory(prefix="subflow-asr-")
        cls.addClassCleanup(folder.cleanup)
        cls.inputs = Path(folder.name)
        exact_root = os.environ.get("SUBFLOW_ASR_SENTINEL_FIXTURES")
        if exact_root:
            for name, expected in ACCEPTANCE_SHA256.items():
                source = Path(exact_root) / (name + ".mp4")
                if not source.is_file():
                    raise RuntimeError("Missing acceptance fixture: " + str(source))
                actual = hashlib.sha256(source.read_bytes()).hexdigest()
                if actual != expected:
                    raise RuntimeError("Wrong SHA-256 for the acceptance fixture: " + str(source))
                shutil.copyfile(source, cls.inputs / ("acceptance-" + name + ".mp4"))
        needed = ["sintel.webm", "pamgaea.mp3", "fluidscape.mp3", "odyssey.mp3",
                  "jfk.wav", "whisper.wav", "hello.ogg"]
        for name in needed:
            if not (cls.sources / name).is_file():
                raise RuntimeError("Missing ASR fixture: " + str(cls.sources / name))

        def ff(out, *args):
            result = cls.inputs / out
            subprocess.run([cls.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                            *map(str, args), str(result)], check=True)
            return result

        sintel, beat, bed, cinema, jfk, whisper, hello = [cls.sources / n for n in needed]
        for name, start, length in (("credits", 845, 12), ("dialogue", 106, 31)):
            ff(name + ".mp4", "-ss", start, "-i", sintel, "-t", length,
               "-c:v", "libx264", "-c:a", "aac")
        ff("silence.mp4", "-f", "lavfi", "-i", "color=c=black:s=320x240",
           "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", 5,
           "-c:v", "libx264", "-c:a", "aac")
        for name, start, source in (("beat", 26, beat), ("bed", 15, bed), ("cinema", 12, cinema)):
            ff(name + ".wav", "-ss", start, "-i", source, "-t", 12)
        line = ff("sintel-line.wav", "-ss", 106.55, "-i", sintel, "-t", 2.8, "-vn")
        ff("distant.wav", "-i", line, "-af", "volume=-24dB,lowpass=f=3400,aecho=0.8:0.85:45|90:0.23|0.10")
        ff("hello.wav", "-i", hello, "-af", "adelay=350:all=1,apad", "-t", 2)
        ff("hello-tail.mp4", "-f", "lavfi", "-i", "color=c=black:s=320x240",
           "-i", hello, "-af", "adelay=100:all=1,apad", "-t", 10,
           "-c:v", "libx264", "-c:a", "aac")
        ff("mostly-music.wav", "-ss", 26, "-i", beat, "-i", line, "-filter_complex",
           "[0:a]atrim=duration=18,volume=0.055[m];[1:a]volume=4,adelay=8000:all=1[s];"
           "[m][s]amix=inputs=2:duration=first:normalize=0")
        ff("separation-rescue.wav", "-ss", 28, "-i", beat, "-i", line, "-filter_complex",
           "[0:a]atrim=duration=7,volume=0.45[m];[1:a]adelay=1500:all=1[s];"
           "[m][s]amix=inputs=2:duration=first:normalize=0")
        shutil.copyfile(whisper, cls.inputs / "whisper.wav")
        jfk_line = ff("jfk-line.wav", "-ss", 2.84, "-i", jfk, "-t", 8.16)
        ff("loud-bed.wav", "-ss", 26, "-i", beat, "-i", jfk_line, "-filter_complex",
           "[0:a]atrim=duration=12,volume=0.8[m];[1:a]adelay=1500:all=1[s];"
           "[m][s]amix=inputs=2:duration=first:normalize=0")

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="subflow-output-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.out = root / "out"
        self.log = root / "run.log"
        test_paths = mock.patch.multiple(self.vc, APP_DATA=str(root), OUT_DIR=str(self.out),
                                         WORK_DIR=str(root / "work"), RUN_LOG=str(self.log))
        test_paths.start()
        self.addCleanup(test_paths.stop)
        previous = self.i18n.language()
        self.i18n.set_language("en")
        self.addCleanup(self.i18n.set_language, previous)

    def _settings(self, **options):
        return dict(dict(quality=self.model, device="cpu", language="auto", word_times=True,
                         denoise=True, demucs=self.demucs, auto_flow=True, auto_translate_to="ar"),
                    **options)

    def _logs(self, expect_demucs=True):
        result = self.log.read_text(encoding="utf-8")
        if self.demucs and expect_demucs:
            self.assertNotIn("Music separation failed", result)
            self.assertNotIn("did not produce the separated file", result)
            self.assertNotIn("Music separation is not installed", result)
            self.assertRegex(result, r"-i [^\n]+vocals\.wav")
        return result

    def _run(self, media):
        settings = self._settings()
        statuses = []
        srt, txt, extras, count = self.engine.process_one(
            str(self.inputs / media), settings, self.engine.new_job(),
            lambda status: statuses.append(self.vc.render(status)), lambda *args: None)
        return srt, txt, extras, count, statuses, self._logs()

    def _assert_no_speech(self, *names):
        from subflow_qt.worker import TranscribeWorker, set_renderer
        set_renderer(self.engine.render)
        self.addCleanup(set_renderer, None)
        media = [self.inputs / name for name in names]
        worker = TranscribeWorker(self.engine, list(map(str, media)), self._settings())
        done, failed, status, summary = [], [], [], []
        worker.file_done.connect(lambda *args: done.append(args))
        worker.file_failed.connect(lambda *args: failed.append(args))
        worker.status.connect(status.append)
        worker.all_done.connect(lambda *args: summary.append(args))
        # A spy around the real next step proves it isn't reached. No fake ASR, VAD,
        # preprocessing or transcription worker is used.
        with mock.patch.object(self.engine, "auto_after", wraps=self.engine.auto_after) as auto:
            worker.run()
        auto.assert_not_called()
        self.assertEqual(failed, [])
        self.assertEqual(summary, [(False, 0, 0)])
        self.assertEqual([r[:4] for r in done], [(str(name), "", "", 0) for name in media])
        self.assertTrue(all(r[4]["state"] == "no_speech" for r in done))
        self.assertEqual(status.count("No speech found in this file"), len(media))
        self.assertEqual(list(self.out.iterdir()), [])
        return self._logs(expect_demucs=names not in (("silence.mp4",), ("acceptance-silence.mp4",)))

    def test_credits_skip_automatic_arabic_translation(self):
        log = self._assert_no_speech("credits.mp4")
        if not self.demucs:
            self.assertIn("No-speech guard: dropped", log)

    def test_instrumental_beat_skips_automatic_arabic_translation(self):
        self._assert_no_speech("beat.wav")

    def test_ambient_music_skips_automatic_arabic_translation(self):
        self._assert_no_speech("bed.wav")

    def test_cinematic_music_skips_automatic_arabic_translation(self):
        self._assert_no_speech("cinema.wav")

    def test_digital_silence_skips_automatic_arabic_translation(self):
        self._assert_no_speech("silence.mp4")

    def test_acceptance_music_only_does_not_reach_translation(self):
        self._assert_no_speech("acceptance-music_only.mp4")

    def test_acceptance_sports_does_not_reach_translation(self):
        self._assert_no_speech("acceptance-sports.mp4")

    def test_acceptance_silence_stays_empty(self):
        self._assert_no_speech("acceptance-silence.mp4")

    def test_acceptance_applause_stays_empty(self):
        self._assert_no_speech("acceptance-applause.mp4")

    def test_acceptance_beat_stays_empty(self):
        self._assert_no_speech("acceptance-beat.mp4")

    def test_acceptance_noisy_market_keeps_real_arabic_speech(self):
        srt, _, _, count, _, _ = self._run("acceptance-noise.mp4")
        self.assertGreater(count, 0)
        self.assertEqual(self.vc.LAST_DETECTED, "ar")
        self.assertRegex(Path(srt).read_text(encoding="utf-8"), r"[\u0600-\u06ff]")

    def test_short_greeting_with_long_silent_tail_survives(self):
        srt, _, _, count, _, _ = self._run("hello-tail.mp4")
        self.assertEqual(count, 1)
        (start, end, text), = self.subtitles.read_subs(srt)
        self.assertGreaterEqual(start, 0)
        self.assertLessEqual(end, 1.5)
        self.assertRegex(text.lower(), r"\bhello\b")

    def test_real_dialogue_with_a_score_survives(self):
        srt, _, _, count, _, _ = self._run("dialogue.mp4")
        self.assertGreater(count, 0)
        text = Path(srt).read_text(encoding="utf-8").lower()
        self.assertIn("dark past", text)
        self.assertIn("searching for someone", text)

    def test_only_the_one_sentence_in_mostly_music_is_kept(self):
        srt, _, _, count, _, _ = self._run("mostly-music.wav")
        self.assertEqual(count, 1)
        (start, end, text), = self.subtitles.read_subs(srt)
        self.assertGreaterEqual(start, 7.5)
        self.assertLessEqual(end, 11.5)
        normalized = re.sub(r"[^a-z ]", "", text.lower())
        if self.demucs:
            # A random shift can change a word; assert a single on-target cue,
            # not perfect transcription on the already-known speech interval.
            self.assertRegex(normalized, r"^this blade has a dark \w+$")
        else:
            self.assertEqual(normalized, "this blade has a dark past")

    def test_short_and_loud_bed_speech_survive(self):
        for name, expected in (("hello.wav", "hello"), ("loud-bed.wav", "you can do for your country")):
            with self.subTest(name=name):
                srt, _, _, count, _, _ = self._run(name)
                self.assertGreater(count, 0)
                self.assertIn(expected, Path(srt).read_text(encoding="utf-8").lower())

    def test_whisper_and_simulated_distant_speaker_survive(self):
        for track, expected in (("whisper.wav", "can kick"), ("distant.wav", "dark past")):
            with self.subTest(name=track):
                srt, _, _, count, _, log = self._run(track)
                self.assertGreater(count, 0)
                self.assertIn(expected, Path(srt).read_text(encoding="utf-8").lower())
                if not self.demucs:
                    self.assertIn("retrying without denoise", log)

    def test_demucs_can_recover_speech_the_raw_vad_misses(self):
        if not self.demucs:
            self.skipTest("requires real Demucs; set SUBFLOW_ASR_DEMUCS=1")
        srt, _, _, count, _, _ = self._run("separation-rescue.wav")
        self.assertEqual(count, 1)
        # Demucs's random shift can change the exact words; this regression is
        # about not deleting the actual timed speech cue, not word error rate.
        (start, end, text), = self.subtitles.read_subs(srt)
        self.assertGreaterEqual(start, 1.25)
        self.assertLessEqual(end, 5.0)
        self.assertIn("blade has", text.lower())


def main(argv):
    """Fail on missing fixtures, zero execution or an incomplete run."""
    if not os.environ.get("SUBFLOW_ASR_FIXTURES"):
        print("No acoustic tests ran: set SUBFLOW_ASR_FIXTURES to the fixture directory.",
              file=sys.stderr)
        return 1

    loader = unittest.defaultTestLoader
    available = loader.getTestCaseNames(NoSpeechPipelineTests)
    if os.environ.get("SUBFLOW_ASR_DEMUCS") != "1":
        available = [name for name in available
                     if name != "test_demucs_can_recover_speech_the_raw_vad_misses"]
    if not os.environ.get("SUBFLOW_ASR_SENTINEL_FIXTURES"):
        available = [name for name in available if not name.startswith("test_acceptance_")]
    selected = argv or available
    invalid = sorted(set(selected) - set(available))
    if not selected or invalid or len(set(selected)) != len(selected):
        print("No acoustic tests ran: select distinct methods available in this mode. "
              "Unknown or unavailable: %s. Available: %s."
              % (", ".join(invalid) or "none", ", ".join(available)), file=sys.stderr)
        return 1

    expected = os.environ.get("SUBFLOW_ASR_EXPECT_CASES")
    if expected is not None and expected != str(len(selected)):
        print("No acoustic tests ran: scheduling requires %s cases, but selected %d."
              % (expected, len(selected)), file=sys.stderr)
        return 1

    suite = unittest.TestSuite(NoSpeechPipelineTests(name) for name in selected)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    executed = result.testsRun - len(result.skipped)
    if executed == 0:
        print("No acoustic tests ran.", file=sys.stderr)
    elif executed != len(selected):
        print("Incomplete acoustic run: executed %d of %d selected tests."
              % (executed, len(selected)), file=sys.stderr)
    else:
        print("Acoustic tests executed: %d of %d." % (executed, len(selected)))
    return 0 if executed == len(selected) and executed > 0 and result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
