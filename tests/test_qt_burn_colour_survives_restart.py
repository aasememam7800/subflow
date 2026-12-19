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
        # الإقلاع اللي بعده: بانل جديد من نفس الإعدادات
        from subflow_qt.burnpanel import style_from_settings
        again = style_from_settings(panel.settings)
        self.assertEqual(again["color_label"], chosen,
                         "after a restart the colour is %r, not %r"
                         % (again["color_label"], chosen))
