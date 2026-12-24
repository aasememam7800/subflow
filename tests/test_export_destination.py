# -*- coding: utf-8 -*-
"""التصدير بيسأل عن الملف مش عن الاسم: نفس الملف بأسماء مختلفة لسه نفس الملف.

القاعدة اللي تحت الاختبار هنا هي اللي الشباك بيحكم بيها قبل ما يكتب: مسار
التصدير لو رجع على نفس ملف الترجمة اللي اتقرا منه، مفيش كتابة. الاختبار ده
بيختبر القاعدة نفسها من غير واجهة، و`test_export_refuses_the_source.py` بيدخل
من الباب الحقيقي (زرار التصدير) وبيتأكد إن الملف على القرص ما اتغيّرش.

اللي بيتغطى هنا وبس: إن المقارنة بتحصل على المسار بعد ما يتحل، مش على النص.
الحالات: نفس الاسم، اسم نسبي ضد مطلق، لينك رمزي، ولينك رمزي في فولدر تاني.
والعكس كمان: ملف تاني بنفس الاسم في فولدر تاني لازم يعدي.

اللي مش هنا: فرق الحروف على ويندوز. `os.path.normcase` مش بتغيّر حاجة على
لينكس، فالاختبار بيثبتها بس على جهاز بيطوي الحروف (شوف `CaseOnWindows`)،
واللي بيشغّل الاختبار ده على ويندوز بيشوفها بتشتغل فعلًا.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import export_destination  # noqa: E402


class SameFileTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(self._clean)
        self.source = os.path.join(self.folder, "talk.srt")
        with open(self.source, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\noriginal\n")

    def _clean(self):
        # اللينكات في الفولدر بتخلّي المشي اليدوي هش: شجرة واحدة بتتمسح مرة واحدة
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_the_source_itself_is_the_source(self):
        self.assertTrue(export_destination.same_file(self.source, self.source))

    def test_a_relative_name_for_it_is_the_same_file(self):
        """`talk.srt` مكتوب والشغل واقف في الفولدر: نفس الملف، مش اسم تاني."""
        here = os.getcwd()
        os.chdir(self.folder)
        self.addCleanup(os.chdir, here)
        self.assertTrue(export_destination.same_file(self.source, "talk.srt"))

    def test_a_symlink_to_it_is_the_same_file(self):
        link = os.path.join(self.folder, "export", "talk.srt")
        os.makedirs(os.path.dirname(link))
        try:
            os.symlink(self.source, link)
        except (OSError, NotImplementedError) as error:  # pragma: no cover
            self.skipTest("this machine cannot make a symlink: %s" % error)
        self.assertNotEqual(os.path.abspath(link), os.path.abspath(self.source))
        self.assertTrue(export_destination.same_file(self.source, link))

    def test_a_relative_path_against_a_symlinked_folder_is_the_same_file(self):
        """فولدر التصدير نفسه لينك: الاسمين مختلفين تمامًا وبيوصلوا لنفس الملف."""
        real = os.path.join(self.folder, "subs")
        os.makedirs(real)
        source = os.path.join(real, "lines.srt")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\noriginal\n")
        alias = os.path.join(self.folder, "alias")
        try:
            os.symlink(real, alias, target_is_directory=True)
        except (OSError, NotImplementedError) as error:  # pragma: no cover
            self.skipTest("this machine cannot make a symlink: %s" % error)
        self.assertTrue(export_destination.same_file(source,
                                                     os.path.join(alias, "lines.srt")))

    def test_a_file_of_the_same_name_in_another_folder_is_not_the_source(self):
        """الحارس ما يبقاش بيرفض كل حاجة: نفس الاسم في فولدر تاني مسموح."""
        other = os.path.join(self.folder, "out")
        os.makedirs(other)
        destination = os.path.join(other, "talk.srt")
        self.assertFalse(export_destination.same_file(self.source, destination))

    def test_a_destination_that_does_not_exist_yet_is_not_the_source(self):
        destination = os.path.join(self.folder, "talk_en.srt")
        self.assertFalse(export_destination.same_file(self.source, destination))

    def test_no_source_means_no_refusal(self):
        """التصدير من غير ملف مفتوح مالوش مصدر يتحمي."""
        self.assertFalse(export_destination.same_file("", self.source))
        self.assertFalse(export_destination.same_file(self.source, ""))


class CheckTest(unittest.TestCase):
    """`check` هو اللي الشباك بينادي عليه: بيرجّع الوجهة أو بيرمي."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.source = os.path.join(self.folder, "talk.srt")
        with open(self.source, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\noriginal\n")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_the_source_is_refused_and_the_refusal_names_it(self):
        with self.assertRaises(export_destination.SourceIsTheDestination) as caught:
            export_destination.check(self.source, self.source)
        self.assertEqual(export_destination.resolved(self.source), caught.exception.resolved)

    def test_a_different_destination_is_handed_back_unchanged(self):
        destination = os.path.join(self.folder, "talk_en.srt")
        self.assertEqual(destination, export_destination.check(self.source, destination))


class CaseOnWindows(unittest.TestCase):
    """فرق الحروف: ويندوز بيعتبر `Talk.srt` و`talk.srt` ملف واحد."""

    def test_case_folding_follows_the_platform(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        source = os.path.join(folder, "talk.srt")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\noriginal\n")
        self.addCleanup(os.unlink, source)
        shouted = os.path.join(folder, "TALK.SRT")
        if os.path.normcase("A") == os.path.normcase("a"):
            # ويندوز: نفس الملف، والحارس لازم يشوفها
            self.assertTrue(export_destination.same_file(source, shouted))
        else:
            # لينكس: اسمين لملفين، واللي على القرص اسمه الصغير
            self.assertFalse(export_destination.same_file(source, shouted))


if __name__ == "__main__":
    unittest.main(verbosity=2)
