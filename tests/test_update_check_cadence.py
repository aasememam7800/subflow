# -*- coding: utf-8 -*-
"""The automatic update check: at most once a day, and off when the user says so.

Two separate promises are held here. The cadence rule is pure logic and is
tested directly. The switch is tested through the real UpdateNotice, because
the thing that matters is that the *request* is skipped, not that the offer is
hidden: a person who turned the check off should see no traffic to GitHub.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import subflow_update  # noqa: E402

DAY = subflow_update.CHECK_INTERVAL_SECONDS


class CadenceTests(unittest.TestCase):
    def test_a_fresh_install_is_due(self):
        self.assertTrue(subflow_update.check_due({}, 1000.0))

    def test_a_check_inside_the_window_is_not_due(self):
        now = 1_000_000.0
        settings = {"update_checked_at": int(now - 60)}
        self.assertFalse(subflow_update.check_due(settings, now))

    def test_a_check_older_than_a_day_is_due(self):
        now = 1_000_000.0
        settings = {"update_checked_at": int(now - DAY - 1)}
        self.assertTrue(subflow_update.check_due(settings, now))

    def test_exactly_one_day_later_is_due(self):
        now = 1_000_000.0
        settings = {"update_checked_at": int(now - DAY)}
        self.assertTrue(subflow_update.check_due(settings, now))

    def test_an_unreadable_stamp_does_not_silence_updates(self):
        for stamp in ("", "yesterday", None, 0, -5):
            with self.subTest(stamp=stamp):
                self.assertTrue(subflow_update.check_due({"update_checked_at": stamp}, 1000.0))

    def test_a_future_stamp_from_a_clock_change_is_due(self):
        self.assertTrue(subflow_update.check_due({"update_checked_at": 5000}, 1000.0))

    def test_the_switch_off_means_not_due_even_with_no_stamp(self):
        self.assertFalse(subflow_update.check_due({"update_check_enabled": False}, 1000.0))
        self.assertTrue(subflow_update.check_enabled({}))
        self.assertTrue(subflow_update.check_enabled({"update_check_enabled": True}))
        self.assertFalse(subflow_update.check_enabled({"update_check_enabled": False}))

    def test_recording_a_check_makes_the_next_one_wait(self):
        settings = {}
        subflow_update.record_check(settings, 2_000_000.7)
        self.assertEqual(settings["update_checked_at"], 2_000_000)
        self.assertFalse(subflow_update.check_due(settings, 2_000_000.7 + 60))
        self.assertTrue(subflow_update.check_due(settings, 2_000_000.7 + DAY))


class NoticeGateTests(unittest.TestCase):
    """The notice itself, with the network call replaced by a counter."""

    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtCore, QtWidgets
        self.QtCore, self.QtWidgets = QtCore, QtWidgets
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

        class Preferences(QtCore.QObject):
            languageChanged = QtCore.Signal()

        class Engine(object):
            def __init__(self):
                self.saved = []

            def save_settings(self, settings):
                self.saved.append(dict(settings))

        self.window = QtWidgets.QMainWindow()
        self.window.prefs = Preferences(self.window)
        self.window.engine = Engine()
        self.addCleanup(self.window.close)
        self.log = []
        self.requests = []

    def notice(self, settings):
        from subflow_qt import updater
        # The patch stays in place for the whole test: the first check is a
        # zero-delay timer, so it fires while events are processed, not during
        # construction.
        patcher = patch.object(updater.UpdateNotice, "_request",
                               side_effect=lambda url: self.requests.append(url))
        patcher.start()
        self.addCleanup(patcher.stop)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        notice = updater.UpdateNotice(self.window, "3.4.36", Path(folder),
                                      self.log.append, settings)
        self.addCleanup(notice.stop)
        for _ in range(50):
            self.app.processEvents()
        return notice

    def test_a_stamped_check_makes_no_request_on_this_launch(self):
        self.notice({"update_checked_at": int(time.time()) - 60})
        self.assertEqual(self.requests, [])

    def test_no_stamp_makes_exactly_one_request(self):
        self.notice({})
        self.assertEqual(len(self.requests), 1)

    def test_the_switch_off_makes_no_request_at_all(self):
        self.notice({"update_check_enabled": False})
        self.assertEqual(self.requests, [])

    def test_turning_it_off_writes_the_setting_and_stops_the_notice(self):
        settings = {}
        notice = self.notice(settings)
        self.assertEqual(len(self.requests), 1)
        notice.set_enabled(False)
        self.assertFalse(settings["update_check_enabled"])
        self.assertEqual(self.window.engine.saved[-1]["update_check_enabled"], False)
        self.assertFalse(notice.notice.isVisible())

    def test_a_completed_check_is_stamped_and_saved(self):
        settings = {}
        notice = self.notice(settings)
        self.assertNotIn("update_checked_at", settings)
        notice._stamp_check()
        self.assertIn("update_checked_at", settings)
        self.assertIsInstance(settings["update_checked_at"], int)
        self.assertEqual(self.window.engine.saved[-1]["update_checked_at"],
                         settings["update_checked_at"])


if __name__ == "__main__":
    unittest.main()
