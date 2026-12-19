# -*- coding: utf-8 -*-
"""المعاينة: الستايل اللي على الشاشة هو اللي بيتحرق، والبانل بيفتح من زراره.

الحجم واللون والخط في بانل الحرق بيتقاسوا بالستايل اللي الحرق بياخده فعلًا
(`BurnSettings.style`)، وزرار الستايل بيتقاس بالبانل اللي بيظهر ويختفي.

سايب شخصي: `ui-control:style` (القايمة الجاهزة) و`ui-control:font_box` (قائمة
الخط في الإعدادات) و`ui-control:play_btn` و`ui-control:render_btn`. الأولى
اسمها متعارض مع دالة `style()` في نفس الكلاس، والتانية بياناتها مش اسم خط،
والتالتين محتاجين ملف ميديا حقيقي شغال على مشغّل الصوت في بيئة الاختبار.
"""
import os
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
from test_qt import HAVE_QT, WorkspaceFixture, make_srt  # noqa: E402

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


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PlayerPlayButtonTest(WorkspaceFixture, unittest.TestCase):
    """زرار التشغيل: بيبدّل بين تشغيل وإيقاف، والزرار بيقول الحالة."""

    def test_ui_control_play_btn(self):
        from subflow_qt.media import PlayerCard
        engine, window = self.make(behavior={}, lang="en")
        card = PlayerCard()
        calls = []
        card.surface.play = lambda: calls.append("play") or True
        card.surface.pause = lambda: calls.append("pause") or True
        seen = []
        card.playToggled.connect(seen.append)
        card.play_btn.click()
        self.app.processEvents()
        self.assertTrue(card.playing, "the play button did not start playing")
        self.assertEqual(card.play_btn.text(), "\u23f8", "the button did not show that it is playing")
        card.play_btn.click()
        self.app.processEvents()
        self.assertFalse(card.playing, "the play button did not stop playing")
        self.assertEqual(card.play_btn.text(), "\u25b6")
        self.assertEqual(calls, ["play", "pause"])
        self.assertEqual(seen, [True, False])


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class CueRenderButtonTest(WorkspaceFixture, unittest.TestCase):
    """زرار الكادر: بيشتغل بس لما فيه سطر وفيديو، وبيرسم السطر المختار بنفس الستايل."""

    def panel(self):
        from subflow_qt.cuepreview_panel import CuePreviewPanel
        from subflow_qt.state import LineSet
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=2)
        lines = LineSet(engine)
        lines.load(path)
        lines.selected = 1
        video = os.path.join(os.path.dirname(path), "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"\x00")
        panel = CuePreviewPanel(engine, lines, window.settings)
        panel.video = video
        panel.burn_style_provider = lambda: {"style": {"font_size": 44, "position": "Top"}, "top": True}
        return panel

    def test_ui_control_render_btn(self):
        panel = self.panel()
        started = []
        panel.runner.start = lambda job, on_error=None: started.append(job)
        panel._sync()
        self.assertTrue(panel.render_btn.isEnabled(), "the render button stayed disabled with a cue and a video")
        panel.render_btn.click()
        self.app.processEvents()
        self.assertEqual(len(started), 1, "the render button started nothing")
        panel.runner.is_running = lambda: True
        panel._sync()
        self.assertFalse(panel.render_btn.isEnabled(), "the button stayed live while a render was running")
