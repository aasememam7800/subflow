# -*- coding: utf-8 -*-
"""شريط التصدير: كل صيغة في القايمة بتوصل للمحرك، والشريط بيقول هو بيعمل إيه.

الفحص بيدوس على الصناديق الحقيقية وعلى زرار التصدير الحقيقي، وبعدين بيسأل
المحرك نفسه: أنهي صيغة وصلته. صيغة مالهاش أثر في المحرك = الصندوق بيوعد
بحاجة مش بيعملها.
"""
import os
import tempfile
import unittest

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video, wait_until  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets

SUBTITLE_KINDS = ("vtt", "txt", "docx", "ass", "ssa", "pdf")
ALL_KINDS = ("mp4", "srt") + SUBTITLE_KINDS


class ExportFixture(WorkspaceFixture):
    def build(self):
        engine, window = self.make(behavior={}, lang="en")
        folder = tempfile.mkdtemp()
        clip = make_video(folder, "clip.mp4")
        srt = make_srt(folder, "clip.srt", lines=3)
        window.add_paths([clip])
        window.lineset.load(srt)
        self.app.processEvents()
        window.ask_quit = lambda: True
        return engine, window, folder

    def choose_only(self, window, kind):
        bar = window.workspace.export_bar
        for key, box in bar.checks.items():
            if box.isChecked() != (key == kind):
                box.click()
        self.app.processEvents()
        return bar

    def export_only(self, window, kind):
        bar = self.choose_only(window, kind)
        bar.export_btn.click()
        self.app.processEvents()
        bar.options.go_btn.click()
        self.app.processEvents()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ExportFormatsTest(ExportFixture, unittest.TestCase):
    def test_ui_registry_checks_vtt(self):
        self.check_subtitle("vtt")

    def test_ui_registry_checks_txt(self):
        self.check_subtitle("txt")

    def test_ui_registry_checks_docx(self):
        self.check_subtitle("docx")

    def test_ui_registry_checks_ass(self):
        self.check_subtitle("ass")

    def test_ui_registry_checks_ssa(self):
        self.check_subtitle("ssa")

    def test_ui_registry_checks_pdf(self):
        self.check_subtitle("pdf")

    def check_subtitle(self, kind):
        engine, window, _folder = self.build()
        self.export_only(window, kind)
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "exported", [])),
                        "%s never reached the engine" % kind)
        self.assertEqual([item[1] for item in engine.exported], [kind])
        self.assertTrue(wait_until(self.app, lambda: kind.upper() in
                                    window.workspace.lines.strip_text.text()),
                        "the bar never said which format it wrote")

    def test_ui_registry_checks_srt(self):
        engine, window, folder = self.build()
        self.export_only(window, "srt")
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "saved", [])),
                        "the srt export wrote nothing")
        target = engine.saved[-1][0]
        self.assertTrue(target.endswith(".srt"))
        self.assertTrue(os.path.exists(target), "the srt export named a file it did not write")

    def test_ui_registry_checks_mp4(self):
        engine, window, _folder = self.build()
        self.export_only(window, "mp4")
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "burned", [])),
                        "mp4 never reached the burn")
        self.assertTrue(engine.burned[0][1].endswith(".srt"))


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ExportBarTest(ExportFixture, unittest.TestCase):
    def test_ui_control_export_btn(self):
        engine, window, _folder = self.build()
        bar = self.choose_only(window, "txt")
        bar.export_btn.click()
        self.app.processEvents()
        self.assertTrue(bar.options.isVisible(), "the export button opened no options")
        self.assertIn("TXT", bar.export_btn.text(), "the button does not say what it will write")
        bar.options.go_btn.click()
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "exported", [])))
        self.assertEqual(engine.exported[-1][1], "txt")

    def test_ui_control_formats_menu(self):
        engine, window, _folder = self.build()
        bar = window.workspace.export_bar
        actions = bar.formats_menu.actions()
        self.assertEqual(len(actions), len(ALL_KINDS))
        widgets = [action.defaultWidget() for action in actions]
        self.assertEqual(sorted(widget.text() for widget in widgets if widget is not None),
                         sorted(bar.checks[key].text() for key in ALL_KINDS))
        # من القايمة نفسها: الضغط على الصندوق بيغيّر الاختيار والزرار بيقول العدد
        pdf = bar.checks["pdf"]
        before = pdf.isChecked()
        pdf.click()
        self.app.processEvents()
        self.assertNotEqual(pdf.isChecked(), before)
        self.assertEqual(bar.chosen(), [key for key in ALL_KINDS if bar.checks[key].isChecked()])
        self.assertIn(str(len(bar.chosen())), bar.formats_btn.text())

    def test_ui_control_activity_button(self):
        engine, window, _folder = self.build()
        watch = window.watch
        self.assertIsNone(watch.activity_dialog)
        watch.activity_button.click()
        self.app.processEvents()
        self.assertIsNotNone(watch.activity_dialog)
        self.assertTrue(watch.activity_dialog.isVisible())

    def test_ui_control_activity_text(self):
        engine, window, _folder = self.build()
        watch = window.watch
        watch.activity_button.click()
        self.app.processEvents()
        text = watch.activity_text.toPlainText()
        self.assertTrue(text.strip(), "the activity window opened empty with no explanation")

    def test_ui_control_close_activity(self):
        engine, window, _folder = self.build()
        watch = window.watch
        watch.activity_button.click()
        self.app.processEvents()
        watch.close_activity.click()
        self.app.processEvents()
        self.assertFalse(watch.activity_dialog.isVisible(), "close left the activity window open")


if __name__ == "__main__":
    unittest.main()
