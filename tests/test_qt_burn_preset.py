# -*- coding: utf-8 -*-
"""A saved burn preset comes back the way it was saved."""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PresetTest(WorkspaceFixture, unittest.TestCase):
    def test_a_preset_restores_the_colour_and_font_it_was_saved_with(self):
        # العيب: save_preset بيحفظ color_label و family، و _apply_preset كان
        # بيقرأ font_color و font_name، فاللون والخط بيرجعوا للافتراضي في صمت.
        # الاختبار بيحفظ لون وخط مش الافتراضيين، يغيّرهم، يطبّق القالب، ويقارن
        # القيمة الكاملة اللي رجعت - مش كلمة واحدة منها.
        from PySide6 import QtWidgets
        _engine, window = self.make()
        panel = window.workspace.burn_panel

        colours = [panel.color.itemData(i) for i in range(panel.color.count())]
        fonts = [panel.font.itemData(i) for i in range(panel.font.count())]
        saved_colour = next(c for c in colours if c != "White")
        saved_font = next(f for f in fonts if f)
        other_colour = "White"
        other_font = next(f for f in fonts if f and f != saved_font)

        panel.color.setCurrentIndex(panel.color.findData(saved_colour))
        panel.auto_font.setChecked(False)
        panel.font.setCurrentIndex(panel.font.findData(saved_font))
        real_get = QtWidgets.QInputDialog.getText
        QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: ("قالب الاختبار", True))
        self.addCleanup(setattr, QtWidgets.QInputDialog, "getText", real_get)
        panel.save_preset()

        stored = dict(panel.settings.get("presets") or {}).get("قالب الاختبار")
        self.assertTrue(stored, "the preset was not stored at all")
        self.assertEqual(stored.get("color_label", stored.get("font_color")), saved_colour)
        self.assertEqual(stored.get("family", stored.get("font_name")), saved_font)

        # نغيّر الاتنين لحاجة تانية، وبعدين نطبّق القالب
        panel.color.setCurrentIndex(panel.color.findData(other_colour))
        panel.font.setCurrentIndex(panel.font.findData(other_font))
        panel.preset.setCurrentIndex(panel.preset.findData("قالب الاختبار"))
        panel._apply_preset()

        self.assertEqual(panel.color.currentData(), saved_colour,
                         "the preset came back with colour %r, not %r"
                         % (panel.color.currentData(), saved_colour))
        self.assertEqual(panel.font.currentData(), saved_font,
                         "the preset came back with font %r, not %r"
                         % (panel.font.currentData(), saved_font))
        self.assertFalse(panel.auto_font.isChecked(), "the saved font came back as automatic")

    def test_a_preset_saved_before_the_fix_still_loads(self):
        # قوالب اتخفظت قبل التصليح بمفاتيح font_color و font_name. لو القراءة
        # بقت بالمفاتيح الجديدة بس، القوالب دي هترجع أبيض من غير ما حد يعرف.
        from PySide6 import QtWidgets
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        fonts = [panel.font.itemData(i) for i in range(panel.font.count())]
        legacy_font = next(f for f in fonts if f)
        presets = dict(panel.settings.get("presets") or {})
        presets["قديم"] = {"font_size": 41, "font_color": "Yellow",
                           "position": "Top", "outline": 2, "font_name": legacy_font}
        panel.settings["presets"] = presets
        panel._fill_presets("قديم")
        panel.preset.setCurrentIndex(panel.preset.findData("قديم"))
        panel.color.setCurrentIndex(panel.color.findData("White"))
        panel._apply_preset()
        self.assertEqual(panel.color.currentData(), "Yellow",
                         "a pre-fix preset came back with %r" % (panel.color.currentData(),))
        self.assertEqual(panel.font.currentData(), legacy_font)

    def test_a_preset_saved_then_reloaded_after_a_restart_comes_back_whole(self):
        """النص اللي كان ناقص: احفظ قالب، اقفل، افتح، اختاره، وشوف اللون والخط."""
        from PySide6 import QtWidgets
        from subflow_qt.burnpanel import BurnSettings
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        colours = [panel.color.itemData(i) for i in range(panel.color.count())]
        fonts = [panel.font.itemData(i) for i in range(panel.font.count())]
        saved_colour = next(c for c in colours if c != "White")
        saved_font = next(f for f in fonts if f)
        panel.color.setCurrentIndex(panel.color.findData(saved_colour))
        panel.auto_font.setChecked(False)
        panel.font.setCurrentIndex(panel.font.findData(saved_font))
        real_get = QtWidgets.QInputDialog.getText
        QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: ("قالب الإقلاع", True))
        self.addCleanup(setattr, QtWidgets.QInputDialog, "getText", real_get)
        panel.save_preset()

        # الإقلاع اللي بعده: بانل جديد من نفس الإعدادات، والقوالب لسه هناك
        again = BurnSettings(panel.engine, panel.settings)
        self.addCleanup(again.deleteLater)
        again._fill_presets("قالب الإقلاع")
        again.preset.setCurrentIndex(again.preset.findData("قالب الإقلاع"))
        again._apply_preset()
        self.assertEqual(again.color.currentData(), saved_colour,
                         "after a restart the preset came back as %r, not %r"
                         % (again.color.currentData(), saved_colour))
        self.assertEqual(again.font.currentData(), saved_font)
        self.assertFalse(again.auto_font.isChecked())

    def test_loading_a_current_preset_never_writes_a_default_over_the_stored_colour(self):
        """التوأم بتاع عيب الكتابة: قراءة فاشلة بتتخزن فوق اللون اللي الشخص حافظه.

        القالب مكتوب بالشكل الحالي (color_label)، واللون المخزّن مختلف عنه.
        بعد التطبيق، المخزّن لازم يبقى لون القالب - مش الأبيض ومش اللون القديم.
        """
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        panel.settings["font_color"] = "Red"
        presets = dict(panel.settings.get("presets") or {})
        presets["حالي"] = {"font_size": 30, "color_label": "Yellow",
                           "position": "Bottom", "outline": 2, "family": ""}
        panel.settings["presets"] = presets
        panel._fill_presets("حالي")
        panel.preset.setCurrentIndex(panel.preset.findData("حالي"))
        panel._apply_preset()
        # القراءة من اللي اتحفظ فعلًا، مش من الشاشة: الشاشة بتفضل شايلة صح
        # والعيب كان بيكتب وراها
        stored = panel.engine.load_settings()
        self.assertEqual(stored.get("font_color"), "Yellow",
                         "the saved colour became %r after loading a preset that says Yellow"
                         % (stored.get("font_color"),))
        self.assertEqual(panel.settings.get("font_color"), "Yellow")

    def test_the_current_key_wins_when_both_are_present(self):
        """الاسم الحالي بيغلب القديم: غير كده لون قديم بيرجع على ملف اتلمس بالاتنين."""
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        presets = dict(panel.settings.get("presets") or {})
        presets["مختلط"] = {"font_size": 30, "color_label": "Yellow", "font_color": "Green",
                            "position": "Bottom", "outline": 2, "family": ""}
        panel.settings["presets"] = presets
        panel._fill_presets("مختلط")
        panel.preset.setCurrentIndex(panel.preset.findData("مختلط"))
        panel._apply_preset()
        self.assertEqual(panel.color.currentData(), "Yellow")
        self.assertEqual(panel.settings.get("font_color"), "Yellow")

    def test_a_legacy_only_preset_loads_without_writing_a_default_over_the_saved_colour(self):
        """قالب بالشكل القديم بس: بيتحمّل بلونه وخطه، ومايكتبش افتراضي فوق المحفوظ.

        الشكل القديم = font_color وfont_name ومفيش color_label ولا family خالص.
        """
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        panel.settings["font_color"] = "Red"
        panel.settings["font_name"] = "Courier New"
        fonts = [panel.font.itemData(i) for i in range(panel.font.count())]
        legacy_font = next(f for f in fonts if f and f != "Courier New")
        presets = dict(panel.settings.get("presets") or {})
        presets["قديم"] = {"font_size": 30, "font_color": "Yellow",
                           "font_name": legacy_font, "position": "Top", "outline": 2}
        panel.settings["presets"] = presets
        panel._fill_presets("قديم")
        panel.preset.setCurrentIndex(panel.preset.findData("قديم"))
        panel._apply_preset()
        stored = panel.engine.load_settings()
        self.assertEqual(stored.get("font_color"), "Yellow",
                         "a legacy-only preset wrote %r over the saved colour"
                         % (stored.get("font_color"),))
        self.assertEqual(stored.get("font_name"), legacy_font,
                         "a legacy-only preset wrote %r over the saved font"
                         % (stored.get("font_name"),))
        self.assertEqual(panel.color.currentData(), "Yellow")
        self.assertEqual(panel.font.currentData(), legacy_font)
