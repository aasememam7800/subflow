# -*- coding: utf-8 -*-
"""تصدير واستيراد القاموس وذاكرة الترجمة: أزواج حقيقية ترجع زي ما دخلت."""
import os
import sys
import tempfile
import time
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


class CapTests(unittest.TestCase):
    """الحدود: ملف كبير أو ملف مش جدول بيترفض برسالة، مش بيعلّق التطبيق."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def path(self, name):
        return os.path.join(self.folder, name)

    def with_limit(self, name, value, call):
        old = getattr(memory_io, name)
        setattr(memory_io, name, value)
        try:
            return call()
        finally:
            setattr(memory_io, name, old)

    def test_a_file_over_the_byte_cap_is_refused_with_the_cap_in_the_message(self):
        target = self.path("big.csv")
        with open(target, "w", encoding="utf-8") as handle:
            for i in range(60000):
                handle.write("term %d,مصطلح %d\n" % (i, i))
        self.assertGreater(os.path.getsize(target), 1024 * 1024)
        with self.assertRaises(memory_io.MemoryIOError) as caught:
            self.with_limit("MAX_FILE_BYTES", 1024 * 1024,
                            lambda: memory_io.read_glossary(target))
        message = str(caught.exception)
        self.assertIn("الحد المسموح", message)
        self.assertIn("ميجا", message)

    def test_more_rows_than_the_cap_is_refused_not_truncated(self):
        target = self.path("many.csv")
        memory_io.write_glossary(target, [("term %d" % i, "مصطلح %d" % i)
                                          for i in range(40)])
        with self.assertRaises(memory_io.MemoryIOError) as caught:
            self.with_limit("MAX_ROWS", 10, lambda: memory_io.read_glossary(target))
        self.assertIn("10", str(caught.exception))

    def test_a_tmx_over_the_row_cap_is_refused_too(self):
        target = self.path("many.tmx")
        memory_io.write_tm(target, [("term %d" % i, "مصطلح %d" % i)
                                    for i in range(10)])
        with self.assertRaises(memory_io.MemoryIOError):
            self.with_limit("MAX_ROWS", 3, lambda: memory_io.read_tm(target))

    def test_nested_tu_units_do_not_take_quadratic_time(self):
        # tu جوه tu قانوني في XML. الشكل اللي بيوجع: كل مستوى له tuv بتاعته،
        # فالقراءة القديمة كانت بتلف الشجرة الفرعية كلها لكل tu: 2500 مستوى =
        # 3 ثواني، و4000 = حوالي 8. الخطّي بيرجّع نفس الصفوف في أجزاء من الثانية.
        depth = 4000
        parts = []
        for i in range(depth):
            parts.append('<tu><tuv xml:lang="en"><seg>s%d</seg></tuv>'
                         '<tuv xml:lang="ar"><seg>ت%d</seg></tuv>' % (i, i))
        body = "".join(parts) + "</tu>" * depth
        text = ('<?xml version="1.0" encoding="utf-8"?>'
                '<tmx version="1.4"><header srclang="en"/>'
                "<body>%s</body></tmx>" % body)
        target = self.path("nested.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)
        started = time.time()
        rows = memory_io.read_tm(target)
        elapsed = time.time() - started
        self.assertEqual(len(rows), depth)
        self.assertEqual(rows[0], ("s0", "ت0"))
        self.assertEqual(rows[-1], ("s3999", "ت3999"))
        self.assertLess(elapsed, 4.0, "took %.2fs" % elapsed)

    def test_a_cell_over_the_field_limit_is_a_friendly_error(self):
        target = self.path("wide.csv")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("a," + "x" * (memory_io.MAX_FIELD_BYTES + 10) + "\n")
        with self.assertRaises(memory_io.MemoryIOError):
            memory_io.read_glossary(target)

    def test_a_binary_file_is_refused_instead_of_imported_as_garbage(self):
        # cp1256 بيفكّ أي بايت، فصورة متسمّية .csv كانت بتستورد مئات مصطلحات
        # زبالة بدل ما تترفض.
        target = self.path("photo.csv")
        with open(target, "wb") as handle:
            handle.write(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + bytes(range(256)))
        with self.assertRaises(memory_io.MemoryIOError):
            memory_io.read_glossary(target)

    def test_utf16_without_a_bom_is_a_friendly_error(self):
        # بايتات UTF-16 من غير BOM كلها أقل من 0x80، ففك UTF-8 بينجح ويطلّع
        # نص فيه NUL. الفحص لازم يبقى على البايتات قبل أي فك، وإلا الحكم
        # بيبقى حسب تصرف csv في النظام.
        target = self.path("nobom.csv")
        with open(target, "wb") as handle:
            handle.write("cue,سطر\n".encode("utf-16-le"))
        with self.assertRaises(memory_io.MemoryIOError) as caught:
            memory_io.read_glossary(target)
        # الرفض من الحارس بتاعنا (نص مش جدول)، مش من رسالة csv الإنجليزية
        self.assertIn("مش ملف نصي", str(caught.exception))

    def test_the_byte_check_runs_before_any_decoding(self):
        # نفس الملف لو اتقرا UTF-8 كان هينجح، فبنثبت إن الرفض مش جاي من الفك
        raw = "cue,سطر\n".encode("utf-16-le")
        self.assertEqual(raw.decode("utf-8")[:3], "c\x00u")
        self.assertTrue(memory_io._looks_binary(raw))
        # وملف UTF-16 بـBOM لسه بيتقرا عادي - الفحص على البايتات مش على النص
        good = self.path("bom.csv")
        with open(good, "wb") as handle:
            handle.write("cue,سطر\n".encode("utf-16"))
        self.assertEqual(memory_io.read_glossary(good), [("cue", "سطر")])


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

    def _three_languages(self, name="three.tmx", header=""):
        target = os.path.join(self.folder, name)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<tmx version="1.4">%s<body><tu>'
                '<tuv xml:lang="en"><seg>cue</seg></tuv>'
                '<tuv xml:lang="ar"><seg>سطر</seg></tuv>'
                '<tuv xml:lang="fr"><seg>réplique</seg></tuv>'
                '</tu></body></tmx>' % header)
        return target

    def test_a_unit_with_three_languages_is_refused_and_says_which(self):
        target = self._three_languages()
        with self.assertRaises(memory_io.MemoryIOError) as caught:
            memory_io.read_tm(target)
        message = str(caught.exception)
        self.assertIn("1", message)          # مكان الوحدة
        for language in ("en", "ar", "fr"):
            self.assertIn(language, message)

    def test_the_same_file_cut_to_two_languages_imports(self):
        target = os.path.join(self.folder, "two.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<tmx version="1.4"><header srclang="en"/><body><tu>'
                '<tuv xml:lang="en"><seg>cue</seg></tuv>'
                '<tuv xml:lang="ar"><seg>سطر</seg></tuv>'
                '</tu></body></tmx>')
        self.assertEqual(memory_io.read_tm(target), [("cue", "سطر")])

    def test_two_variants_sharing_a_primary_language_are_refused(self):
        target = os.path.join(self.folder, "same.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<tmx version="1.4"><header srclang="en"/><body><tu>'
                '<tuv xml:lang="en"><seg>cue</seg></tuv>'
                '<tuv xml:lang="en-US"><seg>line</seg></tuv>'
                '</tu></body></tmx>')
        with self.assertRaises(memory_io.MemoryIOError) as caught:
            memory_io.read_tm(target)
        message = str(caught.exception)
        self.assertIn("en", message)
        # الرسالة بتقول الحقيقة: الذاكرة مش قادرة تمثّل الزوج، والملف ما اتلمسش
        # - مش نصيحة تمسح لهجة حقيقية.
        self.assertIn("الملف زي ما هو", message)
        self.assertIn("قبل ما يبني الزوج", message)
        self.assertNotIn("الذاكرة بتخزّن", message)
        self.assertNotIn("امسح", message)

    def test_a_srclang_that_names_neither_language_is_refused(self):
        target = os.path.join(self.folder, "wrong-source.tmx")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<tmx version="1.4"><header srclang="de"/><body><tu>'
                '<tuv xml:lang="en"><seg>cue</seg></tuv>'
                '<tuv xml:lang="ar"><seg>سطر</seg></tuv>'
                '</tu></body></tmx>')
        with self.assertRaises(memory_io.MemoryIOError) as caught:
            memory_io.read_tm(target)
        self.assertIn("de", str(caught.exception))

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

    def test_a_cp1252_file_with_a_late_accent_is_not_mangled(self):
        # أول 256 كيلو ASCII والحروف المشكولة في آخر الملف: القرار كان بيتاخد
        # من العيّنة، فالعيّنة تقول ASCII، والباقي يتفك cp1256 والحروف تتشوّه
        # من غير أي خطأ.
        filler = ("cue,line\r\n" * 40000).encode("ascii")
        tail = "Straße,Ça va\r\n".encode("cp1252")
        self.assertGreater(len(filler), 256 * 1024)
        source = self.write_bytes("late.csv", filler + tail)
        got = memory_io.read_glossary(source)
        self.assertIn(("Straße", "Ça va"), got)
        for pair in got:
            for cell in pair:
                self.assertFalse(any(0x0600 <= ord(ch) <= 0x06FF for ch in cell), cell)

    def test_a_file_only_cp1256_can_decode_is_read_not_refused(self):
        # 0x81 مش معرّفة في cp1252 ومتعرّفة في cp1256 (پ). الملف ده cp1256
        # بيفكّه كله، فما ينفعش يترفض: الحكم كان بيختار cp1252 وبعدين يفشل
        # في الفك، والمرشح الوحيد اللي كان شغال ما اتجربش.
        filler = ("cue,line\r\n" * 30000).encode("ascii")
        self.assertGreater(len(filler), 256 * 1024)
        source = self.write_bytes("cp1256only.csv", filler + b"Espa\xf1a,\x81\r\n")
        got = memory_io.read_glossary(source)
        self.assertEqual(got[-1], ("Espa\u064ca", "\u067e"))

    def test_the_same_cp1256_file_with_the_persian_in_the_middle_is_read(self):
        half = ("cue,line\r\n" * 30000).encode("ascii")
        middle = b"Espa\xf1a,\x81\r\n"
        source = self.write_bytes("cp1256mid.csv", half + middle + half)
        got = memory_io.read_glossary(source)
        self.assertEqual(got[-1], ("Espa\u064ca", "\u067e"))

    def test_a_spanish_cp1252_file_is_not_read_as_arabic(self):
        # 0xE1 في cp1252 «á» وفي cp1256 «ل»: نفس البايت، حرفين مختلفين
        source = self.write_bytes("es.csv", "España,niño\n".encode("cp1252"))
        self.assertEqual(memory_io.read_glossary(source), [("España", "niño")])

    def test_three_accents_do_not_turn_spanish_into_arabic(self):
        # إعادة إنتاج المراجعة: ثلاثة حروف مشكولة كانت بتخلّي العدّاد يقول
        # عربي، فيتقرا «Espaٌa, niٌo, canciَن» بدل الإسباني الصح.
        text_in = "canción,España niño\n"
        source = self.write_bytes("es3.csv", text_in.encode("cp1252"))
        self.assertEqual(memory_io.read_glossary(source),
                         [("canción", "España niño")])

    def test_arabic_with_a_latin_word_still_reads_as_arabic(self):
        # الكلمة اللاتينية جوه ملف عربي مش دليل لاتيني: الجيران هما الدليل
        source = self.write_bytes(
            "ar_mixed.csv", "SubFlow,سب فلو\r\ncue,سطر بالإنجليزي SubFlow\r\n"
            .encode("cp1256"))
        self.assertEqual(memory_io.read_glossary(source),
                         [("SubFlow", "سب فلو"),
                          ("cue", "سطر بالإنجليزي SubFlow")])

    def test_a_file_that_reads_two_ways_is_refused_not_guessed(self):
        # زوج غامض ورا بعض (دليل عربي 1)، وبايت غامض ملزوق في حرف ASCII
        # (دليل لاتيني 1): الملف بيقرا معقول في الاتنين، والاستيراد بيرفض بدل
        # ما يطلّع نص معقول الشكل وغلط.
        source = self.write_bytes("tie.csv", b"\xc7\xc8,a\xc7\r\n")
        with self.assertRaises(memory_io.MemoryIOError) as caught:
            memory_io.read_glossary(source)
        self.assertIn("UTF-8", str(caught.exception))

    def test_pick_encoding_can_say_it_does_not_know(self):
        self.assertIsNone(memory_io._pick_encoding(b"\xc7\xc8,a\xc7"))

    def test_a_punctuation_only_high_byte_is_not_a_refusal(self):
        # 0xA0 مسافة في الفكين، فمفيش حرف بيتشوّه: الملف بيتقرا، وما بيترفضش
        source = self.write_bytes("nbsp.csv", b"SubFlow,\xa0word\r\n")
        self.assertEqual(memory_io.read_glossary(source), [("SubFlow", "\xa0word")])

    # ---------- الترميز اللي ما بيتحسمش: بيسأل، ما بيخمّنش وما بيرفضش ----------
    def ask_taking(self, choice):
        asked = []

        def ask(candidates, previews):
            asked.append({"candidates": list(candidates), "previews": dict(previews)})
            return choice

        return ask, asked

    def test_short_latin_entries_are_never_silently_substituted(self):
        # Ø,x و Å,angstrom و ß,ss: كل واحدة إما تتدخل صح أو تسأل
        for text in ("Ø,x", "Å,angstrom", "ß,ss"):
            with self.subTest(text=text):
                source = self.write_bytes("short.csv", (text + "\r\n").encode("cp1252"))
                ask, asked = self.ask_taking("cp1252")
                rows = memory_io.read_glossary(source, ask=ask)
                if asked:
                    self.assertIn("cp1256", asked[0]["candidates"])
                else:
                    head, tail = text.split(",")
                    self.assertEqual(rows, [(head, tail)])

    def test_a_single_arabic_letter_asks_or_imports_but_never_mangles(self):
        source = self.write_bytes("one.csv", "ا,x\r\n".encode("cp1256"))
        ask, asked = self.ask_taking("cp1256")
        rows = memory_io.read_glossary(source, ask=ask)
        if asked:
            self.assertEqual(rows, [("ا", "x")])
        else:
            self.assertEqual(rows, [("ا", "x")])

    def test_two_adjacent_accented_letters_ask_instead_of_turning_arabic(self):
        # ÆØ: دليل عربي واحد مش كفاية، والحالة دي كانت بتطلع حروف عربية في صمت
        source = self.write_bytes("ae.csv", "ÆØ,x\r\n".encode("cp1252"))
        ask, asked = self.ask_taking("cp1252")
        rows = memory_io.read_glossary(source, ask=ask)
        self.assertTrue(asked, "the file reads two ways and nothing decided it")
        self.assertEqual(rows, [("ÆØ", "x")])

    def test_the_ask_carries_both_readings_so_the_user_can_choose(self):
        source = self.write_bytes("pick.csv", "ÆØ,x\r\n".encode("cp1252"))
        ask, asked = self.ask_taking("cp1252")
        memory_io.read_glossary(source, ask=ask)
        previews = asked[0]["previews"]
        self.assertIn("cp1252", previews)
        self.assertIn("cp1256", previews)
        self.assertEqual(previews["cp1252"][0], "ÆØ,x")
        self.assertNotEqual(previews["cp1256"][0], previews["cp1252"][0])

    def test_choosing_the_arabic_reading_imports_it(self):
        source = self.write_bytes("choose.csv", "ا,x\r\n".encode("cp1256"))
        self.assertEqual(memory_io.read_glossary(source, ask=lambda c, p: "cp1256"),
                         [("ا", "x")])

    def test_a_persian_only_byte_is_decided_without_asking(self):
        # 0x81 مش موجودة في cp1252، فالفك الصارم بيحسم ومفيش سؤال
        source = self.write_bytes("fa.csv", b"x,\x81\r\n")
        ask, asked = self.ask_taking("cp1252")
        rows = memory_io.read_glossary(source, ask=ask)
        self.assertFalse(asked)
        self.assertEqual(rows, [("x", "\u067e")])

    def test_the_non_interactive_path_names_the_candidates(self):
        source = self.write_bytes("tie.csv", "ÆØ,x\r\n".encode("cp1252"))
        with self.assertRaises(memory_io.EncodingNeeded) as caught:
            memory_io.read_glossary(source)
        self.assertEqual(caught.exception.candidates, ["cp1252", "cp1256"])
        self.assertIn("cp1252", str(caught.exception))
        self.assertTrue(caught.exception.previews)

    def test_the_confirmed_good_cases_still_import_without_asking(self):
        for text, codec in (("café,ok", "cp1252"), ("Straße,ss", "cp1252"),
                            ("SubFlow,سب فلو", "cp1256")):
            with self.subTest(text=text):
                source = self.write_bytes("good.csv", (text + "\r\n").encode(codec))
                ask, asked = self.ask_taking("cp1252")
                rows = memory_io.read_glossary(source, ask=ask)
                self.assertFalse(asked, text)
                head, tail = text.split(",")
                self.assertEqual(rows, [(head, tail)])

    def test_the_csv_field_limit_is_put_back_after_reading(self):
        # csv.field_size_limit إعداد على مستوى العملية كلها: لو سِبناه مرفوع
        # بعد القراءة، كل قارئ تاني في التطبيق بيتغيّر سلوكه من غير ما حد يقصد.
        import csv
        before = csv.field_size_limit()
        source = self.write_bytes("plain.csv", "SubFlow,سب فلو\r\n".encode("utf-8"))
        self.assertEqual(memory_io.read_glossary(source), [("SubFlow", "سب فلو")])
        self.assertEqual(csv.field_size_limit(), before)

    def test_a_tmx_cell_bigger_than_the_limit_is_refused(self):
        # TMX كان محدود بعدد الأزواج بس: زوج واحد بنص أكبر من الحد كان بيعدّي.
        big = "x" * (memory_io.MAX_FIELD_BYTES + 10)
        payload = ('<?xml version="1.0" encoding="utf-8"?><tmx version="1.4">'
                   '<header srclang="en"/><body><tu>'
                   '<tuv xml:lang="en"><seg>%s</seg></tuv>'
                   '<tuv xml:lang="ar"><seg>سب فلو</seg></tuv>'
                   '</tu></body></tmx>' % big)
        source = self.write_bytes("big.tmx", payload.encode("utf-8"))
        with self.assertRaises(memory_io.MemoryIOError):
            memory_io.read_tm(source)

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


if __name__ == "__main__":
    unittest.main()
