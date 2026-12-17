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

    def test_a_formula_in_a_term_is_written_as_text(self):
        # الخلية اللي بتبدأ بـ = + - @ أو تاب أو CR بتتشغّل كمعادلة في Excel،
        # فبنتأكد إن التصدير بيحطّ قدامها اقتباس واحد.
        pairs = [("=cmd|' /C calc'!A0", "x"), ("@SUM(1+1)", "y"),
                 ("-ish", "suffix"), ("+ve", "positive"),
                 ("\tleading tab", "z"), ("\rleading cr", "w")]
        target = self.path("formula.csv")
        memory_io.write_glossary(target, pairs)
        with open(target, encoding="utf-8-sig", newline="") as handle:
            rows = [row for row in __import__("csv").reader(handle)][1:]
        for (source, _), row in zip(pairs, rows):
            self.assertEqual(row[0], "'" + source)
        # اللي مش معادلة بيتكتب زي ما هو
        plain = self.path("plain.csv")
        memory_io.write_glossary(plain, [("cue", "سطر")])
        with open(plain, encoding="utf-8-sig") as handle:
            self.assertIn("cue,سطر", handle.read())

    def test_formula_terms_round_trip_unchanged(self):
        pairs = [("=cmd|' /C calc'!A0", "x"), ("@SUM(1+1)", "y"),
                 ("-ish", "suffix"), ("+ve", "positive"),
                 ("-5°", "خمسة تحت الصفر")]
        for name in ("formula.csv", "formula.tsv"):
            target = self.path(name)
            memory_io.write_glossary(target, pairs)
            self.assertEqual(memory_io.read_glossary(target), pairs, name)

    def test_a_term_that_really_starts_with_a_quote_is_kept(self):
        pairs = [("'=x", "a"), ("'hello", "b"), ("'", "c")]
        target = self.path("quotes.csv")
        memory_io.write_glossary(target, pairs)
        self.assertEqual(memory_io.read_glossary(target), pairs)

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


class RealWorldFileTests(unittest.TestCase):
    """ملفات زي اللي المستخدم بيجيبها فعلًا: Excel عربي، أدوات تانية، مسافات."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def path(self, name):
        return os.path.join(self.folder, name)

    def write_bytes(self, name, payload):
        with open(self.path(name), "wb") as handle:
            handle.write(payload)
        return self.path(name)

    def test_a_term_with_a_newline_survives_a_round_trip(self):
        pairs = [("سطر\nتاني", "two\nlines")]
        target = self.path("g.csv")
        memory_io.write_glossary(target, pairs)
        self.assertEqual(memory_io.read_glossary(target), pairs)

    def test_leading_and_trailing_spaces_are_kept_not_trimmed(self):
        pairs = [("  مسافة  ", "  spaced  ")]
        target = self.path("g.csv")
        memory_io.write_glossary(target, pairs)
        self.assertEqual(memory_io.read_glossary(target), pairs)

    def test_crlf_inside_a_quoted_field_survives(self):
        source = self.write_bytes(
            "mixed.csv",
            "\ufeff".encode("utf-8") + '"سطر\r\nجديد","a, b"\r\n'.encode("utf-8"))
        self.assertEqual(memory_io.read_glossary(source),
                         [("سطر\r\nجديد", "a, b")])

    def test_an_arabic_windows_cp1256_file_opens(self):
        source = self.write_bytes(
            "ar1256.csv", "SubFlow,سب فلو\r\ncue,سطر\r\n".encode("cp1256"))
        self.assertEqual(memory_io.read_glossary(source),
                         [("SubFlow", "سب فلو"), ("cue", "سطر")])

    def test_a_cp1252_file_with_typographic_quotes_stays_latin(self):
        source = self.write_bytes("q.csv", '“hello”,"say “yes”"\r\n'.encode("cp1252"))
        got = memory_io.read_glossary(source)
        self.assertEqual(got, [("“hello”", "say “yes”")])
        for pair in got:
            for cell in pair:
                self.assertFalse(any(0x0600 <= ord(ch) <= 0x06FF for ch in cell), cell)

    def test_a_spanish_cp1252_file_is_not_read_as_arabic(self):
        # 0xE1 في cp1252 «á» وفي cp1256 «ل»: نفس البايت، حرفين مختلفين
        source = self.write_bytes("es.csv", "España,niño\n".encode("cp1252"))
        self.assertEqual(memory_io.read_glossary(source), [("España", "niño")])

    def test_excel_unicode_text_export_utf16_opens(self):
        payload = ("\ufeff".encode("utf-16-le") +
                   "SubFlow\tسب فلو\r\ncue\tسطر\r\n".encode("utf-16-le"))
        source = self.write_bytes("u16.tsv", payload)
        self.assertEqual(memory_io.read_glossary(source),
                         [("SubFlow", "سب فلو"), ("cue", "سطر")])

    def test_a_single_column_file_imports_nothing(self):
        source = self.write_bytes("one.csv", "SubFlow\ncue\n".encode("utf-8"))
        self.assertEqual(memory_io.read_glossary(source), [])

    def test_an_empty_file_imports_nothing(self):
        source = self.write_bytes("empty.csv", b"")
        self.assertEqual(memory_io.read_glossary(source), [])

    def test_duplicates_differing_only_in_case_are_one_term(self):
        source = self.write_bytes("dup.tsv", "SubFlow\tسب فلو\nsubflow\tنسخة\n".encode("utf-8"))
        self.assertEqual(len(memory_io.read_glossary(source)), 1)

    def test_a_tsv_field_is_written_without_quotes(self):
        target = self.path("out.tsv")
        memory_io.write_pairs(target, [("SubFlow", "سب فلو")])
        with open(target, "rb") as handle:
            lines = handle.read().decode("utf-8-sig").splitlines()
        self.assertEqual(lines[1], "SubFlow\tسب فلو")


class TmxLanguageTests(unittest.TestCase):
    """ملف TMX من أداة تانية: الترتيب مش دليل، واللغة هي الدليل."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def write(self, name, text):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_target_first_with_a_header_srclang_is_not_reversed(self):
        path = self.write("d.tmx",
            '<?xml version="1.0" encoding="utf-8"?><tmx version="1.4">'
            '<header srclang="en"/><body><tu>'
            '<tuv xml:lang="ar-EG"><seg>سطر</seg></tuv>'
            '<tuv xml:lang="en"><seg>cue</seg></tuv>'
            '</tu></body></tmx>')
        self.assertEqual(memory_io.read_tm(path), [("cue", "سطر")])

    def test_plain_lang_attributes_are_read_and_an_arabic_source_is_kept(self):
        path = self.write("lang.tmx",
            '<?xml version="1.0" encoding="utf-8"?><tmx version="1.4">'
            '<header srclang="ar"/><body><tu>'
            '<tuv lang="en"><seg>cue</seg></tuv>'
            '<tuv lang="ar"><seg>سطر</seg></tuv>'
            '</tu></body></tmx>')
        self.assertEqual(memory_io.read_tm(path), [("سطر", "cue")])

    def test_mixed_pairs_are_refused_instead_of_relabeling_a_target(self):
        path = self.write("mixed.tmx",
            '<tmx><header srclang="en"/><body>'
            '<tu><tuv xml:lang="en"><seg>One</seg></tuv>'
            '<tuv xml:lang="fr"><seg>Un</seg></tuv></tu>'
            '<tu><tuv xml:lang="en"><seg>Two</seg></tuv>'
            '<tuv xml:lang="de"><seg>Zwei</seg></tuv></tu></body></tmx>')
        with self.assertRaisesRegex(memory_io.MemoryIOError, "en-fr.*en-de"):
            memory_io.read_pairs_with_langs(path)

    def test_the_reported_pair_comes_from_the_variants_actually_used(self):
        path = self.write("selected.tmx",
            '<tmx><header srclang="en"/><body><tu>'
            '<tuv xml:lang="en-GB"><seg>Colour</seg></tuv>'
            '<tuv xml:lang="fr-CA"><seg>Couleur</seg></tuv>'
            '</tu></body></tmx>')
        self.assertEqual(memory_io.read_pairs_with_langs(path),
                         ([("Colour", "Couleur")], "en-gb", "fr-ca"))

    def test_a_header_source_missing_from_a_unit_is_refused(self):
        path = self.write("wrong-source.tmx",
            '<tmx><header srclang="en"/><body><tu>'
            '<tuv xml:lang="fr"><seg>Deux</seg></tuv>'
            '<tuv xml:lang="de"><seg>Zwei</seg></tuv>'
            '</tu></body></tmx>')
        with self.assertRaisesRegex(memory_io.MemoryIOError, "en"):
            memory_io.read_pairs_with_langs(path)

    def test_without_a_header_the_document_order_is_kept(self):
        path = self.write("plain.tmx",
            '<?xml version="1.0" encoding="utf-8"?><tmx version="1.4"><body><tu>'
            '<tuv xml:lang="en"><seg>cue</seg></tuv>'
            '<tuv xml:lang="ar"><seg>سطر</seg></tuv>'
            '</tu></body></tmx>')
        self.assertEqual(memory_io.read_tm(path), [("cue", "سطر")])

    def test_escaping_survives_a_round_trip(self):
        pairs = [('a & b <tag> "q"', 'أ & ب <وسم> "س"')]
        target = os.path.join(self.folder, "esc.tmx")
        memory_io.write_tm(target, pairs)
        self.assertEqual(memory_io.read_tm(target), pairs)


    def test_a_file_that_does_not_say_its_language_is_not_two_equal_languages(self):
        # und/und و ?/? مش رفض: الملف ما قالش لغته، ومكانه المراجعة
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "no-pair.tmx")
        memory_io.write_tm(path, [("hello", "أهلاً")])
        _pairs, source, target = memory_io.read_pairs_with_langs(path)
        self.assertEqual((source, target), ("und", "und"))
        self.assertFalse(memory_io.same_known_language(source, target))
        self.assertTrue(memory_io.is_unknown_lang("und"))
        self.assertTrue(memory_io.is_unknown_lang(""))
        self.assertTrue(memory_io.is_unknown_lang("?"))
        # لكن لغتين معروفتين ونفس الحاجة لسه مرفوضين
        self.assertTrue(memory_io.same_known_language("ar", "ar-EG"))
        self.assertFalse(memory_io.same_known_language("ar", "en"))
        self.assertFalse(memory_io.is_unknown_lang("ar"))


if __name__ == "__main__":
    unittest.main()
