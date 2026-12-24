"""Two names that were fixed, and overwrote the evidence underneath them.

Both of these are outputs whose whole job is to be evidence of a run: the
reading-pass CSV next to a subtitle, and the problem report the user sends us.
A fixed name means a second run writes over the first one's file without a word,
and the file that is left looks exactly like the only one that ever existed.

The tests enter where the app writes: `engine.quality_pass` for the CSV, which is
what the translation step calls, and `report.write` for the report, which is what
the menu item calls.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import report  # noqa: E402


def long_line():
    """سطر أطول من كارت، عشان تمريرة القراءة يبقى عندها حاجة تكتبها."""
    return [[0.0, 6.0, " ".join(["word"] * 40)]]


class ReadingPassReportNameTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = str(self.root / "clip_ar.srt")
        self.target_path = Path(self.target)
        self.target_path.write_text("", encoding="utf-8")

    def pass_once(self):
        return engine.quality_pass(long_line(), "latin", {"reading_pass": True},
                                   self.target)

    def test_a_second_reading_pass_does_not_overwrite_the_first_report(self):
        _rows, first = self.pass_once()
        self.assertTrue(first, "the reading pass wrote no report at all")
        self.assertTrue(os.path.exists(first))
        first_bytes = Path(first).read_bytes()
        self.assertTrue(first_bytes, "the first report is empty")

        _rows, second = self.pass_once()

        self.assertTrue(second, "the second reading pass wrote no report")
        self.assertNotEqual(os.path.abspath(first), os.path.abspath(second),
                            "the second pass wrote over the first report")
        self.assertEqual(Path(first).read_bytes(), first_bytes,
                         "the first report changed when the second one was written")
        self.assertTrue(Path(second).read_bytes())


class ReportFileNameTests(unittest.TestCase):
    def test_two_reports_in_the_same_second_do_not_overwrite_each_other(self):
        with tempfile.TemporaryDirectory() as folder:
            # نفس الاسم بالثانية: التقريرين بيتكتبوا في نفس اللحظة
            same = os.path.join(folder, "Mihbar-report-20261224-050000.txt")
            with mock.patch.object(report, "default_path", return_value=same):
                first = report.write()
                first_bytes = Path(first).read_bytes()
                self.assertTrue(first_bytes, "the first report is empty")
                second = report.write()

            self.assertNotEqual(os.path.abspath(first), os.path.abspath(second),
                                "the second report wrote over the first")
            self.assertTrue(os.path.exists(second))
            self.assertEqual(Path(first).read_bytes(), first_bytes,
                             "the first report changed when the second was written")
            self.assertTrue(Path(second).read_bytes())


if __name__ == "__main__":
    unittest.main()
