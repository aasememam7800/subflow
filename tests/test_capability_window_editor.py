# -*- coding: utf-8 -*-
"""محرر السطور وما حواليه: التراجع، العلامة، المتابعة، النسخ، وصلّح الناقص.

كل فحص بيدوس على الزرار الحقيقي وبعدين بيقيس اللي المستخدم بيشوفه: النص رجع
ولا لأ، السطر اللي اتعلّم هو اللي اتعلّم، الحافظة فيها اللي على الشاشة.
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


def write_srt(path, lines):
    with open(path, "w", encoding="utf-8") as handle:
        for position, text in enumerate(lines):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, text))
    return path


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class EditorButtonsTest(WorkspaceFixture, unittest.TestCase):
    def load(self):
        _engine, window = self.make(behavior={}, lang="en")
        path = write_srt(os.path.join(os.path.dirname(make_srt(None)), "clip.srt"),
                         ["one", "two", "three"])
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.select(1)
        window.lineset.set_text(1, "two edited")
        self.app.processEvents()
        return window, window.workspace.lines

    def test_ui_control_undo_btn(self):
        window, panel = self.load()
        self.assertEqual(window.lineset.at(1).text, "two edited")
        panel.undo_btn.click()
        self.app.processEvents()
        self.assertEqual(window.lineset.at(1).text, "two",
                         "undo did not put the line back")

    def test_ui_control_redo_btn(self):
        window, panel = self.load()
        panel.undo_btn.click()
        self.app.processEvents()
        panel.redo_btn.click()
        self.app.processEvents()
        self.assertEqual(window.lineset.at(1).text, "two edited",
                         "redo did not bring the edit back")

    def test_ui_control_strip_undo(self):
        window, panel = self.load()
        panel.strip_undo.click()
        self.app.processEvents()
        self.assertEqual(window.lineset.at(1).text, "two",
                         "the undo on the change strip did nothing")

    def test_ui_control_flag_btn(self):
        window, _panel = self.load()
        detail = window.workspace.detail
        window.workspace.show_line(1)
        self.app.processEvents()
        detail.flag_btn.click()
        self.app.processEvents()
        self.assertTrue(window.lineset.at(1).flagged, "the flag was not set on the line")
        self.assertEqual(window.lineset.flagged_count(), 1)
        self.assertTrue(detail.flag_btn.isChecked())

    def test_ui_control_follow_btn(self):
        window, _panel = self.load()
        player = window.workspace.player
        before = player.follow
        player.follow_btn.click()
        self.app.processEvents()
        self.assertNotEqual(player.follow, before, "the follow switch changed nothing")
        player.follow_btn.click()
        self.app.processEvents()
        self.assertEqual(player.follow, before)

    def test_ui_control_copy_btn(self):
        _engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_log_dialog()
        dialog.copy_btn.click()
        self.app.processEvents()
        copied = QtWidgets.QApplication.clipboard().text()
        self.assertIn("App started", copied,
                      "the copy button did not put the log on the clipboard")

    def test_ui_control_fix_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        strip = window.workspace.tools
        called = []
        engine.fix_missing = lambda progress=None, cancel=None: called.append(True) or "done"
        strip.fix_btn.setEnabled(True)
        strip.fix_btn.click()
        self.assertTrue(wait_until(self.app, lambda: called, 5),
                        "the fix button never asked the engine to install anything")

    def test_ui_control_subtitle_edit_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        window.lineset.load(path)
        self.app.processEvents()
        window.workspace.burn_panel.subtitle_edit_btn.click()
        self.app.processEvents()
        self.assertIn(("subtitle_edit", path), getattr(engine, "opened", []),
                      "the subtitle edit button did not hand the file to the editor")

    def test_ui_control_swap_btn(self):
        _engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        page = window.open_translate(path)
        a, b = page.from_box.currentIndex(), page.to_box.currentIndex()
        page.swap_btn.click()
        self.app.processEvents()
        self.assertEqual(page.from_box.currentIndex(), b, "swap did not exchange the languages")
        self.assertEqual(page.to_box.currentIndex(), a)


if __name__ == "__main__":
    unittest.main()
