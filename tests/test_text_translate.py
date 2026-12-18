# -*- coding: utf-8 -*-
"""ترجمة الملف النصي: من غير توقيتات، ومن غير ما نكتب فوق الأصل."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import text_translate  # noqa: E402


def _write(folder, name, text, encoding="utf-8"):
    path = os.path.join(folder, name)
    with open(path, "w", encoding=encoding, newline="\n") as handle:
        handle.write(text)
    return path


class TextTranslateTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_blank_lines_stay_where_they_were(self):
        # الفقرات هي اللي بتفضل زي ما هي: السطر الفاضي مش كلام يترجم
        source = _write(self.folder, "notes.txt", "one\n\ntwo\n")
        calls = []

        def translate(texts):
            calls.append(list(texts))
            return ["ترجمة " + text for text in texts]

        target, count = text_translate.translate_text_file(source, "en", "ar", translate)
        self.assertEqual(count, 2)
        self.assertEqual(calls, [["one", "two"]])
        with open(target, encoding="utf-8-sig") as handle:
            self.assertEqual(handle.read(), "ترجمة one\n\nترجمة two\n")

    def test_it_never_writes_over_the_source(self):
        # ملف اسمه أصلاً بالامتداد اللي الناتج هياخده
        source = _write(self.folder, "notes.ar.txt", "hello\n")
        target = text_translate.output_path(source, "ar")
        self.assertNotEqual(os.path.abspath(target), os.path.abspath(source))
        self.assertIn("translated", os.path.basename(target))
        text_translate.translate_text_file(source, "en", "ar",
                                           lambda texts: ["أهلاً"] * len(texts))
        with open(source, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "hello\n")

    def test_a_big_file_goes_in_batches_and_reports_progress(self):
        source = _write(self.folder, "big.txt",
                        "\n".join("line %d" % index for index in range(120)))
        sizes, seen = [], []

        def translate(texts):
            sizes.append(len(texts))
            return list(texts)

        def progress(done, total):
            seen.append((done, total))

        target, count = text_translate.translate_text_file(
            source, "en", "ar", translate, progress=progress)
        self.assertEqual(count, 120)
        self.assertEqual(sizes, [50, 50, 20])
        self.assertEqual(seen[-1], (120, 120))
        self.assertTrue(os.path.isfile(target))

    def test_a_cp1256_file_is_read_as_arabic(self):
        source = _write(self.folder, "old.txt", "مرحبا\n", encoding="cp1256")
        got = []

        def translate(texts):
            got.extend(texts)
            return ["welcome"] * len(texts)

        text_translate.translate_text_file(source, "ar", "en", translate)
        self.assertEqual(got, ["مرحبا"])

    def test_an_empty_file_is_refused_not_written_empty(self):
        source = _write(self.folder, "empty.txt", "\n\n")
        with self.assertRaises(ValueError):
            text_translate.translate_text_file(source, "en", "ar", lambda texts: texts)
        self.assertFalse(os.path.exists(text_translate.output_path(source, "ar")))

    def test_a_short_reply_from_the_engine_is_an_error_not_a_silent_shift(self):
        # لو المحرك رجّع أسطر أقل، الترجمة هتزح على الأسطر الغلط
        source = _write(self.folder, "two.txt", "one\ntwo\n")
        with self.assertRaises(RuntimeError):
            text_translate.translate_text_file(source, "en", "ar", lambda texts: ["x"])
