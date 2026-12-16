# -*- coding: utf-8 -*-
"""ذاكرة المشروع: ملف جانبي، إعادة استخدام، وتعديل المستخدم محفوظ ضد المحرك."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import project_memory as pm  # noqa: E402

ROWS = [[0.0, 1.0, "Hello there."], [1.0, 2.0, "Goodbye."]]


def fresh(project_id="p1"):
    folder = tempfile.mkdtemp()
    project = os.path.join(folder, "film.subflow")
    return pm.ProjectMemory.beside(project, project_id), project


class TheMemoryLivesBesideTheProject(unittest.TestCase):
    def test_the_sidecar_sits_next_to_the_project(self):
        memory, project = fresh()
        try:
            self.assertEqual(memory.path, project + ".tm.sqlite")
            self.assertTrue(os.path.isfile(project + ".tm.sqlite"))
        finally:
            memory.close()

    def test_a_sidecar_from_another_project_is_refused(self):
        memory, project = fresh("p1")
        memory.put("Hello there.", "أهلاً")
        memory.close()
        with self.assertRaises(pm.ProjectMemoryError):
            pm.ProjectMemory.beside(project, "p2")


class TheSameLineNeverGetsTwoTranslations(unittest.TestCase):
    def test_a_repeated_source_line_is_reused(self):
        memory, _project = fresh()
        try:
            memory.put("Hello there.", "أهلاً")
            hits, pending = memory.reuse(ROWS)
            self.assertEqual(hits, {0: "أهلاً"})
            self.assertEqual(pending, [1])
        finally:
            memory.close()

    def test_punctuation_and_case_do_not_make_a_new_line(self):
        memory, _project = fresh()
        try:
            memory.put("Hello, there!", "أهلاً")
            self.assertEqual(memory.get("hello there"), "أهلاً")
        finally:
            memory.close()


class AUserEditIsNeverOverwritten(unittest.TestCase):
    def test_an_engine_result_does_not_replace_an_edited_line(self):
        memory, _project = fresh()
        try:
            memory.put("Hello there.", "أهلاً من المستخدم", edited=True)
            self.assertFalse(memory.put("Hello there.", "أهلاً من المحرك"))
            self.assertEqual(memory.get("Hello there."), "أهلاً من المستخدم")
            self.assertTrue(memory.is_edited("Hello there."))
        finally:
            memory.close()

    def test_a_later_user_edit_does_replace_the_earlier_one(self):
        memory, _project = fresh()
        try:
            memory.put("Hello there.", "أول تعديل", edited=True)
            self.assertTrue(memory.put("Hello there.", "تاني تعديل", edited=True))
            self.assertEqual(memory.get("Hello there."), "تاني تعديل")
        finally:
            memory.close()

    def test_a_fresh_engine_line_is_still_written(self):
        memory, _project = fresh()
        try:
            memory.put("Hello there.", "أهلاً")
            self.assertTrue(memory.put("Hello there.", "أهلاً تاني"))
            self.assertEqual(memory.get("Hello there."), "أهلاً تاني")
        finally:
            memory.close()

    def test_remembering_a_batch_marks_the_edited_indices(self):
        memory, _project = fresh()
        try:
            memory.remember(ROWS, ["واحد", "اتنين"], engine="hymt", edited_indices=[1])
            self.assertFalse(memory.is_edited("Hello there."))
            self.assertTrue(memory.is_edited("Goodbye."))
            self.assertFalse(memory.put("Goodbye.", "من المحرك"))
        finally:
            memory.close()


class TheExportCanSayWhereTheLinesCameFrom(unittest.TestCase):
    def test_the_counts_and_the_sentence(self):
        memory, _project = fresh()
        try:
            memory.put("Hello there.", "أهلاً")
            hits, pending = memory.reuse(ROWS)
            counts = pm.summary(ROWS, hits, glossary_lines=1)
            self.assertEqual(counts, {"total": 2, "from_memory": 1,
                                      "glossary": 1, "translated": 1})
            sentence = pm.describe(counts)
            self.assertIn("1 of 2 lines came from memory", sentence)
            self.assertIn("1 used a glossary term", sentence)
            self.assertIn("1 were translated now", sentence)
        finally:
            memory.close()

    def test_an_empty_file_has_no_sentence(self):
        self.assertEqual(pm.describe({"total": 0}), "")

    def test_stats_count_the_edited_entries(self):
        memory, _project = fresh()
        try:
            memory.put("Hello there.", "أهلاً", edited=True)
            memory.put("Goodbye.", "سلام")
            self.assertEqual(memory.stats(), {"entries": 2, "edited": 1})
        finally:
            memory.close()


if __name__ == "__main__":
    unittest.main()
