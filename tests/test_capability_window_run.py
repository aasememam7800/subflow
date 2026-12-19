# -*- coding: utf-8 -*-
"""أزرار التشغيل: كل زرار بيعمل اللي اسمه بيقوله، على الشاشة الحقيقية.

الفحص بيدوس على الزرار الحقيقي وبعدين بيسأل النافذة: التشغيل بدأ؟ الحرق طُلب؟
الإلغاء وصل؟ إعادة الفحص اشتغلت؟ الزرار اللي بيتخفي وقت الشغل بيختفي؟
"""
import os
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt, wait_until  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets
    from subflow_qt.pages_music import MusicPage
    from subflow_qt.preflight import PreflightDialog
    from subflow_qt.queue import QueueRow


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class RunButtonsTest(WorkspaceFixture, unittest.TestCase):
    def test_ui_control_mode_chip(self):
        _engine, window = self.make(behavior={}, lang="en")
        chip = window.workspace.mode_chip
        self.assertTrue(chip.text().strip(), "the mode chip says nothing")
        opened = []
        window.open_preflight = lambda: opened.append(True)
        chip.click()
        self.app.processEvents()
        self.assertEqual(opened, [True], "the mode chip opened nothing")

    def test_ui_control_burn_btn(self):
        _engine, window = self.make(behavior={}, lang="en")
        panel = window.workspace.burn_panel
        asked = []
        panel.burnRequested.connect(lambda: asked.append(True))
        panel.burn_btn.click()
        self.app.processEvents()
        self.assertEqual(asked, [True], "the burn button asked for no burn")

    def test_ui_control_start_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        window.lineset.load(make_srt(folder, "clip.srt", lines=2))
        self.app.processEvents()
        made = []

        class Recorder(PreflightDialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                made.append(self)

        import subflow_qt.window as window_module
        with mock.patch.object(window_module, "PreflightDialog", Recorder):
            with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
                window.open_preflight()
        self.assertTrue(made, "the pre-flight window was not built")
        started = []
        window.start_batch = lambda indexes=None: started.append(indexes)
        made[-1].start_btn.click()
        self.app.processEvents()
        self.assertEqual(len(started), 1, "start asked for no run")

    def test_ui_control_cancel_btn(self):
        _engine, window = self.make(behavior={}, lang="en")
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        self.app.processEvents()
        made = []

        class Recorder(PreflightDialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                made.append(self)

        import subflow_qt.window as window_module
        with mock.patch.object(window_module, "PreflightDialog", Recorder):
            with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
                window.open_preflight()
        dialog = made[-1]
        dialog.show()
        self.app.processEvents()
        dialog.cancel_btn.click()
        self.app.processEvents()
        self.assertFalse(dialog.isVisible(), "cancel left the pre-flight window open")

    def test_ui_control_stop_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        bar = window.workspace.export_bar
        self.assertFalse(bar.stop_btn.isVisible(), "stop is showing with nothing running")
        bar.set_running(True)
        self.app.processEvents()
        self.assertTrue(bar.stop_btn.isVisible(), "stop is hidden while a job runs")
        stopped = []
        window.cancel = lambda: stopped.append(True)
        bar.stop_btn.click()
        self.app.processEvents()
        self.assertEqual(stopped, [True], "the stop button asked for no cancellation")
        bar.set_running(False)
        self.app.processEvents()
        self.assertFalse(bar.stop_btn.isVisible())

    def test_ui_control_retry(self):
        engine, window = self.make(behavior={"clip.mp4": "fail"}, lang="en")
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        window.lineset.load(make_srt(folder, "clip.srt", lines=2))
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "failed", 8),
                        "the failed file never reached the failed state")
        row = window.workspace.queue.rows[0]
        retried = []
        window.retry_file = lambda index: retried.append(index)
        row.retry.click()
        self.app.processEvents()
        self.assertEqual(retried, [0], "the retry button asked for no retry")

    def test_ui_control_recheck_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        asked = []
        window.recheck_last_burn = lambda: asked.append(True)
        window.workspace.burn_panel.recheck_btn.click()
        self.app.processEvents()
        self.assertEqual(asked, [True], "the recheck button asked for no check")

    def test_ui_control_action_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        page = MusicPage(engine, window.settings)
        page.action_btn.click()
        self.app.processEvents()
        self.assertTrue(engine.pack_starts, "the music action button started nothing")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class GoBurnButtonTest(WorkspaceFixture, unittest.TestCase):
    """زرار الحرق: بيبعت اللي عالشاشة، ومش بيبعت حاجة وهو فاضي."""

    def page(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        page = window.open_translate(path)
        return window, page

    def test_ui_control_go_burn_btn(self):
        window, page = self.page()
        seen = []
        page.burnRequested.connect(seen.append)
        page.last_output = ""
        page.go_burn_btn.click()
        self.app.processEvents()
        self.assertEqual(seen, [], "the burn button fired with nothing to burn")
        page.last_output = "/tmp/clip.ar.srt"
        page.go_burn_btn.click()
        self.app.processEvents()
        self.assertEqual(seen, ["/tmp/clip.ar.srt"],
                         "the burn button did not send the file the page produced")
