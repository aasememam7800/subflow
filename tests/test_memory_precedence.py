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


class SettingsGuardTests(unittest.TestCase):
    """الحفظ بيقف على دليل من القراءة الحالية، مش على علامة قديمة."""

    def setUp(self):
        import video_clean
        self.vc = video_clean
        self.folder = tempfile.mkdtemp()
        self._path = video_clean.SETTINGS_PATH
        self._load = list(video_clean._LAST_LOAD)
        self._owns = list(video_clean._OWNS_SETTINGS)
        video_clean.SETTINGS_PATH = os.path.join(self.folder, "settings.json")
        video_clean._OWNS_SETTINGS[0] = True
        video_clean._LAST_LOAD[0] = ""

    def tearDown(self):
        self.vc.SETTINGS_PATH = self._path
        self.vc._LAST_LOAD[0] = self._load[0]
        self.vc._OWNS_SETTINGS[0] = self._owns[0]

    def test_a_failed_read_after_a_success_refuses_to_write(self):
        path = self.vc.SETTINGS_PATH
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('{"language": "en", "glossary_text": "SubFlow=سب فلو"}')
        settings = self.vc.load_settings()
        self.assertEqual(settings.get("language"), "en")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{ this is not json")
        before = open(path, "rb").read()
        self.vc.load_settings()
        self.assertFalse(self.vc.save_settings(dict(settings)))
        self.assertEqual(open(path, "rb").read(), before)

    def test_the_first_run_still_writes_a_file(self):
        # ملف مش موجود: مفيش حاجة تتكتب فوقها، فأول تشغيل لازم يشتغل
        self.assertTrue(self.vc.save_settings({"language": "ar"}))
        self.assertTrue(os.path.exists(self.vc.SETTINGS_PATH))


@unittest.skipUnless(HAVE_QT, "needs PySide6")
class SettingsPageRefusalTests(unittest.TestCase):
    """رفض الحفظ لازم يبان على الشاشة، مش يتبلع في قيمة راجعة."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()

    def test_a_refused_save_is_visible_on_the_settings_page(self):
        from subflow_qt import pages
        from subflow_qt.strings import tr

        class _Engine:
            def __getattr__(self, name):
                return lambda *a, **k: None

            def save_settings(self, settings):
                return False

        page = pages.SettingsPage(_Engine(), {})
        self.assertFalse(page._persist_settings())
        self.assertTrue(page.save_status.isVisibleTo(page))
        self.assertEqual(page.save_status.text(), tr("settings_not_saved"))

    def test_a_successful_save_clears_the_message(self):
        from subflow_qt import pages

        class _Engine:
            def __getattr__(self, name):
                return lambda *a, **k: None

            def save_settings(self, settings):
                return True

        page = pages.SettingsPage(_Engine(), {})
        self.assertTrue(page._persist_settings())
        self.assertFalse(page.save_status.isVisibleTo(page))


if __name__ == "__main__":
    unittest.main()
