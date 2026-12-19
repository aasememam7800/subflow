# -*- coding: utf-8 -*-
"""اللون اللي المستخدم اختاره بيفضل موجود بعد ما يقفل البرنامج ويفتحه."""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class ColourTest(WorkspaceFixture, unittest.TestCase):
    def test_a_colour_chosen_in_the_panel_is_still_there_next_launch(self):
        # العيب: _changed بيلف على STYLE_KEYS، و style() بيطلع color_label مش
        # font_color، فالإعداد font_color عمره ما اتكتب من نافذة Qt. البانل
        # بيقراه في الإقلاع اللي بعده، فاللون بيرجع للقيمة القديمة في صمت.
        _engine, window = self.make()
        panel = window.workspace.burn_panel
        chosen = next(panel.color.itemData(i) for i in range(panel.color.count())
                      if panel.color.itemData(i) != "White")
        panel.color.setCurrentIndex(panel.color.findData(chosen))
        self.assertEqual(panel.settings.get("font_color"), chosen,
                         "the panel saved %r while the person chose %r"
                         % (panel.settings.get("font_color"), chosen))
        # الإقلاع اللي بعده: بانل جديد حقيقي من نفس الإعدادات، مش دالة مساعدة
        from subflow_qt.burnpanel import BurnSettings
        from PySide6 import QtWidgets
        again = BurnSettings(window.workspace.burn_panel.engine, panel.settings)
        self.addCleanup(again.deleteLater)
        self.assertEqual(again.color.currentData(), chosen,
                         "after a restart the panel opens on %r, not %r"
                         % (again.color.currentData(), chosen))

    def test_every_style_key_has_a_settings_key(self):
        """مفتاح جديد في style() من غير سطر في الخريطة = لون بيضيع في صمت تاني."""
        from subflow_qt.burnpanel import STYLE_SETTINGS
        _engine, window = self.make()
        # المقارنة على اللي _changed بيستهلكه فعلًا: style() من البانل، مش دالة
        # مساعدة على dict فاضي
        produced = set(window.workspace.burn_panel.style())
        self.assertEqual(produced, set(STYLE_SETTINGS),
                         "style() produces %s and the map covers %s"
                         % (sorted(produced), sorted(STYLE_SETTINGS)))
