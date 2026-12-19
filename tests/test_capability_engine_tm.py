# -*- coding: utf-8 -*-
"""عائلة tm: القاموس والذاكرة بيتستوردوا ويتطبّقوا زي ما الشخص كتبهم.

الفحص بيمشي على كل عضو (7 أعضاء). الملفات بتتكتب هنا بترميز معروف وبتتقرا
بالكود الحقيقي، والدمج مع السطور المعدّلة بيتعمل على مستند حقيقي في مجلد
الخرج - يعني السطر اللي المستخدم عدّله بإيده هو اللي بيتقاس، مش نسخة منه.
"""
import os
import shutil
import tempfile
import unittest

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import editor_document as ed  # noqa: E402
import engine  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.tm"]


def write_srt(path, lines):
    with open(path, "w", encoding="utf-8") as handle:
        for position, text in enumerate(lines):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, text))
    return path


class MemoryFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.out = os.path.join(self.home, "output")
        os.makedirs(self.out, exist_ok=True)
        self._real = (video_clean.OUT_DIR, video_clean.APP_DATA, list(engine._TM_HANDLE))
        video_clean.OUT_DIR = self.out
        video_clean.APP_DATA = os.path.join(self.home, "app")
        os.makedirs(video_clean.APP_DATA, exist_ok=True)
        engine._TM_HANDLE[:] = []
        self.addCleanup(self._restore)

    def _restore(self):
        (video_clean.OUT_DIR, video_clean.APP_DATA, handles) = self._real
        for handle in list(engine._TM_HANDLE):
            if handle is not None:
                try:
                    handle.conn.close()
                except Exception:
                    pass
        engine._TM_HANDLE[:] = handles

    def csv(self, name, rows):
        path = os.path.join(self.home, name)
        with open(path, "w", encoding="utf-8") as handle:
            for source, target in rows:
                handle.write("%s,%s\n" % (source, target))
        return path

    # ---- الأعضاء ----

    def parse_glossary(self):
        text = "Ahmed=أحمد\n# تعليق\n\n=بلا أصل\nSame=نفس\n"
        pairs = engine.parse_glossary(text)
        self.assertEqual(pairs, {"Ahmed": "أحمد", "Same": "نفس"})

    def import_glossary(self):
        path = self.csv("glossary.csv", [("Ahmed", "أحمد"), ("Cairo", "القاهرة")])
        settings = {"glossary_text": "Old=قديم"}
        result = engine.import_glossary(path, settings)
        self.assertEqual(result["read"], 2)
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["total"], 3)
        self.assertIn("Old=قديم", settings["glossary_text"])
        self.assertIn("Ahmed=أحمد", settings["glossary_text"])
        # الاستيراد التاني لنفس الملف ما بيكررش سطور
        again = engine.import_glossary(path, settings)
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["total"], 3)

    def import_tm(self):
        path = self.csv("tm.csv", [("hello", "أهلا"), ("world", "عالم")])
        result = engine.import_tm(path)
        self.assertEqual(result["read"], 2)
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["total"], 2)
        again = engine.import_tm(path)
        self.assertEqual(again["added"], 0, "the same rows were stored twice")
        self.assertEqual(again["total"], 2)

    def tm_stats(self):
        before = engine.tm_stats()["entries"]
        engine.tm_memory().put("a brand new line %d" % before, "سطر جديد", "")
        self.assertEqual(engine.tm_stats()["entries"], before + 1)
        # نفس السطر تاني ما بيعدّش مرتين
        engine.tm_memory().put("a brand new line %d" % before, "سطر جديد", "")
        self.assertEqual(engine.tm_stats()["entries"], before + 1)

    def memory_path(self):
        path = engine.memory_path()
        self.assertEqual(os.path.basename(path), "tm.sqlite")
        self.assertEqual(os.path.dirname(os.path.abspath(path)),
                         os.path.abspath(video_clean.APP_DATA))

    def merge_kept_edits(self):
        source = write_srt(os.path.join(self.home, "movie.srt"),
                           ["Hello there", "World now", "Third line"])
        target = write_srt(os.path.join(self.out, "movie_ar.srt"),
                           ["واحد", "اتنين بإيدي", "تلاتة"])
        document = ed.record_translation(
            [[0.0, 1.0, "واحد"], [1.0, 2.0, "اتنين"], [2.0, 3.0, "تلاتة"]],
            [[0.0, 1.0, "Hello there"], [1.0, 2.0, "World now"], [2.0, 3.0, "Third line"]],
            source_file=source, target_lang="ar", target_file=target)
        document.set_text(1, "اتنين بإيدي")
        ed.save_sidecar(document, target)
        machine = write_srt(os.path.join(self.out, "movie_ar_2.srt"),
                            ["new one", "new two", "new three"])
        merged = engine.merge_kept_edits(machine, source, "ar")
        self.assertEqual(os.path.abspath(merged), os.path.abspath(target))
        rows = engine.read_subs(merged)
        self.assertEqual(rows[1][2], "اتنين بإيدي", "the edit made by hand was overwritten")
        self.assertEqual(rows[0][2], "new one", "the new translation did not arrive")
        self.assertFalse(os.path.exists(machine), "the raw machine copy was left behind")
        # مفيش ملف معدّل = مفيش دمج، والمحرك زي ما هو
        lone = write_srt(os.path.join(self.home, "other.srt"), ["a", "b"])
        machine2 = write_srt(os.path.join(self.out, "other_ar.srt"), ["x", "y"])
        self.assertEqual(engine.merge_kept_edits(machine2, lone, "ar"), machine2)

    def last_merge_report(self):
        engine._LAST_MERGE.clear()
        self.assertEqual(engine.last_merge_report(), {})
        engine._LAST_MERGE.update({"kept": 2, "refreshed": 1})
        self.assertEqual(engine.last_merge_report(), {"kept": 2, "refreshed": 1})
        # نسخة، مش المرجع: الواجهة ما تقدرش تغيّر التقرير اللي المحرك سايبه
        engine.last_merge_report()["kept"] = 99
        self.assertEqual(engine._LAST_MERGE["kept"], 2)
        engine._LAST_MERGE.clear()

    # ---- الفحص ----

    def test_engine_parse_glossary(self):
        check_member('family.tm', 'engine:parse_glossary', self.parse_glossary)

    def test_engine_import_glossary(self):
        check_member('family.tm', 'engine:import_glossary', self.import_glossary)

    def test_engine_import_tm(self):
        check_member('family.tm', 'engine:import_tm', self.import_tm)

    def test_engine_tm_stats(self):
        check_member('family.tm', 'engine:tm_stats', self.tm_stats)

    def test_engine_memory_path(self):
        check_member('family.tm', 'engine:memory_path', self.memory_path)

    def test_engine_merge_kept_edits(self):
        check_member('family.tm', 'engine:merge_kept_edits', self.merge_kept_edits)

    def test_engine_last_merge_report(self):
        check_member('family.tm', 'engine:last_merge_report', self.last_merge_report)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        self.assertEqual(sorted(['engine:import_glossary', 'engine:import_tm', 'engine:last_merge_report', 'engine:memory_path', 'engine:merge_kept_edits', 'engine:parse_glossary', 'engine:tm_stats']), sorted(members('family.tm')))

if __name__ == "__main__":
    unittest.main()
