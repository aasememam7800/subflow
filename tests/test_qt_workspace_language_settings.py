# -*- coding: utf-8 -*-
"""Workspace language, direction and settings."""
import unittest

from test_qt import (FakeEngine, HAVE_QT, WorkspaceFixture, destroy, make_video,
                     wait_until)

if HAVE_QT:
    from test_qt import QtCore, QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_builds_rtl_in_arabic_and_ltr_in_english(self):
        engine, window = self.make(lang="ar")
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.RightToLeft)
        window.set_language("en")
        self.app.processEvents()
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.LeftToRight)
        window.set_language("ar")
        self.app.processEvents()
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.RightToLeft)

    def _arabic_labels(self, window):
        """كل نص ظاهر لسه فيه حروف عربي. النصوص اللي بيحطها المستخدم مش هنا."""
        found = []
        for cls in (QtWidgets.QPushButton, QtWidgets.QLabel, QtWidgets.QCheckBox,
                    QtWidgets.QRadioButton):
            for widget in window.findChildren(cls):
                text = widget.text()
                if any("\u0600" <= letter <= "\u06ff" for letter in text):
                    found.append((type(widget).__name__, widget.objectName(), text))
        for combo in window.findChildren(QtWidgets.QComboBox):
            for index in range(combo.count()):
                text = combo.itemText(index)
                if any("\u0600" <= letter <= "\u06ff" for letter in text):
                    found.append(("QComboBox", combo.objectName(), text))
        return found

    def test_switching_the_language_rewrites_the_visible_labels(self):
        """تغيير اللغة بيغيّر النصوص المرسومة فعلًا، مش بيرجع من غير ما يرفع."""
        from subflow_qt.strings import tr
        engine, window = self.make(lang="ar")
        before = self._arabic_labels(window)
        self.assertGreaterEqual(len(before), 20,
                                "the Arabic window has almost no Arabic labels: %r" % (before,))
        ws = window.workspace
        self.assertEqual(ws.export_bar.setup_btn.text(), tr("setup_open"))

        window.set_language("en")
        self.app.processEvents()

        left = self._arabic_labels(window)
        self.assertEqual(left, [],
                         "labels still in Arabic after switching to English: %r" % (left,))
        self.assertEqual(ws.export_bar.setup_btn.text(), tr("setup_open"))
        self.assertEqual(ws.export_bar.log_btn.text(), tr("nav_log"))
        self.assertEqual(ws.lines.more_btn.text(), tr("editor_more"))
        # «إضافة سطر» بقت على الشريط مش في قايمة «المزيد»، فالسطر ده كان
        # بيرمي KeyError على menu_actions["add"]. الفحص هنا بيثبت إن الفعل
        # نفسه لسه شغّال من مكانه الجديد، مش إن النص اتغيّر وخلاص.
        self.assertNotIn("add", ws.lines.menu_actions,
                         "Add is back in the More menu; the toolbar carries it now")
        add_btn, add_key = ws.lines.tool_buttons["add"]
        self.assertTrue(add_btn.isVisible(), "the toolbar Add button is not on the bar")
        self.assertTrue(add_btn.text().startswith(tr(add_key)),
                        "the toolbar Add says %r" % (add_btn.text(),))
        ran = []
        original = ws.lines.run_editor_action
        ws.lines.run_editor_action = lambda name: ran.append(name) or True
        try:
            add_btn.click()
        finally:
            ws.lines.run_editor_action = original
        self.assertEqual(ran, ["add"], "the toolbar Add does not run the add action")
        self.assertEqual(ws.lines.preview.status.text(), tr("cue_preview_idle"))
        # سطر الملخّص بقى ElidedLabel في الشاشة الواحدة: بيرسم النص المقصوص في
        # paintEvent و QLabel.text() بيفضل فاضي بالتصميم. الاختبار كان بيقرا
        # .text()، فالقراءة بقت من fullText() - نفس المعنى: السطر شايل نص
        # الحالة باللغة الجديدة، مش فاضي.
        # الرأس بيعرض الحالة بس، والشرح الكامل في التلميح. الحالة اللي
        # مفيهاش فيديو بقت زرار بيعمل الخطوة، مش سطر ثابت، فالنص بيتقري منه
        self.assertEqual(ws.lines.preview.pick_btn.text(), tr("cue_preview_state_pick"))
        self.assertEqual(ws.lines.preview.pick_btn.toolTip(), tr("cue_preview_idle"))

        window.set_language("ar")
        self.app.processEvents()
        self.assertGreaterEqual(len(self._arabic_labels(window)), len(before),
                                "switching back to Arabic lost labels")
        self.assertEqual(ws.export_bar.setup_btn.text(), tr("setup_open"))
        self.assertEqual(ws.lines.more_btn.text(), tr("editor_more"))

    def test_settings_from_ui_reach_the_engine(self):
        """بورت: نفس الصفحة، بس الملف جاي من هيلبر الملفات بتاع الاختبارات.

        اللي بيتأكد عليه زي ما هو: اللي المستخدم بيختاره في الصفحة بيوصل
        للمحرك نفسه، مش بيفضل في الواجهة.
        """
        from subflow_qt.pages import TranscribePage

        engine = FakeEngine()
        page = TranscribePage(engine, engine.load_settings())
        self.addCleanup(destroy, page)
        page.add_paths([make_video(None, "a.mp4")])
        page.q_box.setCurrentIndex(1)
        page.l_box.setCurrentIndex(2)
        page.precise_cb.setChecked(True)
        page.words_cb.setChecked(False)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: page.thread is None and not page.is_busy()))
        used = engine.calls[0][1]
        self.assertEqual((used["quality"], used["language"], used["timing"], used["word_times"]),
                         ("medium", "en", "precise", False))

    def test_the_transcription_options_are_in_the_shipped_settings(self):
        """الجودة والموديل والكلمات والتوقيت والتنضيف: كانت على صفحة قديمة بس."""
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.layout().itemAt(0).widget()
        self.assertGreaterEqual(page.quality_box.count(), 2)
        for box in (page.words_cb, page.precise_cb, page.denoise_cb,
                    page.clean_cb, page.audio_cb):
            self.assertIsNotNone(box)
            self.assertTrue(box.text().strip())
        page.denoise_cb.setChecked(True)
        self.assertTrue(engine.settings_saved["denoise"])
        page.clean_cb.setChecked(True)
        self.assertTrue(engine.settings_saved["clean_video"])
        page.audio_cb.setChecked(True)
        self.assertTrue(engine.settings_saved["audio_only"])
        page.precise_cb.setChecked(True)
        self.assertEqual(engine.settings_saved["timing"], "precise")
        page.words_cb.setChecked(False)
        self.assertFalse(engine.settings_saved["word_times"])
        index = page.quality_box.findData("medium")
        if index < 0:
            index = page.quality_box.count() - 1
        page.quality_box.setCurrentIndex(index)
        self.assertEqual(engine.settings_saved["quality"], page.quality_box.currentData())
        dialog.close()

    def test_the_device_control_offers_three_states_and_names_what_was_detected(self):
        engine, window = self.make(behavior={"cuda": False}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        self.assertEqual([card.device.itemData(i) for i in range(card.device.count())],
                         ["auto", "cpu", "cuda"])
        self.assertEqual(card.device.currentData(), "auto")
        self.assertIn("CPU", card.device_hint.text())
        dialog.close()

    def test_picking_gpu_without_a_card_says_the_cpu_will_be_used(self):
        engine, window = self.make(behavior={"cuda": False}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        card.device.setCurrentIndex(card.device.findData("cuda"))
        self.app.processEvents()
        self.assertEqual(window.batch.settings["device"], "cuda")
        self.assertIn("CPU will be used", card.device_hint.text())
        dialog.close()

    def test_the_device_choice_is_saved_and_a_card_changes_the_message(self):
        engine, window = self.make(behavior={"cuda": True}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        self.assertIn("GPU", card.device_hint.text())
        card.device.setCurrentIndex(card.device.findData("cpu"))
        self.app.processEvents()
        self.assertEqual(engine.load_settings()["device"], "cpu")
        dialog.close()

    def test_a_fresh_settings_file_starts_on_automatic(self):
        engine, window = self.make(behavior={"cuda": True}, lang="en")
        self.assertEqual(engine.load_settings()["device"], "auto")

    def test_a_refused_settings_save_is_shown_and_the_window_says_so(self):
        """حفظ مرفوض لازم يبان، مش يرجع False في صمت."""
        from unittest.mock import patch
        engine, window = self.make(behavior={}, lang="en")
        engine.save_settings = lambda settings: False
        shown = []
        with patch.object(QtWidgets.QMessageBox, "warning",
                          side_effect=lambda *args: shown.append(args[2:])):
            self.assertFalse(window._save_settings())
            self.assertTrue(shown, "the refusal was swallowed")
            self.assertTrue(str(shown[0][-1]).strip())

    def test_a_refused_save_on_a_language_change_is_shown_too(self):
        """تغيير اللغة بيحفظ كمان: الرفض فيه ما بقاش ساكت."""
        from unittest.mock import patch
        engine, window = self.make(behavior={}, lang="en")
        engine.save_settings = lambda settings: False
        shown = []
        with patch.object(QtWidgets.QMessageBox, "warning",
                          side_effect=lambda *args: shown.append(args[2:])):
            window.set_language("ar")
        self.assertTrue(shown, "the language change was refused in silence")
        self.assertEqual(window.settings.get("ui_language"), "ar")

    def test_the_online_switch_says_what_leaves_the_machine(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.layout().itemAt(0).widget()
        note = page.online_hint.text()
        self.assertIn("online service", note)
        self.assertIn("MyMemory", note)
        dialog.close()

    def test_switching_the_ui_language_keeps_the_translate_choices(self):
        engine, window = self.make(behavior={}, lang="en")
        window.settings["translate_engine"] = "argos"
        window.settings["auto_translate_to"] = "en"
        window.settings["online_engines"] = True
        window.set_language("ar")
        self.app.processEvents()
        self.assertEqual(window.settings.get("translate_engine"), "argos")
        self.assertEqual(window.settings.get("auto_translate_to"), "en")
        self.assertTrue(window.settings.get("online_engines"))
        window.set_language("en")
        self.app.processEvents()
        self.assertEqual(window.settings.get("translate_engine"), "argos")

    def test_the_default_engine_comes_from_the_engine_not_from_the_ui(self):
        engine, window = self.make()
        engine.default_engine = lambda: "hymt3"
        window.batch.preset.engine_name = ""
        window.batch.changed.emit()
        self.assertEqual(window.batch.default_engine(), "hymt3")
        self.assertEqual(window.batch._load_preset().engine_name, "hymt3")

    def test_every_timecode_is_an_isolated_ltr_run(self):
        from subflow_qt import bidi
        text = bidi.srt_stamp(386.12)
        self.assertTrue(text.startswith(bidi.LRI) and text.endswith(bidi.PDI))
        self.assertIn("00:06:26,120", text)
        duration = bidi.duration(760)
        self.assertEqual(duration, bidi.LRI + "0:12:40" + bidi.PDI)
        name = bidi.filename("حلقة_42.mp4")
        self.assertEqual(name, bidi.LRI + "حلقة_42.mp4" + bidi.PDI)
        path = bidi.path_segments("D:\\الليل\\42_حلقة")
        self.assertEqual(path.count(bidi.LRI), path.count(bidi.PDI))
        self.assertIn("D:", path)


    def test_the_pair_card_shows_the_source_the_run_will_use(self):
        """البطاقة بتعرض الزوج اللي هيتنفّذ، مش مصدر القالب.

        الملفات بتتضاف بـAutomatic، والقالب افتراضيًا عربي/إنجليزي، فالبطاقة
        كانت بتقول عربي/إنجليزي والتشغيل بيمشي إنجليزي/إنجليزي.
        """
        from subflow_qt.preflight import PreflightDialog
        engine, window = self.make(behavior={}, lang="en")
        window.add_paths([make_video(None, "english.mp4")])
        self.app.processEvents()
        self.assertEqual(window.batch.files[0].language, "auto")
        self.assertEqual(window.batch.preset.src, "ar")      # القالب زي ما هو
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        self.assertEqual(card.src.currentData(), "auto")
        # والاختيار من البطاقة هو اللي بيمشي على الملفات
        card.src.setCurrentIndex(card.src.findData("ar"))
        self.app.processEvents()
        self.assertEqual(window.batch.files[0].language, "ar")
        self.assertEqual(card.src.currentData(), "ar")
        # وملف تاني بلغة تانية بيخلّي البطاقة تقول «مختلف» بدل ما تدّعي لغة واحدة
        window.add_paths([make_video(None, "second.mp4")])
        self.app.processEvents()
        window.batch.files[1].language = "en"
        card.refresh_source()
        self.assertEqual(card.src.itemText(card.src.currentIndex()), "Mixed")
        item = card.src.model().item(card.src.currentIndex())
        self.assertFalse(item.isEnabled())             # عرض مش اختيار
        dialog.close()

    def test_starting_with_a_mixed_card_saves_a_real_language_never_the_marker(self):
        """«مختلف» علامة عرض: مش بتنزل في القالب ولا الإعدادات ولا توصل للمحرك.

        المسار الحقيقي: البطاقة بتعرض «مختلف» لما الملفات مش على لغة واحدة،
        والضغط على البدء بينادي `_collect`، و`_collect` كان بياخد
        `self.src.currentData()` زي ما هو. العلامة نص حقيقي، فكانت بتتحفظ في
        `preset_src` و`client_preset` وتوصل للمحرك كلغة مصدر: مفيش مسار ترجمة
        ليها، فالملفات تخلص «تم من غير ترجمة» وتفضل كده بعد إعادة التشغيل.
        """
        import engine as real_engine
        from subflow_qt.preflight import MIXED_SOURCE, PreflightDialog
        engine, window = self.make(behavior={}, lang="en")
        window.add_paths([make_video(None, "english.mp4")])
        window.batch.files[0].language = "en"
        window.add_paths([make_video(None, "arabic.mp4")])
        self.app.processEvents()
        window.batch.files[1].language = "ar"

        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(dialog.deleteLater)
        dialog.startRequested.connect(lambda: window.start_batch())
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        card.refresh_source()
        self.assertEqual(card.src.currentData(), MIXED_SOURCE,
                         "the card is not showing Mixed, so the case is not covered")
        self.assertTrue(dialog.start_btn.isEnabled(), dialog.start_btn.toolTip())

        dialog.start_btn.click()          # الضغط على البدء نفسه، مش استدعاء داخلي
        self.app.processEvents()

        self.assertNotEqual(window.batch.preset.src, MIXED_SOURCE)
        self.assertNotEqual(window.settings.get("preset_src"), MIXED_SOURCE)
        self.assertNotEqual((window.settings.get("client_preset") or {}).get("src"), MIXED_SOURCE)
        saved = (engine.saved or [{}])[-1]
        self.assertNotEqual(saved.get("language"), MIXED_SOURCE)
        self.assertNotEqual(saved.get("preset_src"), MIXED_SOURCE)
        self.assertNotEqual((saved.get("client_preset") or {}).get("src"), MIXED_SOURCE)
        # ولغة حقيقية ليها مسار ترجمة، فالتشغيل اللي بعده بيترجم فعلًا
        self.assertIn(saved.get("language"), ("ar", "en"))
        self.assertEqual(real_engine._translate.route(saved.get("language"), "en"), ["ar_en"])

    def test_the_preset_never_saves_the_mixed_marker(self):
        """حتى لو العلامة وصلت القالب من مسار تاني، الحفظ بيرجّع لغة حقيقية.

        البوابة التانية: `_collect` بيمنع العلامة من إنها تدخل القالب، والحفظ
        بيمنعها من إنها تنزل على القرص لو دخلت بأي طريق تاني.
        """
        from subflow_qt.preflight import MIXED_SOURCE
        engine, window = self.make(behavior={}, lang="en")
        window.settings["preset_src"] = "en"
        window.batch.preset.src = MIXED_SOURCE
        window.batch.save_preset()
        self.assertEqual(window.batch.preset.src, "en")
        self.assertEqual(window.settings["preset_src"], "en")
        self.assertEqual((window.settings.get("client_preset") or {}).get("src"), "en")

    def test_a_run_never_takes_the_mixed_marker_as_its_language(self):
        """التشغيل بيقرا «مختلف» كـ"auto" (كل ملف بلغته)، مش كنص بيشبه لغة."""
        from subflow_qt.preflight import MIXED_SOURCE
        from subflow_qt.state import Preset
        from subflow_qt.window import _run_language
        preset = Preset("mixed", MIXED_SOURCE, "en")
        self.assertEqual(_run_language(preset), "auto")
        preset.src = "ar"
        self.assertEqual(_run_language(preset), "ar")


if __name__ == "__main__":
    unittest.main()
