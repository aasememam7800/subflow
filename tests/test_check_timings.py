# -*- coding: utf-8 -*-
"""The timings comparator must notice a shard that never uploaded.

Each test shard writes `timings-shard-N.json` and uploads it. When a shard
produced no file, the upload used to warn and say nothing, the timings job
downloaded whatever arrived, and the comparator compared that remainder as if
it were the whole run - so a file nobody measured read as a file that matched.
These tests pin the fix: the comparator refuses a partial set when it is told how
many shards to expect, and it refuses a file that arrived but measured nothing -
an empty `files` map, or a name with no file behind it - because a count of file
names would let either stand in for a shard that matched. The old behaviour is
shown passing on the same partial set, which is the hole.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))

import check_timings  # noqa: E402


def committed_entries(count):
    """Entries copied straight out of the committed table, so only the count varies."""
    with open(check_timings.COMMITTED, encoding="utf-8") as handle:
        files = json.load(handle).get("files") or {}
    return dict(sorted(files.items())[:count])


class ShardCountTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.addCleanup(self._clean)

    def _clean(self):
        for name in os.listdir(self.directory):
            os.unlink(os.path.join(self.directory, name))
        os.rmdir(self.directory)

    def shard(self, number, entries):
        path = os.path.join(self.directory, "timings-shard-%d.json" % number)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"files": entries}, handle)
        return path

    def run_check(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_timings.main(list(argv))
        return code, out.getvalue()

    def four_parts(self, entries):
        """Split the entries across four shards, every one of them non-empty."""
        size = max(1, len(entries) // 4)
        items = list(entries.items())
        return [dict(items[index * size:(index + 1) * size]) for index in range(4)]

    def test_four_shards_with_expect_four_passes(self):
        parts = self.four_parts(committed_entries(8))
        paths = [self.shard(number, part)
                 for number, part in zip((1, 2, 3, 4), parts)]
        code, text = self.run_check("--expect", "4", *paths)
        self.assertEqual(0, code, text)

    def test_four_files_arrive_but_one_measured_nothing(self):
        """A valid file with an empty map is not a shard that matched.

        Counting file names lets this through: four files arrived, so the count
        is satisfied, and the shard that measured nothing reads as a shard whose
        files all matched their committed cost.
        """
        parts = self.four_parts(committed_entries(8))
        paths = [self.shard(1, parts[0]), self.shard(2, parts[1]),
                 self.shard(3, {}), self.shard(4, parts[3])]
        code, text = self.run_check("--expect", "4", *paths)
        self.assertEqual(1, code, text)
        self.assertIn("has no entries in its `files` map", text)
        self.assertIn("timings-shard-3.json", text)
        self.assertNotIn("shard timing files arrived", text)

    def test_a_shard_file_that_is_not_on_disk_does_not_count_as_arrived(self):
        """The name on the command line is not evidence the file measured anything."""
        parts = self.four_parts(committed_entries(8))
        paths = [self.shard(1, parts[0]), self.shard(2, parts[1]),
                 os.path.join(self.directory, "timings-shard-3.json"),
                 self.shard(4, parts[3])]
        code, text = self.run_check("--expect", "4", *paths)
        self.assertEqual(1, code, text)
        self.assertIn("could not be read", text)

    def test_two_shards_with_expect_four_fails_and_names_the_missing(self):
        entries = committed_entries(8)
        half = len(entries) // 2
        paths = [self.shard(1, dict(list(entries.items())[:half])),
                 self.shard(2, dict(list(entries.items())[half:]))]
        code, text = self.run_check("--expect", "4", *paths)
        self.assertEqual(1, code, text)
        self.assertIn("only 2 of 4 shard timing files arrived", text)
        self.assertIn("shards 3, 4", text)

    def test_the_same_partial_set_passes_without_the_expectation(self):
        """The old behaviour, kept as the demonstration of the hole."""
        entries = committed_entries(8)
        half = len(entries) // 2
        paths = [self.shard(1, dict(list(entries.items())[:half])),
                 self.shard(2, dict(list(entries.items())[half:]))]
        code, text = self.run_check(*paths)
        self.assertEqual(0, code, text)
        self.assertNotIn("shard timing files arrived", text)


if __name__ == "__main__":
    unittest.main()


class CeilingTests(unittest.TestCase):
    """السقف اللي بيقتل ملف لازم يتحاسب مع الجدول اللي بيسعّره.

    الرقمين كانوا منفصلين: الجدول كان بيسعّر `tests/test_qt_panels.py` بـ493.0
    ثانية والـworkflow بيدّي `--file-timeout 300`. مش عيب بيفشل كل يوم - عيب
    مستني: أول ملف محتاج وقته المسجّل بيتقتل بالاسم كل تشغيل، واللوج بيقول
    «timeout» فبيتقري كاختبار متذبذب.
    """

    def table(self, files, ceiling=300):
        return {"files": dict(files), "_file_ceiling_seconds": ceiling}

    def test_a_committed_cost_above_the_ceiling_is_refused(self):
        problems = check_timings.ceiling_problems(
            {"tests/test_qt_panels.py": 493.0}, 300, "--file-timeout 300")
        self.assertTrue(problems, "a cost of 493 s under a 300 s ceiling passed")
        self.assertIn("test_qt_panels.py", " ".join(problems))
        self.assertIn("493.0", " ".join(problems))

    def test_a_ceiling_that_does_not_follow_the_table_is_refused(self):
        """السقف بيتحسب من أغلى ملف: ١٠٠ × ١.٥ = ١٥٠، فـ١٢٠ سقف قديم."""
        problems = check_timings.ceiling_problems(
            {"tests/a.py": 100.0}, 120, "--file-timeout $ceiling")
        self.assertTrue(problems, "a 120 s ceiling over a 100 s file was accepted")
        self.assertIn("150", " ".join(problems))

    def test_the_workflow_must_read_the_ceiling_from_the_table(self):
        problems = check_timings.ceiling_problems(
            {"tests/a.py": 10.0}, 20, "--file-timeout 300")
        self.assertTrue(problems, "a literal ceiling in the workflow was accepted")
        self.assertIn("literal", " ".join(problems))
        self.assertIn("--print-ceiling", " ".join(problems))

    def test_a_derived_ceiling_is_the_heaviest_cost_plus_headroom(self):
        self.assertEqual(check_timings.derive_ceiling({"a": 100.0}), 150)
        self.assertEqual(check_timings.derive_ceiling({"a": 102.5}), 160)
        self.assertEqual(check_timings.derive_ceiling({}), 0)

    def test_a_missing_ceiling_is_refused_rather_than_ignored(self):
        problems = check_timings.ceiling_problems({"tests/a.py": 10.0}, None,
                                                  "--file-timeout 300")
        self.assertTrue(problems, "a table with no ceiling passed")

    def test_the_committed_table_and_the_workflow_agree(self):
        """الجدول الحقيقي والـworkflow الحقيقي: صفر مشاكل، وبالسقف ده."""
        with open(check_timings.COMMITTED, encoding="utf-8") as handle:
            table = json.load(handle)
        problems = check_timings.ceiling_problems(
            table.get("files") or {}, table.get("_file_ceiling_seconds"),
            check_timings.workflow_text())
        self.assertEqual(problems, [], problems)
        self.assertEqual(table["_file_ceiling_seconds"],
                         check_timings.derive_ceiling(table.get("files") or {}))
