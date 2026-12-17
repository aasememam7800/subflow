# -*- coding: utf-8 -*-
"""المحرك: تصدير القاموس والذاكرة واستيرادهم، والسطر المستورد بيتستخدم فعلًا."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402
import tm  # noqa: E402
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

    def test_an_imported_row_is_not_served_until_the_user_approves_it(self):
        # المستورد بيتخزن pending: الذاكرة ما بترجّعوش للترجمة قبل الموافقة،
        # عشان ملف حد تاني ما يغيّرش ترجمة من غير ما المستخدم يشوفه.
        source = os.path.join(self.folder, "tm.tmx")
        memory_io.write_tm(source, [("Total", "Gesamt")], "fr", "de")
        result = engine.import_tm(source)
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["pending"], 1)
        self.assertEqual(result["pair"], "fr-de")
        memory = engine.tm_memory()
        self.assertIsNone(memory.get("Total", ""))
        self.assertIsNone(memory.get("Total", "hymt"))
        self.assertIsNone(memory.get("Total", tm.import_engine("ok", "fr", "de")))

    def test_mixed_language_tmx_never_adds_a_pending_or_approved_row(self):
        source = os.path.join(self.folder, "mixed.tmx")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('<tmx><header srclang="en"/><body>'
                         '<tu><tuv xml:lang="en"><seg>One</seg></tuv>'
                         '<tuv xml:lang="fr"><seg>Un</seg></tuv></tu>'
                         '<tu><tuv xml:lang="en"><seg>Two</seg></tuv>'
                         '<tuv xml:lang="de"><seg>Zwei</seg></tuv></tu></body></tmx>')
        with self.assertRaisesRegex(memory_io.MemoryIOError, "en-fr.*en-de"):
            engine.import_tm(source)
        self.assertEqual(engine.tm_pending_count(), 0)
        self.assertEqual(engine.tm_stats()["entries"], 0)

    def test_a_foreign_pair_never_answers_a_different_project(self):
        source = os.path.join(self.folder, "tm.tmx")
        memory_io.write_tm(source, [("Total", "Gesamt")], "fr", "de")
        engine.import_tm(source)
        self.assertEqual(engine.tm_approve_imports(), 1)
        memory = engine.tm_memory()
        self.assertEqual(memory.get("Total", tm.import_engine("ok", "fr", "de")),
                         "Gesamt")
        self.assertIsNone(memory.get("Total", tm.import_engine("ok", "ar", "en")))
        self.assertIsNone(memory.get("Total", ""))
        self.assertIsNone(memory.get("Total", "hymt"))

    def test_approving_one_row_leaves_the_others_waiting(self):
        source = os.path.join(self.folder, "tm.tmx")
        memory_io.write_tm(source, [("a", "١"), ("b", "٢"), ("c", "٣")], "ar", "en")
        engine.import_tm(source)
        rows = engine.tm_pending_imports()
        self.assertEqual(len(rows), 3)
        self.assertEqual(engine.tm_approve_imports([rows[0]["key"]]), 1)
        self.assertEqual(engine.tm_pending_count(), 2)
        memory = engine.tm_memory()
        self.assertEqual(memory.get("a", tm.import_engine("ok", "ar", "en")), "١")
        self.assertIsNone(memory.get("b", tm.import_engine("ok", "ar", "en")))
        self.assertEqual(engine.tm_discard_imports([rows[1]["key"]]), 1)
        self.assertEqual(engine.tm_pending_count(), 1)

    def test_a_csv_import_without_a_pair_is_unknown_until_the_user_says(self):
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("a", "١")])
        result = engine.import_tm(source)
        self.assertEqual(result["pair"], "?-?")
        rows = engine.tm_pending_imports()
        self.assertEqual(rows[0]["pair"], "?-?")
        self.assertEqual(engine.tm_approve_imports(None, "ar", "en"), 1)
        memory = engine.tm_memory()
        self.assertEqual(memory.get("a", tm.import_engine("ok", "ar", "en")), "١")

    def test_a_row_that_collides_on_the_key_is_counted_once(self):
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("Hello, world!", "مرحبا بالعالم"),
                                    ("Hello world", "أهلا بالعالم")])
        result = engine.import_tm(source)
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["total"], 1)
        self.assertEqual(engine.tm_pending_count(), 1)

    def test_old_imports_are_tagged_once_and_then_reviewed(self):
        memory = engine.tm_memory()
        memory.put_many([("Total", "Gesamt"), ("Haus", "منزل")], "")
        # عملية جديدة: أول ما الذاكرة تتفتح، الهجرة بتتنفّذ - مش مستنية
        # حد يفتح صفحة الإعدادات
        engine._TM_HANDLE.clear()
        engine._IMPORTS_TAGGED[0] = False
        memory = engine.tm_memory()
        self.assertTrue(engine.imports_tagged())
        self.assertEqual(engine.tm_pending_count(), 2)
        # النداء التاني بيكلّف استعلام واحد وبيرجّع صفر
        self.assertEqual(engine.tag_old_imports({}), 0)
        self.assertEqual(engine.tm_pending_count(), 2)

    def test_opening_the_memory_keeps_the_users_settings(self):
        # أول فتح للذاكرة بيهاجر الصفوف القديمة، وكان بيحفظ علامة الهجرة على
        # قاموس فاضي - فالملف كان بيتكتب من جديد ومفاتيح المستخدم كلها بتضيع.
        settings_path = os.path.join(self.folder, "settings.json")
        real = {"language": "ar", "denoise": True, "whisper_model": "medium",
                "output_dir": "/home/u/out", "glossary_text": "أ=1", "font_scale": 120}
        with open(settings_path, "w", encoding="utf-8") as handle:
            json.dump(real, handle, ensure_ascii=False)
        saved = (engine._vc.SETTINGS_PATH, engine._vc._OWNS_SETTINGS[0],
                 engine._IMPORTS_TAGGED[0])
        engine._vc.SETTINGS_PATH = settings_path
        engine._vc._OWNS_SETTINGS[0] = True
        engine._IMPORTS_TAGGED[0] = False
        try:
            engine.tm_memory()          # أول ترجمة بعد التحديث، من غير ما حد يفتح الإعدادات
        finally:
            (engine._vc.SETTINGS_PATH, engine._vc._OWNS_SETTINGS[0],
             engine._IMPORTS_TAGGED[0]) = saved
        with open(settings_path, encoding="utf-8") as handle:
            after = json.load(handle)
        for key, value in real.items():
            self.assertEqual(after.get(key), value, "settings key %r was lost" % key)
        self.assertTrue(after.get("imports_tagged_v1"))

    def test_opening_the_memory_actually_tags_the_old_rows(self):
        """الفتح لازم يهاجر فعلًا، مش يبلع خطأ ويقول «ما اشتغلتش».

        العيب اللي الاختبار ده بيمسكه: الهجرة كانت بتنادي دالة مش موجودة في
        الفرع، والنداء محاط بـtry/except، فكان بيتم رمي الخطأ في اللوج
        و_IMPORTS_TAGGED تفضل False - يعني الصف القديم اللي محركه فاضي يفضل
        يتخدم زي الأول، وهو بالظبط العيب اللي الفرع ده موجود عشان يصلحه.
        """
        engine._TM_HANDLE.clear()
        engine.tm_memory().put("Total", "Gesamt", "")
        engine._IMPORTS_TAGGED[0] = False
        engine._TM_HANDLE.clear()
        # قراءة إعدادات ناجحة: الملف مقروء في التشغيل ده، فالهجرة مسموح لها تكتب
        saved_marker = engine._vc._LAST_LOAD[0]
        engine._vc._LAST_LOAD[0] = engine._vc.SETTINGS_PATH
        try:
            memory = engine.tm_memory()
        finally:
            engine._vc._LAST_LOAD[0] = saved_marker
        self.assertTrue(engine.imports_tagged(),
                        "opening the memory did not run the migration")
        rows = memory.conn.execute(
            "SELECT target, engine FROM tm WHERE source = ?", ("Total",)).fetchall()
        self.assertEqual(rows, [("Gesamt", tm.import_engine("pending", "", ""))])
        self.assertIsNone(memory.get("Total", ""))
        self.assertIsNone(memory.get("Total", tm.import_engine("ok", "en", "de")))
        self.assertEqual(engine.tm_approve_imports(None, "en", "de"), 1)
        self.assertEqual(memory.get("Total", tm.import_engine("ok", "en", "de")), "Gesamt")

    def test_approving_with_the_same_language_twice_writes_nothing(self):
        # زوج ar-ar بيتبني لما المستخدم يوافق والصندوقين على نفس اللغة،
        # والصف ده ما بيتقريش في أي ترجمة - يعني الموافقة بتضيّعه في صمت.
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("a", "١")])
        engine.import_tm(source)
        self.assertEqual(engine.tm_pending_count(), 1)
        self.assertEqual(engine.tm_approve_imports(None, "ar", "ar"), 0)
        self.assertEqual(engine.tm_pending_count(), 1)
        self.assertEqual(engine.tm_approve_imports(None, "ar", "en"), 1)

    def test_a_settings_read_that_failed_never_writes_over_the_file(self):
        # ملف إعدادات مش JSON: القراءة بترجع الافتراضيات. لو الهجرة حفظت
        # علامتها، الافتراضيات بتمسح إعدادات المستخدم الحقيقية.
        settings_path = os.path.join(self.folder, "settings.json")
        broken = b'{"language": "ar", "denoise": tr'
        with open(settings_path, "wb") as handle:
            handle.write(broken)
        saved = (engine._vc.SETTINGS_PATH, engine._vc._OWNS_SETTINGS[0],
                 engine._vc._LAST_LOAD[0], engine._IMPORTS_TAGGED[0])
        engine._vc.SETTINGS_PATH = settings_path
        engine._vc._OWNS_SETTINGS[0] = True
        engine._vc._LAST_LOAD[0] = ""
        engine._IMPORTS_TAGGED[0] = False
        try:
            engine.tm_memory()
            tagged = engine.imports_tagged()      # قبل ما نرجّع الحالة القديمة
        finally:
            (engine._vc.SETTINGS_PATH, engine._vc._OWNS_SETTINGS[0],
             engine._vc._LAST_LOAD[0], engine._IMPORTS_TAGGED[0]) = saved
        with open(settings_path, "rb") as handle:
            self.assertEqual(handle.read(), broken)
        # والهجرة ما اشتغلتش: الفتح الجاي بيحاول تاني
        self.assertFalse(tagged)



    def test_a_tmx_this_app_exported_without_a_pair_can_be_imported_back(self):
        # المسار اللي المستخدم بيمشيه فعلًا: تصدير من غير ما يختار زوج، وبعدين
        # استيراد نفس الملف. كان بيترفض كأن اللغتين زي بعض، لأن und-und بتتحول
        # ?-? والمقارنة كانت بتقول «نفس اللغة».
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("SubFlow", "سب فلو"), ("cue", "سطر")])
        engine.import_tm(source)
        exported = os.path.join(self.folder, "exported.tmx")
        self.assertEqual(engine.export_tm(exported), 2)
        self.assertEqual(memory_io.read_pairs_with_langs(exported)[1:], ("und", "und"))
        result = engine.import_tm(exported)
        self.assertEqual(result["read"], 2)
        # والصفوف بتستنى مراجعة، مش بتتخدم على طول
        self.assertEqual(engine.tm_pending_count(), 2)

    def test_an_import_that_names_one_language_twice_is_refused(self):
        source = os.path.join(self.folder, "tm.csv")
        memory_io.write_tm(source, [("a", "١")])
        with self.assertRaises(memory_io.MemoryIOError):
            engine.import_tm(source, "ar", "ar")
        self.assertEqual(engine.tm_pending_count(), 0)

    def test_a_first_run_with_no_settings_file_still_migrates(self):
        # أول تشغيل: مفيش ملف إعدادات خالص، فمفيش حاجة تتكتب فوقها. الهجرة
        # لازم تشتغل زي ما كانت، وإلا الصفوف القديمة ما تتراجعش أبدًا.
        settings_path = os.path.join(self.folder, "absent.json")
        memory = engine.tm_memory()
        memory.put_many([("Total", "Gesamt")], "")
        saved = (engine._vc.SETTINGS_PATH, engine._vc._OWNS_SETTINGS[0],
                 engine._vc._LAST_LOAD[0], engine._IMPORTS_TAGGED[0])
        engine._vc.SETTINGS_PATH = settings_path
        engine._vc._OWNS_SETTINGS[0] = False
        engine._vc._LAST_LOAD[0] = ""
        engine._IMPORTS_TAGGED[0] = False
        engine._TM_HANDLE.clear()
        try:
            engine.tm_memory()
            tagged = engine.imports_tagged()
        finally:
            (engine._vc.SETTINGS_PATH, engine._vc._OWNS_SETTINGS[0],
             engine._vc._LAST_LOAD[0], engine._IMPORTS_TAGGED[0]) = saved
        self.assertTrue(tagged)
        self.assertEqual(engine.tm_pending_count(), 1)

    def test_a_stale_empty_engine_row_is_never_served_after_the_retag(self):
        # العيب اللي Muse لقيته: الهجرة كانت مربوطة بصفحة الإعدادات، فاللي
        # بيترجم على طول كان ممكن يقابل الصف القديم ويتخدم.
        memory = engine.tm_memory()
        memory.put_many([("Total", "Gesamt")], "")
        self.assertEqual(memory.get("Total", ""), "Gesamt")
        engine._TM_HANDLE.clear()
        engine._IMPORTS_TAGGED[0] = False
        memory = engine.tm_memory()          # فتح الذاكرة بيهاجر
        self.assertIsNone(engine.memory_lookup(memory, "Total", "hymt", "en", "ar"))
        self.assertIsNone(engine.memory_lookup(memory, "Total", "", "en", "ar"))
        self.assertIsNone(memory.get("Total", ""))
        self.assertEqual(engine.tm_pending_count(), 1)


if __name__ == "__main__":
    unittest.main()
