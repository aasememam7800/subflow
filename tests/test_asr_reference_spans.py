# -*- coding: utf-8 -*-
"""المرجع بيوصف الكلام، مش الملف.

العيب: كل مقطع مرجعي كان بيبدأ من أول ملف الـutterance وينتهي بآخره، فالملف
اللي فيه صمت قبل الكلام كان بيخلّي الكي بتاعنا «متأخر» بمقدار الصمت ده. على
slots الـmsa كان المتوسط +454 مللي، بيتغيّر من 0 لـ1200 مللي بين المقاطع،
وكلهم موجبين - وده اللي بيبيّن إنه مش إزاحة ثابتة في الكود.

الباب: بناء المرجع في make_set.py. الاختبار بيسأل عن الحدّين اللي بيتكتبوا في
refs/<id>.txt، على ملف صنعناه بإيدينا: صمت 0.5، نغمة 2.0، صمت 0.5.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASR_EVAL = os.path.join(HERE, "tests", "asr-eval")
if ASR_EVAL not in sys.path:
    sys.path.insert(0, ASR_EVAL)

import build_set  # noqa: E402
import make_set  # noqa: E402

HAVE_FFMPEG = shutil.which("ffmpeg") is not None


def build(folder, pieces):
    """يبني wav من قطع (نوع، مدة) ويقول مدته."""
    paths = []
    for index, (kind, seconds) in enumerate(pieces):
        path = os.path.join(folder, "p%d.wav" % index)
        source = ("anullsrc=r=16000:cl=mono" if kind == "silence"
                  else "sine=frequency=440:duration=%s:sample_rate=16000" % seconds)
        subprocess.check_call(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                               "-f", "lavfi", "-i", source, "-t", str(seconds),
                               "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", path])
        paths.append(path)
    listing = os.path.join(folder, "list.txt")
    with open(listing, "w", encoding="utf-8") as handle:
        for path in paths:
            handle.write("file '%s'\n" % path)
    target = os.path.join(folder, "clip.wav")
    subprocess.check_call(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                           "-f", "concat", "-safe", "0", "-i", listing,
                           "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", target])
    duration = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", target]).decode().strip())
    return target, duration


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg is not on this machine")
class TheReferenceDescribesTheSpeechTest(unittest.TestCase):
    def test_a_lead_in_and_a_tail_are_both_trimmed(self):
        with tempfile.TemporaryDirectory() as folder:
            path, duration = build(folder, [("silence", 0.5), ("tone", 2.0), ("silence", 0.5)])
            onset, tail = make_set.speech_span(path, duration)
            self.assertAlmostEqual(0.5, onset, delta=0.08,
                                   msg="the reference starts at %.3f, and the speech starts at 0.5"
                                       % onset)
            self.assertAlmostEqual(2.5, tail, delta=0.08,
                                   msg="the reference ends at %.3f, and the speech ends at 2.5"
                                       % tail)

    def test_a_file_with_no_silence_keeps_its_whole_span(self):
        with tempfile.TemporaryDirectory() as folder:
            path, duration = build(folder, [("tone", 2.0)])
            self.assertEqual((0.0, duration), make_set.speech_span(path, duration))

    def test_a_lead_in_only_is_trimmed_at_the_start(self):
        with tempfile.TemporaryDirectory() as folder:
            path, duration = build(folder, [("silence", 0.6), ("tone", 1.5)])
            onset, tail = make_set.speech_span(path, duration)
            self.assertAlmostEqual(0.6, onset, delta=0.08)
            self.assertAlmostEqual(duration, tail, delta=0.08)

    def test_a_file_ffmpeg_cannot_read_keeps_its_whole_span(self):
        # الصمت الكامل مش حالة نادرة في corpus، والرجوع للمدى الكامل هو
        # السلوك القديم - آمن، ومش تخمين في النص.
        with tempfile.TemporaryDirectory() as folder:
            missing = os.path.join(folder, "not-there.wav")
            self.assertEqual((0.0, 7.0), make_set.speech_span(missing, 7.0))

    def test_the_threshold_is_written_down_rather_than_inherited(self):
        self.assertEqual("-35dB", make_set.SILENCE_NOISE)
        self.assertEqual(0.2, make_set.SILENCE_MIN)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg is not on this machine")
class EverySlotWritesTheSpeechTest(unittest.TestCase):
    """الباني التاني بيكتب المرجع بنفس القاعدة.

    الـmsa والـenglish والـnoise بيتبنوا من build_set.py مش من make_set.py،
    وكانوا لسه بيكتبوا (0.0, length) - فالمرجع هناك فضل بيوصف الملف، وده اللي
    خلّى إزاحة البداية على الـmsa تفضل +454 مللي بعد ما الاتنين التانيين اتصلحوا.
    """

    def write(self, folder, segments, audio=None):
        target = os.path.join(folder, "ref.txt")
        build_set.write_reference(target, segments, audio=audio)
        with open(target, encoding="utf-8") as handle:
            return [line.split("\t") for line in handle.read().splitlines() if line]

    def test_a_reference_written_for_a_clip_starts_at_the_speech(self):
        with tempfile.TemporaryDirectory() as folder:
            path, duration = build(folder, [("silence", 0.5), ("tone", 2.0), ("silence", 0.5)])
            rows = self.write(folder, [(0.0, duration, "hello")], audio=path)
            self.assertEqual(1, len(rows), rows)
            self.assertAlmostEqual(500, int(rows[0][0]), delta=80,
                                   msg="the reference starts at %s and the speech at 500 ms"
                                       % rows[0][0])
            self.assertAlmostEqual(2500, int(rows[0][1]), delta=80,
                                   msg="the reference ends at %s and the speech ends at 2500 ms"
                                       % rows[0][1])

    def test_without_a_clip_the_whole_span_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = self.write(folder, [(0.0, 3.0, "hello")])
            self.assertEqual([["0", "3000", "hello"]], rows)

    def test_a_segment_that_is_entirely_silence_is_dropped(self):
        with tempfile.TemporaryDirectory() as folder:
            path, duration = build(folder, [("silence", 0.5), ("tone", 2.0), ("silence", 0.5)])
            rows = self.write(folder, [(0.0, 0.2, "noise")], audio=path)
            self.assertEqual([], rows,
                             "a segment that contains no speech was written anyway: %r" % (rows,))

    def test_both_builders_share_one_rule(self):
        self.assertIs(make_set.speech_span, build_set.speech_span,
                      "the two builders have separate copies of the rule again")


if __name__ == "__main__":
    unittest.main()
