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

    def test_loading_a_legacy_only_preset_never_saves_a_default_even_once(self):
        """مش بس القيمة النهائية: مفيش حفظ بيفوت بالافتراضي في النص.

        الحفظ اللي بيحصل عند التطبيق هو حفظ اختيار الشخص، فالمطلوب إنه يكون
        حفظ واحد بقيم القالب - ومفيش حفظ تاني بيحمل White ولا قيمة افتراضية.
        """
        import json
        import os
        import tempfile
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        path = os.path.join(tempfile.mkdtemp(), "settings.json")
        real_save = panel.engine.save_settings
        calls = []

        def save(settings):
            calls.append(dict(settings))
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(settings, handle, sort_keys=True, ensure_ascii=False)
            return real_save(settings)

        panel.engine.save_settings = save
        self.addCleanup(setattr, panel.engine, "save_settings", real_save)

        fonts = [panel.font.itemData(i) for i in range(panel.font.count())]
        legacy_font = next(f for f in fonts if f)
        presets = dict(panel.settings.get("presets") or {})
        presets["قديم"] = {"font_size": 30, "font_color": "Yellow",
                           "font_name": legacy_font, "position": "Top", "outline": 2}
        panel.settings["presets"] = presets
        panel._fill_presets("قديم")
        panel.preset.setCurrentIndex(panel.preset.findData("قديم"))
        calls.clear()                       # من هنا بس بنعدّ
        panel._apply_preset()

        self.assertTrue(calls, "the applied preset was never saved at all")
        self.assertEqual(len(calls), 1, "the load wrote %d times: %r" % (len(calls), calls))
        self.assertEqual(calls[0].get("font_color"), "Yellow",
                         "a save during the load carried %r" % (calls[0].get("font_color"),))
        self.assertEqual(calls[0].get("font_name"), legacy_font)
        with open(path, encoding="utf-8") as handle:
            on_disk = json.load(handle)
        self.assertEqual(on_disk.get("font_color"), "Yellow")
        self.assertEqual(on_disk.get("font_name"), legacy_font)

    def test_an_empty_current_colour_does_not_beat_a_real_legacy_colour(self):
        """color_label فاضية مش لون: القالب اللي فيها font_color حقيقي بيتحمّل بيه.

        القالب ده متخزن بالاسمين، والتاني فاضي. لو "الاسم موجود" اتقرا على إنه
        "الاسم حامل قيمة"، البانل بيرجع White ويكتبه فوق الأحمر المحفوظ.
        """
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        panel.settings["font_color"] = "Red"
        presets = dict(panel.settings.get("presets") or {})
        presets["فاضي"] = {"font_size": 30, "color_label": "", "font_color": "Yellow",
                           "position": "Top", "outline": 2, "family": ""}
        panel.settings["presets"] = presets
        panel._fill_presets("فاضي")
        panel.preset.setCurrentIndex(panel.preset.findData("فاضي"))
        panel._apply_preset()
        self.assertEqual(panel.color.currentData(), "Yellow",
                         "an empty color_label won and the panel showed %r"
                         % (panel.color.currentData(),))
        stored = panel.engine.load_settings()
        self.assertEqual(stored.get("font_color"), "Yellow",
                         "an empty color_label wrote %r over the saved colour"
                         % (stored.get("font_color"),))

    def test_a_none_current_colour_does_not_beat_a_real_legacy_colour(self):
        """نفس الحالة بـ None: قالب JSON ممكن يوصل بـ null مش بس بنص فاضي."""
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        panel.settings["font_color"] = "Red"
        presets = dict(panel.settings.get("presets") or {})
        presets["نل"] = {"font_size": 30, "color_label": None, "font_color": "Yellow",
                         "position": "Top", "outline": 2, "family": ""}
        panel.settings["presets"] = presets
        panel._fill_presets("نل")
        panel.preset.setCurrentIndex(panel.preset.findData("نل"))
        panel._apply_preset()
        self.assertEqual(panel.color.currentData(), "Yellow",
                         "a null color_label won and the panel showed %r"
                         % (panel.color.currentData(),))
        self.assertEqual(panel.engine.load_settings().get("font_color"), "Yellow",
                         "a null color_label wrote %r over the saved colour"
                         % (panel.engine.load_settings().get("font_color"),))

    def test_an_empty_family_still_means_automatic_font(self):
        """الاستثناء الوحيد: family فاضية قيمة، معناها خط تلقائي، مش غياب.

        القالب ده متخزن بالاسم القديم font_name كمان. لو family اتعاملت زي
        اللون، الخط القديم هيرجع والخط التلقائي هيتلغى من غير ما حد يطلبه.
        """
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        fonts = [panel.font.itemData(i) for i in range(panel.font.count())]
        old_font = next(f for f in fonts if f)
        panel.settings["font_name"] = old_font
        presets = dict(panel.settings.get("presets") or {})
        presets["تلقائي"] = {"font_size": 30, "color_label": "Yellow", "font_color": "Yellow",
                             "position": "Top", "outline": 2, "family": "",
                             "font_name": old_font}
        panel.settings["presets"] = presets
        panel._fill_presets("تلقائي")
        panel.preset.setCurrentIndex(panel.preset.findData("تلقائي"))
        panel._apply_preset()
        self.assertTrue(panel.auto_font.isChecked(),
                        "an empty family came back as the old font %r" % (old_font,))
        self.assertEqual(panel.engine.load_settings().get("font_name"), "",
                         "an empty family saved %r instead of the automatic font"
                         % (panel.engine.load_settings().get("font_name"),))

    def test_every_style_name_maps_to_its_own_settings_key(self):
        """الخريطة injective: اسمين ستايل على نفس مفتاح الإعدادات مش مسموح.

        النهارده التصادم بيبان بس نتيجةً: واحد بياخد مكان التاني في السكوت.
        التصادم اللي قيمته واحدة في الاتنين مش بيبان خالص. السطر ده بيخلي
        الخاصية مكتوبة بدل ما تكون حادثة.
        """
        from subflow_qt.burnpanel import PRESET_LEGACY, STYLE_SETTINGS
        keys = list(STYLE_SETTINGS.values())
        self.assertEqual(len(keys), len(set(keys)),
                         "two style names share one settings key: %r" % (STYLE_SETTINGS,))
        renamed = {name for name, key in STYLE_SETTINGS.items() if name != key}
        self.assertEqual(set(PRESET_LEGACY), renamed,
                         "the legacy map covers %r, the renamed fields are %r"
                         % (sorted(PRESET_LEGACY), sorted(renamed)))
        for name, key in PRESET_LEGACY.items():
            self.assertEqual(STYLE_SETTINGS[name], key,
                             "the legacy map disagrees with the map it comes from")

    def test_applying_a_preset_leaves_the_font_box_in_the_state_the_preset_says(self):
        """الخط اللي القالب بيحمله هو اللي بيتفعّل، وصندوق الخط بيفضل متاح.

        الإشارات اللي بتتقفل وقت التطبيق بتقفل _on_auto_font كمان، وهو المكان
        الوحيد اللي بيفعّل أو بيعطّل الصندوق. الاتجاهين بيتقاسوا هنا: قالب بخط
        حقيقي وصندوقه لازم يبقى متاح، وقالب بخط تلقائي وصندوقه لازم يبقى مقفول.
        """
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        fonts = [panel.font.itemData(i) for i in range(panel.font.count())]
        real_font = next(f for f in fonts if f)

        # اتجاه ١: التلقائي شغال، والقالب بيحمل خط حقيقي
        presets = dict(panel.settings.get("presets") or {})
        presets["بخط"] = {"font_size": 30, "color_label": "Yellow", "position": "Top",
                          "outline": 2, "family": real_font}
        presets["تلقائي"] = {"font_size": 30, "color_label": "Yellow", "position": "Top",
                             "outline": 2, "family": ""}
        panel.settings["presets"] = presets
        panel._fill_presets("بخط")
        panel.auto_font.setChecked(True)
        self.assertFalse(panel.font.isEnabled(), "the font box started enabled with automatic on")
        panel.preset.setCurrentIndex(panel.preset.findData("بخط"))
        panel._apply_preset()
        self.assertFalse(panel.auto_font.isChecked(), "the preset's font did not turn automatic off")
        self.assertEqual(panel.font.currentData(), real_font)
        self.assertTrue(panel.font.isEnabled(),
                        "the preset brought a font and left the font box disabled")

        # اتجاه ٢: التلقائي مقفول، والقالب بيحمل خط تلقائي
        panel.auto_font.setChecked(False)
        panel.font.setCurrentIndex(panel.font.findData(real_font))
        self.assertTrue(panel.font.isEnabled(), "the font box stayed disabled with automatic off")
        panel.preset.setCurrentIndex(panel.preset.findData("تلقائي"))
        panel._apply_preset()
        self.assertTrue(panel.auto_font.isChecked(), "the automatic preset did not turn automatic on")
        self.assertFalse(panel.font.isEnabled(),
                         "the automatic preset left the font box enabled")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class OutlineDefaultTest(WorkspaceFixture, unittest.TestCase):
    """غياب سمك الحدود: البانل والحرق بيقروا نفس الرقم من مكان واحد.

    البانل كان بيقول 3 والحرق بيحرق 2، فالرقم اللي على الشاشة مكانش اللي
    بيتحرق، وأي حد يصلّح واحد منهم كان بيسيب التاني.
    """

    def test_a_settings_dict_without_an_outline_shows_what_the_burn_uses(self):
        import re

        import engine
        from subtitles import DEFAULT_OUTLINE

        _engine, window = self.make()
        panel = window.workspace.burn_panel
        settings = {key: value for key, value in panel.settings.items() if key != "outline"}
        panel.settings = settings
        panel._fill()
        shown = panel.outline.currentData()
        burned = re.search(r"Outline=(\d+)", engine.auto_style(settings, "")).group(1)
        self.assertEqual(str(shown), burned,
                         "the panel shows an outline the burn does not use")
        self.assertEqual(int(shown), DEFAULT_OUTLINE)
