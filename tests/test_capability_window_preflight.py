# -*- coding: utf-8 -*-
"""قبل التشغيل: الاختيارات اللي على الشاشة هي اللي التشغيل بيستخدمها.

القوائم والمفاتيح دي في تلات شاشات (كارت القالب، الإعدادات، صفحة الترجمة).
كل فحص بيغيّر العنصر الحقيقي وبعدين بيسأل نفس المكان اللي التشغيل بيقرا منه:
`batch.settings` و`batch.preset` والصفحة نفسها.
"""
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets
    from subflow_qt.pages import SettingsPage
    from subflow_qt.preflight import PreflightDialog


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PreflightCardTest(WorkspaceFixture, unittest.TestCase):
    def card(self):
        engine, window = self.make(behavior={}, lang="en")
        # ستايل محفوظ واحد جانب "الحالي": القايمة بتعرض الاتنين
        window.settings["presets"] = {"yellow": {"font_color": "Yellow", "font_size": 40}}
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        self.app.processEvents()
        made = []

        class Recorder(PreflightDialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                made.append(self)

        import subflow_qt.window as window_module
        with mock.patch.object(window_module, "PreflightDialog", Recorder):
            with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
                window.open_preflight()
        self.assertTrue(made, "the pre-flight window was not built")
        return window, made[-1].preset_card

    def test_ui_control_device(self):
        window, card = self.card()
        index = 1 if card.device.currentIndex() == 0 else 0
        value = card.device.itemData(index)
        card.device.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(window.batch.settings.get("device"), value,
                         "the device on screen is not the device the run gets")

    def test_ui_control_quality(self):
        window, card = self.card()
        index = 1 if card.quality.currentIndex() == 0 else 0
        value = card.quality.itemData(index)
        card.quality.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(window.batch.settings.get("quality"), value)

    def test_ui_control_engine(self):
        window, card = self.card()
        index = 1 if card.engine.currentIndex() == 0 else 0
        value = card.engine.itemData(index)
        card.engine.setCurrentIndex(index)
        self.app.processEvents()
        card._collect()
        self.assertEqual(window.batch.preset.engine_name, value,
                         "the engine on screen is not the engine the run uses")

    def test_ui_control_cloud_chip(self):
        window, card = self.card()
        card.cloud_chip.click()
        self.app.processEvents()
        self.assertTrue(card.cloud_chip.isChecked(), "the cloud chip did not take the choice")
        self.assertFalse(card.local_chip.isChecked())

    def test_ui_control_local_chip(self):
        window, card = self.card()
        card.local_chip.click()
        self.app.processEvents()
        self.assertTrue(card.local_chip.isChecked(), "the local chip did not take the choice")
        self.assertFalse(card.cloud_chip.isChecked())



@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PreflightSettingsTest(WorkspaceFixture, unittest.TestCase):
    def page(self):
        engine, window = self.make(behavior={}, lang="en")
        page = window.build_settings_dialog().findChild(SettingsPage)
        return window, page

    def test_ui_control_quality_box(self):
        window, page = self.page()
        index = 1 if page.quality_box.currentIndex() == 0 else 0
        value = page.quality_box.itemData(index)
        page.quality_box.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(window.settings.get("quality"), value,
                         "the quality in settings is not the quality the run gets")

    def test_ui_control_lang_box(self):
        window, page = self.page()
        index = 1 if page.lang_box.currentIndex() == 0 else 0
        value = page.lang_box.itemData(index)
        page.lang_box.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(window.settings.get("ui_language"), value)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TranslatePageChoicesTest(WorkspaceFixture, unittest.TestCase):
    def page(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        return window, window.open_translate(path)

    def test_ui_control_from_box(self):
        window, page = self.page()
        index = 1 if page.from_box.currentIndex() == 0 else 0
        value = page.from_box.itemData(index)
        page.from_box.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(page.from_box.currentData(), value,
                         "the source language on screen is not the one the page reads")

    def test_ui_control_to_box(self):
        window, page = self.page()
        index = 1 if page.to_box.currentIndex() == 0 else 0
        value = page.to_box.itemData(index)
        page.to_box.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(page.to_box.currentData(), value)

    def test_ui_control_engine_box(self):
        window, page = self.page()
        index = 1 if page.engine_box.currentIndex() == 0 else 0
        value = page.engine_box.itemData(index)
        page.engine_box.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(page.engine_box.currentData(), value)

@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PreflightSwitchesTest(WorkspaceFixture, unittest.TestCase):
    """المفاتيح التلاتة اللي في الإعدادات والتاني اللي في صفحة المزيكا.

    family.preflight بيسمّيهم، بس مكانهم مش كارت القالب: تلاتة في SettingsPage
    وواحد في MusicPage. الفحص بيدوّر عليهم مكانهم الحقيقي.
    """

    def page(self):
        engine, window = self.make(behavior={}, lang="en")
        return window, window.build_settings_dialog().findChild(SettingsPage)

    def test_ui_control_online_cb(self):
        window, page = self.page()
        before = bool(window.settings.get("online_engines"))
        page.online_cb.click()
        self.app.processEvents()
        self.assertNotEqual(bool(window.settings.get("online_engines")), before,
                            "the online switch changed nothing")

    def test_ui_control_model_by_language_cb(self):
        window, page = self.page()
        before = bool(window.settings.get("model_by_language"))
        page.model_by_language_cb.click()
        self.app.processEvents()
        self.assertNotEqual(bool(window.settings.get("model_by_language")), before,
                            "the model-per-language switch changed nothing")

    def test_ui_control_precise_cb(self):
        window, page = self.page()
        page.precise_cb.click()
        self.app.processEvents()
        self.assertEqual(window.settings.get("timing"), "precise")
        page.precise_cb.click()
        self.app.processEvents()
        self.assertEqual(window.settings.get("timing"), "fast")

    def test_ui_control_demucs_cb(self):
        from subflow_qt.pages_music import MusicPage
        engine, window = self.make(behavior={}, lang="en")
        # المفتاح مقفول لحد ما الحزمة تبقى جاهزة، فبنقول للمحرك إنها جاهزة.
        engine.musicpack_state = lambda: "ready"
        engine.musicpack_busy = lambda: False
        page = MusicPage(engine, window.settings)
        page.refresh()
        self.assertTrue(page.demucs_cb.isEnabled(), "the switch stayed disabled with the pack ready")
        before = bool(window.settings.get("demucs"))
        page.demucs_cb.click()
        self.app.processEvents()
        self.assertNotEqual(bool(window.settings.get("demucs")), before,
                            "the music separation switch changed nothing")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class DownloadButtonTest(WorkspaceFixture, unittest.TestCase):
    """زرار تنزيل الموديل: بيبان لما الزوج ناقص، وبيبعت الزوج الناقص."""

    def test_ui_control_download_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        window.batch.engine.translate_missing = lambda src, dst: [("ar", "en", "opus-mt")]
        window.batch.preset.src = "ar"
        window.batch.preset.dst = "en"
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        self.app.processEvents()
        made = []

        class Recorder(PreflightDialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                made.append(self)

        import subflow_qt.window as window_module
        with mock.patch.object(window_module, "PreflightDialog", Recorder):
            with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
                window.open_preflight()
        card = made[-1].preset_card
        card.refresh_download()
        self.app.processEvents()
        self.assertTrue(card.download_btn.isVisibleTo(card),
                        "the download button stayed hidden with a model missing")
        asked = []
        card.downloadRequested.connect(lambda pairs: asked.append(list(pairs)))
        card.download_btn.click()
        self.app.processEvents()
        self.assertEqual(asked, [[("ar", "en", "opus-mt")]],
                         "the download button did not ask for the missing pair")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class StyleChoiceTest(WorkspaceFixture, unittest.TestCase):
    """الستايل المختار هو الستايل اللي هيتحرق: القايمة بتكتب في القالب اللي الحرق بيقرا منه."""

    def test_ui_control_style(self):
        engine, window = self.make(behavior={}, lang="en")
        # ستايل محفوظ واحد جانب "الحالي": القايمة بتعرض الاتنين
        window.settings["presets"] = {"yellow": {"font_color": "Yellow", "font_size": 40}}
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        self.app.processEvents()
        made = []

        class Recorder(PreflightDialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                made.append(self)

        import subflow_qt.window as window_module
        with mock.patch.object(window_module, "PreflightDialog", Recorder):
            with mock.patch.object(QtWidgets.QDialog, "exec", lambda dialog: 0):
                window.open_preflight()
        card = made[-1].preset_card
        self.assertGreater(card.style.count(), 1, "the style list has nothing to choose")
        index = 1 if card.style.currentIndex() == 0 else 0
        value = card.style.itemData(index)
        card.style.setCurrentIndex(index)
        self.app.processEvents()
        card._collect()
        self.assertEqual(window.batch.preset.style, value,
                         "the style on screen is not the style the burn will use")
