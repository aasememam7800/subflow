# -*- coding: utf-8 -*-
"""أول ظهور للنافذة: الفحص ما يوقفش الرسم، والنافذة ما تظهرش بيضا.

فحص الأدوات بيشغّل ffmpeg وffprobe وffsubsync وبيستورد torch (demucs)، وده جوه
showEvent بيمنع أول رسم، فالمستخدم بيشوف مستطيل أبيض لحد ما يخلص. الاختبار
بيسجّل وقت النداء نفسه: الفحص لازم يكون بعد ما showEvent ترجع، مش جواها.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from qt_teardown import destroy  # noqa: E402

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt.window import MainWindow  # noqa: E402
from test_qt import FakeEngine  # noqa: E402


class FirstShowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, rows=None):
        i18n.set_language("en")
        engine = FakeEngine()
        if rows is not None:
            engine.check_rows = rows
        values = engine.load_settings()
        values["ui_language"] = "en"
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        self.addCleanup(destroy, window)
        return engine, window

    def test_the_tool_check_runs_after_the_window_is_shown(self):
        engine, window = self.make()
        calls = []

        def check():
            calls.append("checked")
            return []

        engine.check_status = check
        window._setup_shown = False
        window.hide()
        window.show()

        self.assertEqual([], calls,
                         "the tool check ran inside showEvent, before the window could paint")
        self.app.processEvents()
        self.assertEqual(["checked"], calls, "the check never ran at all")

    def test_the_setup_window_still_opens_on_the_first_show(self):
        engine, window = self.make(rows=[{"key": "ffmpeg", "label": "ffmpeg",
                                          "value": "", "state": "missing"}])
        window._setup_shown = False
        window.hide()
        window.show()
        self.app.processEvents()
        self.app.processEvents()

        self.assertIsNotNone(window._setup_panel)
        self.assertTrue(window._setup_panel.isVisible())
        window._setup_panel.close()

    def test_nothing_opens_when_everything_is_ready(self):
        engine, window = self.make()
        window._setup_shown = False
        window.hide()
        window.show()
        self.app.processEvents()
        self.app.processEvents()

        self.assertIsNone(window._setup_panel)


if __name__ == "__main__":
    unittest.main()
