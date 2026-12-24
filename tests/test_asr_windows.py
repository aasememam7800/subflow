"""Where a file gets cut so each window can be transcribed in its own language.

A file that switches between two languages cannot be transcribed in one language
throughout, and the model decides one language per call. So the audio is cut into
windows and each window is transcribed with the language heard in it. These are
the three pieces that decide where the cuts go and what happens to the text at a
seam; the transcription path itself uses them.

The tests enter at the functions the transcription path will call, with the
numbers it will pass: the duration it knows, and the silent spans the VAD gives.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import tkstub  # noqa: E402

tkstub.install()

import qc  # noqa: E402


class PlanWindowsTests(unittest.TestCase):
    def test_without_silence_the_file_is_cut_every_window_with_an_overlap(self):
        windows = qc.plan_windows(70)

        self.assertGreater(len(windows), 1)
        self.assertEqual(windows[0][0], 0.0)
        self.assertEqual(windows[-1][1], 70)
        for start, end in windows:
            self.assertLessEqual(end - start, qc.WINDOW_SECONDS + qc.SEAM_OVERLAP + 0.001,
                                 "a window ran longer than the limit: %r" % ((start, end),))
        # الكلمة اللي على الحد بتتسمع في النافذتين
        for previous, following in zip(windows, windows[1:]):
            self.assertLess(following[0], previous[1], "the cut left a gap")

    def test_a_silence_long_enough_is_where_the_cut_lands(self):
        windows = qc.plan_windows(70, [(31, 33)])

        self.assertEqual(windows[0][1], 32.0, "the cut ignored the silence at 31-33 s")
        self.assertEqual(windows[1][0], 32.0, "the next window did not start at the cut")

    def test_a_silence_too_short_to_cut_in_is_left_alone(self):
        # 200 ms صمت: القطع فيه بيقطع كلمة، فبيتجاهل
        windows = qc.plan_windows(70, [(31, 31.2)])

        self.assertEqual(windows[0][1], qc.WINDOW_SECONDS + qc.SEAM_OVERLAP,
                         "a 200 ms silence was used as a cut")

    def test_a_silence_near_the_start_does_not_make_a_tiny_window(self):
        windows = qc.plan_windows(70, [(31, 33), (34, 36)])

        # النافذة الأخيرة بتاخد اللي فاضل، مهما كان قصير
        for start, end in windows[:-1]:
            self.assertGreaterEqual(end - start, qc.WINDOW_SECONDS * 0.2,
                                    "a window shorter than the shortest useful one: %r"
                                    % ((start, end),))

    def test_a_file_shorter_than_one_window_is_one_window(self):
        self.assertEqual(qc.plan_windows(12), [(0.0, 12.0)])

    def test_no_duration_is_no_windows(self):
        self.assertEqual(qc.plan_windows(0), [])
        self.assertEqual(qc.plan_windows(None), [])


class SeamTests(unittest.TestCase):
    def test_the_repeated_words_at_the_seam_are_dropped(self):
        previous = "we were talking about the report"
        following = "about the report and then we left"

        self.assertEqual(qc.seam_overlap_words(previous, following), 3)
        self.assertEqual(qc.drop_seam_repeat(previous, following), "and then we left")

    def test_nothing_is_dropped_when_the_words_do_not_repeat(self):
        self.assertEqual(qc.drop_seam_repeat("the end of one", "a different start"),
                         "a different start")

    def test_the_comparison_ignores_case(self):
        self.assertEqual(qc.drop_seam_repeat("Hello There", "hello there my friend"),
                         "my friend")

    def test_a_repeat_longer_than_the_limit_is_not_half_dropped(self):
        """تكرار أطول من السقف ما بيتعرفش، والنص المكرر بيفضل بدل ما يتشال غلط.

        السقف 12 كلمة: تكرار 14 كلمة بيسيب سطر مكرر، وده أرخص من إني أمسح
        كلام حقيقي. الحالة دي في حدود الفرع مش في الاختبار بس.
        """
        words = ["word%d" % index for index in range(14)]
        previous = " ".join(words)
        following = " ".join(words + ["tail"])

        self.assertEqual(qc.seam_overlap_words(previous, following), 0)
        self.assertEqual(qc.drop_seam_repeat(previous, following), following)


class SplitRowTests(unittest.TestCase):
    def test_a_cue_across_the_boundary_becomes_two_cues_with_their_own_times(self):
        halves = qc.split_row_at((0.0, 4.0, "one two three four"), 2.0)

        self.assertEqual(halves, [(0.0, 2.0, "one two"), (2.0, 4.0, "three four")])

    def test_a_cue_that_does_not_touch_the_boundary_is_left_alone(self):
        self.assertEqual(qc.split_row_at((0.0, 2.0, "one two"), 3.0),
                         [(0.0, 2.0, "one two")])

    def test_a_single_word_across_the_boundary_keeps_its_text_on_the_first_half(self):
        halves = qc.split_row_at((0.0, 4.0, "hello"), 2.0)

        self.assertEqual(halves, [(0.0, 2.0, "hello"), (2.0, 4.0, "")])


if __name__ == "__main__":
    unittest.main()
