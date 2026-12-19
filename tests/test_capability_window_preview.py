# -*- coding: utf-8 -*-
"""المعاينة: الستايل اللي على الشاشة هو اللي بيتحرق، والبانل بيفتح من زراره.

الحجم واللون والخط في بانل الحرق بيتقاسوا بالستايل اللي الحرق بياخده فعلًا
(`BurnSettings.style`)، وزرار الستايل بيتقاس بالبانل اللي بيظهر ويختفي.

سايب شخصي: `ui-control:style` (القايمة الجاهزة) و`ui-control:font_box` (قائمة
الخط في الإعدادات) و`ui-control:play_btn` و`ui-control:render_btn`. الأولى
اسمها متعارض مع دالة `style()` في نفس الكلاس، والتانية بياناتها مش اسم خط،
والتالتين محتاجين ملف ميديا حقيقي شغال على مشغّل الصوت في بيئة الاختبار.
"""
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets
    from subflow_qt.pages import SettingsPage


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PreviewStyleTest(WorkspaceFixture, unittest.TestCase):
    def panel(self):
        _engine, window = self.make(behavior={}, lang="en")
        return window, window.workspace.burn_panel

    def test_ui_control_size(self):
        window, panel = self.panel()
        index = panel.size.count() - 1
        value = int(panel.size.itemData(index))
        panel.size.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(int(panel.style()["font_size"]), value)
        self.assertEqual(int(window.settings.get("font_size") or 0), value)

    def test_ui_control_color(self):
        window, panel = self.panel()
        index = 1
        label = panel.color.itemData(index)
        panel.color.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(panel.style()["color_label"], label)

    def test_ui_control_font(self):
        window, panel = self.panel()
        panel.auto_font.setChecked(False)
        index = min(1, panel.font.count() - 1)
        family = panel.font.itemData(index)
        panel.font.setCurrentIndex(index)
        self.app.processEvents()
        self.assertEqual(panel.style()["family"], family,
                         "the font chosen on the panel is not the font the burn gets")

    def test_ui_control_style_btn(self):
        _engine, window = self.make(behavior={}, lang="en")
        bar = window.workspace.export_bar
        self.assertFalse(window.workspace.burn_panel.isVisible())
        bar.style_btn.click()
        self.app.processEvents()
        self.assertTrue(window.workspace.burn_panel.isVisible(),
                        "the style button did not show the burn panel")
        bar.style_btn.click()
        self.app.processEvents()
        self.assertFalse(window.workspace.burn_panel.isVisible())


if __name__ == "__main__":
    unittest.main()
