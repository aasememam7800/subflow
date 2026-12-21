# -*- coding: utf-8 -*-
"""علامة الاستكمال: المخرج هو الحقيقة، والعلامة فهرس عليه."""
import json
import os
import tempfile
import unittest

import resume_marker


class MarkerTest(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        self.folder = tempfile.mkdtemp()
        self.source = os.path.join(self.folder, "movie.mp4")
        with open(self.source, "wb") as handle:
            handle.write(b"video")
        self.output = os.path.join(self.folder, "movie.srt")
        self.expected = resume_marker.fingerprint(
            self.source, self.output, {"language": "ar", "timing": "fast"})

    def marker_file(self):
        return resume_marker.path_for(self.state, self.output)

    def test_it_lives_in_the_state_directory_and_never_beside_the_output(self):
        resume_marker.mark(self.state, self.output, self.expected, 12)
        self.assertTrue(os.path.exists(self.marker_file()))
        self.assertFalse(os.path.exists(self.output + ".json"),
                         "a marker was written beside the user's file")
        self.assertEqual([], [name for name in os.listdir(self.folder)
                              if name.startswith("movie.srt")],
                         "something was written into the output folder")

    def test_a_marker_is_keyed_to_the_output_path(self):
        other = os.path.join(self.folder, "other.srt")
        self.assertNotEqual(resume_marker.path_for(self.state, self.output),
                            resume_marker.path_for(self.state, other))
        resume_marker.mark(self.state, self.output, self.expected, 12)
        self.assertEqual({}, resume_marker.read(self.state, other),
                         "one output read another output's marker")

    def test_a_corrupt_marker_reads_as_absent(self):
        with open(self.marker_file(), "w", encoding="utf-8") as handle:
            handle.write("{half a json")
        self.assertEqual({}, resume_marker.read(self.state, self.output))

    def test_a_marker_missing_a_field_reads_as_absent(self):
        with open(self.marker_file(), "w", encoding="utf-8") as handle:
            json.dump({"schema": resume_marker.SCHEMA, "cues": 3}, handle)
        self.assertEqual({}, resume_marker.read(self.state, self.output))

    def test_a_marker_from_another_schema_reads_as_absent(self):
        with open(self.marker_file(), "w", encoding="utf-8") as handle:
            json.dump({"schema": "other/v1", "fingerprint": self.expected, "cues": 3},
                      handle)
        self.assertEqual({}, resume_marker.read(self.state, self.output))

    def test_a_half_written_temp_file_never_becomes_a_marker(self):
        resume_marker.mark(self.state, self.output, self.expected, 7)
        with open(self.marker_file() + ".tmp", "w", encoding="utf-8") as handle:
            handle.write("{still writing")
        self.assertEqual(7, resume_marker.read(self.state, self.output)["cues"],
                         "a temp file was read as the marker")

    def test_the_marker_ahead_of_the_output_is_corrected_down_not_trusted(self):
        """العلامة بتدّعي ٦٢ والمخرج فيه ٤٠: نكمّل من ٤٠ والعلامة تتصحّح."""
        resume_marker.mark(self.state, self.output, self.expected, 62)
        start = resume_marker.settle(self.state, self.output,
                                     resume_marker.read(self.state, self.output),
                                     actual_cues=40, expected=self.expected)
        self.assertEqual(40, start, "the run resumed from what the marker claimed")
        self.assertEqual(40, resume_marker.read(self.state, self.output)["cues"],
                         "the marker was left claiming more than the output holds")

    def test_the_marker_behind_the_output_does_not_rewind_the_run(self):
        resume_marker.mark(self.state, self.output, self.expected, 10)
        start = resume_marker.settle(self.state, self.output,
                                     resume_marker.read(self.state, self.output),
                                     actual_cues=25, expected=self.expected)
        self.assertEqual(25, start, "the run went back to the marker instead of the output")

    def test_different_settings_start_clean_and_remove_the_stale_marker(self):
        resume_marker.mark(self.state, self.output, self.expected, 30)
        changed = resume_marker.fingerprint(
            self.source, self.output, {"language": "en", "timing": "fast"})
        start = resume_marker.settle(self.state, self.output,
                                     resume_marker.read(self.state, self.output),
                                     actual_cues=30, expected=changed)
        self.assertEqual(0, start, "a settings change resumed the old work")
        self.assertFalse(os.path.exists(self.marker_file()),
                         "the stale marker was left behind")

    def test_a_changed_source_size_starts_clean(self):
        resume_marker.mark(self.state, self.output, self.expected, 30)
        with open(self.source, "ab") as handle:
            handle.write(b"more")
        changed = resume_marker.fingerprint(
            self.source, self.output, {"language": "ar", "timing": "fast"})
        start = resume_marker.settle(self.state, self.output,
                                     resume_marker.read(self.state, self.output),
                                     actual_cues=30, expected=changed)
        self.assertEqual(0, start)
        self.assertFalse(os.path.exists(self.marker_file()))

    def test_a_finished_file_is_marked_complete(self):
        resume_marker.mark(self.state, self.output, self.expected, 40, complete=True)
        self.assertTrue(resume_marker.read(self.state, self.output)["complete"])

    def test_no_marker_means_start_clean(self):
        """مخرج موجود من غير علامة: مصدره مش معروف، فمش بنكمّل عليه."""
        self.assertEqual(0, resume_marker.settle(self.state, self.output, {}, 0,
                                                 expected=self.expected))
        self.assertEqual(0, resume_marker.settle(self.state, self.output, {}, 5,
                                                 expected=self.expected))


if __name__ == "__main__":
    unittest.main(verbosity=2)
