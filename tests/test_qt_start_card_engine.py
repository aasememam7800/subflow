# -*- coding: utf-8 -*-
"""The engine on the before-you-start card is the engine the run uses.

Aasem picked an offline engine on the card and the run translated with the one
on the Tools page: `PresetCard._collect` saved the pick into the preset,
`state.save_preset` stored it as `preset_engine`, and `window.start_batch`
built the run's settings without ever writing `translate_engine`, so
`engine.auto_after` read the Tools page value instead.

These tests enter through the path the defect lives on - the card's value is
collected, the queue runs copy-and-translate, the worker hands settings to the
engine layer - and assert what the engine layer received. The engine is the
substitute from test_qt, so nothing is transcribed and nothing is translated.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_qt import (HAVE_QT, WorkspaceFixture, destroy, make_video,  # noqa: E402
                     wait_until)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class StartCardEngineTest(WorkspaceFixture, unittest.TestCase):
    def card_for(self, window):
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(destroy, dialog)
        return dialog, dialog.preset_card

    def pick(self, card, code):
        index = card.engine.findData(code)
        self.assertGreaterEqual(index, 0, "the card does not list the %r engine" % code)
        card.engine.setCurrentIndex(index)
        card._collect()
        self.assertEqual(card.engine.currentData(), code)

    def run_copy_and_translate(self, mode, pick="argos", ran=None):
        """بطاقة تختار محرك، وصفحة الأدوات على محرك تاني، وتشغيل حقيقي."""
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(lang="en", settings={"translate_engine": "google"})
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        window.batch.mode = mode
        dialog, card = self.card_for(window)
        self.pick(card, pick)
        # المحرك اللي بيوصل لطبقة المحرك: نفس القاموس اللي worker بيبعته
        # لـauto_after، وده اللي بيوصل منه اسم المحرك لـtranslate_file.
        seen = []
        real_auto = engine.auto_after

        def watch(video_path, srt, settings, on_status, job=None, progress=None):
            seen.append(dict(settings))
            return {"srt": srt, "lines": 0, "translated": srt, "burned": "",
                    "notes": [], "errors": [], "state": "done",
                    "already_in": "", "engine": ran if ran is not None else pick}

        engine.auto_after = watch
        self.addCleanup(setattr, engine, "auto_after", real_auto)
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        return engine, window, seen

    def test_the_cards_engine_reaches_the_engine_layer_in_copy_and_translate(self):
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, _window, seen = self.run_copy_and_translate(MODE_TRANSCRIBE_TRANSLATE)
        self.assertTrue(seen, "the run never reached the engine layer")
        self.assertEqual(seen[0].get("translate_engine"), "argos",
                         "the run carried the Tools page engine, not the card's: %r"
                         % (seen[0].get("translate_engine"),))
        self.assertEqual(engine.calls[0][1].get("translate_engine"), "argos")

    def test_the_cards_engine_reaches_the_engine_layer_in_copy_translate_and_burn(self):
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE_BURN
        engine, _window, seen = self.run_copy_and_translate(MODE_TRANSCRIBE_TRANSLATE_BURN)
        self.assertTrue(seen, "the run never reached the engine layer")
        self.assertEqual(seen[0].get("translate_engine"), "argos")
        self.assertTrue(seen[0].get("auto_burn"))
        self.assertEqual(engine.calls[0][1].get("translate_engine"), "argos")

    def test_the_run_does_not_write_the_cards_engine_into_the_tools_page_setting(self):
        """اختيار البطاقة بيحكم التشغيل ده، مش بيغيّر اختيار صفحة الأدوات."""
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, _window, seen = self.run_copy_and_translate(MODE_TRANSCRIBE_TRANSLATE)
        self.assertEqual(seen[0].get("translate_engine"), "argos")
        self.assertEqual(engine.settings_saved.get("translate_engine"), "google",
                         "the run overwrote the engine the Tools page shows")

    def test_translate_only_runs_the_engine_the_card_resolved(self):
        """«ترجمة فقط» بتمشي بنفس جواب البطاقة، مش بافتراضي القالب.

        البطاقة كانت تسأل عن المحرك اللي التشغيل هيمشي بيه وتسمح بالبدء،
        و«ترجمة فقط» كانت تاخد preset.engine_name: Tools على Google والقالب
        على Argos، فالبطاقة تسأل عن واحد والتشغيل يمشي بالتاني.
        """
        from subflow_qt.state import MODE_TRANSLATE
        engine, window = self.make(lang="en", settings={"translate_engine": "google"})
        folder, (video,) = self.files("clip.mp4")
        with open(os.path.join(folder, "clip.srt"), "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
        window.add_paths([video])
        window.batch.mode = MODE_TRANSLATE
        _dialog, card = self.card_for(window)
        # البطاقة ما اتلمستش: بتعرض المحرك اللي التشغيل هيمشي بيه، وبتسمح بالبدء
        self.assertFalse(window.batch.preset.engine_chosen)
        self.assertEqual(card.engine.currentData(), "google")
        self.assertEqual(card._blocked_reason(), "",
                         "the card blocks a run it would have allowed")
        window.start_batch()      # «ترجمة فقط» بترجع من غير قيمة، زي ما هي
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertTrue(engine.translate_calls, "translate-only never translated")
        self.assertEqual(engine.translate_calls[0][3], "google",
                         "translate-only ran the preset default, not the engine the "
                         "card resolved and the gate checked")

    def test_the_engine_that_ran_is_on_the_finished_file(self):
        """المحرك اللي ترجم فعلًا بيبان في صف الترجمة، مش في السجل بس."""
        from subflow_qt import stages as stage_defs
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, window, seen = self.run_copy_and_translate(MODE_TRANSCRIBE_TRANSLATE)
        self.assertEqual(seen[0].get("translate_engine"), "argos")
        stage = window.batch.files[0].pipeline.get(stage_defs.TRANSLATE)
        self.assertIsNotNone(stage, "the file has no translate stage")
        self.assertIn("Argos", stage.result,
                      "the finished file does not say which engine translated it: %r"
                      % (stage.result,))

    def test_a_card_the_user_never_touched_keeps_the_tools_page_engine(self):
        """البطاقة اللي حد ما لمسهاش ما بتكتبش افتراضيها فوق اختيار المستخدم."""
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(lang="en", settings={"translate_engine": "google"})
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        dialog, card = self.card_for(window)
        self.assertEqual(window.batch.preset.engine_name, "argos")
        self.assertFalse(window.batch.preset.engine_chosen)
        self.assertEqual(card.engine.currentData(), "google",
                         "the card shows an engine the run will not use")
        seen = []
        engine.auto_after = lambda v, s, settings, status, job=None, progress=None: (
            seen.append(dict(settings)) or
            {"srt": s, "lines": 0, "translated": s, "burned": "", "notes": [],
             "errors": [], "state": "done", "already_in": "", "engine": "google"})
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertEqual(seen[0].get("translate_engine"), "google",
                         "an untouched card overrode the saved engine")

    def test_a_card_choice_beats_the_tools_page_engine(self):
        """واختيار حقيقي في البطاقة بيكسب المحفوظ."""
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, window, seen = self.run_copy_and_translate(MODE_TRANSCRIBE_TRANSLATE)
        self.assertTrue(window.batch.preset.engine_chosen)
        self.assertEqual(seen[0].get("translate_engine"), "argos")

    def test_auto_shows_the_engine_the_chain_landed_on(self):
        """«auto» سلسلة: الصف بيقول المحرك اللي السلسلة وقفت عنده، مش auto."""
        from subflow_qt import stages as stage_defs
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        _engine, window, seen = self.run_copy_and_translate(
            MODE_TRANSCRIBE_TRANSLATE, pick="auto", ran="argos")
        self.assertEqual(seen[0].get("translate_engine"), "auto")
        stage = window.batch.files[0].pipeline.get(stage_defs.TRANSLATE)
        self.assertIn("Argos", stage.result)
        self.assertNotIn("Auto", stage.result,
                         "the chain was shown as if it were the engine that ran")

    def test_auto_without_a_reported_engine_does_not_claim_auto_ran(self):
        """السلسلة ما قالتش مين اشتغل: الصف ما بيدّعيش إن auto هو اللي ترجم."""
        from subflow_qt import stages as stage_defs
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        from subflow_qt.strings import tr
        _engine, window, seen = self.run_copy_and_translate(
            MODE_TRANSCRIBE_TRANSLATE, pick="auto", ran="auto")
        self.assertEqual(seen[0].get("translate_engine"), "auto")
        stage = window.batch.files[0].pipeline.get(stage_defs.TRANSLATE)
        self.assertEqual(stage.result, tr("stage_result_ready"))

    def test_a_run_stops_and_says_so_when_the_chosen_engine_cannot_run(self):
        """المحرك مش قادر يشتغل: الملف بيفشل بالسبب، والدفعة بتقف مش بتكمّل."""
        import engine as engine_module
        from subflow_qt import stages as stage_defs
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(lang="en")
        folder = os.path.dirname(make_video(None, "a.mp4"))
        window.add_paths([make_video(folder, "a.mp4"), make_video(folder, "b.mp4")])
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE

        def stop(video_path, srt, settings, on_status, job=None, progress=None):
            # زي المحرك الحقيقي: التشغيل بيوصل خطوة الترجمة الأول، وبعدها
            # بيكتشف إن المحرك مش قادر، فالمفروض المرحلة اللي تفشل هي الترجمة
            on_status("Translating...")
            raise engine_module.EngineNotAvailable(
                "Argos was chosen for this run and cannot run here")

        engine.auto_after = stop
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        first, second = window.batch.files
        self.assertEqual(first.state, "failed")
        self.assertIn("Argos", first.error)
        self.assertEqual(second.state, "waiting",
                         "the queue kept going after the engine refused")
        self.assertEqual(len(engine.calls), 1, "a second file was transcribed")
        # المرحلة تقول إن مفيش محرك اشتغل، والاسم المطلوب مكانه رسالة الصف
        from subflow_qt.strings import tr
        stage = first.pipeline.get(stage_defs.TRANSLATE)
        self.assertIsNotNone(stage)
        self.assertEqual(stage.result, tr("stage_result_no_engine"))
        self.assertNotIn("Argos", stage.result,
                         "the requested engine was shown as if it had run")

    def test_a_file_that_fails_does_not_stop_the_rest_of_the_queue(self):
        """ملف بيفشل مايوقفش الطابور: اللي بعده بيكمل، والفشل يفضل على صاحبه."""
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(lang="en", settings={"translate_engine": "argos"},
                                   behavior={"one.mp4": "fail"})
        folder, (first, second) = self.files("one.mp4", "two.mp4")
        window.add_paths([first, second])
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        ran = [os.path.basename(call[0]) for call in engine.calls]
        self.assertIn("two.mp4", ran,
                      "the file after the failed one never ran: %r" % (ran,))

    def test_an_engine_that_cannot_run_stops_nothing_outside_the_copy_paths(self):
        """الوقوف الجماعي مكانه مسار النسخ والترجمة بس: التفريغ لوحده بيكمّل."""
        from subflow_qt.state import MODE_TRANSCRIBE
        from translate import EngineNotAvailable
        engine, window = self.make(lang="en", settings={"translate_engine": "argos"})
        folder, (first, second) = self.files("one.mp4", "two.mp4")

        def refuse(*args, **kwargs):
            raise EngineNotAvailable("this build has no engine with that name")

        engine.auto_after = refuse
        window.add_paths([first, second])
        window.batch.mode = MODE_TRANSCRIBE
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        ran = [os.path.basename(call[0]) for call in engine.calls]
        self.assertEqual(sorted(ran), ["one.mp4", "two.mp4"],
                         "the transcribe-only batch did not run both files: %r" % (ran,))

    def test_the_card_blocks_the_start_for_an_engine_the_run_would_refuse(self):
        """البطاقة بتمنع البدء لما التشغيل نفسه هيتوقف: نفس السؤال عن نفس المحرك."""
        from subflow_qt.state import MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(lang="en")
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        engine.engine_run_problem = lambda name, settings, src, dst: (
            "models_missing" if str(name) == "argos" else "")
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        dialog, card = self.card_for(window)
        self.pick(card, "argos")
        card._refresh_engine_reason()
        self.assertFalse(dialog._sync_start_state(),
                         "start stayed enabled for an engine the run would stop on")
        self.assertIn("models", dialog.start_btn.toolTip().lower())
        started = []
        dialog.startRequested.connect(lambda: started.append(1))
        dialog._start()
        self.assertEqual(started, [], "the card started a run it said it would refuse")
        # نسخ فقط: مفيش ترجمة في التشغيل ده، فمحرك الترجمة مش شرط للبدء
        window.batch.mode = MODE_TRANSCRIBE
        self.assertTrue(dialog._sync_start_state(),
                        "a copy-only run was blocked for a translation engine")
        # ومحرك قادر: البدء مفتوح تاني في وضع الترجمة
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        self.pick(card, "auto")
        self.assertTrue(dialog._sync_start_state())

    def test_the_card_asks_about_the_engine_the_run_uses_not_the_one_the_picker_shows(self):
        """The card's two questions are about the run's engine, not the picker's value.

        The picker cannot show every engine: a preset that chose one this build's
        list does not carry leaves `_fill_engines` on its first entry while
        `run_engine()` keeps the chosen name. While the card is open those two
        disagree, and a card that asks the picker asks about one engine while the
        run uses another. That is the defect this branch closes, so the test makes
        the two disagree on purpose and then asks which one the card asked about.
        """
        from subflow_qt.preflight import _fill_engines
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(lang="en", settings={"translate_engine": "google"})
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        dialog, card = self.card_for(window)

        # قالب اختار محرك مش في قايمة النسخة دي: القايمة بتنزل على أول عنصر،
        # والتشغيل بيفضل المحرك المختار
        window.batch.preset.engine_name = "hy-mt3"
        window.batch.preset.engine_chosen = True
        _fill_engines(card.engine, window.batch, window.batch.run_engine())
        self.assertEqual(window.batch.run_engine(), "hy-mt3")
        self.assertNotEqual(card.engine.currentData(), "hy-mt3",
                            "the picker can show this engine, so the test proves nothing")

        asked = []

        def record(name, settings=None, src="", dst=""):
            asked.append(str(name))
            return "engine_missing" if str(name) == "hy-mt3" else ""

        for attr in ("engine_run_problem", "engine_blocker", "engine_note"):
            self.addCleanup(setattr, engine, attr, getattr(engine, attr, None))
            setattr(engine, attr, record)

        blocked = card._blocked_reason()
        card._reason_text("note")
        card._reason_text("blocker")
        self.assertTrue(blocked, "the card allows a start on an engine that cannot run")
        self.assertEqual(asked, ["hy-mt3", "hy-mt3", "hy-mt3"],
                         "the card asked about %r, and the run uses %r"
                         % (asked, window.batch.run_engine()))

        # والتشغيل نفسه بيمشي بنفس اللي البطاقة سألت عنه
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertTrue(engine.calls, "the run never reached the engine layer")
        self.assertEqual(engine.calls[0][1].get("translate_engine"),
                         window.batch.run_engine())


if __name__ == "__main__":
    unittest.main()
