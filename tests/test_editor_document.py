# -*- coding: utf-8 -*-
"""اختبارات مستند الترجمة: مين كتب كل سطر، وإعادة الترجمة بتحمي إيه.

كل الاختبارات دي من غير واجهة (مفيش PySide6)، لأن القرار نفسه (إيه اللي
يتحفظ وإيه اللي يتحدّث وإيه اللي بقى قديم) لازم يكون متغطي في أي مكان.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import editor_document as ed


def rows(*texts):
    return [[float(index), float(index) + 1.0, text] for index, text in enumerate(texts)]


def texts(row_list):
    return [row[2] for row in row_list]


def write_srt(path, row_list):
    """ملف ترجمة حقيقي على القرص، عشان البحث والقراءة يشتغلوا عليه."""
    with open(path, "w", encoding="utf-8") as handle:
        for position, row in enumerate(row_list):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, row[2]))
    return path


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.doc = ed.Document.from_rows(rows("one", "two", "three"),
                                         sources=["one", "two", "three"])
        self.doc.source_file = "/films/a.srt"
        self.doc.target_lang = "ar"
        self.doc.src_digest = ed.source_digest(rows("one", "two", "three"))

    def test_a_hand_edit_survives_a_rerun_and_the_machine_lines_refresh(self):
        self.doc.set_text(1, "اتنين (المستخدم)")
        report = self.doc.apply_machine(
            ["واحد جديد", "اتنين من المحرك", "تلاتة جديد"],
            ["one", "two", "three"])
        self.assertTrue(report.aligned)
        self.assertEqual(report.kept, 1)
        self.assertEqual(report.refreshed, 2)
        self.assertEqual(texts(self.doc.rows()),
                         ["واحد جديد", "اتنين (المستخدم)", "تلاتة جديد"])
        self.assertEqual(self.doc.state_of(1), ed.EDITED)

    def test_an_edit_made_outside_the_app_is_protected_too(self):
        """الملف اتغيّر من محرر تاني: النص ده مش بتاعنا، فما بنكتبش فوقه."""
        folder = tempfile.mkdtemp()
        try:
            target = os.path.join(folder, "a_ar.srt")
            # إحنا كتبنا الترجمة دي قبل كده، وكلها نص محرك
            document = ed.Document.from_rows(rows("واحد", "اتنين", "تلاتة"))
            ed.save_sidecar(document, target)
            # وبعدين حد عدّل السطر التاني من محرر تاني
            write_srt(target, rows("واحد", "عدّلها في محرر تاني", "تلاتة"))
            document = ed.attach(target, rows("واحد", "عدّلها في محرر تاني", "تلاتة"))
            self.assertEqual(document.protected(), [1])
            report = document.apply_machine(
                ["واحد المحرك", "اتنين المحرك", "تلاتة المحرك"],
                ["one", "two", "three"])
            self.assertEqual(report.kept, 1)
            self.assertEqual(document.rows()[1][2], "عدّلها في محرر تاني")
            self.assertEqual(document.rows()[0][2], "واحد المحرك")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_the_edit_record_survives_a_restart(self):
        folder = tempfile.mkdtemp()
        try:
            target = os.path.join(folder, "a_ar.srt")
            self.doc.set_text(0, "واحد بإيد المستخدم")
            ed.save_sidecar(self.doc, target)
            document = ed.attach(target, self.doc.rows())
            self.assertEqual(document.protected(), [0])
            report = document.apply_machine(["واحد المحرك", "٢", "٣"],
                                            ["one", "two", "three"])
            self.assertEqual(report.kept, 1)
            self.assertEqual(document.rows()[0][2], "واحد بإيد المستخدم")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_changed_source_makes_the_kept_translation_stale(self):
        """الأصل اتغيّر: الترجمة القديمة مش صحيحة، فبنقول كده وما بنمسحهاش."""
        self.doc.set_text(1, "اتنين بإيد المستخدم")
        report = self.doc.apply_machine(
            ["one", "two changed", "three"],
            ["one", "two changed", "three"])
        self.assertEqual(report.stale, 1)
        self.assertEqual(report.kept, 0)
        self.assertEqual(self.doc.state_of(1), ed.STALE)
        self.assertEqual(self.doc.rows()[1][2], "اتنين بإيد المستخدم")
        self.assertEqual(self.doc.stale_cues(), [1])

    def test_a_stale_line_is_not_stale_again_after_the_source_is_seen(self):
        self.doc.set_text(1, "اتنين بإيد المستخدم")
        self.doc.apply_machine(["one", "two changed", "three"],
                               ["one", "two changed", "three"])
        report = self.doc.apply_machine(["one", "two changed", "three"],
                                        ["one", "two changed", "three"])
        self.assertEqual(report.stale, 0)
        self.assertEqual(self.doc.state_of(1), ed.EDITED)

    def test_a_whole_file_change_counts_when_no_per_line_source_was_recorded(self):
        """مفيش نص أصلي لكل سطر: الحكم من بصمة الملف كله، وبنقول إننا مش متأكدين."""
        document = ed.Document.from_rows(rows("واحد", "اتنين"))
        document.set_text(0, "واحد بإيدي")
        report = document.apply_machine(["a", "b"], ["", ""], src_changed=True)
        self.assertEqual(report.stale, 1)
        self.assertEqual(document.state_of(0), ed.STALE)
        fresh = ed.Document.from_rows(rows("واحد", "اتنين"))
        fresh.set_text(0, "واحد بإيدي")
        report = fresh.apply_machine(["a", "b"], ["", ""], src_changed=None)
        self.assertEqual(report.kept, 1)
        self.assertEqual(report.unverified, 1)
        self.assertEqual(fresh.rows()[0][2], "واحد بإيدي")

    def test_a_compared_unchanged_whole_file_does_not_count_as_unverified(self):
        fresh = ed.Document.from_rows(rows("واحد", "اتنين"))
        fresh.set_text(0, "واحد بإيدي")
        report = fresh.apply_machine(["a", "b"], ["", ""], src_changed=False)
        self.assertEqual(report.kept, 1)
        self.assertEqual(report.unverified, 0)
        self.assertEqual(fresh.rows()[0][2], "واحد بإيدي")

    def test_translate_anyway_replaces_the_edit_when_the_user_asks(self):
        self.doc.set_text(1, "اتنين بإيد المستخدم")
        report = self.doc.apply_machine(["١", "اتنين المحرك", "٣"],
                                        ["one", "two", "three"],
                                        translate_edited=True)
        self.assertEqual(report.translated, 1)
        self.assertEqual(report.refreshed, 2)
        self.assertEqual(self.doc.rows()[1][2], "اتنين المحرك")
        self.assertEqual(self.doc.protected(), [])

    def test_a_different_line_count_is_refused_instead_of_guessed(self):
        self.doc.set_text(1, "اتنين بإيد المستخدم")
        before = self.doc.rows()
        report = self.doc.apply_machine(["١", "٢"], ["one", "two"])
        self.assertFalse(report.aligned)
        self.assertEqual(report.reason, "count")
        self.assertEqual(self.doc.rows(), before)

    def test_release_makes_the_line_the_machines_again(self):
        self.doc.set_text(0, "واحد بإيدي")
        freed = self.doc.release([0])
        self.assertEqual(freed, [0])
        self.assertEqual(self.doc.protected(), [])
        report = self.doc.apply_machine(["واحد المحرك", "٢", "٣"],
                                        ["one", "two", "three"])
        self.assertEqual(report.kept, 0)
        self.assertEqual(self.doc.rows()[0][2], "واحد المحرك")

    def test_times_only_edits_do_not_protect_the_text(self):
        changed = self.doc.rows()
        changed[0][0], changed[0][1] = 5.0, 6.0
        self.doc.sync(changed)
        self.assertEqual(self.doc.protected(), [])
        report = self.doc.apply_machine(["واحد المحرك", "٢", "٣"],
                                        ["one", "two", "three"])
        self.assertEqual(report.refreshed, 3)

    def test_deleting_a_line_does_not_turn_the_rest_into_hand_edits(self):
        """مسح سطر مش معناه إن كل اللي بعده بقى تعديل يدوي."""
        self.doc.set_text(0, "واحد بإيدي")
        self.doc.sync(rows("واحد بإيدي", "three"))
        self.assertEqual(self.doc.protected(), [0])
        report = self.doc.apply_machine(["واحد المحرك", "تلاتة المحرك"],
                                        ["one", "three"])
        self.assertEqual(report.kept, 1)
        self.assertEqual(report.refreshed, 1)
        self.assertEqual(self.doc.rows()[1][2], "تلاتة المحرك")

    def test_undo_restores_the_protection_that_was_there(self):
        self.doc.set_text(0, "واحد بإيدي")
        snapshot = self.doc.snapshot()
        self.doc.release([0])
        self.assertEqual(self.doc.protected(), [])
        self.doc.restore(snapshot)
        self.assertEqual(self.doc.protected(), [0])
        self.assertEqual(self.doc.rows()[0][2], "واحد بإيدي")


class RerunTest(unittest.TestCase):
    """إعادة الترجمة من أولها لآخرها: بتتكتب فين، وإيه اللي بيتحفظ."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.target = os.path.join(self.folder, "movie_ar.srt")
        self.source = os.path.join(self.folder, "movie.srt")
        self.source_rows = rows("Hello there", "World now", "Third line")
        self.written = []

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def write(self, row_list):
        self.written.append([list(row) for row in row_list])
        write_srt(self.target, row_list)
        return self.target

    def first_run(self, target_rows):
        write_srt(self.target, rows(*target_rows))
        document = ed.record_translation(
            rows(*target_rows), self.source_rows,
            source_file=self.source, target_lang="ar", target_file=self.target)
        ed.save_sidecar(document, self.target)
        return ed.attach(self.target, rows(*target_rows))

    def test_a_rerun_writes_the_merged_file_and_keeps_the_edit(self):
        document = self.first_run(["واحد", "اتنين", "تلاتة"])
        document.set_text(1, "اتنين بإيدي")
        report = ed.merge_translation(
            document, rows("new one", "new two", "new three"), self.source_rows,
            write=self.write, source_file=self.source, target_lang="ar")
        self.assertTrue(report.aligned)
        self.assertEqual([row[2] for row in self.written[-1]],
                         ["new one", "اتنين بإيدي", "new three"])
        # والسجل الجديد على القرص عارف مين كتب إيه
        reloaded = ed.attach(self.target, rows("new one", "اتنين بإيدي", "new three"))
        self.assertEqual(reloaded.protected(), [1])

    def test_a_rerun_with_a_different_count_writes_nothing(self):
        document = self.first_run(["واحد", "اتنين", "تلاتة"])
        document.set_text(1, "اتنين بإيدي")
        report = ed.merge_translation(
            document, rows("a", "b"), self.source_rows,
            write=self.write, source_file=self.source, target_lang="ar")
        self.assertFalse(report.aligned)
        self.assertEqual(self.written, [])

    def test_a_changed_source_on_a_rerun_is_reported_not_hidden(self):
        document = self.first_run(["واحد", "اتنين", "تلاتة"])
        document.set_text(1, "اتنين بإيدي")
        changed_source = rows("Hello there", "World changed", "Third line")
        report = ed.merge_translation(
            document, rows("new one", "new two", "new three"), changed_source,
            write=self.write, source_file=self.source, target_lang="ar")
        self.assertEqual(report.stale, 1)
        self.assertEqual(self.written[-1][1][2], "اتنين بإيدي")

    def test_a_released_line_is_refreshed_after_a_restart(self):
        """فك الحماية بيتحفظ في السجل، فأول تشغيل بعد كده بيحدّث السطر فعلاً.

        ده الاختبار اللي بيغطي نفس اللي بيقع في الواجهة، من غير أي Qt: لو
        السجل ما اتكتبش، أو اتحفظ وعليه لسه محمي، السطر هيفضل زي ما هو.
        """
        document = self.first_run(["واحد", "اتنين", "تلاتة"])
        document.set_text(1, "اتنين بإيدي")
        ed.save_sidecar(document, self.target)
        document.release([1])
        ed.save_sidecar(document, self.target)
        reloaded = ed.attach(self.target, rows("واحد", "اتنين بإيدي", "تلاتة"))
        self.assertEqual(reloaded.protected(), [])
        report = ed.merge_translation(
            reloaded, rows("new one", "new two", "new three"), self.source_rows,
            write=self.write, source_file=self.source, target_lang="ar")
        self.assertEqual(report.kept, 0)
        self.assertEqual(self.written[-1][1][2], "new two")

    def test_the_record_knows_the_source_file_it_came_from(self):
        document = self.first_run(["واحد", "اتنين", "تلاتة"])
        self.assertEqual(ed.find_document(self.folder, self.source, "ar"), self.target)
        self.assertEqual(document.source_file, os.path.abspath(self.source))
        self.assertEqual(len(document.src_digest), 12)


class SidecarTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.target = os.path.join(self.folder, "a_ar.srt")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_a_corrupt_sidecar_does_not_stop_the_editor(self):
        with open(ed.sidecar_path(self.target), "w", encoding="utf-8") as handle:
            handle.write("{not json")
        document = ed.attach(self.target, rows("one", "two"))
        self.assertEqual(len(document), 2)
        self.assertEqual(document.protected(), [])

    def test_a_sidecar_from_a_newer_version_is_ignored(self):
        data = {"format": ed.FORMAT, "version": ed.VERSION + 1,
                "cue_count": 1, "cues": [{"h": "x", "o": "human"}]}
        with open(ed.sidecar_path(self.target), "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        self.assertIsNone(ed.load_sidecar(self.target))

    def test_a_sidecar_with_a_different_line_count_is_not_trusted(self):
        write_srt(self.target, rows("one", "two"))
        document = ed.Document.from_rows(rows("one", "two"))
        ed.save_sidecar(document, self.target)
        with open(ed.sidecar_path(self.target), encoding="utf-8") as handle:
            data = json.load(handle)
        data["cue_count"] = 9
        with open(ed.sidecar_path(self.target), "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        loaded = ed.load_sidecar(self.target)
        self.assertFalse(loaded.provenance_ok)
        report = loaded.apply_machine(["a", "b"], ["x", "y"])
        self.assertFalse(report.aligned)
        self.assertEqual(report.reason, "provenance")

    def test_the_newest_edited_file_for_the_same_source_wins(self):
        older = os.path.join(self.folder, "a_ar.srt")
        newer = os.path.join(self.folder, "a_ar_2.srt")
        for path, text in ((older, "قديمة"), (newer, "أحدث")):
            write_srt(path, rows(text))
            document = ed.Document.from_rows(rows(text))
            document.set_text(0, text)
            document.source_file = "/films/a.srt"
            document.target_lang = "ar"
            ed.save_sidecar(document, path)
        os.utime(older, (1000, 1000))
        os.utime(newer, (2000, 2000))
        self.assertEqual(ed.find_document(self.folder, "/films/a.srt", "ar"), newer)

    def test_a_file_for_another_source_or_language_is_ignored(self):
        write_srt(self.target, rows("واحد"))
        document = ed.Document.from_rows(rows("واحد"))
        document.set_text(0, "واحد")
        document.source_file = "/films/b.srt"
        document.target_lang = "ar"
        ed.save_sidecar(document, self.target)
        self.assertEqual(ed.find_document(self.folder, "/films/a.srt", "ar"), None)
        document.source_file = "/films/a.srt"
        document.target_lang = "ko"
        ed.save_sidecar(document, self.target)
        self.assertEqual(ed.find_document(self.folder, "/films/a.srt", "ar"), None)
        self.assertEqual(ed.find_document(self.folder, "/films/a.srt", "ko"), self.target)

    def test_a_missing_target_file_is_not_offered(self):
        write_srt(self.target, rows("واحد"))
        document = ed.Document.from_rows(rows("واحد"))
        document.set_text(0, "واحد")
        document.source_file = "/films/a.srt"
        document.target_lang = "ar"
        ed.save_sidecar(document, self.target)
        os.remove(self.target)
        self.assertEqual(ed.find_document(self.folder, "/films/a.srt", "ar"), None)


if __name__ == "__main__":
    unittest.main()
