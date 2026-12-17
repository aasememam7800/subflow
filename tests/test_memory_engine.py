# -*- coding: utf-8 -*-
"""المحرك: تصدير القاموس والذاكرة واستيرادهم، والسطر المستورد بيتستخدم فعلًا."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402
import memory_io  # noqa: E402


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

    def test_an_imported_line_is_read_back_by_the_memory_lookup(self):
        # الاستيراد بيكتب بمحرك فاضي، والقراءة في الترجمة بقت بتقبل ده
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("SubFlow", "سب فلو")])
        engine.import_tm(source)
        memory = engine.tm_memory()
        self.assertIsNotNone(memory)
        self.assertEqual(memory.get("SubFlow", ""), "سب فلو")


if __name__ == "__main__":
    unittest.main()
