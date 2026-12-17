# -*- coding: utf-8 -*-
"""اختيار الترميز بيتحفظ للملف، والملف اللي اتغيّر بيتسأل عنه تاني.

الملف ده بيستورد engine (اللي بيستورد video_clean)، فتشغيله محليًا محتاج Tk؛
CI بيشغّله.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402


class RememberedEncodingTests(unittest.TestCase):
    """engine بيستورد video_clean، فالاستيراد جوه الاختبار: CI هو اللي يشغّله."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "a.csv")
        with open(self.path, "wb") as handle:
            handle.write(b"x,y\r\n")

    def test_a_choice_is_remembered_for_that_file(self):
        settings = {}
        self.assertEqual(engine.remembered_encoding(settings, self.path), "")
        engine.remember_encoding(settings, self.path, "cp1256")
        self.assertEqual(engine.remembered_encoding(settings, self.path), "cp1256")

    def test_a_changed_file_is_asked_about_again(self):
        settings = {}
        engine.remember_encoding(settings, self.path, "cp1256")
        os.utime(self.path, (1, 1))
        with open(self.path, "ab") as handle:
            handle.write(b"z,w\r\n")
        self.assertEqual(engine.remembered_encoding(settings, self.path), "")




if __name__ == "__main__":
    unittest.main()
