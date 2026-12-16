# -*- coding: utf-8 -*-
"""دمج نموذج القاموس: النطاقات والأنواع والموافقة البشرية والمفتاح والمطابقة.

كل اختبار هنا بيقف على وعد واحد من الوعود اللي اتفقنا عليها مع الفرع التاني.
"""
import os
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import project_memory  # noqa: E402


def entry(source, target, scope="project", kind="mandatory", name=False):
    return project_memory.make_entry(source, target, scope=scope, kind=kind,
                                     approved_by="aasem", name=name)


class AFreshMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "film.subflow.tm.sqlite")
        self.memory = project_memory.ProjectMemory(self.path, "film-1")

    def tearDown(self):
        self.memory.close()


class TheNarrowestScopeWins(AFreshMemory):
    def test_a_film_entry_beats_a_project_entry_for_the_same_source(self):
        found = project_memory.matching_entries(
            "the harbour at dawn",
            [entry("harbour", "ميناء", scope="project"),
             entry("harbour", "مرسى", scope="film")])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["target"], "مرسى")

    def test_a_user_entry_loses_to_a_project_entry(self):
        found = project_memory.matching_entries(
            "harbour", [entry("harbour", "مرسى", scope="user"),
                        entry("harbour", "ميناء", scope="project")])
        self.assertEqual(found[0]["target"], "ميناء")

    def test_a_global_entry_is_the_last_resort(self):
        found = project_memory.matching_entries(
            "harbour", [entry("harbour", "ميناء", scope="global")])
        self.assertEqual(found[0]["target"], "ميناء")


class TheSeverityFollowsTheKind(unittest.TestCase):
    def test_a_missing_mandatory_term_is_an_error_that_quarantines(self):
        value, issues = project_memory.apply_glossary(
            "the harbour at dawn", "الميناء عند الفجر",
            [entry("harbour", "مرسى")])
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["severity"], "error")
        self.assertTrue(issues[0]["quarantine"])
        self.assertEqual(value, "الميناء عند الفجر")

    def test_a_missing_preferred_term_is_only_a_warning(self):
        value, issues = project_memory.apply_glossary(
            "the harbour at dawn", "الميناء عند الفجر",
            [entry("harbour", "مرسى", kind="preferred")])
        self.assertEqual(issues[0]["severity"], "warning")
        self.assertFalse(issues[0]["quarantine"])

    def test_a_translated_do_not_translate_term_is_an_error(self):
        value, issues = project_memory.apply_glossary(
            "SubFlow keeps the file", "سب فلو بيحفظ الملف",
            [entry("SubFlow", "SubFlow", kind="dnt")])
        self.assertEqual(issues[0]["severity"], "error")
        self.assertTrue(issues[0]["quarantine"])

    def test_a_kept_term_produces_nothing(self):
        value, issues = project_memory.apply_glossary(
            "the harbour at dawn", "المرسى عند الفجر", [entry("harbour", "مرسى")])
        self.assertEqual(issues, [])
        self.assertEqual(value, "المرسى عند الفجر")


class NothingEntersAsApprovedWithoutAHuman(unittest.TestCase):
    def test_make_entry_refuses_an_engine_origin(self):
        with self.assertRaises(ValueError):
            project_memory.make_entry("harbour", "مرسى", origin="engine",
                                      approved_by="aasem")

    def test_make_entry_refuses_a_missing_approver(self):
        with self.assertRaises(ValueError):
            project_memory.make_entry("harbour", "مرسى")

    def test_put_refuses_an_engine_origin(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        self.assertFalse(memory.put("harbour", "مرسى", origin="engine",
                                    approved_by="aasem"))
        self.assertIsNone(memory.get("harbour"))
        memory.close()

    def test_put_refuses_an_empty_approver(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        self.assertFalse(memory.put("harbour", "مرسى"))
        self.assertIsNone(memory.get("harbour"))
        memory.close()

    def test_an_engine_result_lands_in_the_cache_and_not_in_the_entries(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        saved = memory.remember([[0.0, 1.0, "harbour"]], ["مرسى"], engine="argos")
        self.assertEqual(saved, 1)
        self.assertIsNone(memory.get("harbour"))
        self.assertEqual(memory.lookup_cache("harbour", engine="argos"), "مرسى")
        self.assertEqual(memory.stats(), {"entries": 0, "edited": 0, "cached": 1})
        memory.close()

    def test_an_approved_run_writes_entries(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.remember([[0.0, 1.0, "harbour"]], ["مرسى"], engine="hymt",
                        approved_by="aasem")
        self.assertEqual(memory.get("harbour"), "مرسى")
        memory.close()


class TheKeyCarriesTheRegister(unittest.TestCase):
    def test_the_same_line_in_narration_and_dialogue_is_two_entries(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.put("the harbour", "الميناء", approved_by="aasem", content="narration")
        memory.put("the harbour", "المرسى", approved_by="aasem", content="dialogue")
        self.assertEqual(memory.get("the harbour", content="narration"), "الميناء")
        self.assertEqual(memory.get("the harbour", content="dialogue"), "المرسى")
        memory.close()

    def test_formality_is_part_of_the_key_too(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.put("come here", "تعال", approved_by="aasem", formality="informal")
        memory.put("come here", "تفضل بالحضور", approved_by="aasem", formality="formal")
        self.assertEqual(memory.get("come here", formality="informal"), "تعال")
        self.assertEqual(memory.get("come here", formality="formal"), "تفضل بالحضور")
        memory.close()

    def test_reuse_only_returns_the_matching_register(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.put("the harbour", "الميناء", approved_by="aasem", content="narration")
        hits, pending = memory.reuse([[0.0, 1.0, "the harbour"]], content="dialogue")
        self.assertEqual(hits, {})
        self.assertEqual(pending, [0])
        memory.close()


class ArabicVariantsMatchTheSameEntry(unittest.TestCase):
    def test_hamza_and_plain_alef_are_the_same_word(self):
        self.assertEqual(project_memory.normalize("أحمد"), project_memory.normalize("احمد"))

    def test_taa_marbuta_and_haa_are_the_same_word(self):
        self.assertEqual(project_memory.normalize("مدينة"), project_memory.normalize("مدينه"))

    def test_punctuation_does_not_make_a_new_line(self):
        self.assertEqual(project_memory.normalize("Hello, world!"),
                         project_memory.normalize("Hello world"))

    def test_an_asr_spelling_still_finds_the_approved_entry(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.put("أحمد في المدينة", "Ahmed is in the city", approved_by="aasem")
        self.assertEqual(memory.get("احمد في المدينه!"), "Ahmed is in the city")
        memory.close()


class NamesAreProtectedAndTheMatchIsBounded(unittest.TestCase):
    def test_a_name_is_swapped_for_a_token_and_back(self):
        entries = [entry("Aasem", "عاصم", name=True)]
        text, mapping = project_memory.placeholder_names("Aasem went home", entries)
        self.assertNotIn("Aasem", text)
        self.assertEqual(project_memory.restore_names(text, mapping), "عاصم went home")

    def test_a_term_that_is_not_a_name_is_not_masked(self):
        entries = [entry("harbour", "مرسى")]
        text, mapping = project_memory.placeholder_names("the harbour", entries)
        self.assertEqual(text, "the harbour")
        self.assertEqual(mapping, {})

    def test_the_match_stops_at_eight_entries(self):
        entries = [entry("word%d" % i, "كلمة%d" % i) for i in range(12)]
        text = " ".join("word%d" % i for i in range(12))
        self.assertEqual(len(project_memory.matching_entries(text, entries)), 8)


class TheRepairHasAGuard(unittest.TestCase):
    def test_the_whole_segment_being_the_term_is_repaired(self):
        value, issues = project_memory.apply_glossary("harbour", "harbour",
                                                      [entry("harbour", "مرسى")])
        self.assertEqual(value, "مرسى")
        self.assertEqual(issues, [])

    def test_a_term_inside_a_longer_sentence_is_flagged_not_repaired(self):
        value, issues = project_memory.apply_glossary(
            "the harbour at dawn", "the harbour عند الفجر", [entry("harbour", "مرسى")])
        self.assertEqual(value, "the harbour عند الفجر")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["severity"], "error")

    def test_a_name_inside_a_sentence_is_repaired(self):
        value, issues = project_memory.apply_glossary(
            "Aasem went home", "Aasem رجع البيت",
            [entry("Aasem", "عاصم", name=True)])
        self.assertEqual(value, "عاصم رجع البيت")
        self.assertEqual(issues, [])

    def test_a_kept_do_not_translate_term_is_clean(self):
        value, issues = project_memory.apply_glossary(
            "SubFlow", "SubFlow", [entry("SubFlow", "SubFlow", kind="dnt")])
        self.assertEqual(value, "SubFlow")
        self.assertEqual(issues, [])

    def test_a_translated_do_not_translate_term_is_never_rewritten_back(self):
        value, issues = project_memory.apply_glossary(
            "SubFlow", "سب فلو", [entry("SubFlow", "SubFlow", kind="dnt")])
        self.assertEqual(value, "سب فلو")
        self.assertEqual(len(issues), 1)
        self.assertTrue(issues[0]["quarantine"])


class AnOlderMemoryIsMigrated(unittest.TestCase):
    def _write_v1(self, path):
        conn = sqlite3.connect(path)
        conn.executescript(project_memory.SCHEMA_V1)
        conn.execute("INSERT INTO memory (source, target, engine, edited) "
                     "VALUES ('harbour', 'مرسى', 'argos', 1)")
        conn.execute("INSERT INTO memory (source, target, engine, edited) "
                     "VALUES ('dawn', 'فجر', 'argos', 0)")
        conn.commit()
        conn.close()

    def test_a_user_edit_stays_approved_and_an_engine_line_goes_to_the_cache(self):
        path = os.path.join(tempfile.mkdtemp(), "old.tm.sqlite")
        self._write_v1(path)
        memory = project_memory.ProjectMemory(path, "film-1")
        self.assertEqual(memory.get("harbour"), "مرسى")
        self.assertTrue(memory.is_edited("harbour"))
        self.assertIsNone(memory.get("dawn"))
        self.assertEqual(memory.lookup_cache("dawn", engine="argos"), "فجر")
        self.assertEqual(memory.stats()["entries"], 1)
        memory.close()

    def test_reopening_does_not_migrate_twice(self):
        path = os.path.join(tempfile.mkdtemp(), "old.tm.sqlite")
        self._write_v1(path)
        first = project_memory.ProjectMemory(path, "film-1")
        first.close()
        second = project_memory.ProjectMemory(path, "film-1")
        self.assertEqual(second.stats()["entries"], 1)
        self.assertEqual(second.stats()["cached"], 1)
        second.close()


class TheOldPromisesStillHold(unittest.TestCase):
    def test_the_sidecar_refuses_another_project(self):
        path = os.path.join(tempfile.mkdtemp(), "film.subflow.tm.sqlite")
        first = project_memory.ProjectMemory(path, "film-1")
        first.close()
        with self.assertRaises(project_memory.ProjectMemoryError):
            project_memory.ProjectMemory(path, "film-2")

    def test_an_engine_line_does_not_replace_an_edit(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.put("harbour", "مرسى", edited=True, approved_by="aasem")
        memory.remember([[0.0, 1.0, "harbour"]], ["ميناء"], engine="argos",
                        approved_by="aasem")
        self.assertEqual(memory.get("harbour"), "مرسى")
        memory.close()

    def test_a_repeated_line_is_reused(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.put("the harbour", "الميناء", approved_by="aasem")
        hits, pending = memory.reuse([[0.0, 1.0, "The harbour."],
                                      [1.0, 2.0, "something else"]])
        self.assertEqual(hits, {0: "الميناء"})
        self.assertEqual(pending, [1])
        memory.close()

    def test_a_remembered_engine_line_is_reused_on_the_next_run(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.remember([[0.0, 1.0, "the harbour"]], ["الميناء"], engine="argos")
        hits, pending = memory.reuse([[0.0, 1.0, "The harbour."]])
        self.assertEqual(hits, {0: "الميناء"})
        self.assertEqual(pending, [])

    def test_the_approved_entry_wins_over_the_cache(self):
        memory = project_memory.ProjectMemory(
            os.path.join(tempfile.mkdtemp(), "m.sqlite"), "p1")
        memory.cache_engine("the harbour", "ميناء", engine="argos")
        memory.put("the harbour", "المرسى", approved_by="aasem")
        hits, _pending = memory.reuse([[0.0, 1.0, "the harbour"]])
        self.assertEqual(hits[0], "المرسى")

    def test_the_export_sentence_is_unchanged(self):
        counts = project_memory.summary([[0, 1, "a"], [1, 2, "b"]], {0: "س"}, 1)
        self.assertEqual(project_memory.describe(counts),
                         "1 of 2 lines came from memory, 1 used a glossary term, "
                         "1 were translated now")


if __name__ == "__main__":
    unittest.main()
