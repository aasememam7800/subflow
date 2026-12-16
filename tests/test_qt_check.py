# -*- coding: utf-8 -*-
"""اختبارات صفحة الفحص: عرض الحالة، وزر تثبيت الناقص."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from qtpump import pump

from PySide6 import QtWidgets

import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine, wait_until


class CheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, behavior=None, rows=None):
        engine = FakeEngine(behavior or {})
        if rows is not None:
            engine.status_rows = rows
        window = MainWindow(engine, engine.load_settings())
        window.show()
        window.show_page(window.check_page)
        pump(self.app)
        return engine, window.check_page

    def test_rows_are_listed_with_their_state(self):
        engine, page = self.make()
        self.assertEqual(len(page.rows), 3)
        self.assertIn("3.11.9", page.value_labels["python"].text())
        self.assertIn("#e05a5a", page.value_labels["subs"].styleSheet())

    def test_status_names_what_is_missing(self):
        engine, page = self.make()
        self.assertIn("pysubs2", page.status.text())
        self.assertTrue(page.fix_btn.isEnabled())

    def test_nothing_missing_means_no_fix_button(self):
        rows = [{"key": "python", "label": "Python 3.11", "value": "3.11.9", "state": "ok"}]
        engine, page = self.make(rows=rows)
        self.assertIn("Everything needed", page.status.text())
        self.assertFalse(page.fix_btn.isEnabled())

    def test_fix_installs_and_rechecks(self):
        engine, page = self.make()
        page.fix()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 5000))
        self.assertEqual(engine.fix_calls, 1)
        self.assertIn("Install finished", page.status.text())
        self.assertEqual(page.rows[0]["state"], "ok")
        self.assertFalse(page.fix_btn.isEnabled())

    def test_fix_failure_is_shown(self):
        engine, page = self.make({"fix": "fail"})
        page.fix()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 5000))
        self.assertIn("pip is not here", page.status.text())

    def test_fix_is_locked_while_another_page_runs(self):
        engine, page = self.make({"fix": "slow"})
        page.fix()
        self.assertTrue(page.is_busy())
        self.assertFalse(page.fix_btn.isEnabled())
        self.assertTrue(self.app is not None)
        page.cancel()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 6000))


if __name__ == "__main__":
    unittest.main()
