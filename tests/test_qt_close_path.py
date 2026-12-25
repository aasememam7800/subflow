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

    def test_a_quit_the_program_started_does_not_ask_the_quit_question(self):
        """`_request_quit()` برمجي: البرنامج بيقفل نفسه، مفيش حد يجاوب.

        `_finish_close` بينادي `_request_quit()` بعد ما الشغل يقف. قبل الإصلاح
        الدالة دي كانت بتعلّم `_quitting`، و`_close_app` كان بيقراها كإن «فيه
        واحد طلب الخروج» فبيسأل - والنتيجة تعليق أبدي لو الشغل لسه شغال.
        """
        _engine, window = self.make(behavior={}, lang="en")
        asked = []
        window.ask_quit = lambda: asked.append(True) or True
        window.busy = True
        window._request_quit()
        self.assertEqual(
            asked, [],
            "a quit the program started asked the quit question; nobody answers "
            "it outside a desktop, so the process hangs instead of failing")
        self.assertTrue(window._close_pending,
                        "a programmatic quit did not go pending")

    def test_a_quit_a_person_asked_still_asks_the_question(self):
        """الضغط من القايمة أو شريط النظام لسه بيسأل - ده القرار اللي بنحميه."""
        _engine, window = self.make(behavior={}, lang="en")
        asked = []
        window.ask_quit = lambda: asked.append(True) or False
        window.busy = True
        window._request_quit(True)
        self.assertEqual(asked, [True],
                         "a quit a person asked for stopped asking the question")

    def test_the_tray_and_menu_quit_entries_ask_the_question(self):
        """الإدخالين اللي المستخدم بيضغطهم فعلًا لازم يوصّلوا «واحد طلب».

        الدالة بتاخد العلم، ولو الإدخالين اترجعوا لـ`self._request_quit` من غير
        وسيط، كل اختبارات الإغلاق بتفضل خضراء والقفل بيقفل من غير سؤال - وده
        بالظبط القرار اللي الإصلاح ده بيحميه. فالاختبار بيضغط الإدخالين نفسهما.
        """
        _engine, window = self.make(behavior={}, lang="en")
        asked = []
        window.ask_quit = lambda: asked.append(True) or False
        window.busy = True
        window.quit_action.trigger()
        self.assertEqual(asked, [True],
                         "the tray Quit entry closed without asking the question")
        window.app_quit_action.trigger()
        self.assertEqual(asked, [True, True],
                         "the app menu Quit entry (Ctrl+Q) closed without asking")

    def test_a_refused_person_quit_does_not_make_the_next_programmatic_one_a_person(self):
        """العلم بيخص المحاولة، مش النافذة: «لأ» بعدها قفل برمجي ما بيسألش.

        من غير تصفير العلم في `finally`، القفل البرمجي اللي بعده بيتحسب كإن
        واحد طلبه، وبيقفل من غير ما ياخد طريق «بيقفل» المؤجّل.
        """
        _engine, window = self.make(behavior={}, lang="en")
        asked = []
        window.ask_quit = lambda: asked.append(True) or False
        window.busy = True
        window._request_quit(True)                 # واحد طلب، وقال «لأ»
        self.assertEqual(asked, [True], "the person's quit did not ask")
        window.ask_quit = lambda: asked.append("again") or True
        # قفل برمجي مجرّد، مش من `_request_quit`: ده اللي بيقرا العلم اللي فضل
        self.assertFalse(window.close(), "the programmatic close was accepted at once")
        self.assertEqual(asked, [True],
                         "a refused quit left the person mark raised, so the next "
                         "programmatic quit asked a question nobody can answer")
        self.assertTrue(window._close_pending,
                        "the programmatic quit did not go pending")


if __name__ == "__main__":
    unittest.main(verbosity=2)
