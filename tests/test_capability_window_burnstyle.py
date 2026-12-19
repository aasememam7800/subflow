# -*- coding: utf-8 -*-
"""شكل الحرق: الحدود اللي في البانل هي اللي بتتحرق، والهيدر بيفتح ويقفل.

الفحص بيدوس على البانل الحقيقي، وبعدين بيسأل الستايل اللي الحرق بياخده فعلًا
(نفس الدالة اللي `burn_mp4` بتنادي عليها)، وبيتأكد إن كارت المعاينة بيتفتح
ويقفل من زراره.
"""
import os
import tempfile
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt, make_video  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class BurnStyleTest(WorkspaceFixture, unittest.TestCase):
    def test_ui_control_outline(self):
        _engine, window = self.make(behavior={}, lang="en")
        panel = window.workspace.burn_panel
        index = panel.outline.findData(5)
        self.assertGreaterEqual(index, 0)
        panel.outline.setCurrentIndex(index)
        self.app.processEvents()
        style = panel.style()
        self.assertEqual(int(style["outline"]), 5,
                         "the outline on screen is not the outline the burn gets")
        self.assertEqual(int(window.settings.get("outline") or 0), 5,
                         "the outline choice was not kept")

    def test_ui_control_header_btn(self):
        _engine, window = self.make(behavior={}, lang="en")
        panel = window.workspace.lines.preview
        opened = panel.body.isVisible()
        panel.header_btn.click()
        self.app.processEvents()
        self.assertNotEqual(panel.body.isVisible(), opened,
                            "the header button did not open or close the preview card")
        panel.header_btn.click()
        self.app.processEvents()
        self.assertEqual(panel.body.isVisible(), opened,
                         "the header button did not put the card back")


if __name__ == "__main__":
    unittest.main()
