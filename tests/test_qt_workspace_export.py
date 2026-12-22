# -*- coding: utf-8 -*-
"""Workspace exports and the last-run control."""
import os
import tempfile
import unittest

from test_qt import FakeEngine, HAVE_QT, WorkspaceFixture, make_srt, make_video, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_the_export_row_offers_every_format_main_had(self):
        engine, window = self.make()
        bar = window.workspace.export_bar
        for kind in ("srt", "vtt", "txt", "docx", "ass", "ssa", "pdf", "mp4"):
            self.assertIn(kind, bar.checks)
        self.assertEqual(list(bar.checks),
                         ["mp4", "srt", "vtt", "txt", "docx", "ass", "ssa", "pdf"])

    def test_pdf_is_disabled_with_its_reason_when_the_library_is_missing(self):
        engine, window = self.make(behavior={"pdf": False})
        box = window.workspace.export_bar.checks["pdf"]
        self.assertFalse(box.isEnabled())
        self.assertIn("fpdf2", box.toolTip())

    def test_each_checked_format_reaches_the_engine(self):
        engine, window = self.make(behavior={"pdf": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.export(["ass", "ssa", "pdf"])
        self.assertTrue(wait_until(self.app, lambda: len(getattr(engine, "exported", [])) == 3,
                                   timeout=15))
        kinds = [kind for _path, kind in getattr(engine, "exported", [])]
        self.assertEqual(sorted(kinds), ["ass", "pdf", "ssa"])

    def test_the_last_run_control_opens_the_burned_video(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        bar = window.workspace.export_bar
        self.assertFalse(bar.last_run_btn.isEnabled())
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        burned = os.path.join(engine.tmp, "burned.mp4")
        self.assertTrue(wait_until(self.app, lambda: bar.last_run_btn.isEnabled(), timeout=15))
        from subflow_qt.strings import tr as _tr
        self.assertEqual(bar.last_run_btn.text(), _tr("last_run_open"))
        self.assertIn(burned, engine.last_run())
        bar.last_run_btn.click()
        self.assertTrue(wait_until(self.app, lambda: ("file", burned) in engine.opened, timeout=10))

    def test_the_last_run_memory_survives_a_restart(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.burn_mp4(window.batch.files[0])
        self.assertTrue(wait_until(self.app, lambda: engine.last_run(), timeout=15))
        burned = engine.last_run()
        window.close()
        # برنامج جديد تمامًا على نفس مجلد البيانات: الذاكرة من القرص مش من الجلسة
        engine2, window2 = self.make(behavior={}, lang="en", folder=engine.tmp)
        bar = window2.workspace.export_bar
        self.assertTrue(bar.last_run_btn.isEnabled())
        self.assertEqual(engine2.last_run(), burned)
        self.assertEqual(engine2.last_run_action()[0], "open")

    def test_the_open_output_switch_is_saved_with_the_engine_key(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.layout().itemAt(0).widget()
        # النافذة بتحفظ فورًا، زي باقي إعداداتها
        page.open_after_cb.setChecked(True)
        self.assertTrue(window.settings["open_output_after"])
        self.assertTrue(window.settings["open_output_after_user"])
        self.assertTrue(engine.settings_saved["open_output_after"])
        page.open_after_cb.setChecked(False)
        self.assertFalse(window.settings["open_output_after"])
        self.assertFalse(engine.settings_saved["open_output_after"])
        dialog.close()

    def test_several_burned_files_switch_the_control_to_the_folder(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.save_last_run([os.path.join(engine.tmp, "a.mp4"),
                              os.path.join(engine.tmp, "b.mp4")])
        window.refresh_last_run()
        self.app.processEvents()
        bar = window.workspace.export_bar
        from subflow_qt.strings import tr as _tr
        self.assertEqual(bar.last_run_btn.text(), _tr("last_run_folder"))
        bar.last_run_btn.click()
        self.assertTrue(wait_until(
            self.app, lambda: ("folder", engine.output_dir()) in engine.opened, timeout=10))

    def test_a_new_run_clears_the_previous_last_run_list(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.save_last_run([os.path.join(engine.tmp, "old.mp4")])
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        self.assertTrue(window.start_batch())
        self.assertEqual(engine.last_run(), [])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_the_open_output_setting_opens_the_folder_when_the_run_finishes(self):
        settings = FakeEngine(None, None).load_settings()
        settings["open_output_after"] = True
        settings["open_output_after_user"] = True
        engine, window = self.make(behavior={}, lang="en", settings=settings)
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        window.burn_mp4(window.batch.files[0])
        self.assertTrue(wait_until(
            self.app, lambda: ("folder", engine.output_dir()) in engine.opened, timeout=15))

    def test_nothing_opens_when_the_open_output_setting_is_off(self):
        settings = FakeEngine(None, None).load_settings()
        settings["open_output_after"] = False
        engine, window = self.make(behavior={}, lang="en", settings=settings)
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        window.burn_mp4(window.batch.files[0])
        self.assertTrue(wait_until(
            self.app, lambda: window.workspace.export_bar.last_run_btn.isEnabled(), timeout=15))
        self.assertNotIn(("folder", engine.output_dir()), engine.opened)

    def test_the_last_run_control_is_disabled_while_a_job_runs(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.save_last_run([os.path.join(engine.tmp, "burned.mp4")])
        window.refresh_last_run()
        bar = window.workspace.export_bar
        self.assertTrue(bar.last_run_btn.isEnabled())
        window.busy = True
        window.refresh_last_run()
        self.assertFalse(bar.last_run_btn.isEnabled())
        window.busy = False
        window.refresh_last_run()
        self.assertTrue(bar.last_run_btn.isEnabled())

    def test_a_failed_export_is_shown_to_the_user(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()

        def boom(_path, _kind):
            raise RuntimeError("no room on the output drive")

        engine.export_subs = boom
        window.export(["vtt"])
        self.assertTrue(wait_until(self.app, lambda: "export failed" in
                                   window.workspace.lines.strip_text.text().lower(), timeout=15))
        self.assertIn("no room", window.workspace.lines.strip_text.text())

    def test_a_finished_export_says_which_format(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.export(["ass"])
        self.assertTrue(wait_until(self.app, lambda: "ASS" in
                                   window.workspace.lines.strip_text.text(), timeout=15))

    def test_export_bar_states_the_low_count_and_the_chosen_formats(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=3, low=[0.4, 0.9, 0.95])
        window.lineset.load(path)
        self.app.processEvents()
        bar = window.workspace.export_bar
        self.assertIn("1", bar.count.text())
        self.assertEqual(bar.chosen(), ["mp4", "srt"])
        bar.checks["docx"].setChecked(True)
        self.assertEqual(bar.chosen(), ["mp4", "srt", "docx"])

    def test_export_saves_first_then_calls_the_engine(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        video = make_video(folder, "clip.mp4")
        window.add_paths([video])
        path = make_srt(folder, "clip.srt", lines=2)
        window.batch.files[0].srt = path
        window.show_file(0)
        window.lineset.set_text(0, "changed")
        window.export(["srt", "vtt"])
        self.assertTrue(wait_until(self.app, lambda: bool(getattr(engine, "exported", None)), timeout=10))
        self.assertTrue(engine.saved)                       # اتحفظ قبل التصدير
        self.assertEqual(engine.exported[0][1], "vtt")

    def test_every_format_check_reaches_the_engine(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        window.add_paths([make_video(folder, "clip.mp4")])
        path = make_srt(folder, "clip.srt", lines=2)
        window.batch.files[0].srt = path
        window.show_file(0)
        window.export(["txt", "docx"])
        self.assertTrue(wait_until(self.app, lambda: len(getattr(engine, "exported", [])) >= 2,
                                   timeout=10))
        kinds = [kind for _path, kind in engine.exported]
        # كل صيغة بتتصدّر في runner لوحدها، فالترتيب اللي بيوصل بيه المحرك
        # مش وعد: اللي بيتأكد عليه إن كل صيغة اتطلبت وصلت، مش مين خلص الأول.
        self.assertEqual(sorted(kinds), ["docx", "txt"])


if __name__ == "__main__":
    unittest.main()
