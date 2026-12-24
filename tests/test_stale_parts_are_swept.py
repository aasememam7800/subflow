# -*- coding: utf-8 -*-
"""الأجزاء اللي بيسيبها حفظ مات بتتنضف، واللي لسه بيكتب بيتساب.

الحفظ الذرّي بيكتب في ملف مؤقت جانب الهدف وبيحطّه مكانه في الآخر. عملية بتتقتل
بين الاتنين بتسيب الملف المؤقت مكانه، ومحدش بيقراه - فبيفضل للأبد. التنضيف
بيحصل قبل ما الحفظ يعمل ملفه المؤقت، على الأجزاء اللي بتخص نفس الهدف بالظبط
واللي عمرها أكتر من ساعة، ومش بيرجّع فشل للحفظ مهما حصل.

اللي الاسم والعمر بيثبتوه: ده ملف مؤقت سابته كتابة على نفس الهدف، وعمره أكبر من
أي كتابة هنا. اللي ما بيثبتوهوش: إن مفيش عملية لسه شايلاه - كتابة بتاخد أكتر من
ساعة هيتشال ملفها المؤقت بحفظ تاني لنفس الهدف. ده الحد الأمين، وعشان كده
التنضيف ما بيلمسش حاجة تانية.

الاختبار بيدخل من الباب: `atomic_write.atomic_write` و`atomic_path`، على ملف
موجود، واسم الجزء نفسه اللي الكاتب بيستخدمه (`part_prefix`).
"""
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import atomic_write  # noqa: E402

OLD = b"the document that was already there"
HOUR = atomic_write.STALE_PART_AGE_SECONDS


class StalePartsTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "subs.docx")
        with open(self.path, "wb") as handle:
            handle.write(OLD)

    def part(self, destination, age_seconds):
        """جزء زي اللي كتابة ماتت بتسيبه، معمر بميعاد تعديله."""
        prefix = atomic_write.part_prefix(destination)
        descriptor, path = tempfile.mkstemp(prefix=prefix, suffix=".part",
                                            dir=os.path.dirname(destination))
        os.close(descriptor)
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))
        return path

    def leftovers(self):
        return sorted(name for name in os.listdir(self.folder)
                      if name != "subs.docx")

    def test_a_part_from_a_dead_write_is_gone_after_the_next_save(self):
        stale = self.part(self.path, HOUR + 60)
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("new\n")

        self.assertFalse(os.path.exists(stale),
                         "a part left by a write that died survived the next save")
        self.assertEqual(self.leftovers(), [],
                         "the save left something beside the document: %r"
                         % (self.leftovers(),))
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "new\n")

    def test_a_part_younger_than_an_hour_is_left_alone(self):
        young = self.part(self.path, 10 * 60)
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("new\n")

        self.assertTrue(os.path.exists(young),
                        "a part young enough to be a live write was deleted")
        self.assertEqual(self.leftovers(), [os.path.basename(young)],
                         "the save left something of its own beside the document")

    def test_a_part_belonging_to_another_destination_is_left_alone(self):
        other = os.path.join(self.folder, "other.docx")
        theirs = self.part(other, HOUR + 60)
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("new\n")

        self.assertTrue(os.path.exists(theirs),
                        "a sweep for one destination removed another's part")
        self.assertEqual(self.leftovers(), [os.path.basename(theirs)])

    def test_a_part_of_a_name_that_starts_with_this_one_is_left_alone(self):
        # `subs.docx.bak` بيبدأ بـ`subs.docx`: المطابقة بالمسار الكامل، مش بالبادئة
        backup = os.path.join(self.folder, "subs.docx.bak")
        theirs = self.part(backup, HOUR + 60)
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("new\n")

        self.assertTrue(os.path.exists(theirs),
                        "saving subs.docx swept the part of subs.docx.bak")
        self.assertEqual(self.leftovers(), [os.path.basename(theirs)])

    def test_a_failed_write_keeps_the_old_file_and_leaves_no_part_of_its_own(self):
        with self.assertRaises(RuntimeError):
            with atomic_write.atomic_write(self.path) as handle:
                handle.write("half")
                raise RuntimeError("stopped")

        self.assertEqual(self.leftovers(), [],
                         "a failed save left its own temp behind")
        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), OLD)

    def test_a_sweep_that_fails_does_not_fail_the_save(self):
        real = atomic_write._sweep_stale_parts

        def exploding(folder, prefix):
            raise OSError("the folder would not list")

        atomic_write._sweep_stale_parts = exploding
        try:
            with atomic_write.atomic_write(self.path) as handle:
                handle.write("new\n")
        finally:
            atomic_write._sweep_stale_parts = real

        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "new\n",
                             "a failed sweep cost the save that committed the bytes")

    def test_the_path_is_case_folded_before_it_is_hashed(self):
        # على ويندوز `normcase` بيوحّد الحروف، وهنا بنحط واحدة بتحوّل لحروف
        # صغيرة عشان القاعدة تبان على أي منصة؛ الاختبار اللي بعده بيشوفها
        # على ويندوز نفسها
        real = os.path.normcase
        os.path.normcase = lambda value: value.lower()
        try:
            one = atomic_write.part_prefix(os.path.join(self.folder, "Subs.docx"))
            other = atomic_write.part_prefix(os.path.join(self.folder, "subs.docx"))
        finally:
            os.path.normcase = real
        self.assertEqual(one, other,
                         "the prefix is hashed without folding the case, so two "
                         "spellings of one destination would not share it")

    def test_two_spellings_of_one_destination_share_a_prefix(self):
        # على ويندوز نفس الملف بمجموعة حروف تانية هو نفس الهدف، و`normcase` هو
        # اللي بيوحّدهم قبل الهاش. على POSIX الحروف بتفرق فعلًا، فالمقارنة
        # مالهاش معنى هناك
        if os.name != "nt":
            self.skipTest("case folding of paths is a Windows rule; POSIX keeps case")
        one = os.path.join(self.folder, "Subs.docx")
        other = one.upper()
        self.assertNotEqual(one, other, "the two spellings are already identical")
        self.assertEqual(atomic_write.part_prefix(one), atomic_write.part_prefix(other),
                         "two spellings of one destination got two prefixes, so the "
                         "sweep would not recognise its own leftovers")

    def test_the_path_variant_sweeps_too(self):
        target = os.path.join(self.folder, "subs.pdf")
        stale = self.part(target, HOUR + 60)
        with atomic_write.atomic_path(target) as temp:
            with open(temp, "w", encoding="utf-8") as handle:
                handle.write("%PDF-1.4\n")

        self.assertFalse(os.path.exists(stale),
                         "the path variant does not sweep what it left behind")
        self.assertEqual(self.leftovers(), ["subs.pdf"])


if __name__ == "__main__":
    unittest.main()
