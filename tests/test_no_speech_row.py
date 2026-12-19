# -*- coding: utf-8 -*-
"""ملف بلا كلام: يقولها، ومش يرمي.

تقرير سراج، البند ٤: تريس باك وقت عدّ السطور منخفضة الثقة على ملف بلا كلام.
الأصل: التفريغ بيرجع بـsrt فاضي (مفيش ترجمة اتكتبت)، و`read_subs("")` كانت
تفتح المسار الفاضي في `subtitles._subtitle_bytes` فترمي
`FileNotFoundError: [Errno 2] No such file or directory: ''`. الواجهة كانت
تمسكها وتكتب «counting low confidence lines failed» في السجل بتريس باك،
والعدّاد يفضل صفر، والصف يقول «تم» — ملف بلا كلام كان بيبان شغل ناجح.

القاعدة اللي الملف بيتأكد منها: مسار فاضي معناه «مفيش ترجمة»، مش ملف مفقود؛
والمسار المش موجود فعلًا بيفضل يرمي، عشان الخطأ الحقيقي ما يتدفنش.

الجزء التاني من العيب - الشيب اللي في الصف - مش بيتفحص هنا: مكانه
`tests/test_no_speech_window.py`، على نافذة حقيقية. كان هنا تأكيدان على نص
الكود (`PHASE_KEYS` والكتالوج) واتشالوا: شيل المفتاح كان بيسقّطهم، لكن الشيب
اللي المستخدم شايفه ما كانش بيتفحص أصلاً.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402


class NoSpeechReadTests(unittest.TestCase):
    def test_an_empty_path_is_no_rows_not_an_exception(self):
        """ده اللي كان بيرمي: المسار الفاضي اللي التفريغ بيرجعه."""
        self.assertEqual(engine.read_subs(""), [])

    def test_a_missing_path_value_is_no_rows_too(self):
        self.assertEqual(engine.read_subs(None), [])

    def test_the_counter_path_a_no_speech_file_takes_does_not_raise(self):
        """نفس شكل اللي في window._on_file_done: قراية ثم عدّ."""
        low = 0
        try:
            lines = engine.read_subs("")
            low = sum(1 for line in lines if getattr(line, "low", False))
        except Exception as error:                       # noqa: BLE001
            self.fail("the counter raised on a no-speech file: %r" % (error,))
        self.assertEqual(low, 0)

    def test_a_real_missing_file_still_raises(self):
        """الحارس ده للمسار الفاضي بس: الملف اللي اتشال بيفضل خطأ ظاهر."""
        missing = os.path.join(ROOT, "no-such-file.srt")
        with self.assertRaises(Exception):
            engine.read_subs(missing)


if __name__ == "__main__":
    unittest.main(verbosity=2)
