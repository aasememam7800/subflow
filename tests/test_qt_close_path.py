# -*- coding: utf-8 -*-
"""إغلاق النافذة برمجيًا ما بيسألش سؤال المستخدم.

`close()` اللي مش جاي من نظام النوافذ (اختبار، تحديث، إيقاف من الكود) مش قرار
مستخدم. لو الشغل شغال، `_close_app` بيسأل «تقفل والشغل شغال؟» بـ
`QMessageBox.question`، ومفيش حد يجاوب: الاستنى بيتحوّل لتعليق أبدي بدل فشل.

حصل فعلًا: شظية #173 على ويندوز قعدت 53 دقيقة جوه `_ask_quit` والـstack وقت
الإلغاء كان `_ask_quit -> _close_app -> closeEvent -> _callCleanup`.

الاختبار هنا بيقيس القرار، مش الشكل: النافذة شغالة، و`ask_quit` مسجّل، وبنقفل
برمجيًا. قبل الإصلاح السؤال بيتسأل والنافذة بتفضل مفتوحة؛ بعده ما بيتسألش
والنافذة بتقفل.

اللي مش متغطي: الإغلاق اللي جاي من المستخدم (spontaneous) لازم يفضل بيسأل.
مش ممكن نعمل QCloseEvent spontaneous من بايثون، فالسطر ده بيتحقق في الاستخدام
الحقيقي مش هنا.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ClosePathTests(WorkspaceFixture, unittest.TestCase):
    def test_a_programmatic_close_never_asks_the_quit_question(self):
        _engine, window = self.make(behavior={}, lang="en")
        asked = []
        window.ask_quit = lambda: asked.append(True) or False   # زي مستخدم رافض
        window.busy = True
        closed = window.close()
        self.assertEqual(
            asked, [],
            "a programmatic close asked the quit question; on a runner nobody "
            "answers it and the process hangs instead of failing")
        # القفل مؤجّل بقى: close() بترجّع False وبتدخل «بيقفل» لحد ما الشغل يقف،
        # زي أي قفل تاني. اللي بيتغير هنا إن مفيش سؤال حد يجاوبه.
        self.assertFalse(closed, "a programmatic close was accepted synchronously")
        self.assertTrue(window._close_pending, "a programmatic close did not go pending")


if __name__ == "__main__":
    unittest.main(verbosity=2)
