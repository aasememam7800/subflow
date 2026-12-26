# -*- coding: utf-8 -*-
"""مجلد البيانات بيتنقل لاسم المنتج الجديد مرة واحدة، والحركة آمنة للقطع.

السؤال اللي الاختبار بيسأله: لو الحركة اتقطعت في النص، هل الإقلاع اللي بعدها
بيشوف مجلدًا نصّه منقول ويحسبه الجديد؟ الجواب المطلوب: لأ. إما الحركة بتخلص،
أو المجلد القديم بيفضل زي ما هو والحركة بتتعاد.

الطفرة اللي بتحوّله أحمر: نسخ الملفات مباشرة على الاسم النهائي بدل مجلد
مؤقت بيتحوّل في الآخر - ساعتها الحالة التالتة بتشوف مجلدًا ناقصًا على إنه
المجلد الجديد.
"""
import os
import shutil
import tempfile
import unittest

import brand
import video_clean

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


class TheDataFolderMovesOnce(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.old = os.path.join(self.root, "SubFlow")
        self.new = os.path.join(self.root, brand.PRODUCT_NAME)

    def write(self, folder, name, text="x"):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            handle.write(text)

    def test_an_old_folder_is_moved_and_the_old_one_is_gone(self):
        self.write(self.old, "settings.json", '{"ui_language": "en"}')
        video_clean.move_legacy_data_folder(self.old, self.new)
        self.assertTrue(os.path.isfile(os.path.join(self.new, "settings.json")))
        self.assertFalse(os.path.exists(self.old))

    def test_an_existing_new_folder_is_never_overwritten(self):
        self.write(self.new, "settings.json", '{"ui_language": "en"}')
        self.write(self.old, "settings.json", '{"ui_language": "ar"}')
        video_clean.move_legacy_data_folder(self.old, self.new)
        with open(os.path.join(self.new, "settings.json"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), '{"ui_language": "en"}')
        self.assertTrue(os.path.isdir(self.old), "the old folder was touched")

    def test_a_move_that_cannot_rename_copies_through_a_temp_folder(self):
        """الحالة الحقيقية: rename بيفشل (مجلد على قرص تاني)، فالنسخ بيحصل.

        النسخ بيروح لمجلد مؤقت والاسم النهائي بياخده برينيم واحد، عشان مجلد
        نصّه منقول ما يتقراش كأنه المجلد الجديد لو الحركة اتقطعت.
        """
        self.write(self.old, "settings.json", '{"ui_language": "en"}')
        self.write(self.new + ".partial", "half-written.json")
        real_rename = video_clean._os.rename
        calls = []

        def rename(source, target):
            calls.append((source, target))
            if len(calls) == 1:
                raise OSError(18, "Invalid cross-device link")  # rename بين قروص
            return real_rename(source, target)

        video_clean._os.rename = rename
        self.addCleanup(setattr, video_clean._os, "rename", real_rename)
        video_clean.move_legacy_data_folder(self.old, self.new)
        self.assertGreaterEqual(len(calls), 2,
                                "the copy never finished with a rename onto the new name")
        self.assertTrue(calls[1][0].endswith(".partial"),
                        "the copy went straight onto the final name: %r" % (calls[1],))
        self.assertTrue(os.path.isfile(os.path.join(self.new, "settings.json")),
                        "the retry did not complete the move")
        self.assertFalse(os.path.exists(self.new + ".partial"),
                         "the half-written folder was left beside the new one")
        self.assertFalse(os.path.exists(self.old))
        self.assertFalse(os.path.exists(os.path.join(self.new, "half-written.json")),
                         "the half-written folder was treated as part of the new one")

    def test_the_app_moves_it_before_it_reads_any_setting(self):
        """المجلد بيتنقل قبل أول قراءة إعدادات، وإلا النسخة الجديدة بتقرا مجلد فاضي.

        الضمانة إن النداء موجود وقبل `load_settings`: لو اتشال أو اتأخر، اللي
        مسطّب 4.0.0 بيفتح البرنامج ومالاقيش إعداداته ولا مشاريعه.
        """
        body = _read("subflow_qt_main.py")
        # النداء نفسه، مش ذكره في تعليق: التعليق فوق بيشرح الحركة وبيسبق القراءة.
        move = body.index("engine.move_legacy_data_folder(")
        load = body.index("engine.load_settings()")
        self.assertLess(move, load,
                        "the app reads settings before it moves the old data folder")
        self.assertIn("engine.move_legacy_data_folder(", body)

    def test_nothing_to_move_is_not_an_error(self):
        message = video_clean.move_legacy_data_folder(self.old, self.new)
        self.assertIn("no old data folder", message)
        self.assertFalse(os.path.exists(self.new))


if __name__ == "__main__":
    unittest.main(verbosity=2)
