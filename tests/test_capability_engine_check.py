# -*- coding: utf-8 -*-
"""عائلة check: فحص التسليم بيرد على كل سطر، وفحص الأدوات بيرد على كل أداة.

الفحص بيمشي على العضوين. السطور بتتبني هنا بحالات معروفة (سطر طويل، سطرين
ملزوقين، سطر فاضي) والعدّ بيتقارن بالحالة نفسها - والفحص اللي مش عارف حاجة
بيقول «مش متحقّق» مش «تمام». وفحص الأدوات بيتنفّذ فعلًا على الجهاز ده، فكل
صف بيرجّع حالة من الحالات المعروفة، ومفيش صف فاضي بلا اسم.
"""
import os
import shutil
import sys
import tempfile
import unittest

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402

SWEEPS = ["family.check"]

STATES = ("ok", "warn", "missing", "optional")


class CheckFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)

    # ---- الأعضاء ----

    def check_rows(self):
        clean = [[0.0, 1.0, "سطر قصير"], [1.0, 2.0, "سطر تاني"]]
        counts = engine.check_rows(clean, "arabic")
        self.assertEqual(counts["lines"], 2)
        problems = sum(value for key, value in counts.items() if key != "lines")
        self.assertEqual(problems, 0, "clean lines were reported as problems: %r" % counts)

        long_line = [[0.0, 9.0, "كلام كتير جدًا في سطر واحد ومحتاج يتقسم على أكتر من سطر "
                                "عشان يبان كويس على الشاشة كلها من غير ما يتقطع" * 2]]
        bad = engine.check_rows(long_line, "arabic")
        self.assertEqual(bad["lines"], 1)
        self.assertGreater(sum(value for key, value in bad.items() if key != "lines"), 0,
                           "a line that cannot fit on screen passed the check")
        # العدّ بيتغيّر مع الحالة: مش رقم ثابت
        self.assertNotEqual(bad, counts)

    def check_status(self):
        rows = engine.check_status()
        self.assertTrue(rows, "the tool check answered with nothing")
        for row in rows:
            self.assertTrue(str(row.get("key") or "").strip(), row)
            self.assertTrue(str(row.get("label") or "").strip(), row)
            self.assertIn(row.get("state"), STATES, row)
        keys = {row["key"] for row in rows}
        self.assertIn("ffmpeg", keys)
        self.assertIn("python", keys)
        # كل أداة ليها صف واحد بس: التكرار بيلخبط اللي بيقرا الشاشة
        self.assertEqual(len(rows), len(keys))

    # ---- الفحص ----

    def test_engine_check_rows(self):
        check_member('family.check', 'engine:check_rows', self.check_rows)

    def test_engine_check_status(self):
        check_member('family.check', 'engine:check_status', self.check_status)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        self.assertEqual(sorted(['engine:check_rows', 'engine:check_status']), sorted(members('family.check')))

if __name__ == "__main__":
    unittest.main()
