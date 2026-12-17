# -*- coding: utf-8 -*-
"""تصدير واستيراد القاموس وذاكرة الترجمة: أزواج حقيقية ترجع زي ما دخلت."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import memory_io  # noqa: E402

PAIRS = [("SubFlow", "سب فلو"), ("cue", "سطر"), ("burn-in", "حرق")]


class CsvTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def path(self, name):
        return os.path.join(self.folder, name)

    def test_csv_round_trip_keeps_arabic(self):
        target = self.path("g.csv")
        self.assertEqual(memory_io.write_glossary(target, PAIRS), 3)
        self.assertEqual(memory_io.read_glossary(target), PAIRS)

    def test_tsv_round_trip(self):
        target = self.path("g.tsv")
        memory_io.write_glossary(target, PAIRS)
        self.assertEqual(memory_io.read_glossary(target), PAIRS)

    def test_written_file_opens_in_excel_with_a_bom(self):
        target = self.path("g.csv")
        memory_io.write_glossary(target, PAIRS)
        with open(target, "rb") as handle:
            self.assertTrue(handle.read(3) == b"\xef\xbb\xbf")

    def test_a_header_line_is_skipped(self):
        target = self.path("g.csv")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("source,target\nSubFlow,سب فلو\n")
        self.assertEqual(memory_io.read_glossary(target), [("SubFlow", "سب فلو")])

    def test_semicolon_files_and_extra_columns(self):
        target = self.path("g.csv")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("SubFlow;سب فلو;اسم\n")
        self.assertEqual(memory_io.read_glossary(target), [("SubFlow", "سب فلو")])

    def test_a_windows_arabic_encoding_still_reads(self):
        target = self.path("g.csv")
        with open(target, "wb") as handle:
            handle.write("SubFlow,سب فلو\n".encode("cp1256"))
        self.assertEqual(memory_io.read_glossary(target), [("SubFlow", "سب فلو")])

    def test_empty_rows_and_duplicates_are_dropped(self):
        target = self.path("g.csv")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("SubFlow,سب فلو\n\n,بلا أصل\nSubFlow,سب فلو\ncue,سطر\n")
        self.assertEqual(memory_io.read_glossary(target), PAIRS[:1] + PAIRS[1:2])

    def test_a_missing_file_is_a_clear_error(self):
        with self.assertRaises(memory_io.MemoryIOError):
            memory_io.read_glossary(self.path("nothing.csv"))


class TmxTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_tmx_round_trip(self):
        target = os.path.join(self.folder, "tm.tmx")
        self.assertEqual(
            memory_io.write_tm(target, PAIRS, "en", "ar"), 3)
        self.assertEqual(memory_io.read_tm(target), PAIRS)

    def test_tmx_carries_the_language_codes(self):
        target = os.path.join(self.folder, "tm.tmx")
        memory_io.write_tm(target, PAIRS[:1], "en", "ar")
        with open(target, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn('xml:lang="en"', text)
        self.assertIn('xml:lang="ar"', text)
        self.assertIn('version="1.4"', text)

    def test_tmx_with_more_than_two_languages_takes_the_first_pair(self):
        target = os.path.join(self.folder, "three.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<tmx version="1.4"><body><tu>'
                '<tuv xml:lang="en"><seg>cue</seg></tuv>'
                '<tuv xml:lang="ar"><seg>سطر</seg></tuv>'
                '<tuv xml:lang="fr"><seg>réplique</seg></tuv>'
                '</tu></body></tmx>')
        self.assertEqual(memory_io.read_tm(target), [("cue", "سطر")])

    def test_entities_and_markup_in_a_segment_are_text_not_tags(self):
        target = os.path.join(self.folder, "entities.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<tmx version="1.4"><body><tu>'
                '<tuv xml:lang="en"><seg>a &lt;b&gt; &amp; c</seg></tuv>'
                '<tuv xml:lang="ar"><seg>أ &lt;ب&gt;</seg></tuv>'
                '</tu></body></tmx>')
        self.assertEqual(memory_io.read_tm(target), [("a <b> & c", "أ <ب>")])

    def test_a_broken_tmx_is_a_clear_error(self):
        target = os.path.join(self.folder, "broken.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("<tmx><body>")
        with self.assertRaises(memory_io.MemoryIOError):
            memory_io.read_tm(target)

    def test_a_file_that_is_not_tmx_is_refused(self):
        target = os.path.join(self.folder, "other.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("<html></html>")
        with self.assertRaises(memory_io.MemoryIOError):
            memory_io.read_tm(target)


class MergeTests(unittest.TestCase):
    def test_import_appends_and_never_overwrites_what_the_user_has(self):
        text = "SubFlow=ترجمتي أنا\n"
        merged, added = memory_io.merge_glossary_text(
            text, [("SubFlow", "سب فلو"), ("cue", "سطر")])
        self.assertEqual(added, 1)
        self.assertIn("SubFlow=ترجمتي أنا", merged)
        self.assertIn("cue=سطر", merged)
        self.assertNotIn("SubFlow=سب فلو", merged)

    def test_the_same_file_twice_adds_nothing_the_second_time(self):
        first, added = memory_io.merge_glossary_text("", PAIRS)
        self.assertEqual(added, 3)
        second, again = memory_io.merge_glossary_text(first, PAIRS)
        self.assertEqual(again, 0)
        self.assertEqual(second, first)

    def test_comments_and_blank_lines_survive(self):
        merged, added = memory_io.merge_glossary_text(
            "# أسماء\n\nSubFlow=سب فلو\n", [("cue", "سطر")])
        self.assertEqual(added, 1)
        self.assertTrue(merged.startswith("# أسماء"))

    def test_a_duplicate_inside_one_file_is_added_once(self):
        merged, added = memory_io.merge_glossary_text(
            "", [("cue", "سطر"), ("cue", "سطر")])
        self.assertEqual(added, 1)
        self.assertEqual(merged.count("cue=سطر"), 1)


if __name__ == "__main__":
    unittest.main()
