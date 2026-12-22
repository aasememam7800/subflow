# -*- coding: utf-8 -*-
"""Workspace sync and translation."""
import os
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_the_sync_button_is_disabled_with_the_reason_when_the_tool_is_missing(self):
        engine, window = self.make(behavior={"sync": False})
        widget = window.workspace.lines.menu_actions["sync"][0]
        self.assertFalse(widget.isEnabled())
        self.assertIn("ffsubsync", widget.toolTip())

    def test_the_sync_button_is_enabled_when_the_tool_is_there(self):
        engine, window = self.make(behavior={"sync": True})
        widget = window.workspace.lines.menu_actions["sync"][0]
        self.assertTrue(widget.isEnabled())
        self.assertNotIn("ffsubsync", widget.toolTip())

    def test_sync_runs_and_opens_the_synced_file(self):
        engine, window = self.make(behavior={"sync": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.sync_with_video())
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "synced", None), timeout=15))
        self.assertTrue(wait_until(self.app, lambda: window.lineset.path.endswith("synced.srt"),
                                   timeout=15))
        self.assertEqual(window.lineset.path, os.path.join(engine.tmp, "synced.srt"))
        # الحرق والتصدير بياخدوا مسار الـ entry، فلازم يتحوّل هو كمان
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].srt ==
                                   os.path.join(engine.tmp, "synced.srt"), timeout=15))

    def test_sync_saves_the_open_edits_before_it_runs(self):
        engine, window = self.make(behavior={"sync": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.set_text(0, "edited before the sync")
        seen = []
        original = engine.sync_with_video

        def spy(srt, video, on_status=None, cancel=None):
            with open(srt, encoding="utf-8") as handle:
                seen.append(handle.read())
            return original(srt, video, on_status=on_status, cancel=cancel)

        engine.sync_with_video = spy
        self.assertTrue(window.sync_with_video())
        self.assertTrue(wait_until(self.app, lambda: seen, timeout=15))
        self.assertIn("edited before the sync", seen[0])

    def test_the_sync_control_is_disabled_while_a_job_runs(self):
        engine, window = self.make(behavior={"sync": True})
        widget = window.workspace.lines.menu_actions["sync"][0]
        self.assertTrue(widget.isEnabled())
        window.busy = True
        window.set_sync_state()
        self.assertFalse(widget.isEnabled())
        self.assertTrue(widget.toolTip())
        window.busy = False
        window.set_sync_state()
        self.assertTrue(widget.isEnabled())

    def test_the_locks_follow_the_subtitles_to_the_synced_file(self):
        engine, window = self.make(behavior={"sync": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.toggle_protection([0])
        self.assertTrue(window.lineset.is_protected(0))
        self.assertTrue(window.sync_with_video())
        target = os.path.join(engine.tmp, "synced.srt")
        self.assertTrue(wait_until(self.app, lambda: window.lineset.path == target, timeout=15))
        self.assertTrue(wait_until(self.app, lambda: window.lineset.is_protected(0), timeout=15))
        self.assertTrue(os.path.exists(target + ".edits.json"))

    def test_a_failed_sync_is_reported_and_leaves_the_file_alone(self):
        engine, window = self.make(behavior={"sync": "fail"}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.sync_with_video())
        self.assertTrue(wait_until(self.app, lambda: "Sync failed" in
                                   window.workspace.lines.strip_text.text(), timeout=15))
        self.assertEqual(window.lineset.path, path)

    def test_a_blocked_translation_offers_a_download_that_works(self):
        engine, window = self.make(behavior={"missing_models": ["ar-en"]}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        window.batch.preset.src, window.batch.preset.dst = "ar", "en"
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        card.refresh_download()
        self.assertFalse(card.download_btn.isHidden())
        self.assertIn("90", card.download_btn.text())
        dialog.downloadRequested.connect(
            lambda pairs: window.download_translation_models(pairs, dialog))
        card.download_btn.click()
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "installed", []),
                                   timeout=15))
        self.assertEqual(engine.installed, ["ar-en"])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))
        dialog.close()

    def test_no_download_button_when_the_model_is_there(self):
        engine, window = self.make(behavior={"missing_models": []}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        window.batch.preset.src, window.batch.preset.dst = "ar", "en"
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        dialog.preset_card.refresh_download()
        self.assertTrue(dialog.preset_card.download_btn.isHidden())
        dialog.close()

    def test_a_translation_result_keeps_its_shape_and_the_merge_report(self):
        """الدمج بياخد المسار لوحده، والنتيجة بترجع بنفس شكلها.

        translate_file بيرجّع (المسار، عدد السطور)، وفروع تانية بترجّع تلاتة.
        تمرير النتيجة كلها للدمج كان بيخلي الدمج يفشل في صمت ويرجّع النتيجة
        زي ما هي، فالسطور المعدّلة كانت بتضيع من غير ما حد يعرف.
        """
        engine, window = self.make(behavior={}, lang="en")
        seen = {}

        def merge(what, source, target):
            seen["args"] = (what, source, target)
            engine.merge_report = {"kept": 2, "refreshed": 1, "stale": 1, "aligned": True}
            return "merged.srt"

        engine.merge_kept_edits = merge
        # تلاتة: الشكل اللي الفروع التانية بترجّعه
        three = window._merged_translation(("machine.srt", 7, "argos"), "source.srt", "ar")
        self.assertEqual(seen["args"], ("machine.srt", "source.srt", "ar"))
        self.assertEqual(three, ("merged.srt", 7, "argos"))
        # اتنين: شكل المحرك النهارده
        two = window._merged_translation(("machine.srt", 5), "source.srt", "ar")
        self.assertEqual(two, ("merged.srt", 5))
        # مسار لوحده
        self.assertEqual(window._merged_translation("machine.srt", "source.srt", "ar"),
                         "merged.srt")
        # والدمج اللي بيرمي: النتيجة الأصلية بتفضل زي ما هي
        def boom(*_args):
            raise RuntimeError("merge failed")

        engine.merge_kept_edits = boom
        self.assertEqual(window._merged_translation(("machine.srt", 3, "argos"), "s.srt", "ar"),
                         ("machine.srt", 3, "argos"))
        # وتقرير الدمج بيوصل للمستخدم: كام اتساب وكام أصله اتغيّر
        window._say_merge_report()
        status = window.workspace.lines.strip_text.text()
        self.assertIn("2", status)
        self.assertIn("1", status)

    def test_a_merge_that_failed_or_was_refused_says_so_on_screen(self):
        """الدمج الفاشل والمرفوض بيتقالوا للمستخدم، ومش بيستبدلوا النتيجة."""
        engine, window = self.make(behavior={}, lang="en")
        strip = window.workspace.lines.strip_text

        engine.merge_report = {"refused": True, "reason": "line counts differ"}
        window._say_merge_report()
        refused = strip.text()
        self.assertIn("line counts differ", refused)
        self.assertIn("unchanged", refused)

        engine.merge_report = {"failed": True, "reason": "boom in the merge"}
        window._say_merge_report()
        failed = strip.text()
        self.assertIn("boom in the merge", failed)
        self.assertIn("did not run", failed)

        # تقرير فيه نزع ترجمة أو سطور مش متأكدين منها ما بقاش صامت
        engine.merge_report = {"translated": 2, "unverified": 1}
        window._say_merge_report()
        counts = strip.text()
        self.assertIn("2", counts)
        self.assertIn("1", counts)

        # الحماية اللي ما اتسجلتش على القرص
        engine.merge_report = {"kept": 1, "sidecar": False}
        window._say_merge_report()
        self.assertIn("not recorded on disk", strip.text())

    def test_a_lost_protected_name_or_a_skipped_gate_is_said_out_loud(self):
        """اسم محمي ضاع، أو فحص النسخ والحذف ما اشتغلش: كان في السجل بس."""
        engine, window = self.make(behavior={}, lang="en")
        strip = window.workspace.lines.strip_text
        engine.translate_report = {"glossary_lost": 3}
        window._say_translate_report()
        self.assertIn("3", strip.text())
        self.assertIn("protected name", strip.text())
        engine.translate_report = {"qa_failed": "no rows"}
        window._say_translate_report()
        self.assertIn("did not run", strip.text())
        self.assertIn("no rows", strip.text())

    def test_a_batch_translation_sends_the_glossary_and_the_corrections(self):
        """الشغل بالجملة بيبعت نفس اللي الترجمة التفاعلية بتبعته."""
        engine, window = self.make(behavior={}, lang="en")
        engine.parse_glossary = lambda text: {"Ahmed": "أحمد"} if text else {}
        engine.parse_corrections = lambda text: [("a", "b")] if text else []
        window.settings["glossary_text"] = "Ahmed=أحمد"
        window.settings["corrections_text"] = "a=b"
        window.settings["reading_pass"] = True
        options = window._translate_options()
        self.assertEqual(options["glossary"], {"Ahmed": "أحمد"})
        self.assertEqual(options["corrections"], [("a", "b")])
        self.assertTrue(options["quality"])
        # الإعدادات الفاضية ما بتبعتش قاموس وهمي
        window.settings["glossary_text"] = ""
        window.settings["corrections_text"] = ""
        window.settings["reading_pass"] = False
        empty = window._translate_options()
        self.assertEqual(empty["glossary"], {})
        self.assertEqual(empty["corrections"], [])
        self.assertFalse(empty["quality"])

    def test_a_sync_can_be_stopped_and_says_the_file_is_unchanged(self):
        from subflow_qt.strings import tr as _tr

        class FakeRunner(object):
            def __init__(self):
                self.cancelled = 0

            def is_running(self):
                return True

            def cancel(self):
                self.cancelled += 1

        engine, window = self.make(behavior={"sync": True}, lang="en")
        runner = FakeRunner()
        window._sync_runner = runner
        window._syncing = True
        window._show_stop(True)
        self.assertFalse(window.workspace.export_bar.stop_btn.isHidden())
        window.cancel()
        self.assertEqual(runner.cancelled, 1)
        self.assertEqual(window.workspace.lines.strip_text.text(), _tr("sync_cancelled"))

    def test_the_merge_report_says_what_was_kept_after_a_translation(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.merge_report = {"kept": 2, "refreshed": 5, "stale": 1, "aligned": True}
        window._say_merge_report()
        text = window.workspace.lines.strip_text.text()
        self.assertIn("Kept 2", text)
        self.assertIn("refreshed 5", text)
        self.assertIn("out of date", text)
        engine.merge_report = {}
        window._say_merge_report()
        self.assertIn("Kept 2", window.workspace.lines.strip_text.text())  # مفيش تقرير = مفيش رسالة جديدة

    def test_the_mode_decides_the_auto_settings_the_run_saves(self):
        """وضع التشغيل هو اللي بيقول للمحرك يكمل ترجمة ولا لأ."""
        from subflow_qt.state import MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.batch.mode = MODE_TRANSCRIBE
        self.assertTrue(window.start_batch())
        self.assertFalse(engine.settings_saved["auto_flow"])
        self.assertEqual(engine.settings_saved["auto_translate_to"], "off")
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        window.batch.preset.dst = "en"
        # نفس الملف بيعمل تاني بأمر صريح: «إعادة» على الصف
        window.redo_file(0)
        self.assertTrue(window.start_batch())
        self.assertTrue(engine.settings_saved["auto_flow"])
        self.assertEqual(engine.settings_saved["auto_translate_to"], "en")
        self.assertFalse(engine.settings_saved["auto_burn"])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        # الوضع اللي بيحرق في نفس التشغيل
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE_BURN
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE_BURN
        window.redo_file(0)
        self.assertTrue(window.start_batch())
        self.assertTrue(engine.settings_saved["auto_flow"])
        self.assertTrue(engine.settings_saved["auto_burn"])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))

    def test_a_translate_failure_names_the_engine_that_failed(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window._translate_failed(entry, "the network went away")
        self.assertEqual(entry.state, "failed")
        self.assertIn("Argos", entry.error)
        self.assertIn("the network went away", entry.error)


    def test_the_translate_row_says_why_when_the_file_is_already_in_the_target(self):
        """المحرك بيقول «أصلًا بالإنجليزي»، فالصف يقول السبب بدل شرطة ساكتة."""
        engine, window = self.make(behavior={}, lang="en")
        video = make_video(None, "english.mp4")
        window.add_paths([video])
        self.app.processEvents()
        entry = window.batch.files[0]
        srt_path = make_srt(os.path.dirname(video), "english.srt", lines=3)
        entry.plan(window.settings, "transcribe_translate", True)
        info = {"auto": {"srt": srt_path, "lines": 3, "translated": "", "burned": "",
                         "notes": ["already"], "errors": [], "state": "done",
                         "already_in": "en"},
                "state": "done"}
        window._on_file_done(video, srt_path, "", 3, info)
        self.app.processEvents()
        translate = entry.pipeline.get("translate")
        self.assertEqual(translate.state, "skipped")
        self.assertEqual(translate.result, "already English")
        self.assertEqual(entry.state, "done")


if __name__ == "__main__":
    unittest.main()
