# -*- coding: utf-8 -*-
"""الذاكرة: الموافق عليه بشريًا بيكسب، والتصدير ما بيضيّعش التعديل.

المرجع: صف محرك «Total → machine» وصف موافق عليه «Total → human». التصدير
كان بياخد واحد منهم حسب ترتيب الإدخال، والقراءة كانت بتفضّل صف المحرك، فتصحيح
المستخدم كان بيتحفظ ويتصدّر ويتجاهَل في نفس الوقت.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402
try:  # pragma: no cover - الواجهة اختيارية في التشغيل ده
    from PySide6 import QtWidgets
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False
import tm  # noqa: E402
import memory_io  # noqa: E402


class MemoryPrecedenceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self._real_path = engine.memory_path
        engine.memory_path = lambda: os.path.join(self.folder, "tm.sqlite")
        engine._TM_HANDLE.clear()
        self.memory = engine.tm_memory()

    def tearDown(self):
        engine._TM_HANDLE.clear()
        engine.memory_path = self._real_path

    def approved(self, source, target, src="en", dst="ar"):
        self.memory.put(source, target, tm.import_engine("ok", src, dst))

    def test_the_approved_row_wins_whatever_the_insertion_order(self):
        for machine_first in (True, False):
            with self.subTest(machine_first=machine_first):
                engine._TM_HANDLE.clear()
                engine.memory_path = lambda: os.path.join(
                    tempfile.mkdtemp(), "tm.sqlite")
                memory = engine.tm_memory()
                if machine_first:
                    memory.put("Total", "machine", "hy-mt3")
                    memory.put("Total", "human", tm.import_engine("ok", "en", "ar"))
                else:
                    memory.put("Total", "human", tm.import_engine("ok", "en", "ar"))
                    memory.put("Total", "machine", "hy-mt3")
                target = os.path.join(self.folder, "out-%s.tmx" % machine_first)
                engine.export_tm(target, "en", "ar")
                # الاختبار بيقارن النص، مش عدد الصفوف: العدد كان صح والتعديل ضايع
                rows = dict(memory_io.read_tm(target))
                self.assertEqual(rows.get("Total"), "human")

    def test_lookup_serves_the_approved_row_not_the_machine_row(self):
        self.memory.put("Total", "machine", "hy-mt3")
        self.approved("Total", "human")
        self.assertEqual(
            engine.memory_lookup(self.memory, "Total", "hy-mt3", "en", "ar"), "human")

    def test_lookup_still_serves_the_machine_row_when_nothing_was_approved(self):
        self.memory.put("Total", "machine", "hy-mt3")
        self.assertEqual(
            engine.memory_lookup(self.memory, "Total", "hy-mt3", "en", "ar"), "machine")

    def test_the_export_keeps_a_pending_row_and_it_comes_back_pending(self):
        """الصف المستني مراجعة بيتصدّر، وبيرجع مستني مراجعة مش موافق عليه.

        التصدير نسخة المستخدم: مكان شغله الوحيد لو قاعدة البيانات ضاعت، فإخفاء
        الصف منه بيمسح شغله بدل ما يحجب ترجمة. الحجب مكانه القراءة، والرحلة
        ذهاب وعودة بتحفظ النص وحالته مع بعض. الاختبار ده مش دعوة للموافقة على
        الصف تلقائيًا - لو اتغيّر عشان "يبقى صح" يبقى ده العيب اللي كان هنا.
        """
        pending = tm.import_engine("pending", "en", "ar")
        self.memory.put("Total", "pending text", pending)
        target = os.path.join(self.folder, "pending.tmx")
        self.assertEqual(engine.export_tm(target, "en", "ar"), 1)
        self.assertEqual(memory_io.read_tm(target), [("Total", "pending text")])

        # القراءة لسه ما بتخدمش الصف ده: الترجمة بتقرا imp:ok بس
        self.assertIsNone(engine.memory_lookup(self.memory, "Total", "hy-mt3", "en", "ar"))

        # والرحلة ذهاب وعودة بترجّعه مستني مراجعة، مش موافق عليه
        engine.import_tm(target)
        engines = [row[0] for row in self.memory.conn.execute(
            "SELECT engine FROM tm WHERE source = ?", ("Total",)).fetchall()]
        self.assertTrue(any(str(name).startswith(tm.IMPORT_PENDING) for name in engines),
                        engines)
        self.assertFalse(any(str(name).startswith(tm.IMPORT_OK) for name in engines),
                         engines)

    def test_a_pending_row_of_another_pair_is_not_exported(self):
        self.memory.put("Total", "gesamt", tm.import_engine("pending", "fr", "de"))
        target = os.path.join(self.folder, "otherpair.tmx")
        self.assertEqual(engine.export_tm(target, "en", "ar"), 0)
        self.assertEqual(memory_io.read_tm(target), [])

    def test_an_approved_row_beats_a_pending_one_for_the_same_source(self):
        """صف واحد لكل أصل: الموافق عليه هو اللي بيتكتب، مش المستني مراجعة."""
        for pending_first in (True, False):
            with self.subTest(pending_first=pending_first):
                engine._TM_HANDLE.clear()
                engine.memory_path = lambda: os.path.join(
                    tempfile.mkdtemp(), "tm.sqlite")
                memory = engine.tm_memory()
                pending = ("Total", "imported", tm.import_engine("pending", "en", "ar"))
                approved = ("Total", "reviewed", tm.import_engine("ok", "en", "ar"))
                for row in ((pending, approved) if pending_first else (approved, pending)):
                    memory.put(*row)
                target = os.path.join(self.folder, "both-%s.tmx" % pending_first)
                engine.export_tm(target, "en", "ar")
                self.assertEqual(dict(memory_io.read_tm(target)).get("Total"), "reviewed")

    def test_the_export_never_writes_another_pairs_row(self):
        self.approved("Total", "gesamt", "fr", "de")
        self.approved("Total", "human", "en", "ar")
        target = os.path.join(self.folder, "pair.tmx")
        engine.export_tm(target, "en", "ar")
        self.assertEqual(dict(memory_io.read_tm(target)).get("Total"), "human")

    def test_the_export_labels_the_pair_instead_of_und(self):
        self.approved("Total", "human", "en", "ar")
        target = os.path.join(self.folder, "langs.tmx")
        engine.export_tm(target)
        _rows, source, dest = memory_io.read_pairs_with_langs(target)
        self.assertEqual((source, dest), ("en", "ar"))

    def test_the_export_is_the_same_file_twice(self):
        self.memory.put("b", "٢", "hy-mt3")
        self.memory.put("a", "١", "hy-mt3")
        first = os.path.join(self.folder, "one.tmx")
        second = os.path.join(self.folder, "two.tmx")
        engine.export_tm(first, "en", "ar")
        engine.export_tm(second, "en", "ar")
        with open(first, "rb") as handle:
            one = handle.read()
        with open(second, "rb") as handle:
            two = handle.read()
        self.assertEqual(one, two)

    def test_the_export_groups_on_the_memory_key_not_on_spelling(self):
        """«Total» و«Total!» أصل واحد في الذاكرة، فلازم يكونوا صف واحد في الملف.

        العيب اللي اتقاس: التصدير كان بيجمّع بـcasefold، فالاتنين بيتصدّروا
        صفين، والاستيراد بيرجّعهم صف واحد على المفتاح المطبَّع - فصف المحرك
        اللي كان الأول كان بيكسب، وتعديل المستخدم يضيع في الرحلة ذهاب وعودة.
        """
        self.memory.put("Total", "machine", "hy-mt3")
        self.approved("Total!", "edited", "en", "ar")
        # القراءة قبل التصدير بتخدم الصف الموافق عليه
        self.assertEqual(
            engine.memory_lookup(self.memory, "Total!", "hy-mt3", "en", "ar"), "edited")
        target = os.path.join(self.folder, "normalized.tmx")
        self.assertEqual(engine.export_tm(target, "en", "ar"), 1)
        self.assertEqual(dict(memory_io.read_tm(target)).get("Total!"), "edited")

        # وبعد الاستيراد، القراءة لسه بتخدم تعديل المستخدم: الصف اللي في الملف
        # أصله موجود ومطابق، فما بيدخلش تاني كصف مستني مراجعة
        engine.import_tm(target)
        self.assertEqual(engine.tm_pending_count(), 0)
        self.assertEqual(
            engine.memory_lookup(self.memory, "Total!", "hy-mt3", "en", "ar"), "edited")

    def test_a_no_pair_backup_keeps_the_pair_it_can_and_says_what_it_left_out(self):
        self.memory.put("Total", "pending text", tm.import_engine("pending", "en", "ar"))
        self.memory.put("Haus", "بيت", tm.import_engine("pending", "fr", "de"))
        target = os.path.join(self.folder, "backup.tmx")
        disclosure = {}
        count = engine.export_tm(target, disclosure=disclosure)
        # الزوج اللي في الملف هو زوج الصفوف المستنية، مش und
        rows, source, dest = memory_io.read_pairs_with_langs(target)
        self.assertEqual(count, 1)
        self.assertEqual((source, dest), ("en", "ar"))
        # واللي اتساب بره بيتقال، مش بيتساب في صمت
        self.assertEqual(disclosure.get("skipped_pairs"), {"fr-de": 1})


if __name__ == "__main__":
    unittest.main()
