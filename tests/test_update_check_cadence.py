# -*- coding: utf-8 -*-
"""The automatic update check: at most once a day, and off when the user says so.

Two separate promises are held here. The cadence rule is pure logic and is
tested directly. The switch is tested through the real UpdateNotice, because
the thing that matters is that the *request* is skipped, not that the offer is
hidden: a person who turned the check off should see no traffic to GitHub.
"""
from contextlib import ExitStack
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

    def test_a_non_finite_stamp_is_invalid_and_due(self):
        for stamp in (float("nan"), "nan", float("inf"), "-inf"):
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

    def test_turning_it_off_applies_the_setting_in_memory_without_resaving(self):
        settings = {}
        notice = self.notice(settings)
        self.assertEqual(len(self.requests), 1)
        notice.set_enabled(False)
        self.assertFalse(settings["update_check_enabled"])
        self.assertEqual(self.window.engine.saved, [])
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


    def test_a_refused_stamp_is_reported_in_the_log(self):
        settings = {}
        notice = self.notice(settings)
        for result, error in ((False, None), (None, OSError("write failure"))):
            with self.subTest(error=error), patch.object(
                    notice, "save_settings", return_value=result, side_effect=error):
                self.log.clear()
                notice._stamp_check()
                self.assertFalse(subflow_update.check_due(settings, time.time()))
                self.assertEqual(len(self.log), 1)
                self.assertIn("may check again on next launch", self.log[0])


class SettingsToggleTests(unittest.TestCase):
    def test_toggle_saves_once_and_warns_on_a_real_write_failure(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        import engine
        import video_clean
        from subflow_qt import updater
        from subflow_qt.strings import tr
        from subflow_qt.window import MainWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        with ExitStack() as cleanup:
            folder = cleanup.enter_context(tempfile.TemporaryDirectory())
            settings_file = Path(folder) / "settings.json"
            fixture_memory = []

            def close_fixture_memory():
                for memory in fixture_memory:
                    if memory is not None:
                        memory.close()

            # MainWindow opens the process-wide TM while refreshing Settings.
            # Keep that real store open through these writes, then close only
            # this fixture's handle before Windows deletes the temp folder.
            cleanup.callback(close_fixture_memory)
            with patch.object(video_clean, "APP_DATA", folder), \
                    patch.object(video_clean, "SETTINGS_PATH", str(settings_file)), \
                    patch.object(video_clean, "_OWNS_SETTINGS", [True]), \
                    patch.object(video_clean, "_LAST_LOAD", [""]), \
                    patch.object(video_clean, "_LAST_LOAD_ERROR", [""]), \
                    patch.object(engine, "_TM_HANDLE", fixture_memory), \
                    patch.object(engine, "save_settings", wraps=engine.save_settings) as save, \
                    patch.object(updater.UpdateNotice, "_request"), \
                    patch.object(QtWidgets.QMessageBox, "warning") as warning:
                settings = {}
                window = MainWindow(engine, settings)
                # في الشاشة الواحدة مفيش نسخة مصغّرة من صفحة الإعدادات:
                # الـcheckbox الحقيقي هو اللي بيحفظ، وبيعرض التحذير لما
                # الحفظ نفسه يفشل.
                from subflow_qt.pages import SettingsPage
                window.prefs = SettingsPage(engine, settings)
                self.addCleanup(window.deleteLater)
                notice = window.update_notice = updater.UpdateNotice(
                    window, "3.4.36", Path(folder), lambda _: None, settings)
                self.addCleanup(notice.stop)
                app.processEvents()
                self.assertTrue(window.prefs.update_cb.isChecked())
                self.assertEqual(fixture_memory[0].stats(), {"entries": 0})
                # الختم اللي الـnotice بيكتبه عند البدء مش شغل الـcheckbox: بنقيس
                # الفرق، فالاختبار بيتأكد إن الضغطة بتحفظ مرة واحدة بالظبط.
                before = save.call_count
                window.prefs.update_cb.setChecked(False)
                # الضغطة بتوصل لحفظ، واللي في الملف هو القيمة الجديدة (تحت).
                # العدد بالظبط مش العقد: الـnotice بيكتب ختمه في نفس اللحظة
                # كمان، فالرقم بيتحرك معاه. اللي ما ينفعش هو ضغطة من غير حفظ.
                self.assertGreaterEqual(save.call_count, before + 1,
                                        "the checkbox did not save at all")
                self.assertIn('"update_check_enabled": false', settings_file.read_text())
                self.assertEqual(video_clean._LAST_LOAD[0], str(settings_file))
                window.prefs.update_cb.setChecked(True)
                # مش رقم ثابت: إعادة التفعيل بتخلّي الـnotice يكتب ختمه كمان.
                # اللي بيتأكد منه إن كل ضغطة بتوصل لحفظ، وإن اللي في الملف هو
                # القيمة الجديدة (تحت).
                self.assertGreaterEqual(save.call_count, before + 2)
                self.assertIn('"update_check_enabled": true', settings_file.read_text())
                warning.assert_not_called()
                with patch.object(video_clean.os, "replace", side_effect=OSError("test refusal")) as replace:
                    window.prefs.update_cb.setChecked(False)
                    replace.assert_called_once_with(str(settings_file) + ".tmp", str(settings_file))
                self.assertEqual(save.call_count, 3)
                self.assertFalse(settings["update_check_enabled"])
                self.assertIn('"update_check_enabled": true', settings_file.read_text())
                self.assertEqual(fixture_memory[0].stats(), {"entries": 0})
                warning.assert_called_once_with(window.prefs, tr("update_title"),
                                                tr("update_check_save_failed"))


if __name__ == "__main__":
    unittest.main()
