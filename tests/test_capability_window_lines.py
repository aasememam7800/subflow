# -*- coding: utf-8 -*-
"""شاشة السطور: البحث والاستبدال، الإزاحة، ورشّح الصفوف.

الفحص بيدوس على العناصر الحقيقية في النافذة الحقيقية (النافذة بتتبني أوف-سكرين
زي ما التطبيق بيبنيها)، ومش بيتأكد إن العنصر موجود: بيتأكد إن السطر اللي قصده
اتغيّر، واللي مش قصده ما اتغيّرش.
"""
import os
import tempfile
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt, wait_until  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets


def write_srt(path, lines, low=None):
    with open(path, "w", encoding="utf-8") as handle:
        for position, text in enumerate(lines):
            handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,000\n%s\n\n"
                         % (position + 1, position, position + 1, text))
    if low is not None:
        import json
        with open(path + ".confidence.json", "w", encoding="utf-8") as handle:
            json.dump({"lines": list(low)}, handle)
    return path


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LinesFindTest(WorkspaceFixture, unittest.TestCase):
    def load(self, lines=("alpha line", "beta line", "gamma"), low=None):
        _engine, window = self.make(behavior={}, lang="en")
        path = write_srt(os.path.join(tempfile.mkdtemp(), "clip.srt"), lines, low)
        window.lineset.load(path)
        self.app.processEvents()
        return window, window.workspace.lines

    def test_ui_control_find_field(self):
        window, panel = self.load()
        panel.find_field.setText("beta")
        self.assertEqual(panel.find_field.text(), "beta")
        # الحقل هو اللي البحث بيقرا منه فعلًا
        found = panel.find_next()
        self.assertEqual(found, 1)
        self.assertEqual(window.lineset.selected, 1)
        panel.find_field.setText("nothing like this")
        self.assertEqual(panel.find_next(), -1)
        self.assertEqual(window.lineset.selected, 1, "the selection moved to a line that does not match")

    def test_ui_control_find_next_btn(self):
        window, panel = self.load()
        panel.find_field.setText("line")
        panel.find_next_btn.click()
        self.assertEqual(window.lineset.selected, 1)
        panel.find_next_btn.click()
        self.assertEqual(window.lineset.selected, 0, "find next did not wrap to the first match")

    def test_ui_control_replace_field(self):
        window, panel = self.load()
        window.lineset.select(1)
        panel.find_field.setText("beta")
        panel.replace_field.setText("BETA")
        self.assertEqual(panel.replace_field.text(), "BETA")
        panel.replace_one_btn.click()
        self.assertEqual(window.lineset.at(1).text, "BETA line")

    def test_ui_control_replace_one_btn(self):
        window, panel = self.load()
        window.lineset.select(0)
        panel.find_field.setText("line")
        panel.replace_field.setText("row")
        panel.replace_one_btn.click()
        self.assertEqual(window.lineset.at(0).text, "alpha row")
        self.assertEqual(window.lineset.at(1).text, "beta line",
                         "replace one changed a line it was not on")

    def test_ui_control_replace_all_btn(self):
        window, panel = self.load()
        panel.find_field.setText("line")
        panel.replace_field.setText("row")
        panel.replace_all_btn.click()
        self.assertEqual([line.text for line in window.lineset.lines],
                         ["alpha row", "beta row", "gamma"])

    def test_ui_control_change_btn(self):
        window, _panel = self.load()
        options = window.workspace.export_bar.options
        target = tempfile.mkdtemp()
        with mock.patch.object(QtWidgets.QFileDialog, "getExistingDirectory",
                               return_value=target):
            options.change_btn.click()
        self.app.processEvents()
        self.assertEqual(window.batch.preset.out_dir, target,
                         "the folder the person picked was not the export folder")
        self.assertIn(os.path.basename(target), window.workspace.export_bar.path.text())


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LinesShiftTest(WorkspaceFixture, unittest.TestCase):
    def load(self):
        _engine, window = self.make(behavior={}, lang="en")
        path = write_srt(os.path.join(tempfile.mkdtemp(), "clip.srt"),
                         ["one", "two", "three"])
        window.lineset.load(path)
        self.app.processEvents()
        return window, window.workspace.lines

    def test_ui_control_shift_box(self):
        window, panel = self.load()
        panel.shift_box.setValue(500)
        self.assertEqual(panel.shift_box.value(), 500)
        panel.shift_apply.click()
        self.app.processEvents()
        self.assertAlmostEqual(window.lineset.at(0).start, 0.5, places=3)
        self.assertAlmostEqual(window.lineset.at(0).end, 1.5, places=3)

    def test_ui_control_shift_apply(self):
        window, panel = self.load()
        before = [(line.start, line.end) for line in window.lineset.lines]
        panel.shift_box.setValue(-500)
        panel.shift_apply.click()
        self.app.processEvents()
        self.assertEqual([(line.start, line.end) for line in window.lineset.lines], before,
                         "a shift below zero was applied instead of refused")
        self.assertTrue(panel.strip_text.text().strip(),
                        "a refused shift said nothing")
        panel.shift_box.setValue(250)
        panel.shift_apply.click()
        self.app.processEvents()
        for index, (start, end) in enumerate(before):
            line = window.lineset.at(index)
            self.assertAlmostEqual(line.start, start + 0.25, places=3)
            self.assertAlmostEqual(line.end, end + 0.25, places=3)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LinesFilterTest(WorkspaceFixture, unittest.TestCase):
    def load(self):
        _engine, window = self.make(behavior={}, lang="en")
        path = write_srt(os.path.join(tempfile.mkdtemp(), "clip.srt"),
                         ["one", "two", "three", "four"], low=[0.95, 0.2, 0.99, 0.1])
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.toggle_flag(2)
        self.app.processEvents()
        return window, window.workspace.lines

    def visible(self, window):
        return [window.lineset.lines[source].text
                for source in window.lineset.filtered(window.workspace.lines.model.filter)]

    def test_ui_registry_buttons_all(self):
        window, panel = self.load()
        panel.filters.buttons["low"].click()
        self.app.processEvents()
        self.assertNotEqual(len(self.visible(window)), 4)
        panel.filters.buttons["all"].click()
        self.app.processEvents()
        self.assertEqual(len(self.visible(window)), 4)
        self.assertTrue(panel.filters.buttons["all"].isChecked())
        self.assertFalse(panel.filters.buttons["low"].isChecked())

    def test_ui_registry_buttons_flagged(self):
        window, panel = self.load()
        panel.filters.buttons["flagged"].click()
        self.app.processEvents()
        self.assertEqual(panel.model.filter, "flagged")
        self.assertEqual(self.visible(window), ["three"])

    def test_ui_registry_buttons_low(self):
        window, panel = self.load()
        panel.filters.buttons["low"].click()
        self.app.processEvents()
        self.assertEqual(panel.model.filter, "low")
        self.assertEqual(self.visible(window), ["two", "four"])


if __name__ == "__main__":
    unittest.main()
