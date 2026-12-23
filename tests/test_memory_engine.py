# -*- coding: utf-8 -*-
"""المحرك: تصدير القاموس والذاكرة واستيرادهم، والسطر المستورد بيتستخدم فعلًا."""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402
import memory_io  # noqa: E402


class _FailingConnection:
    """غلاف حوالين الاتصال بيوقع في الاستدعاء رقم N، عشان نتأكد إن المعاملة بترجع."""

    def __init__(self, connection, fail_at):
        self._connection = connection
        self._fail_at = fail_at
        self.calls = 0

    def __getattr__(self, name):
        return getattr(self._connection, name)

    def execute(self, sql, *args, **kwargs):
        self.calls += 1
        if self.calls == self._fail_at:
            raise sqlite3.OperationalError("disk I/O error")
        return self._connection.execute(sql, *args, **kwargs)


class EngineMemoryTests(unittest.TestCase):
    """بتمشي على ملف ذاكرة مؤقت، مش على ذاكرة المستخدم الحقيقية."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self._real_path = engine.memory_path
        engine.memory_path = lambda: os.path.join(self.folder, "tm.sqlite")
        engine._TM_HANDLE.clear()

    def tearDown(self):
        engine._TM_HANDLE.clear()
        engine.memory_path = self._real_path

    def test_glossary_export_writes_what_the_user_typed(self):
        settings = {"glossary_text": "SubFlow=سب فلو\ncue=سطر\n"}
        target = os.path.join(self.folder, "g.csv")
        self.assertEqual(engine.export_glossary(target, settings), 2)
        self.assertEqual(memory_io.read_glossary(target),
                         [("SubFlow", "سب فلو"), ("cue", "سطر")])

    def test_glossary_import_merges_without_touching_the_users_own_term(self):
        settings = {"glossary_text": "SubFlow=اسمي أنا\n"}
        source = os.path.join(self.folder, "g.csv")
        memory_io.write_glossary(source, [("SubFlow", "سب فلو"), ("cue", "سطر")])
        result = engine.import_glossary(source, settings)
        self.assertEqual(result["read"], 2)
        self.assertEqual(result["added"], 1)
        self.assertIn("SubFlow=اسمي أنا", settings["glossary_text"])
        self.assertIn("cue=سطر", settings["glossary_text"])

    def test_an_empty_glossary_is_refused_rather_than_writing_an_empty_file(self):
        target = os.path.join(self.folder, "g.csv")
        with self.assertRaises(memory_io.MemoryIOError):
            engine.export_glossary(target, {"glossary_text": ""})
        self.assertFalse(os.path.exists(target))

    def test_memory_import_then_export_round_trips_and_second_import_adds_nothing(self):
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("SubFlow", "سب فلو"), ("cue", "سطر")])

        first = engine.import_tm(source)
        self.assertEqual(first["added"], 2)
        self.assertEqual(first["total"], 2)

        second = engine.import_tm(source)
        self.assertEqual(second["added"], 0)
        self.assertEqual(second["total"], 2)

        target = os.path.join(self.folder, "out.tmx")
        self.assertEqual(engine.export_tm(target), 2)
        self.assertEqual(sorted(memory_io.read_tm(target)),
                         sorted([("SubFlow", "سب فلو"), ("cue", "سطر")]))

    def test_an_import_that_fails_partway_writes_nothing(self):
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("a", "١"), ("b", "٢"), ("c", "٣"), ("d", "٤")])
        memory = engine.tm_memory()
        real = memory.conn
        memory.conn = _FailingConnection(real, fail_at=3)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                engine.import_tm(source)
        finally:
            memory.conn = real
        # ولا صف اتكتب: الاستيراد يا كله يا ولا حاجة
        self.assertEqual(engine.tm_stats()["entries"], 0)

    def test_put_many_writes_a_batch_and_rolls_back_on_failure(self):
        memory = engine.tm_memory()
        self.assertEqual(memory.put_many([("a", "١"), ("b", "٢")], ""), 2)
        self.assertEqual(engine.tm_stats()["entries"], 2)
        real = memory.conn
        memory.conn = _FailingConnection(real, fail_at=2)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                memory.put_many([("c", "٣"), ("d", "٤")], "")
        finally:
            memory.conn = real
        self.assertEqual(engine.tm_stats()["entries"], 2)

    def test_an_imported_line_is_read_back_by_the_memory_lookup(self):
        # الاستيراد بيكتب بمحرك فاضي، والقراءة في الترجمة بقت بتقبل ده
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        engine.import_tm(source)
        memory = engine.tm_memory()
        self.assertIsNotNone(memory)
        self.assertEqual(memory.get("SubFlow", ""), "سب فلو")



    def test_a_line_that_came_back_unchanged_is_never_stored(self):
        # Keep a usable file: this exercises the per-cue TM write filter,
        # not the whole-output gate for a completely untranslated file.
        line = "the committee approved the budget for next year"
        neighbours = [
            ("The meeting starts early in the morning.", "يبدأ الاجتماع مبكرا في الصباح."),
            ("Keep the doors closed until the rain stops.", "أبق الأبواب مغلقة حتى يتوقف المطر."),
        ]
        source = os.path.join(self.folder, "in.srt")
        translated = dict(neighbours)
        rows = [[0.0, 3.0, neighbours[0][0]], [4.0, 7.0, line], [8.0, 11.0, neighbours[1][0]]]
        engine._subtitles.write_srt(source, rows)

        def fake(_models, _src, _dst, batch, **_kwargs):
            self.assertEqual(batch, rows)
            return [[start, end, translated.get(text, text)] for start, end, text in batch]

        with patch.object(engine._translate, "translate_rows", side_effect=fake), \
                patch.object(engine._vc, "OUT_DIR", self.folder):
            result = engine.translate_file(source, "en", "ar", "argos", lambda *a: None, lambda: False)
        self.assertTrue(os.path.isfile(result[0]), "the usable mixed translation must be written")
        memory = engine.tm_memory()
        # القراءة بزوج: اللي بيتكتب دلوقتي مفتاحه بيحمل الزوج، والقراءة من غير
        # زوج بترجع للمفتاح القديم ومش بتلقط صف جديد. اللي بيسأل هنا هو نفس
        # الزوج اللي التشغيل كتب بيه.
        for original, target in neighbours:
            self.assertEqual(memory.get(original, "argos",
                                        source_lang="en", target_lang="ar"), target)
        self.assertIsNone(memory.get(line, "argos", source_lang="en", target_lang="ar"))

    def test_a_stored_row_that_equals_its_source_is_not_served(self):
        # صفوف قديمة موجودة عند المستخدمين فعلًا: تجاهلها مش كفاية
        line = "the committee approved the budget for next year"
        engine.tm_memory().put(line, line, "argos")
        self.assertTrue(engine.tm_memory().get(line, "argos"))
        source = os.path.join(self.folder, "in2.srt")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\n%s\n\n" % line)
        called = []
        real = engine._translate.translate_rows

        def fake(models_dir, src, dst, rows, **kwargs):
            called.append([row[2] for row in rows])
            return [[row[0], row[1], "اللجنة وافقت على الموازنة"] for row in rows]

        try:
            engine._translate.translate_rows = fake
            engine.translate_file(source, "en", "ar", "argos", lambda *a: None, lambda: False)
        finally:
            engine._translate.translate_rows = real
        self.assertTrue(called)
        self.assertEqual(called[0], [line])


if __name__ == "__main__":
    unittest.main()
