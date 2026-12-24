# -*- coding: utf-8 -*-
"""الأجزاء اللي بيسيبها حفظ مات بتتنضف، واللي لسه بيكتب بيتساب.

الحفظ الذرّي بيكتب في ملف مؤقت جانب الهدف وبيحطّه مكانه في الآخر. عملية بتتقتل
بين الاتنين بتسيب الملف المؤقت مكانه، ومحدش بيقراه - فبيفضل للأبد. التنضيف
بيحصل على الحفظ الناجح اللي بعده لنفس الهدف، وبيتجاهل أي جزء لسه جديد: ممكن
يكون لعملية بتكتب دلوقتي، ومسحه بيكسر كتابتها بدل ما ينضف بعد واحدة ماتت.

الاختبار بيدخل من الباب: `atomic_write.atomic_write` نفسه، على ملف موجود.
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
DAY = atomic_write.STALE_PART_AGE_SECONDS


class StalePartsTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "subs.docx")
        with open(self.path, "wb") as handle:
            handle.write(OLD)

    def part(self, name, age_seconds):
        """A temp file as a dead write leaves it, aged by its own mtime."""
        path = os.path.join(self.folder, name)
        with open(path, "wb") as handle:
            handle.write(b"half an archive")
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))
        return path

    def leftovers(self):
        return sorted(name for name in os.listdir(self.folder)
                      if name != "subs.docx")

    def test_a_part_from_a_dead_write_is_gone_after_the_next_save(self):
        stale = self.part(".subs.docx.deadbeef.part", DAY + 60)
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("new\n")

        self.assertFalse(os.path.exists(stale),
                         "a part left by a write that died survived the next save")
        self.assertEqual(self.leftovers(), [],
                         "the save left something beside the document: %r"
                         % (self.leftovers(),))
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "new\n")

    def test_a_part_younger_than_a_day_is_left_alone(self):
        young = self.part(".subs.docx.0123abcd.part", 60)
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("new\n")

        self.assertTrue(os.path.exists(young),
                        "a part young enough to be a live write was deleted")
        self.assertEqual(self.leftovers(), [os.path.basename(young)],
                         "the save left something of its own beside the document")

    def test_a_part_belonging_to_another_destination_is_left_alone(self):
        other = self.part(".other.docx.deadbeef.part", DAY + 60)
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("new\n")

        self.assertTrue(os.path.exists(other),
                        "a sweep for one destination removed another's part")
        self.assertEqual(self.leftovers(), [os.path.basename(other)])

    def test_a_failed_write_sweeps_nothing_and_keeps_the_old_file(self):
        stale = self.part(".subs.docx.deadbeef.part", DAY + 60)
        with self.assertRaises(RuntimeError):
            with atomic_write.atomic_write(self.path) as handle:
                handle.write("half")
                raise RuntimeError("stopped")

        self.assertTrue(os.path.exists(stale),
                        "a failed save swept a part, so the sweep is not on success")
        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), OLD)

    def test_the_path_variant_sweeps_too(self):
        target = os.path.join(self.folder, "subs.pdf")
        stale = self.part(".subs.pdf.deadbeef.part", DAY + 60)
        with atomic_write.atomic_path(target) as temp:
            with open(temp, "w", encoding="utf-8") as handle:
                handle.write("%PDF-1.4\n")

        self.assertFalse(os.path.exists(stale),
                         "the path variant does not sweep what it left behind")
        self.assertEqual(self.leftovers(), ["subs.pdf"])


if __name__ == "__main__":
    unittest.main()
