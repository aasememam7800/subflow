# -*- coding: utf-8 -*-
"""Workspace video burn and delivery checks."""
import os
import tempfile
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_the_delivery_check_measures_with_the_files_family(self):
        # العائلة بتغيّر رقمًا واحدًا في الفحص: أقصر مدة مسموحة للكارت.
        # العربي 0.9 واللاتيني 0.8. الاختبار بيقيس الرقم ده بالتحديد لأن
        # cps وعدد الحروف متطابقين بين العائلتين - اختبار عليهم كان هيعدّي
        # على النسخة المكسورة كمان.
        import delivery_qa
        engine, window = self.make()
        seen = []

        def fake_check(burned, subtitle="", profile=None, layout=None, **rest):
            seen.append(profile or {})
            return {"verdict": "ok", "summary": {}}

        real_check, real_ready = delivery_qa.check_delivery, delivery_qa.ready
        delivery_qa.check_delivery = fake_check
        delivery_qa.ready = lambda report: True
        self.addCleanup(lambda: (setattr(delivery_qa, "check_delivery", real_check),
                                 setattr(delivery_qa, "ready", real_ready)))
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        entry = window.batch.files[0]
        # النافذة بتوصل للعائلة بـgetattr، فالمحرك المزيّف مش ملزم يوفّرها.
        # الاختبار بيحطها بنفسه وبيشيلها بعدين، بدل ما يفترض إنها موجودة.
        self.addCleanup(lambda: engine.__dict__.pop("current_family", None))
        for family, expected in (("latin", 0.8), ("arabic", 0.9)):
            engine.current_family = lambda settings, srt="", _f=family: _f
            seen.clear()
            window._delivery_check(entry, video)
            self.assertTrue(seen, "the delivery check was never called")
            self.assertEqual(seen[0].get("min_duration"), expected,
                             "%s file measured with %r" % (family, seen[0].get("min_duration")))

    def test_a_failed_burn_reports_and_clears_the_running_state(self):
        engine, window = self.make(behavior={"burn": "fail"}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        self.assertTrue(wait_until(self.app, lambda: entry.pipeline.get("burn") is not None and
                                   entry.pipeline.get("burn").state == "failed", timeout=15))
        self.assertIn("burn boom", entry.pipeline.get("burn").result)
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_a_burn_can_be_cancelled_while_it_runs(self):
        engine, window = self.make(behavior={"burn": "slow"}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: entry.pipeline.get("burn") is not None and
                                   entry.pipeline.get("burn").state == "failed", timeout=15))
        self.assertIn("cancel", entry.pipeline.get("burn").result.lower())
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_a_second_job_cannot_start_while_a_burn_runs(self):
        engine, window = self.make(behavior={"burn": "slow"}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        # الحرق نفسه بيبدأ في خيط، فبنستنى النداء الأول يوصل للمحرك
        self.assertTrue(wait_until(self.app, lambda: len(engine.burned) == 1, timeout=10))
        window.burn_mp4(entry)
        self.assertEqual(len(engine.burned), 1)
        self.assertFalse(window.start_batch())
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_the_burn_panel_offers_a_recheck_and_subtitle_edit(self):
        engine, window = self.make(behavior={}, lang="en")
        window.workspace._toggle_burn_panel(True)
        self.app.processEvents()
        panel = window.workspace.burn_panel
        self.assertTrue(panel.isVisibleTo(window.workspace))
        self.assertEqual(panel.recheck_btn.text(), "Recheck the last burn")
        self.assertEqual(panel.subtitle_edit_btn.text(), "Open in Subtitle Edit")

    def test_recheck_without_a_burn_says_there_is_nothing_to_recheck(self):
        engine, window = self.make(behavior={}, lang="en")
        self.assertFalse(window.recheck_last_burn())
        self.assertIn("no burned file", window.workspace.lines.strip_text.text().lower())

    def test_recheck_runs_the_delivery_check_on_the_last_burn(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        entry.burned = os.path.join(engine.tmp, "burned.mp4")
        calls = []
        window._delivery_check = lambda e, b: calls.append((e, b)) or {"verdict": "ready"}
        self.assertTrue(window.recheck_last_burn())
        self.assertEqual(calls[0][1], entry.burned)

    def test_open_in_subtitle_edit_uses_the_entry_subtitles(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.open_in_subtitle_edit())
        self.assertIn(("subtitle_edit", path), engine.opened)

    def test_closing_during_a_burn_asks_first_and_cancels_it(self):
        """الإغلاق اللي بيطلبه المستخدم هو اللي بيسأل، مش أي إغلاق برمجي.

        القائمة وCtrl+Q بينادوا `_request_quit(True)`، وده اللي بيعلّم إن فيه
        واحد واقف قدام الشاشة. الإغلاق البرمجي المجرّد (`_request_quit()` من
        غير وسيط) ما بيسألش لأن مفيش حد يجاوب `QMessageBox` في تشغيل آلي -
        شظية #173 قعدت 53 دقيقة جوه `_ask_quit`.
        """
        engine, window = self.make(behavior={"burn": "slow"}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        asked = []
        window.ask_quit = lambda: asked.append(1) or True
        window._request_quit(True)   # زي ما القائمة وCtrl+Q بينادوها
        self.app.processEvents()
        self.assertEqual(asked, [1], "closing while a burn ran did not ask")
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_a_burn_without_subtitles_does_nothing_and_says_nothing_alarming(self):
        engine, window = self.make(behavior={}, lang="en")
        window.add_paths([make_video(None, "nosubs.mp4")])
        window.show_file(0)
        self.app.processEvents()
        self.assertFalse(window.lineset.path)
        self.assertFalse(window.burn_mp4(window.batch.files[0]))
        self.assertEqual(engine.burned, [])
        self.assertIn("no subtitles to burn", window.workspace.lines.strip_text.text().lower())

    def test_translate_only_output_is_what_the_burn_uses(self):
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        entry.srt = path
        window.burn_mp4(entry)
        self.assertTrue(wait_until(self.app, lambda: engine.burned, timeout=15))
        _video, burned_srt, _style, _top = engine.burned[0]
        self.assertEqual(burned_srt, path,
                         "the burn used a different subtitle than the one the editor holds")

    def test_the_delivery_verdict_names_the_cues_that_failed(self):
        engine, window = self.make(behavior={}, lang="en")
        report = {"verdict": "fail", "summary": {"failed": 1, "unverified": 0},
                  "checks": [{"id": "speed", "severity": "hard", "status": "fail",
                              "count": 2, "cues": [12, 34], "value": 21.4, "limit": 17}]}
        line = window.verdict_line(report)
        self.assertIn("Delivery check: failed", line)
        self.assertIn("Reading speed", line)
        # الأرقام بقت في سطر لوحدها تحت الحكم (delivery_cues)، لأن نص لاتيني
        # جوه سطر عربي بيتقلب ترتيبه؛ والأسوأ والحد في التلميح
        self.assertNotIn("12, 34", line)
        self.assertIn("12, 34", window._last_verdict_cues)
        self.assertIn("21.4", window._last_verdict_detail)
        self.assertIn("17", window._last_verdict_detail)

    def test_a_short_gap_the_tool_made_is_not_put_on_the_user(self):
        """فاصل 0.04 ثانية سابه الترتيب نفسه: بيُقال كسبب، مش كطلب تصليح."""
        import delivery_qa
        rows = [[0.0, 1.0, "a"], [1.04, 2.0, "b"]]
        profile = delivery_qa.profile_for()
        check = delivery_qa.check_gap(rows, profile)
        self.assertEqual(check.get("note"), "tidied")
        engine, window = self.make(behavior={}, lang="en")
        note = window._tidied_gap_note({"checks": [check]})
        self.assertIn("on purpose", note)
        self.assertNotIn("over the limit", note.lower())
        self.assertIn("2", note)

    def test_a_gap_bigger_than_the_tool_makes_is_not_excused(self):
        import delivery_qa
        rows = [[0.0, 1.0, "a"], [1.07, 2.0, "b"]]
        profile = delivery_qa.profile_for()
        check = delivery_qa.check_gap(rows, profile)
        self.assertEqual(check.get("note"), "")
        engine, window = self.make(behavior={}, lang="en")
        self.assertEqual(window._tidied_gap_note({"checks": [check]}), "")

    def test_the_delivery_verdict_falls_back_to_the_check_note_without_cues(self):
        engine, window = self.make(behavior={}, lang="en")
        report = {"verdict": "fail", "summary": {"failed": 1},
                  "checks": [{"id": "burned", "severity": "hard", "status": "fail",
                              "count": 1, "cues": [],
                              "note": "the file has no video track"}]}
        line = window.verdict_line(report)
        self.assertIn("no video track", line)

    def test_a_failed_delivery_puts_that_line_on_the_card(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        import delivery_qa
        real = delivery_qa.check_delivery
        delivery_qa.check_delivery = lambda *a, **k: {
            "verdict": "fail", "summary": {"failed": 1, "unverified": 0},
            "checks": [{"id": "overlap", "severity": "hard", "status": "fail",
                        "count": 1, "cues": [7], "value": 0.3, "limit": 0.0}]}
        self.addCleanup(lambda: setattr(delivery_qa, "check_delivery", real))
        entry.burned = os.path.join(engine.tmp, "burned.mp4")
        report = window._delivery_check(entry, entry.burned)
        self.assertIsNotNone(report)
        # الحكم في سطر الكارت، ورقم السطر في السطر اللي تحته
        self.assertIn("Overlapping cues", entry.error)
        self.assertNotIn("7", entry.error)
        self.assertIn("7", entry.delivery_cues)

    def test_the_automatic_burn_records_what_a_manual_burn_records(self):
        """الحرق التلقائي كان بيسيب الصف «تم» من غير entry.burned ولا فحص ولا ذاكرة."""
        import delivery_qa
        engine, window = self.make(behavior={}, lang="en")
        video = make_video(None, "auto.mp4")
        window.add_paths([video])
        self.app.processEvents()
        entry = window.batch.files[0]
        srt_path = make_srt(os.path.dirname(video), "auto.srt", lines=3)
        burned = os.path.join(engine.tmp, "auto_burned.mp4")
        with open(burned, "wb") as handle:
            handle.write(b"x")
        real = delivery_qa.check_delivery
        calls = []

        def failing(*args, **kwargs):
            calls.append(1)
            return {"verdict": "fail", "summary": {"failed": 1, "unverified": 0},
                    "checks": [{"id": "speed", "severity": "hard", "status": "fail",
                                "count": 1, "cues": [2], "value": 30.0, "limit": 17}]}

        delivery_qa.check_delivery = failing
        self.addCleanup(lambda: setattr(delivery_qa, "check_delivery", real))
        window._on_file_done(video, srt_path, "", 3, {"auto": {"burned": burned}})
        self.assertEqual(entry.burned, burned)
        self.assertTrue(calls, "the automatic burn did not run the delivery check")
        self.assertIn(burned, engine.last_run())
        self.assertEqual(entry.state, "review")

    def test_burn_passes_the_style_to_the_engine(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        video = make_video(folder, "clip.mp4")
        window.add_paths([video])
        path = make_srt(folder, "clip.srt", lines=2)
        window.batch.files[0].srt = path
        window.show_file(0)
        window.workspace.burn_panel.size.setCurrentIndex(
            window.workspace.burn_panel.size.findData(36))
        window.export(["mp4"])
        self.assertTrue(wait_until(self.app, lambda: bool(engine.burned), timeout=10))
        self.assertIn("FontSize=36", engine.burned[0][2])


if __name__ == "__main__":
    unittest.main()
