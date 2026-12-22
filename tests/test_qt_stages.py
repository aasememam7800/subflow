# -*- coding: utf-8 -*-
"""اختبارات مراحل الشغل: المطابقة من رسايل المحرك، التخطيط، والمخارج."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import stages  # noqa: E402
from subflow_qt.state import BatchFile, MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE  # noqa: E402
from qt_teardown import destroy  # noqa: E402


class MappingTest(unittest.TestCase):
    """رسايل المحرك الحقيقية → المرحلة الصح."""

    def test_each_real_engine_message_maps_to_its_stage(self):
        cases = {
            ("Extracting the audio", ()): stages.AUDIO,
            ("Removing the background noise", ()): stages.DENOISE,
            ("Separating music from speech (the slowest step)", ()): stages.SEPARATE,
            ("Building the clean-audio video", ()): stages.CLEAN_VIDEO,
            ("Transcribing", ()): stages.TRANSCRIBE,
            ("Loading the transcription model (first time it downloads)", ()): stages.TRANSCRIBE,
            ("Saving the files", ()): stages.TRANSCRIBE,
            ("Translating...", ()): stages.TRANSLATE,
            ("Burning the subtitles into the video (re-encode, takes time)", ()): stages.BURN,
        }
        for message, expected in cases.items():
            self.assertEqual(stages.classify(message), expected, message)

    def test_a_progress_note_still_maps_to_transcription(self):
        self.assertEqual(stages.classify(("Finished %d%% of the audio", (42,))), stages.TRANSCRIBE)
        self.assertEqual(stages.classify("Finished 42% of the audio"), stages.TRANSCRIBE)

    def test_a_translated_message_maps_the_same(self):
        """المحرك بيبعت رسايل مترجمة أصلًا (زي الترجمة والحرق)."""
        i18n.load()
        i18n.set_language("ar")
        rendered = i18n.t_raw("Burning the subtitles into the video (re-encode, takes time)")
        self.assertEqual(stages.classify(rendered, rendered), stages.BURN)

    def test_an_unknown_message_maps_to_nothing(self):
        self.assertEqual(stages.classify("Some other note"), "")
        self.assertEqual(stages.classify(("Settings: used defaults", ())), "")


class PlanTest(unittest.TestCase):
    def test_only_the_stages_this_run_really_runs(self):
        plan = stages.plan({"demucs": False, "denoise": False}, MODE_TRANSCRIBE)
        self.assertEqual(plan, [stages.AUDIO, stages.TRANSCRIBE])

    def test_separation_and_noise_removal_come_in_the_engine_order(self):
        plan = stages.plan({"demucs": True, "denoise": True, "clean_video": True},
                           MODE_TRANSCRIBE)
        self.assertEqual(plan, [stages.AUDIO, stages.SEPARATE, stages.DENOISE,
                                stages.CLEAN_VIDEO, stages.TRANSCRIBE])

    def test_translation_and_burn_join_when_they_are_part_of_the_run(self):
        plan = stages.plan({"auto_burn": True}, MODE_TRANSCRIBE_TRANSLATE)
        self.assertEqual(plan, [stages.AUDIO, stages.TRANSCRIBE, stages.TRANSLATE, stages.BURN])

    def test_audio_input_has_no_clean_video_or_burn(self):
        plan = stages.plan({"clean_video": True, "auto_burn": True}, MODE_TRANSCRIBE,
                           has_video=False)
        self.assertEqual(plan, [stages.AUDIO, stages.TRANSCRIBE])


class PipelineTest(unittest.TestCase):
    def test_stages_start_coming_and_move_on_real_messages(self):
        pipeline = stages.Pipeline([stages.AUDIO, stages.TRANSCRIBE, stages.TRANSLATE])
        self.assertEqual([stage.state for stage in pipeline.stages],
                         [stages.COMING, stages.COMING, stages.COMING])
        pipeline.apply_message(("Extracting the audio", ()))
        self.assertEqual(pipeline.get(stages.AUDIO).state, stages.RUNNING)
        self.assertEqual(pipeline.running_id(), stages.AUDIO)
        pipeline.apply_message(("Transcribing", ()))
        self.assertEqual(pipeline.get(stages.AUDIO).state, stages.DONE)     # اتقفلت لوحدها
        self.assertEqual(pipeline.get(stages.TRANSCRIBE).state, stages.RUNNING)

    def test_elapsed_time_is_measured_not_invented(self):
        pipeline = stages.Pipeline([stages.AUDIO])
        pipeline.start(stages.AUDIO)
        stage = pipeline.get(stages.AUDIO)
        stage.started -= 12.0                      # بنقدّم الساعة بدل ما نستنى
        self.assertGreaterEqual(stage.elapsed(), 12.0)
        pipeline.finish(stages.AUDIO)
        frozen = stage.elapsed()
        self.assertAlmostEqual(stage.elapsed(), frozen, places=3)

    def test_a_message_for_a_stage_outside_the_run_is_ignored(self):
        pipeline = stages.Pipeline([stages.AUDIO, stages.TRANSCRIBE])
        self.assertEqual(pipeline.apply_message(("Separating music from speech (the slowest step)", ())), "")
        self.assertEqual(len(pipeline), 2)

    def test_unfinished_stages_end_as_skipped_and_the_running_one_as_done(self):
        pipeline = stages.Pipeline([stages.AUDIO, stages.TRANSCRIBE, stages.TRANSLATE])
        pipeline.start(stages.AUDIO)
        pipeline.finish_all()
        self.assertEqual(pipeline.get(stages.AUDIO).state, stages.DONE)
        self.assertEqual(pipeline.get(stages.TRANSCRIBE).state, stages.SKIPPED)

    def test_a_failed_stage_keeps_the_reason(self):
        pipeline = stages.Pipeline([stages.AUDIO])
        pipeline.start(stages.AUDIO)
        pipeline.fail(stages.AUDIO, "bad audio")
        self.assertEqual(pipeline.get(stages.AUDIO).state, stages.FAILED)
        self.assertEqual(pipeline.get(stages.AUDIO).result, "bad audio")


class AutoFlowTest(unittest.TestCase):
    """«نسخ + ترجمة»: الترجمة بتحصل فعلًا والمرحلة بتوصل لآخرها."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("ar")

    def test_translation_is_planned_and_marked_done_from_the_real_message(self):
        from test_qt import FakeEngine, make_video, wait_until
        from subflow_qt import theme
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        settings = engine.load_settings()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, settings)
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.add_paths([make_video(None, "a.mp4")])
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        window.batch.preset.dst = "en"
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        entry = window.batch.files[0]
        self.assertEqual(entry.pipeline.ids(), [stages.AUDIO, stages.TRANSCRIBE, stages.TRANSLATE])
        translate_stage = entry.pipeline.get(stages.TRANSLATE)
        self.assertEqual(translate_stage.state, stages.DONE)
        from subflow_qt.strings import tr as _tr
        self.assertEqual(translate_stage.result, _tr("stage_result_ready"))
        self.assertTrue(entry.translated.endswith(".en.srt"))


class OutputsTest(unittest.TestCase):
    def test_only_files_that_exist_are_listed(self):
        import engine
        folder = __import__("tempfile").mkdtemp()
        srt = os.path.join(folder, "clip.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhi\n")
        clean = os.path.join(folder, "clip_clean.mp4")
        with open(clean, "wb") as handle:
            handle.write(b"x")
        outputs = engine.outputs_for(os.path.join(folder, "clip.mp4"), srt=srt, txt="",
                                     extras=[clean, os.path.join(folder, "gone.wav")])
        kinds = [item["kind"] for item in outputs]
        self.assertIn("srt", kinds)
        self.assertIn("clean_video", kinds)
        self.assertNotIn("audio_copy", kinds)       # الملف مش موجود
        for item in outputs:
            self.assertTrue(os.path.isfile(item["path"]))
            self.assertIn(item["kind"], ("audio", "denoised", "vocals", "music", "clean_video",
                                         "audio_copy", "srt", "txt", "burned"))

    def test_the_file_plans_its_own_stages(self):
        entry = BatchFile(os.path.join(ROOT, "video_clean.py"))
        pipeline = entry.plan({"demucs": True}, MODE_TRANSCRIBE)
        self.assertEqual(pipeline.ids(), [stages.AUDIO, stages.SEPARATE, stages.TRANSCRIBE])
        self.assertEqual(entry.stage_message(("Transcribing", ())), stages.TRANSCRIBE)


class StageUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("ar")

    def test_the_queue_row_expands_to_its_stages_and_outputs(self):
        from test_qt import FakeEngine, make_srt, make_video
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        settings = engine.load_settings()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, settings)
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        folder = __import__("tempfile").mkdtemp()
        window.add_paths([make_video(folder, "clip.mp4")])
        entry = window.batch.files[0]
        entry.plan({"denoise": True}, MODE_TRANSCRIBE)
        entry.outputs = [{"kind": "srt", "path": make_srt(folder, "clip.srt", lines=1)}]
        window.workspace.refresh_pipeline(entry)
        self.app.processEvents()
        row = window.workspace.queue.rows[0]
        self.assertTrue(row.expand_btn.isVisible())
        row.toggle_expanded()
        self.app.processEvents()
        self.assertGreater(row.height(), 54)          # الصف فتح
        self.assertIn("التفريغ", row.stage_list.rows.text())
        self.assertIn("clip.srt", row.stage_list.outputs.text())

    def test_the_centre_pane_shows_the_same_stages(self):
        from test_qt import FakeEngine, make_video
        from subflow_qt import theme
        from subflow_qt.window import MainWindow
        engine = FakeEngine()
        settings = engine.load_settings()
        theme.apply(self.app, True, 100)
        window = MainWindow(engine, settings)
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        window.add_paths([make_video(None, "clip.mp4")])
        entry = window.batch.files[0]
        entry.plan({}, MODE_TRANSCRIBE)
        entry.stage_message(("Transcribing", ()))
        window.workspace.refresh_pipeline(entry)
        self.app.processEvents()
        self.assertTrue(window.workspace.pipeline_strip.isVisible())
        self.assertIn("التفريغ", window.workspace.pipeline_strip.line.text())


if __name__ == "__main__":
    unittest.main()
