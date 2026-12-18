import concurrent.futures
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from project_memory import ProjectMemory, ProjectMemoryError, SCHEMA_V1, memory_path
from project_session import ProjectSession
from project_store import ProjectStore
from project_translation_memory import ProjectTranslationMemory
from tm import Memory


class ProjectTranslationMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def make_project(self, name):
        path = self.folder / (name + ".subflow")
        with ProjectStore.create(path) as project:
            return project.memory_ref

    def test_series_reuses_a_term_and_edit_after_closing_project(self):
        ref = self.make_project("Series")
        with ProjectSession(ref.project_path) as episode_one:
            self.assertEqual(episode_one.memory_ref, ref)
            with episode_one.memory_ref.open() as memory:
                project = ProjectTranslationMemory(memory, "en", "ar")
                project.approve_term("Captain Mira", "القبطان ميرا")
                project.approve_translation("See you tomorrow!", "أراك غدًا!")
        with ProjectSession(ref.project_path) as episode_two:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                def resolve(identity):
                    with identity.open() as memory:
                        project = ProjectTranslationMemory(memory, "EN", "ar")
                        return (project.glossary({"captain mira": "قائدة ميرا", "Port": "ميناء"}),
                                project.lookup("see you tomorrow", lambda _: "إلى اللقاء"))
                terms, hit = executor.submit(resolve, episode_two.memory_ref).result()
        self.assertEqual(terms, {"Captain Mira": "القبطان ميرا", "Port": "ميناء"})
        self.assertEqual(hit, "أراك غدًا!")

    def test_global_db_is_fallback_and_is_not_rewritten(self):
        ref = self.make_project("Series")
        global_store = Memory(str(self.folder / "tm.sqlite"))
        self.addCleanup(global_store.close)
        global_store.put("Mira", "ميرا العامة", "argos")
        global_store.put("Later", "لاحقًا", "argos")
        with ref.open() as memory:
            project = ProjectTranslationMemory(memory, "en", "ar")
            project.approve_translation("Mira", "ميرا الخاصة")
            def fallback(text):
                return global_store.get(text, "argos")
            self.assertEqual(project.lookup("Mira", fallback), "ميرا الخاصة")
            self.assertEqual(project.lookup("Later", fallback), "لاحقًا")
            self.assertIsNone(project.lookup("Unknown", fallback))
        self.assertEqual(global_store.get("Mira", "argos"), "ميرا العامة")
        self.assertEqual(global_store.stats()["entries"], 2)

    def test_pair_context_and_project_do_not_bleed(self):
        one = self.make_project("Series one")
        two = self.make_project("Series two")
        with one.open() as first, two.open() as second:
            main = ProjectTranslationMemory(first, "en", "ar", content="dialogue")
            main.approve_translation("Captain Mira", "القبطان ميرا")
            main.approve_term("Captain", "قبطان")
            self.assertIsNone(main.lookup("Captain", lambda _: None))
            self.assertNotIn("Captain Mira", main.project_glossary())
            for other in (ProjectTranslationMemory(first, "en", "fr", content="dialogue"),
                          ProjectTranslationMemory(first, "fr", "ar", content="dialogue"),
                          ProjectTranslationMemory(first, "en", "ar", content="narration"),
                          ProjectTranslationMemory(second, "en", "ar", content="dialogue")):
                self.assertEqual(other.lookup("Captain Mira", lambda _: "fallback"), "fallback")
            self.assertEqual(ProjectTranslationMemory(first, "en", "fr").project_glossary(), {})
            self.assertEqual(ProjectTranslationMemory(second, "en", "ar").project_glossary(), {})

    def test_project_hit_does_not_call_global_but_a_fallback_error_propagates(self):
        ref = self.make_project("Series")
        with ref.open() as memory:
            project = ProjectTranslationMemory(memory, "en", "ar")
            project.approve_translation("Mira", "ميرا")
            def broken(_):
                raise sqlite3.DatabaseError("cannot load global memory")
            self.assertEqual(project.lookup("Mira", broken), "ميرا")
            with self.assertRaisesRegex(sqlite3.DatabaseError, "cannot load global memory"):
                project.lookup("Unknown", broken)

    def test_moved_memory_and_replaced_project_fail_without_writing(self):
        original = self.make_project("Series one")
        other = self.make_project("Series two")
        with original.open() as memory:
            ProjectTranslationMemory(memory, "en", "ar").approve_term("Mira", "ميرا")
        destination = Path(memory_path(other.project_path))
        shutil.copyfile(memory_path(original.project_path), destination)
        before = destination.read_bytes()
        with self.assertRaisesRegex(ProjectMemoryError, "belongs to another project"):
            other.open()
        self.assertEqual(destination.read_bytes(), before)
        shutil.copyfile(other.project_path, original.project_path)
        with self.assertRaisesRegex(ProjectMemoryError, "project changed on disk"):
            original.open()

    def test_corrupt_or_incomplete_memory_is_not_reported_as_empty(self):
        ref = self.make_project("Series")
        sidecar = Path(memory_path(ref.project_path))
        for bad in (b"", b"this is not SQLite"):
            sidecar.write_bytes(bad)
            with self.assertRaisesRegex(ProjectMemoryError, "Could not open project translation memory"):
                ref.open()
            self.assertEqual(sidecar.read_bytes(), bad)
        sidecar.unlink()
        with ref.open() as memory:
            memory.conn.execute("DROP TABLE entries")
            memory.conn.commit()
        with self.assertRaisesRegex(ProjectMemoryError, "missing v2 project memory tables"):
            ref.open()

    def test_legacy_migration_keeps_approvals_and_machine_cache_separate(self):
        ref = self.make_project("Series")
        sidecar = memory_path(ref.project_path)
        db = sqlite3.connect(sidecar)
        try:
            db.executescript(SCHEMA_V1)
            db.execute("INSERT INTO meta VALUES ('project_id', ?)", (ref.project_id,))
            db.executemany("INSERT INTO memory (source, target, engine, edited) VALUES (?,?,?,?)",
                           [("Mira", "ميرا", "argos", 1), ("Line", "سطر", "argos", 0)])
            db.commit()
        finally:
            db.close()
        with ref.open() as memory:
            self.assertEqual(memory.get("Mira"), "ميرا")
            self.assertIsNone(memory.get("Line"))
            self.assertEqual(memory.lookup_cache("Line", "argos"), "سطر")
            self.assertEqual(memory.stats(), {"entries": 1, "edited": 1, "cached": 1})
        with ref.open() as memory:
            self.assertEqual(memory.stats(), {"entries": 1, "edited": 1, "cached": 1})

    def test_bad_legacy_rows_fail_before_project_identity_or_version_is_committed(self):
        ref = self.make_project("Series")
        db = sqlite3.connect(memory_path(ref.project_path))
        try:
            db.executescript("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                             "CREATE TABLE memory (source TEXT PRIMARY KEY);")
            db.commit()
            with self.assertRaisesRegex(ProjectMemoryError, "no verified project ID"):
                ref.open()
            db.execute("INSERT INTO meta VALUES ('project_id', ?)", (ref.project_id,))
            db.commit()
            with self.assertRaisesRegex(ProjectMemoryError, "no such column"):
                ref.open()
            self.assertEqual(db.execute("SELECT * FROM meta").fetchall(),
                             [("project_id", ref.project_id)])
        finally:
            db.close()

    def test_requires_known_pair_and_nonempty_approved_text(self):
        ref = self.make_project("Series")
        with ref.open() as memory:
            with self.assertRaisesRegex(ProjectMemoryError, "known source and target"):
                ProjectTranslationMemory(memory, "auto", "ar")
            project = ProjectTranslationMemory(memory, "en", "ar")
            with self.assertRaisesRegex(ProjectMemoryError, "needs source and target text"):
                project.approve_translation("Mira", "")
            with self.assertRaisesRegex(ProjectMemoryError, "needs source and target text"):
                project.approve_term("!!!", "ميرا")
            self.assertEqual(memory.stats()["entries"], 0)
