# -*- coding: utf-8 -*-
"""المحاولة المكمّلة بتحكم على الملف كله، مش على الذيل اللي كمّلت منه.

المولّد بيرجع من نقطة الاستكمال، فالصفوف اللي المحاولة اللي قبلها فرّغتها مش
بتمر على الحلقة. الحكم على الذيل لوحده معناه إن فراغ في نص الملف - فيه كلام
مسموع - ما حدش شافه، والملف بيتقال عليه «سليم» وهو ما اتقاسش.
"""
import ast
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import qc  # noqa: E402
import video_clean  # noqa: E402


class TheWholeFileIsJudged(unittest.TestCase):
    def test_the_saved_rows_and_the_new_ones_are_both_judged(self):
        saved = [(0.0, 4.0, "first"), (5.0, 9.0, "second")]
        decoded = [(200.0, 204.0, "tail")]
        self.assertEqual(saved + decoded,
                         video_clean.completeness_rows(saved, decoded))

    def test_a_resume_with_no_saved_rows_is_the_new_rows(self):
        decoded = [(10.0, 12.0, "only")]
        self.assertEqual(decoded, video_clean.completeness_rows((), decoded))

    def test_the_judgement_sees_the_start_of_the_file_not_only_the_tail(self):
        """العيب: الذيل مغطّى، فالحكم بيقول سليم، وأول الملف ما اتقاسش.

        الحكم بيرجّع أول سطر عنده - `first_start`. على الذيل لوحده أول سطر هو
        أول الذيل، يعني الحكم شاف نص الملف بس. على الملف كله أول سطر هو أول
        الملف، والفراغ اللي في النص بقى جوه اللي بيتقاس.
        """
        total = 240.0
        saved = [(0.0, 6.0, "opening"), (8.0, 20.0, "more")]
        decoded_tail = [(230.0, 239.0, "closing")]
        tail = qc.transcription_completeness(decoded_tail, total)
        whole = qc.transcription_completeness(
            video_clean.completeness_rows(saved, decoded_tail), total)
        self.assertEqual(230.0, tail["first_start"],
                         "the tail alone is judged from the tail's first row")
        self.assertEqual(0.0, whole["first_start"],
                         "the whole file is judged from the file's first row")
        self.assertEqual(tail["last_end"], whole["last_end"],
                         "both judge the same end")

class TheJudgementUsesThatList(unittest.TestCase):
    """الحكم في الكود بيتنده بالقايمة دي، مش بـdecoded_rows لوحدها."""

    def test_the_call_site_passes_the_whole_file(self):
        source = io.open(os.path.join(ROOT, "video_clean.py"), encoding="utf-8").read()
        calls = []
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            name = getattr(function, "attr", None) or getattr(function, "id", None)
            if name == "transcription_completeness":
                calls.append(node)
        self.assertEqual(1, len(calls), "expected one completeness judgement")
        first = calls[0].args[0]
        self.assertIsInstance(first, ast.Call, "the judgement is handed a list built here")
        self.assertEqual("completeness_rows", getattr(first.func, "id", None),
                         "the judgement must be handed the whole file, not the tail")


if __name__ == "__main__":
    unittest.main()
