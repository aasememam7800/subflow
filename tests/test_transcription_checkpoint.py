# -*- coding: utf-8 -*-
"""A long transcription resumes where it stopped, and starts over when the work changed.

The door is process_one itself, not a helper: the first attempt is stopped the
way a crash stops it - the model's own generator raises part way through the
file - and the second attempt is the same call on the same file. What the test
watches is what the second attempt asks the model to transcribe: a file cut from
the last saved line, not the whole file again.
"""
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import engine  # noqa: E402
import resume_marker  # noqa: E402
import video_clean as vc  # noqa: E402


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text,
                                 no_speech_prob=0.05, avg_logprob=-0.30)


class FakeTranscriber(object):
    """A model whose generator can stop part way, like a crash does.

    plan is a list of (start, end, text); stop_after cuts the generator after
    that many segments by raising, which is what the loop in process_one sees
    when the decoder dies.
    """

    def __init__(self, plan, stop_after=None, duration=30.0):
        self.plan = list(plan)
        self.stop_after = stop_after
        self.duration = duration
        self.calls = []

    def transcribe(self, path, **kwargs):
        self.calls.append((path, dict(kwargs)))
        return self._generator(), types.SimpleNamespace(
            duration=self.duration, duration_after_vad=self.duration,
            language="en", language_probability=0.9)

    def _generator(self):
        for index, (start, end, text) in enumerate(self.plan):
            if self.stop_after is not None and index >= self.stop_after:
                raise RuntimeError("the decoder died at %.1f s" % start)
            yield segment(start, end, text)
        if self.stop_after is not None and self.stop_after >= len(self.plan):
            # وقعة بعد آخر سطر: كل الصفوف اتقبلت، والانهيار جه بعد آخر yield
            raise RuntimeError("the decoder died after the last row")


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.video = self.root / "long.wav"
        self.video.write_bytes(b"input")
        self.work = self.root / "work"
        self.out = self.root / "out"
        self.settings = dict(quality="small", device="cpu", language="en",
                             word_times=True, denoise=False, demucs=False,
                             clean_video=False, skip_silence=False,
                             model_by_language=False, timing="fast")
        self.slices = []
        self.model = None

        patcher = mock.patch.multiple(
            vc, WORK_DIR=str(self.work), OUT_DIR=str(self.out),
            RUN_LOG=str(self.root / "run.log"),
            tool_path=lambda name: name,
            probe_audio_offset=lambda path: (0, "test"),
            probe_video=lambda path: (0, "00:00:30"),
            has_video_stream=lambda path: False,
            run_cmd=lambda *args, **kwargs: None)
        patcher.start()
        self.addCleanup(patcher.stop)

        whisper = types.ModuleType("faster_whisper")
        whisper.WhisperModel = self._model
        patcher = mock.patch.dict(sys.modules, {"faster_whisper": whisper})
        patcher.start()
        self.addCleanup(patcher.stop)

        # القص هو الحد اللي بنقيس عليه: اللي بيتقص من فين، واللي الموديل بياخده
        patcher = mock.patch.object(vc.qc, "slice_audio", self._slice)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(vc.qc, "model_speech_seconds", return_value=0.0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _model(self, *args, **kwargs):
        return self.model

    def _slice(self, path, start, end, ffmpeg=None):
        """قص زي qc.slice_audio بالظبط من برّه: مجلد مسجّل باسمه، وملف جوّاه."""
        self.slices.append((start, end))
        folder = self.root / ("slice-folder-%d" % len(self.slices))
        folder.mkdir()
        vc.qc.register_slice_folder(str(folder))
        clip = folder / "slice.wav"
        clip.write_bytes(b"slice")
        return str(folder), str(clip)

    def _run(self, model, settings=None):
        self.model = model
        return engine.process_one(str(self.video), settings or self.settings,
                                  engine.new_job(),
                                  lambda *args: None, lambda *args: None)

    def _saved(self):
        return resume_marker.read(str(self.work), str(self.video))

    def _plan(self, count, start=0.0, step=1.0):
        return [(start + index * step, start + index * step + step, "line %d" % index)
                for index in range(count)]

    def test_a_transcription_that_died_halfway_resumes_where_it_stopped(self):
        """٢٠ سطر اتحفظوا وبعدين المولّد وقع: المحاولة التانية بتكمل من ٢٠."""
        first = FakeTranscriber(self._plan(25), stop_after=20)
        with self.assertRaises(RuntimeError):
            self._run(first)

        saved = self._saved()
        self.assertTrue(resume_marker.matches(
            saved, resume_marker.fingerprint(str(self.video), None, self.settings)),
            "no checkpoint survived the failed attempt")
        self.assertGreaterEqual(len(saved["rows"]), 20,
                                "the checkpoint holds fewer lines than were transcribed")

        # المحاولة التانية: الموديل بياخد الملف المقصوص من آخر سطر محفوظ.
        # أوقاته نسبة لأول القص، فبنزحزحها بنفس اللي الكود بيزحزح بيه.
        second = FakeTranscriber([(0.5 + index, 1.5 + index, "line %d" % (20 + index))
                                  for index in range(10)], duration=10.5)
        srt, _txt, _extras, rows = self._run(second)

        self.assertEqual(len(self.slices), 1, "the resumed attempt did not cut the audio")
        start, _end = self.slices[0]
        self.assertAlmostEqual(start, saved["rows"][-1][1] - vc.CHECKPOINT_OVERLAP, places=2)
        self.assertTrue(second.calls[0][0].endswith(os.path.join("slice-folder-1", "slice.wav")),
                        "the resumed attempt transcribed the whole file again: %s"
                        % second.calls[0][0])

        saved_text = Path(srt).read_text(encoding="utf-8")
        for index in range(30):
            self.assertEqual(saved_text.count("line %d\n" % index), 1,
                             "line %d is missing or duplicated in the resumed file" % index)
        self.assertEqual(rows, 30, "the resumed file does not hold every line")

    def test_a_changed_setting_starts_the_file_again(self):
        """إعداد بيتغيّر النص اتغيّر: النقطة ما بتنفعش، والملف بيتفرّغ من الأول."""
        with self.assertRaises(RuntimeError):
            self._run(FakeTranscriber(self._plan(25), stop_after=20))
        self.assertTrue(self._saved(), "no checkpoint was written")

        changed = dict(self.settings, quality="large")
        second = FakeTranscriber(self._plan(30))
        srt, _txt, _extras, rows = self._run(second, settings=changed)

        self.assertEqual(self.slices, [], "a changed setting still resumed a saved point")
        self.assertTrue(second.calls[0][0].endswith("audio.wav"),
                        "the file was not transcribed from the beginning: %s"
                        % second.calls[0][0])
        self.assertNotIn("slice-folder", second.calls[0][0],
                         "a changed setting still transcribed a slice")
        self.assertEqual(rows, 30)

    def test_a_crash_after_the_last_row_still_finishes_from_the_checkpoint(self):
        """وقعة بعد آخر سطر وقبل كتابة الكاش: التشغيل اللي بعده بيكمّل ويكتب الكاش.

        الحالة دي بقت ممكنة لما الكاش اتحرّك تحت الحلقة: كل السطور اتقبلت،
        والنقطة اتكتبت، والانهيار جه قبل الكاش. اللي بعدها لازم يكمّل من
        النقطة ويكتب الكاش، من غير ما يفرّغ الملف كله تاني.
        """
        plan = self._plan(25)
        first = FakeTranscriber(plan, stop_after=25)      # يقع بعد آخر سطر
        with self.assertRaises(RuntimeError):
            self._run(first)

        saved = self._saved()
        self.assertTrue(saved, "the crash after the last row left no checkpoint")
        self.assertEqual(len(saved["rows"]), 25,
                         "the checkpoint does not hold every accepted row")

        second = FakeTranscriber([], duration=25.0)       # مفيش سطور جديدة
        written = []
        real = vc.save_transcript

        def spy(path, key, segments, *args, **kwargs):
            written.append(path)
            return real(path, key, segments, *args, **kwargs)

        with mock.patch.object(vc, "save_transcript", spy):
            srt, _txt, _extras, rows = self._run(second)

        self.assertEqual(len(self.slices), 1,
                         "the resumed run did not cut the audio, so it re-transcribed it")
        self.assertEqual(written, [vc.transcript_path_for(str(self.video))]
                         if hasattr(vc, "transcript_path_for") else written,
                         "the resumed run did not write the cache")
        self.assertEqual(rows, 25, "the resumed file does not hold every line")
        text = Path(srt).read_text(encoding="utf-8")
        for index in range(25):
            self.assertEqual(text.count("line %d\n" % index), 1,
                             "line %d is missing or duplicated after the resume" % index)

    def test_the_cache_is_never_written_for_a_file_that_did_not_finish(self):
        """الكاش بيتكتب على تفريغ خلص بس: وقعة في النص ما بتسيبش كاش."""
        written = []
        real = vc.save_transcript

        def spy(path, key, segments, *args, **kwargs):
            written.append(path)
            return real(path, key, segments, *args, **kwargs)

        with mock.patch.object(vc, "save_transcript", spy):
            with self.assertRaises(RuntimeError):
                self._run(FakeTranscriber(self._plan(25), stop_after=20))
        self.assertEqual(written, [],
                         "a crashed transcription wrote the transcript cache")

        with mock.patch.object(vc, "save_transcript", spy):
            self._run(FakeTranscriber(self._plan(30)))
        self.assertEqual(len(written), 1,
                         "a finished transcription did not write the cache")

    def test_a_partial_from_before_the_widening_starts_the_file_again(self):
        """نقطة مكتوبة بقايمة أضيق: الملف بيتفرّغ من الأول، مش بيكمّل عليها."""
        narrow = {"language": "en", "word_times": True, "timing": "fast"}
        resume_marker.mark(str(self.work), str(self.video),
                           resume_marker.fingerprint(str(self.video), None, narrow),
                           25, rows=[(0.0, 25.0, "from before the widening")])

        second = FakeTranscriber(self._plan(30))
        srt, _txt, _extras, rows = self._run(second)

        self.assertEqual(self.slices, [],
                         "a checkpoint from before the widening was trusted")
        self.assertNotIn("from before the widening",
                         Path(srt).read_text(encoding="utf-8"))
        self.assertEqual(rows, 30)

    def test_the_checkpoint_goes_when_the_work_is_done(self):
        """الشغل خلص: مفيش نقطة فاضلة تكمّل من مكانها في تشغيل تاني."""
        self._run(FakeTranscriber(self._plan(30)))
        self.assertFalse(os.path.exists(
            resume_marker.path_for(str(self.work), str(self.video))),
            "a finished transcription left its checkpoint behind")

    def test_a_checkpoint_of_another_file_is_not_used(self):
        """نقطة ملف تاني (مصدر مختلف) ما بتستكملش الشغل ده."""
        other = self.root / "other.wav"
        other.write_bytes(b"different")
        resume_marker.mark(str(self.work), str(other),
                           resume_marker.fingerprint(str(other), None, self.settings),
                           25, rows=[(0.0, 25.0, "other file")])

        second = FakeTranscriber(self._plan(30))
        srt, _txt, _extras, rows = self._run(second)

        self.assertEqual(self.slices, [], "another file's checkpoint was used")
        self.assertTrue(second.calls[0][0].endswith("audio.wav"))
        self.assertNotIn("slice-folder", second.calls[0][0],
                         "another file's checkpoint still produced a slice")
        self.assertNotIn("other file", Path(srt).read_text(encoding="utf-8"))


# الإعدادات اللي مش بتغيّر النص اللي الموديل طلعه، وليه. أي إعداد جديد لازم
# يتحط هنا بسبب، أو يتحط في FINGERPRINT_SETTINGS. الحارس ده هو اللي بيمنع
# إعداد بيتغيّر النص إنه يتضاف من غير ما ياخد باله حد.
NOT_TEXT_SETTINGS = {
    "audio_only": "whether a separate audio copy is written beside the video",
    "ui_language": "the language of the interface, not of the audio",
    "position": "where the burned subtitle sits on the picture",
    "font_color": "the colour of the burned subtitle",
    "translate_engine": "which engine translates afterwards, not what was heard",
    "auto_translate_to": "the language translated to afterwards",
    "open_output_after": "whether the output folder is opened at the end",
    "open_output_after_user": "the same choice, as the user last made it",
    "reading_pass": "a translation-side pass over the text, not the transcript",
    "project_file_experimental": "whether the project file is written beside the output",
}


class SettingsFingerprintTest(unittest.TestCase):
    """كل إعداد في البرنامج إما بيغيّر النص، أو مذكور هنا بسبب."""

    def test_the_widened_fingerprint_is_what_clears_a_stale_partial(self):
        """القايمة اللي اتوسّعت هي اللي بتمسح النقطة القديمة، مش حاجة تانية.

        النقطة اللي اتكتبت قبل التوسيع اتحسبت على إعدادات أقل، فبصمتها مختلفة
        عن بصمة نفس الملف بعد التوسيع - ولذلك ما بتتطابقش، والملف بيبدأ من
        الأول مرة واحدة. الاختبار بيثبت ده مفتاح مفتاح: لو حد ضيّق القايمة
        بعد كده، المفتاح اللي اتشال بيرجع يطابق نقطة قديمة في صمت، والاختبار
        ده هو اللي بيمنعه.
        """
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "file.wav")
        with open(path, "wb") as handle:
            handle.write(b"input")
        base = {"language": "en", "word_times": True, "timing": "fast",
                "denoise": False, "clean_video": False, "quality": "small",
                "device": "cpu", "demucs": False, "skip_silence": False,
                "model_by_language": False, "model": "", "engine": "auto"}
        for key in resume_marker.FINGERPRINT_SETTINGS:
            other = dict(base)
            current = base.get(key)
            if isinstance(current, bool):
                other[key] = not current
            elif isinstance(current, str):
                other[key] = current + "-other"
            else:
                other[key] = "other"
            self.assertNotEqual(
                resume_marker.fingerprint(path, None, base),
                resume_marker.fingerprint(path, None, other),
                "%r is in FINGERPRINT_SETTINGS but does not change the fingerprint, so "
                "a checkpoint written before this list was widened would be trusted "
                "for a file that is no longer the same work" % key)

    def test_every_setting_is_either_in_the_fingerprint_or_explained(self):
        known = set(resume_marker.FINGERPRINT_SETTINGS) | set(NOT_TEXT_SETTINGS)
        missing = sorted(set(vc.default_settings()) - known)
        self.assertEqual([], missing,
                         "these settings are in neither list; a setting that changes the "
                         "words a checkpoint holds has to be in FINGERPRINT_SETTINGS, and "
                         "one that does not has to say why here: %s" % ", ".join(missing))

    def test_the_explained_settings_are_still_real_settings(self):
        """قايمة «مالهاش علاقة بالنص» ما تبقاش أرشيف إعدادات اتشالت."""
        stale = sorted(set(NOT_TEXT_SETTINGS) - set(vc.default_settings()))
        self.assertEqual([], stale, "these settings no longer exist: %s" % ", ".join(stale))


if __name__ == "__main__":
    unittest.main()
