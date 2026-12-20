# -*- coding: utf-8 -*-
"""The start control lives with the queue, on the screen the app actually builds.

Aasem opened the app from Explorer, went looking for the control that starts
the queue, and could not find it. The only way to start a batch was a header
chip that reads like a setting, which opened the before-you-start screen, and
the Start button lived inside that dialog. Nothing next to the queue said
"start".

These tests are written against the window the application constructs, not
against a page object: an earlier attempt moved the button inside
subflow_qt.pages.TranscribePage, which the app never builds, and a test that
only looked at that page passed while the real screen was unchanged. So the
first test here walks the widget chain from the button to the window and
refuses the legacy page by name - it would have failed on that change.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_qt import (HAVE_QT, WorkspaceFixture, make_video, wait_until)  # noqa: E402

if HAVE_QT:
    from test_qt import QtCore, QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class StartControlTest(WorkspaceFixture, unittest.TestCase):
    def test_the_start_control_is_inside_the_window_the_app_builds(self):
        from subflow_qt.pages import TranscribePage
        from subflow_qt.window import MainWindow
        _engine, window = self.make()
        button = window.workspace.queue.start_btn
        node, chain = button.parentWidget(), []
        while node is not None:
            chain.append(node)
            node = node.parentWidget()
        self.assertIn(window, chain,
                      "the start control is not inside the window the app builds: %r"
                      % ([type(w).__name__ for w in chain],))
        self.assertIn(window.workspace.queue, chain,
                      "the start control is not inside the queue panel")
        self.assertFalse([w for w in chain if isinstance(w, TranscribePage)],
                         "the start control is on the legacy page the app never shows")
        self.assertIsInstance(window, MainWindow)

    def test_the_start_control_is_on_screen_at_the_narrow_width(self):
        _engine, window = self.make()
        window.resize(1024, 760)
        self.app.processEvents()
        button = window.workspace.queue.start_btn
        self.assertTrue(button.isVisible(), "the start control is hidden at 1024x760")
        top_left = button.mapTo(window, QtCore.QPoint(0, 0))
        rect = QtCore.QRect(top_left, button.size())
        self.assertTrue(window.rect().contains(rect),
                        "the start control is outside the window at 1024x760: "
                        "button %r inside window %r"
                        % (rect.getRect(), window.rect().getRect()))
        self.assertTrue(button.text().strip(), "the start control has no text on it")

    def test_start_is_disabled_and_says_why_while_the_queue_is_empty(self):
        from subflow_qt.strings import tr
        _engine, window = self.make()
        button = window.workspace.queue.start_btn
        self.assertFalse(button.isEnabled(), "start is enabled with nothing queued")
        self.assertEqual(tr("why_start_empty"), button.toolTip())
        window.add_paths([make_video(None, "clip.mp4")])
        self.app.processEvents()
        self.assertTrue(button.isEnabled(), "start stayed disabled after a file was queued")

    def test_the_start_control_starts_the_run_with_nothing_in_front_of_it(self):
        """الضغط على البدء بيبدأ على طول - مفيش نافذة بين الضغط والشغل."""
        engine, window = self.make(behavior={})
        clip = make_video(None, "clip.mp4")
        window.add_paths([clip])
        dialogs = []

        def watch():
            for widget in QtWidgets.QApplication.topLevelWidgets():
                if type(widget).__name__ == "PreflightDialog" and widget.isVisible():
                    dialogs.append(widget)
        QtCore.QTimer.singleShot(60, watch)
        window.workspace.queue.start_btn.click()
        self.assertTrue(window.is_busy(),
                        "pressing start did not begin the run")
        self.assertTrue(wait_until(self.app, lambda: len(engine.calls) == 1, timeout=15),
                        "pressing start did not reach the engine")
        self.assertEqual([], dialogs, "a dialog stood between the press and the run")
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))

    def test_a_finished_file_stays_in_the_queue_marked_done(self):
        """الملف التمام بيفضل في القايمة معلّم «تم» - مش بيتشال من قدام الشخص."""
        engine, window = self.make(behavior={})
        folder = os.path.dirname(make_video(None, "a.mp4"))
        window.add_paths([make_video(folder, "a.mp4"), make_video(folder, "b.mp4")])
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertEqual(2, len(engine.calls))
        self.assertEqual(["done", "done"], [entry.state for entry in window.batch.files])
        self.assertEqual(2, len(window.batch.files), "the finished files left the queue")
        self.assertEqual(["done", "done"],
                         [row.entry.state for row in window.workspace.queue.rows],
                         "the queue rows do not show the finished state")
        # البدء العادي ما بيعيدش اللي خلص
        self.assertFalse(window.start_batch(), "a plain start redid finished files")
        self.assertEqual(2, len(engine.calls), "a plain start redid a finished file")
        # و«إعادة» على صف بترجّعه مستني، والبدء بعده بيعمله تاني
        window.redo_file(1)
        self.assertEqual("waiting", window.batch.files[1].state)
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        names = [os.path.basename(path) for path, _settings in engine.calls]
        self.assertEqual(["a.mp4", "b.mp4", "b.mp4"], names,
                         "redo did not re-run exactly the file it was pressed on: %r" % (names,))

    def test_pause_stops_after_the_current_file_and_the_rest_waits(self):
        engine, window = self.make(behavior={"a.mp4": "slow"})
        folder = os.path.dirname(make_video(None, "a.mp4"))
        window.add_paths([make_video(folder, "a.mp4"), make_video(folder, "b.mp4")])
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: window.is_busy(), timeout=10))
        window.pause_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        names = [os.path.basename(path) for path, _settings in engine.calls]
        self.assertEqual(["a.mp4"], names,
                         "pause did not stop before the next file: %r" % (names,))
        self.assertEqual(["done", "waiting"], [entry.state for entry in window.batch.files],
                         "pause threw away the finished file or the waiting one")
        self.assertIn("1", window.workspace.lines.strip_text.text())
        # والبدء تاني بيكمّل الباقي، واللي خلص ما بيتعادش
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        names = [os.path.basename(path) for path, _settings in engine.calls]
        self.assertEqual(["a.mp4", "b.mp4"], names,
                         "resuming did not run exactly the remaining file: %r" % (names,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
