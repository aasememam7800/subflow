# -*- coding: utf-8 -*-
"""المرحلة 2: الترجمة والحرق والتنقل بينهم والقفل العام (محرك مزيّف، من غير شاشة)."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_qt import FakeEngine, HAVE_QT, wait_until  # noqa: E402

if HAVE_QT:
    from PySide6 import QtCore, QtWidgets


def make_srt(folder=None, name="movie.srt"):
    folder = folder or tempfile.mkdtemp()
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("1\n00:00:00,000 --> 00:00:02,000\nHello there\n")
    return path


def make_video(folder=None, name="movie.mp4"):
    folder = folder or tempfile.mkdtemp()
    path = os.path.join(folder, name)
    with open(path, "wb") as handle:
        handle.write(b"v")
    return path


def idle(page):
    return lambda: not page.is_busy() and not page.runner.is_running()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class Phase2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, behavior=None, lang="ar", missing=None):
        from subflow_qt.window import MainWindow
        self.i18n.set_language(lang)
        engine = FakeEngine(behavior)
        engine.missing_models = list(missing or [])
        settings = engine.load_settings()
        settings["ui_language"] = lang
        self.theme.apply(self.app, False)
        window = MainWindow(engine, settings)
        window.apply_direction()
        window.show()
        self.app.processEvents()
        self.addCleanup(self._dispose, window)
        return window, engine

    def _dispose(self, window):
        window.close()
        window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.app.processEvents()

    # ---------- بنية ----------
    def test_every_page_has_an_icon(self):
        window, _ = self.make()
        self.assertEqual(len(window.nav), window.stack.count())
        self.assertGreaterEqual(window.stack.count(), 6)
        for button, _key in window.nav:
            self.assertFalse(button.icon().isNull())

    # ---------- ترجمة ----------
    def test_translate_happy_path_then_hand_off_to_burn(self):
        window, engine = self.make()
        page = window.translate
        srt = make_srt()
        window.session["video"] = make_video()
        self.assertTrue(page.set_srt(srt))
        page.from_box.setCurrentIndex(1)       # English
        page.to_box.setCurrentIndex(0)         # Arabic
        self.assertTrue(page.start_btn.isEnabled())
        got = []
        page.translated.connect(got.append)
        page.start()
        self.assertTrue(page.is_busy())
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertEqual(engine.translate_calls[0][1:], ("en", "ar", "argos"))
        self.assertFalse(page.result_card.isHidden())
        self.assertIn("12", page.result_text.text())
        self.assertEqual(got, [page.last_output])
        self.assertEqual(window.session["translated"], page.last_output)
        self.assertFalse(page.go_burn_btn.isHidden())
        # الزرار بينقلك للحرق ومعبّي الفيديو والترجمة
        os.makedirs(os.path.dirname(page.last_output), exist_ok=True)
        with open(page.last_output, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:01,000\nمرحبا\n")
        page.go_burn_btn.click()
        self.assertIs(window.stack.currentWidget(), window.burn)
        self.assertEqual(window.burn.srt_picker.path(), os.path.abspath(page.last_output))
        self.assertEqual(window.burn.video_picker.path(), os.path.abspath(window.session["video"]))

    def test_same_language_and_missing_srt_are_blocked(self):
        window, engine = self.make()
        page = window.translate
        page.start()
        self.assertFalse(page.is_busy())
        page.set_srt(make_srt())
        page.to_box.setCurrentIndex(page.from_box.currentIndex())
        page.start()
        self.assertFalse(page.is_busy())
        self.assertFalse(getattr(engine, "translate_calls", []))

    def test_missing_model_blocks_until_download_finishes(self):
        window, engine = self.make(missing=["en-ar"])
        page = window.translate
        page.set_srt(make_srt())
        page.from_box.setCurrentIndex(1)
        page.to_box.setCurrentIndex(0)
        self.assertFalse(page.download_btn.isHidden())
        page.start()
        self.assertFalse(page.is_busy())                       # لازم يتنزّل الأول
        page.download_model()
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertTrue(page.download_btn.isHidden())
        page.start()
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertTrue(engine.translate_calls)

    def test_engine_failure_is_reported_with_engine_name_and_ui_recovers(self):
        window, engine = self.make({"bad.srt": "fail"})
        page = window.translate
        page.set_srt(make_srt(name="bad.srt"))
        page.engine_box.setCurrentIndex(
            [page.engine_box.itemData(i) for i in range(page.engine_box.count())].index("google"))
        page.start()
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertIn("google", page.result_text.text())
        self.assertTrue(page.go_burn_btn.isHidden())
        self.assertTrue(page.start_btn.isEnabled())

    def test_translate_cancel(self):
        window, engine = self.make({"slow.srt": "slow"})
        page = window.translate
        page.set_srt(make_srt(name="slow.srt"))
        page.start()
        self.assertTrue(wait_until(self.app, lambda: bool(getattr(engine, "translate_calls", []))))
        page.cancel()
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertTrue(page.go_burn_btn.isHidden())
        self.assertTrue(page.start_btn.isEnabled())

    def test_a_key_changes_the_reason_not_the_list(self):
        # القرار: المحرك بمفتاح موجود في القايمة قبل المفتاح وبعده. المفتاح
        # بيغيّر النص اللي جنبه، مش وجوده.
        from subflow_qt.strings import tr
        window, engine = self.make({"online": True})
        page = window.translate
        names = lambda: [page.engine_box.itemData(i) for i in range(page.engine_box.count())]
        self.assertIn("deepl", names())
        page.engine_box.setCurrentIndex(names().index("deepl"))
        self.assertEqual(page.note.text(), tr("engine_key_missing"))
        window.prefs.deepl_edit.setText("secret-key")
        window.prefs.deepl_edit.editingFinished.emit()
        self.assertIn("deepl", names())
        self.assertEqual(engine.keys[0], "secret-key")
        self.assertEqual(engine.saved[-1]["deepl_key"], "secret-key")
        page.engine_box.setCurrentIndex(names().index("deepl"))
        self.assertEqual(page.note.text(), tr("engine_keyed_note"))
    def test_a_refused_save_is_visible_on_the_settings_page(self):
        window, engine = self.make()
        page = window.prefs
        refused = []
        engine.save_settings = lambda settings: (refused.append(dict(settings)), False)[1]
        page._persist_settings()
        self.assertTrue(refused, "the page did not try to save")
        self.assertFalse(page.save_status.isHidden(), "the refusal was swallowed")
        # الرسالة بلغة الواجهة: في العربية بنتحقق إنها موجودة، مش نصها
        self.assertTrue(page.save_status.text().strip())
        # والحفظ الناجح بيخفي الرسالة تاني
        engine.save_settings = lambda settings: True
        page._persist_settings()
        self.assertTrue(page.save_status.isHidden())

    def test_a_refused_save_on_a_language_change_is_shown(self):
        window, engine = self.make()
        engine.save_settings = lambda settings: False
        shown = []
        from unittest import mock
        with mock.patch.object(QtWidgets.QMessageBox, "warning",
                               side_effect=lambda *args: shown.append(args)):
            window.set_language("en")
        self.assertTrue(shown, "the language change was refused in silence")

    def test_language_switch_keeps_translate_choices(self):
        window, _ = self.make()
        page = window.translate
        page.from_box.setCurrentIndex(1)
        page.to_box.setCurrentIndex(2)
        page.engine_box.setCurrentIndex(1)
        before = (page.from_box.currentData(), page.to_box.currentData(), page.engine_box.currentData())
        window.set_language("en")
        window.set_language("ar")
        after = (page.from_box.currentData(), page.to_box.currentData(), page.engine_box.currentData())
        self.assertEqual(before, after)

    # ---------- القاعدة: مفيش أونلاين صامت ----------
    def test_auto_note_does_not_promise_an_online_fallback(self):
        window, _engine = self.make(lang="en")
        page = window.translate
        page.engine_box.setCurrentIndex(
            [page.engine_box.itemData(i) for i in range(page.engine_box.count())].index("auto"))
        note = page.note.text().lower()
        self.assertIn("local", note)
        self.assertIn("never continues online", note)

    def test_online_engine_says_it_is_off_until_the_user_turns_it_on(self):
        window, _engine = self.make(lang="en")
        page = window.translate
        names = [page.engine_box.itemData(i) for i in range(page.engine_box.count())]
        page.engine_box.setCurrentIndex(names.index("google"))
        self.assertIn("turned off", page.note.text().lower())

    def test_turning_online_on_explains_what_leaves_the_machine(self):
        window, _engine = self.make({"online": True}, lang="en")
        page = window.translate
        names = [page.engine_box.itemData(i) for i in range(page.engine_box.count())]
        page.engine_box.setCurrentIndex(names.index("google"))
        self.assertIn("sent to an external service", page.note.text().lower())

    def test_the_other_job_message_clears_when_the_job_ends(self):
        from subflow_qt.strings import tr
        window, _engine = self.make({"slow.srt": "slow"})
        page = window.translate
        page.set_srt(make_srt(name="slow.srt"))
        page.start()
        self.assertTrue(wait_until(self.app, lambda: page.is_busy()))
        self.assertEqual(window.burn.status.text(), tr("locked_hint"))
        page.cancel()
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertNotEqual(window.burn.status.text(), tr("locked_hint"))
        self.assertNotEqual(window.transcribe.status.text(), tr("locked_hint"))

    # ---------- من التفريغ للترجمة ----------
    def test_transcribe_next_steps_prefill_other_pages(self):
        window, engine = self.make()
        folder = tempfile.mkdtemp()
        video = make_video(folder, "talk.mp4")
        window.transcribe.add_paths([video])
        window.transcribe.start()
        self.assertTrue(wait_until(self.app, lambda: window.transcribe.thread is None
                                   and not window.transcribe.is_busy()))
        self.assertFalse(window.transcribe.go_translate_btn.isHidden())
        self.assertFalse(window.translate.use_last_btn.isHidden())
        window.transcribe.go_translate_btn.click()
        self.assertIs(window.stack.currentWidget(), window.translate)
        self.assertEqual(window.translate.picker.path(), os.path.abspath(window.transcribe.last_result))
        window.show_page(window.transcribe)
        window.transcribe.go_burn_btn.click()
        self.assertIs(window.stack.currentWidget(), window.burn)
        self.assertEqual(window.burn.video_picker.path(), os.path.abspath(video))

    # ---------- حرق ----------
    def test_burn_success_passes_style_to_engine(self):
        window, engine = self.make()
        page = window.burn
        page.set_inputs(make_video(), make_srt())
        page.size_box.setValue(30)
        page.outline_box.setValue(3)
        page.pos_box.setCurrentIndex(1)
        page.start()
        self.assertTrue(page.is_busy())
        self.assertTrue(wait_until(self.app, idle(page)))
        style, top = engine.burn_calls[0][2], engine.burn_calls[0][3]
        self.assertIn("FontSize=30", style)
        # المكان مش في الستايل: المحرك بيعملها بعلامة {\an8} جوه كل سطر
        self.assertTrue(top)
        self.assertNotIn("Alignment=8", style)
        self.assertFalse(page.result_card.isHidden())
        self.assertIn("video_subtitled.mp4", page.result_text.text())

    def test_burn_requires_both_inputs(self):
        window, engine = self.make()
        page = window.burn
        self.assertFalse(page.start_btn.isEnabled())
        page.set_inputs(video=make_video())
        self.assertFalse(page.start_btn.isEnabled())
        page.set_inputs(srt=make_srt())
        self.assertTrue(page.start_btn.isEnabled())

    def test_burn_failure_and_cancel_recover(self):
        window, engine = self.make({"bad.mp4": "fail", "slow.mp4": "slow"})
        page = window.burn
        page.set_inputs(make_video(name="bad.mp4"), make_srt())
        page.start()
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertIn("ffmpeg exploded", page.result_text.text())
        page.set_inputs(make_video(name="slow.mp4"), make_srt())
        page.start()
        self.assertTrue(wait_until(self.app, lambda: page.is_busy()))
        page.cancel()
        self.assertTrue(wait_until(self.app, idle(page)))
        self.assertTrue(page.start_btn.isEnabled())

    def test_preview_changes_with_position(self):
        window, _ = self.make()
        page = window.burn
        page.resize(900, 700)
        page.preview.set_style(24, "#FFFFFF", "Bottom", 2, "Arial", "Preview")
        bottom = page.preview.grab().toImage()
        page.preview.set_style(24, "#FFFFFF", "Top", 2, "Arial", "Preview")
        top = page.preview.grab().toImage()
        self.assertNotEqual(bottom, top)

    # ---------- قفل عام وقفل النافذة ----------
    def test_only_one_job_at_a_time(self):
        window, engine = self.make({"slow.srt": "slow"})
        window.burn.set_inputs(make_video(), make_srt())
        window.transcribe.add_paths([make_video(name="x.mp4")])
        window.translate.set_srt(make_srt(name="slow.srt"))
        window.translate.start()
        self.assertTrue(wait_until(self.app, lambda: window.translate.is_busy()))
        self.assertFalse(window.burn.start_btn.isEnabled())
        self.assertFalse(window.transcribe.start_btn.isEnabled())
        self.assertEqual(window.nav[1][0].property("busy"), "true")
        window.burn.start()                                    # لازم يتجاهل
        self.assertFalse(window.burn.is_busy())
        window.transcribe.start()                              # كان بيعدّي القفل لأنه بيتفحص في الزرار بس
        self.assertFalse(window.transcribe.is_busy())
        self.assertIsNone(window.transcribe.thread)
        window.translate.cancel()
        self.assertTrue(wait_until(self.app, idle(window.translate)))
        self.assertTrue(window.burn.start_btn.isEnabled())
        self.assertTrue(window.transcribe.start_btn.isEnabled())
        self.assertEqual(window.nav[1][0].property("busy"), "false")

    def test_close_while_translating_asks_then_cancels(self):
        window, engine = self.make({"slow.srt": "slow"})
        window.translate.set_srt(make_srt(name="slow.srt"))
        window.translate.start()
        self.assertTrue(wait_until(self.app, lambda: bool(getattr(engine, "translate_calls", []))))
        window.ask_quit = lambda: False
        self.assertFalse(window.close())
        self.assertTrue(window.translate.is_busy())
        window.ask_quit = lambda: True
        self.assertTrue(window.close())
        self.assertFalse(window.translate.runner.is_running())

    def test_starting_the_next_job_the_moment_one_finishes_does_not_crash(self):
        """كراش حقيقي اتلقى بالضغط: تنضيف QThread بعد finished مباشرة (Destroyed while thread is still running)."""
        window, engine = self.make({"slow.mp4": "slow"})
        messages = []
        QtCore.qInstallMessageHandler(lambda mode, ctx, text: messages.append(text))
        self.addCleanup(QtCore.qInstallMessageHandler, None)
        window.burn.set_inputs(make_video(name="slow.mp4"), make_srt())
        for round_ in range(12):
            window.transcribe.clear_queue()
            window.transcribe.add_paths([make_video(name="x%d.mp4" % round_)])
            # أول ما التفريغ يخلص (busyChanged False) نبدأ الحرق فورًا، زي مستخدم سريع
            window.transcribe.busyChanged.connect(
                lambda busy: (not busy) and window.burn.start())
            window.transcribe.start()
            self.assertTrue(wait_until(self.app, lambda: not window.transcribe.is_busy()
                                       and window.transcribe.thread is None, timeout=20))
            window.transcribe.busyChanged.disconnect()
            window.transcribe.busyChanged.connect(window._on_busy)
            window.burn.cancel()
            self.assertTrue(wait_until(self.app, idle(window.burn), timeout=20))
        self.assertEqual([m for m in messages if "Destroyed" in m or "QThread" in m], [])


if __name__ == "__main__":
    unittest.main()
