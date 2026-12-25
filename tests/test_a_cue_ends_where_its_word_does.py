# -*- coding: utf-8 -*-
"""الكارت بينتهي عند الكلمة اللي جوّه، وإلا عند السقف وبسبب مكتوب.

العيب: الكارت الطويل اللي جوّه كلمة واحدة. المدى جاي من محاذاة الموديل جوّه
قطعة VAD فضلت مفتوحة (vad_filter و word_timestamps مع faster-whisper 1.2.1)،
والدليل اللي كان يقدر يقوله إن الكلمة نفسها مبتاخدش المدى ده كان بيتقرا
وبعدين بيترمي: video_clean.py بيقرا word.start و word.end، و
subtitles.word_starts_for كان بيرجّع البدايات بس.

المطلوب: النهايات تفضل مع الكلمة من نفس القارئ، والكلمة تكون الدليل الوحيد
المسموح بيه لنهاية أطول من السقف، والكلمة اللي مش بتدعم المدى تخلّي الكارت
ينتهي عند السقف (حكم #352) والرفض يتكتب: الكارت، المدى اللي اتقال، المدى
اللي اتستخدم، والسبب - في السجل وفي تقرير الثقة.

البوابة: subtitles.reflow_with_source - الدالة اللي المحرك بيستخدمها - و
qc.spans_its_text_cannot_fill للفحص على اللي بيطلع.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import qc          # noqa: E402
import subtitles   # noqa: E402

CAP = subtitles.MAX_CUE_SECONDS
FLOOR = max(0.4, subtitles.limits_for("arabic")["min_seconds"])
LONG_SPAN = 139.55          # الكارت من التشغيل الحقيقي (tests/test_a_cue_ends_at_the_cap.py)
ONE_WORD = "نعم"


def reflow_with(rows, spans, notes=None):
    return subtitles.reflow_with_source(
        rows, "arabic", words=[[start for start, _end in row] for row in spans],
        word_spans=spans, notes=notes)


class TheEndsAreKeptWhereTheyAreRead(unittest.TestCase):
    def test_a_word_keeps_its_end(self):
        spans = subtitles.word_spans_for([[0.0, LONG_SPAN, ONE_WORD]], [(0.0, 0.4, ONE_WORD)])
        self.assertEqual(spans, [[(0.0, 0.4)]],
                         "the reader dropped the word's end: %r" % (spans,))

    def test_the_starts_reader_uses_the_same_reader(self):
        spans = subtitles.word_spans_for([[0.0, 3.0, "كلمة تانية"]],
                                         [(0.1, 0.5, "كلمة"), (0.6, 0.9, "تانية")])
        self.assertEqual(subtitles.word_starts_for([[0.0, 3.0, "كلمة تانية"]],
                                                   [(0.1, 0.5, "كلمة"), (0.6, 0.9, "تانية")]),
                         [[start for start, _end in spans[0]]],
                         "the starts and the spans came from two different readers")

    def test_a_row_with_no_word_clock_gets_no_spans(self):
        self.assertEqual(subtitles.word_spans_for([[0.0, LONG_SPAN, ONE_WORD]], []), [[]])

    def test_a_mismatched_row_gets_no_spans(self):
        self.assertEqual(subtitles.word_spans_for([[0.0, LONG_SPAN, "كلمة تانية"]],
                                                  [(0.1, 0.5, "كلمة")]), [[]],
                         "a row whose words do not match the clock took the clock anyway")


class ACueEndsWhereItsWordDoes(unittest.TestCase):
    def test_a_word_that_supports_its_end_ends_the_cue(self):
        notes = []
        rows, _sources = reflow_with([[0.0, LONG_SPAN, ONE_WORD]], [[(0.0, 0.4)]], notes)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0][1], FLOOR, places=3,
                               msg="the cue ran %.2f s on a word that ends at 0.4 s" % (rows[0][1],))
        self.assertEqual(notes, [], "a supported end was recorded as a refusal")

    def test_a_word_that_cannot_support_the_span_ends_at_the_cap_and_says_so(self):
        notes = []
        rows, _sources = reflow_with([[0.0, LONG_SPAN, ONE_WORD]], [[(0.0, LONG_SPAN)]], notes)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0][1], CAP, places=3, msg="the cue ran %.2f s" % (rows[0][1],))
        self.assertEqual(len(notes), 1, "the refusal was not recorded: %r" % (notes,))
        note = notes[0]
        self.assertEqual(set(note), {"start", "claimed_end", "used_end", "reason"},
                         "the note does not name cue, claimed span, used span and reason: %r" % (note,))
        self.assertAlmostEqual(note["claimed_end"], LONG_SPAN, places=2)
        self.assertAlmostEqual(note["used_end"], CAP, places=2)
        self.assertIn("no word can occupy", note["reason"])

    def test_without_a_word_clock_the_end_is_refused_and_said(self):
        notes = []
        rows, _sources = reflow_with([[0.0, LONG_SPAN, ONE_WORD]], [[]], notes)
        self.assertAlmostEqual(rows[0][1], CAP, places=3)
        self.assertEqual(len(notes), 1, "an unbacked end was kept without a note")
        self.assertIn("no word clock", notes[0]["reason"])

    def test_the_word_is_never_cut_or_dropped(self):
        notes = []
        rows, _sources = reflow_with([[0.0, LONG_SPAN, ONE_WORD]], [[(0.0, LONG_SPAN)]], notes)
        self.assertEqual([row[2] for row in rows], [ONE_WORD])

    def test_a_cue_the_text_can_fill_is_untouched(self):
        notes = []
        text = " ".join(["كلمة"] * 30)
        rows, _sources = reflow_with([[0.0, 4.0, text]], [[(0.0, 4.0)]], notes)
        self.assertEqual([row[1] for row in rows], [4.0])
        self.assertEqual(notes, [])


class NoExportClaimsASpanItsTextCannotFill(unittest.TestCase):
    def test_the_one_word_over_two_minutes_is_flagged(self):
        offenders = qc.spans_its_text_cannot_fill([[0.0, LONG_SPAN, ONE_WORD]], "arabic")
        self.assertEqual(len(offenders), 1, "the 139-second word passed the export check")
        self.assertEqual(offenders[0]["index"], 0)

    def test_a_capped_cue_is_not_flagged(self):
        self.assertEqual(qc.spans_its_text_cannot_fill([[0.0, CAP, ONE_WORD]], "arabic"), [])

    def test_a_cue_with_text_to_fill_it_is_not_flagged(self):
        text = " ".join(["كلمة"] * 30)
        self.assertEqual(qc.spans_its_text_cannot_fill([[0.0, 6.0, text]], "arabic"), [])

    def test_a_cue_that_still_holds_the_screen_is_flagged(self):
        text = " ".join(["كلمة"] * 200)
        self.assertEqual(len(qc.spans_its_text_cannot_fill([[0.0, 60.0, text]], "arabic")), 1,
                         "a 60-second cue passed the check")


if __name__ == "__main__":
    unittest.main(verbosity=2)
