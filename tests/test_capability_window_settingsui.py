# -*- coding: utf-8 -*-
"""شاشة الإعدادات: كل مفتاح بيتغيّر، بيتحفظ، والاختيار بيوصل للمحرك.

الفحص بيدوس على المفتاح الحقيقي في الصفحة الحقيقية، وبعدين بيسأل المحرك:
الإعداد اتغيّر واتحفظ؟ وللأزرار: النافذة اللي اسمها بيقوله اتفتحت؟
"""
import os
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets
    from subflow_qt.pages import SettingsPage


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SettingsPageTest(WorkspaceFixture, unittest.TestCase):
    def page(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.findChild(SettingsPage)
        self.assertIsNotNone(page)
        return engine, window, page

    def toggle(self, box, key, expected):
        engine, window, page = self.page()
        widget = box(page)
        self.assertEqual(widget.isChecked(), not expected,
                         "%s did not start in the state this check assumes" % key)
        widget.click()
        self.app.processEvents()
        self.assertEqual(widget.isChecked(), expected)
        self.assertEqual(bool(page.settings.get(key)), expected,
                         "%s did not follow the switch" % key)
        self.assertTrue(getattr(engine, "settings_saved", None),
                        "%s changed and nothing was saved" % key)

    def test_ui_control_words_cb(self):
        self.toggle(lambda page: page.words_cb, "word_times", False)

    def test_ui_control_denoise_cb(self):
        self.toggle(lambda page: page.denoise_cb, "denoise", True)

    def test_ui_control_clean_cb(self):
        self.toggle(lambda page: page.clean_cb, "clean_video", True)

    def test_ui_control_audio_cb(self):
        self.toggle(lambda page: page.audio_cb, "audio_only", True)

    def test_ui_control_open_after_cb(self):
        self.toggle(lambda page: page.open_after_cb, "open_output_after", True)

    def test_ui_control_update_cb(self):
        self.toggle(lambda page: page.update_cb, "update_check_enabled", False)

    def test_ui_control_dark_cb(self):
        engine, window, page = self.page()
        before = bool(window.settings.get("dark"))
        page.dark_cb.click()
        self.app.processEvents()
        self.assertNotEqual(bool(window.settings.get("dark")), before,
                            "the dark switch changed nothing")

    def test_ui_control_reading_pass_cb(self):
        engine, window, page = self.page()
        before = dict(window.settings)
        page.reading_pass_cb.click()
        self.app.processEvents()
        self.assertNotEqual(dict(window.settings), before,
                            "the reading pass switch changed no setting")
        self.assertTrue(getattr(engine, "settings_saved", None))

    def test_ui_control_skip_silence_cb(self):
        engine, window, page = self.page()
        before = dict(window.settings)
        page.skip_silence_cb.click()
        self.app.processEvents()
        self.assertNotEqual(dict(window.settings), before,
                            "the skip silence switch changed no setting")
        self.assertTrue(getattr(engine, "settings_saved", None))

    def test_ui_control_auto_font(self):
        _engine, window = self.make(behavior={}, lang="en")
        panel = window.workspace.burn_panel
        panel.auto_font.setChecked(True)
        self.app.processEvents()
        self.assertFalse(panel.font.isEnabled(),
                         "auto font is on and the font list is still editable")
        panel.auto_font.setChecked(False)
        self.app.processEvents()
        self.assertTrue(panel.font.isEnabled())

    def test_ui_control_period(self):
        engine, window = self.make(behavior={}, lang="en")
        watch = window.watch
        index = 1 if watch.period.currentIndex() == 0 else 0
        value = watch.period.itemData(index)
        watch.period.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(watch.period.currentData(), value)
        self.assertEqual(int(watch.interval), int(value),
                         "the watch interval on screen is not the one the watch uses")

    def test_ui_control_disable(self):
        engine, window = self.make(behavior={}, lang="en")
        watch = window.watch
        watch.set_folder(tempfile_folder())
        self.app.processEvents()
        self.assertTrue(getattr(watch, "folder", ""))
        watch.disable.click()
        self.app.processEvents()
        self.assertEqual(getattr(watch, "folder", ""), "",
                         "disable left the watched folder in place")

    def test_ui_control_settings_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        shown = []
        with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: shown.append(dialog) or 0):
            window.workspace.settings_btn.click()
            self.app.processEvents()
        self.assertTrue(shown, "the settings button opened no window")
        self.assertIsNotNone(shown[-1].findChild(SettingsPage))

    def test_ui_control_setup_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        panel = window.open_setup()
        self.assertTrue(panel.isVisible(), "the setup button opened no panel")
        window.workspace.export_bar.setup_btn.click()
        self.app.processEvents()
        self.assertTrue(panel.isVisible(), "the setup button closed the panel instead of opening it")


def tempfile_folder():
    import tempfile
    return tempfile.mkdtemp()


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class KeepEditedBoxTest(WorkspaceFixture, unittest.TestCase):
    """«احتفظ بالتعديلات»: حالته هي اللي بتوصل لقرار الدمج، مش زرار م décor."""

    class Ctx(object):
        cancelled = False

        def progress(self, value):
            pass

        def cancel(self):
            return False

    def page(self):
        import subflow_qt.pages_tools as pages_tools
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        page = window.open_translate(path)
        page.picker.set_path(path)
        return pages_tools, engine, window, page, path

    def run_once(self, page, pages_tools, engine, path, checked):
        recorded = {}

        class Report(object):
            aligned = False
            added = kept = 0

        class Document(object):
            target_file = path

            def protected(self):
                return [0]

        def merge(document, machine_rows, source_rows, **kwargs):
            recorded.update(kwargs)
            return Report()

        page.keep_edited_box.setChecked(checked)
        page._edited_document = lambda: (path, Document())
        page.runner.start = lambda job, on_error=None: job(self.Ctx())
        engine.translate_file = lambda *a, **k: (path, 3, 0)
        engine.read_subs = lambda p: [{"start": 0, "end": 1, "text": "x"}]
        with mock.patch.object(pages_tools.editor_document, "merge_translation", merge):
            page.start()
            self.app.processEvents()
        self.assertTrue(recorded, "the run never reached the merge step")
        return recorded

    def test_ui_control_keep_edited_box(self):
        pages_tools, engine, window, page, path = self.page()
        self.assertNotEqual(page.from_box.currentData(), page.to_box.currentData(),
                            "both sides of the translation are the same language")
        on = self.run_once(page, pages_tools, engine, path, True)
        self.assertTrue(on.get("translate_edited"),
                        "the switch was on and the merge did not protect the edits")
        page.busy = page.locked = False
        off = self.run_once(page, pages_tools, engine, path, False)
        self.assertFalse(off.get("translate_edited"),
                         "the switch was off and the merge still protected the edits")
