# -*- coding: utf-8 -*-
"""إعادة الترجمة مش بتضيّع تعديلات المستخدم: اختبارات الواجهة من غير شاشة.

المحرك هنا مزيّف بس بيكتب ملفات ترجمة حقيقية على القرص، عشان الدمج والملف
الجانبي يتجرّبوا فعلاً مش على الورق.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import editor_document as ed  # noqa: E402
from test_qt import FakeEngine, HAVE_QT, wait_until  # noqa: E402

if HAVE_QT:
    from PySide6 import QtTest, QtWidgets

import i18n  # noqa: E402


def write_srt(path, lines):
    with open(path, "w", encoding="utf-8") as handle:
        for position, text in enumerate(lines):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, text))
    return path


class EditingEngine(FakeEngine):
    """محرك مزيّف بيكتب ملفات حقيقية: ترجمة، وحفظ، وملف أصلي."""

    def __init__(self, behavior=None):
        super(EditingEngine, self).__init__(behavior)
        self.out = tempfile.mkdtemp()
        self.machine = ["machine one", "machine two", "machine three"]

    def output_dir(self):
        return self.out

    def save_subs(self, path, rows):
        self.save_calls = getattr(self, "save_calls", []) + [path]
        self.saved_rows = [list(row) for row in rows]
        if not rows:
            raise RuntimeError("There are no lines in this file.")
        target = str(path)
        if os.path.splitext(target)[1].lower() not in (".srt", ".vtt"):
            target = os.path.splitext(target)[0] + ".srt"
        write_srt(target, [str(row[2]) for row in rows])
        return target

    def translate_file(self, path, src, dst, engine, progress, cancel, **kwargs):
        self.translate_calls = getattr(self, "translate_calls", []) + [(path, src, dst, engine)]
        name = os.path.splitext(os.path.basename(path))[0]
        target = os.path.join(self.out, "%s_%s.srt" % (name, dst))
        counter = 2
        # زي unique_path في المحرك الحقيقي: ما بيكتبش فوق ملف موجود
        while os.path.exists(target):
            target = os.path.join(self.out, "%s_%s_%d.srt" % (name, dst, counter))
            counter += 1
        write_srt(target, self.machine)
        return target, len(self.machine), 0

    def translate_has_route(self, src, dst):
        return bool(src) and bool(dst) and src != dst


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ProtectEditsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")

    def setUp(self):
        from subflow_qt.window import MainWindow
        self.folder = tempfile.mkdtemp()
        self.engine = EditingEngine()
        self.window = MainWindow(self.engine, self.engine.load_settings())
        self.source = write_srt(os.path.join(self.folder, "movie.srt"),
                                ["Hello there", "World now", "Third line"])
        self.addCleanup(self._dispose)

    def _dispose(self):
        # إغلاق النافذة وفيه تعديل مش محفوظ بيسأل سؤال، والسؤال ده بيعلّق
        # الاختبار من غير شاشة. بنقفل من غير سؤال.
        try:
            self.window.editor.dirty = False
            self.window.ask_quit = lambda: True
            self.window.close()
        except Exception:
            pass

    # ---- أدوات ----
    def translate(self):
        """تشغيل ترجمة كاملة وانتظارها. بيرجّع الصفحة."""
        page = self.window.translate
        page.picker.set_path(self.source)
        page.from_box.setCurrentIndex(1)      # English
        page.to_box.setCurrentIndex(0)        # Arabic
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy()))
        self.app.processEvents()
        return page

    def open_editor(self, path):
        page = self.window.editor
        page.picker.set_path(path)
        self.app.processEvents()
        return page

    def edit_line(self, page, index, text):
        page.table.item(index, 3).setText(text)
        self.app.processEvents()

    # ---- أول ترجمة: الأصل بيتسجّل ----
    def test_the_first_run_records_who_wrote_every_line(self):
        page = self.translate()
        self.assertTrue(os.path.isfile(page.last_output))
        document = ed.load_sidecar(page.last_output)
        self.assertIsNotNone(document)
        self.assertEqual(document.protected(), [])
        self.assertEqual(len(document), 3)
        self.assertEqual(document.target_lang, "ar")

    # ---- تعديل يدوي بيفضل بعد إعادة الترجمة ----
    def test_an_edited_line_survives_a_second_translation_run(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 1, "اتنين بإيدي")
        self.assertTrue(editor.save())
        self.engine.machine = ["new one", "new two", "new three"]
        page = self.translate()
        rows = self.engine.read_subs(page.last_output)
        self.assertEqual([row[2] for row in rows], ["new one", "اتنين بإيدي", "new three"])
        # مفيش ملف تاني اتساب ورا: الترجمة الجديدة اندمجت في نفس الملف
        names = sorted(name for name in os.listdir(self.engine.out) if name.endswith(".srt"))
        self.assertEqual(names, [os.path.basename(first)])

    def test_the_result_says_what_was_kept(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 1, "اتنين بإيدي")
        editor.save()
        page = self.translate()
        text = page.result_text.text()
        self.assertIn("Kept 1", text)
        self.assertIn("refreshed 2", text)

    # ---- الطريق الصريح لتجاهل الحماية ----
    def test_the_tick_translates_the_edited_lines_when_the_user_asks(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 1, "اتنين بإيدي")
        editor.save()
        self.engine.machine = ["new one", "new two", "new three"]
        page = self.window.translate
        page.picker.set_path(self.source)
        page.keep_edited_box.setChecked(True)
        page.from_box.setCurrentIndex(1)
        page.to_box.setCurrentIndex(0)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy()))
        rows = self.engine.read_subs(page.last_output)
        self.assertEqual([row[2] for row in rows], ["new one", "new two", "new three"])
        self.assertIn("because you asked", page.result_text.text())
        # والخيار مش بيفضل متعّلّم لوحده بعد التشغيل
        self.assertFalse(page.keep_edited_box.isChecked())

    def test_releasing_an_explicit_row_refreshes_it_on_the_next_run(self):
        """فك الحماية بأرقام صريحة: مفيش أي اعتماد على حالة الجدول.

        ده الاختبار اللي بيثبت إن الطريق نفسه سليم على أي نظام، لأن الواجهة
        هي اللي بتقول أنهي سطور، مش حالة الاختيار جوه الجدول.
        """
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 1, "اتنين بإيدي")
        editor.save()
        freed = editor.release_protection([1])
        self.assertEqual(freed, [1])
        self.app.processEvents()
        self.assertEqual(editor.document.protected(), [])
        self.assertEqual(editor.table.item(1, 4).text(), "")
        self.engine.machine = ["new one", "new two", "new three"]
        page = self.translate()
        rows = self.engine.read_subs(page.last_output)
        self.assertEqual([row[2] for row in rows], ["new one", "new two", "new three"])

    def test_the_unprotect_button_releases_the_row_the_user_is_on(self):
        """الزرار: بيفك حماية السطر اللي المستخدم واقف عليه، أو ما بيفكش حاجة.

        ويندوز ما بيعرّضش الجدول اللي ما اتعرضش، فـselectRow البرمجي مش بياخد
        مفعول، والجدول بيرجّع -1. بنعرض النافذة ونستنى Qt يجهّزها، وبعد كده
        بنشوف الجدول بيرجّع إيه: لو بيرجّع السطر، لازم الزرار يفك حمايته؛ ولو
        المنصة لسه بترجّع مفيش، الزرار لازم ما يفكش حماية أي سطر ويقول للمستخدم
        يختار سطر. الحالتين متأكّدين، ومفيش skip.
        """
        first = self.translate().last_output
        self.window.show()
        QtTest.QTest.qWaitForWindowExposed(self.window, 2000)
        self.app.processEvents()
        editor = self.open_editor(first)
        self.edit_line(editor, 1, "اتنين بإيدي")
        editor.save()
        editor.table.setCurrentCell(1, 3)
        editor.table.selectRow(1)
        self.app.processEvents()
        reported = self._reported_rows(editor)
        editor.unprotect_btn.click()
        self.app.processEvents()
        state = ("reported=%r protected=%r selection=%r currentRow=%r currentIndex=%r"
                 % (reported, editor.document.protected(),
                    [index.row() for index in editor.table.selectionModel().selectedRows()],
                    editor.table.currentRow(), editor.table.currentIndex().row()))
        if reported:
            self.assertEqual(reported, [1], state)
            self.assertEqual(editor.document.protected(), [], state)
            self.assertEqual(editor.document.state_of(1), ed.FRESH, state)
            self.engine.machine = ["new one", "new two", "new three"]
            page = self.translate()
            rows = self.engine.read_subs(page.last_output)
            self.assertEqual([row[2] for row in rows], ["new one", "new two", "new three"], state)
        else:
            # المنصة ما عرّضتش الجدول: ما اتمسحش حماية أي سطر، والمستخدم بيتقال له
            self.assertEqual(editor.document.protected(), [1], state)
            self.assertIn("select", editor.status.text().lower(), state)

    @staticmethod
    def _reported_rows(editor):
        """السطر اللي الجدول بيقوله للمستخدم دلوقتي (زي ما الصفحة بتقراه)."""
        model = editor.table.selectionModel()
        rows = sorted(index.row() for index in model.selectedRows()) if model else []
        if not rows:
            current = editor.table.currentRow()
            if current < 0:
                current = editor.table.currentIndex().row()
            if current >= 0:
                rows = [current]
        return rows

    # ---- الأصل اتغيّر: مش بنقول «محمي» كأنه سليم ----
    def test_a_changed_source_marks_the_kept_line_out_of_date(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 1, "اتنين بإيدي")
        editor.save()
        write_srt(self.source, ["Hello there", "World changed", "Third line"])
        self.engine.machine = ["new one", "new two", "new three"]
        page = self.translate()
        rows = self.engine.read_subs(page.last_output)
        self.assertEqual(rows[1][2], "اتنين بإيدي")
        self.assertIn("out of date", page.result_text.text())
        editor = self.open_editor(page.last_output)
        self.assertEqual(editor.table.item(1, 4).text(), "Out of date")

    # ---- عدد السطور مختلف: ما بنخمّنش ----
    def test_a_different_line_count_is_not_guessed(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 1, "اتنين بإيدي")
        editor.save()
        self.engine.machine = ["one", "two", "three", "four"]
        page = self.translate()
        self.assertIn("different number of lines", page.result_text.text())
        kept = self.engine.read_subs(first)
        self.assertEqual(kept[1][2], "اتنين بإيدي")
        self.assertTrue(os.path.isfile(page.last_output))

    # ---- المحرر بيوري الحماية ----
    def test_the_editor_shows_which_lines_are_protected(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.assertEqual(editor.table.item(0, 4).text(), "")
        self.edit_line(editor, 0, "واحد بإيدي")
        self.assertEqual(editor.table.item(0, 4).text(), "Edited")
        # وإعادة فتح الملف بتقول للمستخدم كام سطر محمي
        self.assertTrue(editor.save())
        editor.picker.set_path(first)
        self.app.processEvents()
        self.assertIn("1 line(s) protected", editor.status.text())

    def test_the_record_is_written_next_to_the_file_on_save(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 2, "تلاتة بإيدي")
        self.assertTrue(editor.save())
        self.assertTrue(os.path.isfile(ed.sidecar_path(first)))
        document = ed.load_sidecar(first)
        self.assertEqual(document.protected(), [2])

    def test_editing_a_plain_source_file_leaves_no_record_beside_it(self):
        """ملف أصل مش ترجمة: تعديله بإيد المستخدم ما بيسيبش ملف .edits.json جنبه."""
        page = self.window.editor
        page.picker.set_path(self.source)
        self.app.processEvents()
        self.edit_line(page, 0, "Hello there, edited")
        self.assertTrue(page.save())
        self.assertFalse(os.path.exists(ed.sidecar_path(self.source)))

    def test_undo_brings_the_protection_back_with_the_text(self):
        first = self.translate().last_output
        editor = self.open_editor(first)
        self.edit_line(editor, 0, "واحد بإيدي")
        self.assertEqual(editor.document.protected(), [0])
        editor.undo()
        self.app.processEvents()
        self.assertEqual(editor.document.protected(), [])
        self.assertNotEqual(editor.table.item(0, 3).text(), "واحد بإيدي")


if __name__ == "__main__":
    unittest.main()
