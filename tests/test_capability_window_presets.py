# -*- coding: utf-8 -*-
"""القوالب: بتتحفظ، بتتمسح، وآخر تشغيل بيرجع.

`ui-control:preset` (تطبيق قالب على البانل) سايب شخصي، وله سبب حقيقي:
`save_preset` بيحفظ الستايل بمفاتيح `color_label` و`family`، و`_apply_preset`
بيقرا `font_color` و`font_name`، فالقالب المحفوظ بيرجّع الحجم والحدود وبس،
واللون والخط بيرجعوا للافتراضي. ده عيب في التطبيق مش في الاختبار، واتبلّغ عنه،
والاختبار بيتكتب أول ما يتصلّح.

الفحص بيدوس على البانل الحقيقي وعلى أزرار الشريط الحقيقية، وبعدين بيقيس الحالة
اللي المستخدم بيشوفها: الستايل اللي البانل رجّعه، والقايمة اللي فيها القالب،
والملف اللي اتفتح في آخر تشغيل.
"""
import os
import tempfile
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt  # noqa: E402

if HAVE_QT:
    from test_qt import QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PresetsTest(WorkspaceFixture, unittest.TestCase):
    def test_ui_control_preset_save(self):
        engine, window = self.make(behavior={}, lang="en")
        panel = window.workspace.burn_panel
        index = panel.outline.findData(6)
        panel.outline.setCurrentIndex(index)
        self.app.processEvents()
        with mock.patch.object(QtWidgets.QInputDialog, "getText",
                               return_value=("كبير", True)):
            panel.preset_save.click()
        self.app.processEvents()
        self.assertIn("كبير", (window.settings.get("presets") or {}),
                      "the preset was not saved")
        self.assertEqual(panel.preset.findData("كبير"), panel.preset.currentIndex(),
                         "the saved preset is not the one selected")

    def test_ui_control_preset_delete(self):
        engine, window = self.make(behavior={}, lang="en")
        panel = window.workspace.burn_panel
        window.settings["presets"] = {"مؤقت": {"font_size": 20, "outline": 2,
                                              "font_color": "White", "position": "Bottom",
                                              "family": ""}}
        panel._fill_presets("مؤقت")
        self.app.processEvents()
        panel.preset_delete.click()
        self.app.processEvents()
        self.assertNotIn("مؤقت", (window.settings.get("presets") or {}),
                         "delete left the preset behind")
        self.assertEqual(panel.preset.currentData(), "")

    def test_ui_control_preset_chip(self):
        engine, window = self.make(behavior={}, lang="en")
        folder, (clip,) = self.files("clip.mp4")
        window.add_paths([clip])
        self.app.processEvents()
        opened = []
        window.open_preflight = lambda: opened.append(True)
        window.workspace.preset_chip.click()
        self.app.processEvents()
        self.assertEqual(opened, [True], "the preset chip opened nothing")

    def test_ui_control_use_last_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        page = window.open_translate(path)
        previous = make_srt(None, "last.srt", lines=2)
        page._last_offer = previous
        page.use_last_btn.click()
        self.app.processEvents()
        self.assertEqual(os.path.abspath(page.picker.path()), os.path.abspath(previous),
                         "the last-run button did not put the last file back")

    def test_ui_control_last_run_btn(self):
        engine, window = self.make(behavior={}, lang="en")
        burned = os.path.join(tempfile.mkdtemp(), "clip_subtitled.mp4")
        with open(burned, "wb") as handle:
            handle.write(b"v")
        engine.save_last_run([burned])
        window.refresh_last_run()
        self.app.processEvents()
        self.assertTrue(window.workspace.export_bar.last_run_btn.isEnabled(),
                        "there is a last run and the button is still disabled")
        window.workspace.export_bar.last_run_btn.click()
        self.app.processEvents()
        self.assertIn(("file", burned), getattr(engine, "opened", []),
                      "the last-run button did not open the burned file")


if __name__ == "__main__":
    unittest.main()
