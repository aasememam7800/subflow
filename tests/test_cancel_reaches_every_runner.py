# -*- coding: utf-8 -*-
"""الإلغاء بيوصل لكل عامل، مش لأربعة منهم بالاسم.

الإلغاء كان بينادي `self._runner` و`_burn_runner` و`_sync_runner` و
`_download_runner` بالاسم، وتصليح الأدوات بيعمل عامله بـ`_spawn_runner`
مباشرة ومش بيحفظه في أي اسم. فعامله كان بيفضل شغال: الإغلاق بينده `cancel()`
ونسخة تانية تاخد الجلسة بينده `_watch_session` -> `cancel()`، وفي الحالتين
تنزيل الأدوات بيكمّل وبيكتب في نفس مجلد المخرجات اللي نسخة تانية بقت مالكانه.

الاختبار التاني بيثبت السؤال التاني كمان: القفل بيتاخد قبل ما أي نافذة تتبني،
فنسخة تانية ما بتقدرش تبدأ تنزيل ولا تصليح أصلًا. ده كان صح في الشجرة،
والاختبار بيمنعه يرجع.
"""
import ast
import os
import sys
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, HERE)

import test_qt_close_lock as harness  # noqa: E402  (sets up the stub, Qt and the fake engine)

QtWidgets = harness.QtWidgets

HAVE_QT = harness.HAVE_QT


def _main_module_tree():
    path = os.path.join(ROOT, "subflow_qt_main.py")
    with open(path, encoding="utf-8") as handle:
        return ast.parse(handle.read(), path)


def _line_of_first_call(tree, name):
    """أول سطر بينادي `name` كـ...name(...) أو name(...)."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if called == name:
            found.append(node.lineno)
    return min(found) if found else None


class FakeRunner(object):
    """عامل بيسجّل إن اتلغى - مش خيط حقيقي، فالاختبار حتمي ومش بيسيب خيط حي."""

    def __init__(self):
        self.cancelled = False
        self.running = True

    def is_running(self):
        return self.running

    def cancel(self):
        self.cancelled = True
        self.running = False


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed here")
class EveryRunnerIsCancelled(unittest.TestCase):
    """الجلسة بتضيع: كل عامل بيموت، مش أربعة بالاسم.

    الوراثة من unittest.TestCase مباشرة مش من harness.SessionLossTest: البوّابة
    الساكنة بتعرف unittest.TestCase بالاسم، وأب عادي - حتى لو هو TestCase - مش
    بتعرفه، فكانت هتقرا الفصل ده كأنه مش اختبار والـrunner يجمعه.
    """

    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def _window(self):
        import tempfile
        from subflow_qt.window import MainWindow
        self.addCleanup(self.i18n.set_language, self.i18n.language())
        self.i18n.set_language("en")
        folder = tempfile.mkdtemp()
        logs = os.path.join(folder, "logs")
        os.makedirs(logs)
        fake = harness.test_qt.FakeEngine(folder=logs)
        values = fake.load_settings()
        values["ui_language"] = "en"
        self.theme.apply(self.app, True, 100)
        window = MainWindow(fake, values)
        self.addCleanup(window.close)
        # _watch_session بيعرض رسالة ويقفل؛ من غير كده الاختبار بيقف على نافذة
        real = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = staticmethod(lambda *a, **k: None)
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real))
        return fake, window

    def test_the_session_loss_cancels_a_runner_nobody_named(self):
        """تصليح الأدوات بيعمل عامله بـ_spawn_runner ومش بيحفظه في أي اسم."""
        fake, window = self._window()
        repair = FakeRunner()
        window._runners.append(repair)
        # fix_missing_tools بيفتح بوابة الإلغاء بنفسه
        window.busy = True
        fake.session_is_lost = True

        window._watch_session()

        self.assertTrue(repair.cancelled,
                        "the tool-repair runner kept running after the session was lost")

    def test_a_named_runner_is_still_cancelled(self):
        # الحماية: القايمة ما خدتش مكان السلوك القديم - تنزيل مسجّل في
        # _download_runner لسه بيتلغى، والمصفوفة لسه بترجع لـWAITING.
        fake, window = self._window()
        download = FakeRunner()
        window._download_runner = download
        window.busy = True
        fake.session_is_lost = True

        window._watch_session()

        self.assertTrue(download.cancelled, "a download runner survived the session loss")

    def test_a_quiet_window_cancels_nothing(self):
        # الإلغاء ما بيبقاش أوسع من اللازم: نافذة مفيش فيها شغل ما بتلغيش عامل
        # شغال في الخلفية لمجرد إن حد نادى cancel().
        fake, window = self._window()
        quiet = FakeRunner()
        window._runners.append(quiet)
        window.busy = False
        window._syncing = False
        window._download_runner = None

        window.cancel()

        self.assertFalse(quiet.cancelled, "cancel() reached a runner while the window was idle")


class TheClaimComesBeforeAnyWork(unittest.TestCase):
    def test_the_session_is_claimed_before_the_window_is_built(self):
        tree = _main_module_tree()
        claim = _line_of_first_call(tree, "claim_session")
        window = _line_of_first_call(tree, "MainWindow")
        update = _line_of_first_call(tree, "UpdateNotice")
        self.assertIsNotNone(claim, "subflow_qt_main.py no longer claims the session")
        self.assertIsNotNone(window, "subflow_qt_main.py no longer builds MainWindow")
        self.assertLess(claim, window,
                        "the window is built at line %d, before the session is claimed at %d: "
                        "a second copy could start a download" % (window, claim))
        if update is not None:
            self.assertLess(claim, update,
                            "the updater is attached before the session is claimed")

    def test_the_losing_copy_returns_before_it_builds_anything(self):
        source = open(os.path.join(ROOT, "subflow_qt_main.py"), encoding="utf-8").read()
        block = source.split("if not engine.claim_session():", 1)
        self.assertEqual(2, len(block), "the claim no longer gates anything")
        guard = block[1].split("\n    window = MainWindow", 1)[0]
        self.assertIn("return 0", guard,
                      "the copy that lost the session does not return before building the window")


if __name__ == "__main__":
    unittest.main()
