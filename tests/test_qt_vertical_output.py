"""The shipped presets are opt-in and don't change existing burn settings."""
import os
from pathlib import Path
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

import delivery_qa
import i18n
from subflow_qt.pages_tools import BurnPage
from test_qt import FakeEngine, wait_until
import vertical_output


class QtVerticalOutputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")

    def make(self, settings):
        engine = FakeEngine()
        page = BurnPage(engine, settings)
        page.show()
        self.addCleanup(page.close)
        self.app.processEvents()
        return engine, page

    def select(self, page, data):
        index = page._preset_index(data)
        self.assertGreaterEqual(index, 0, f"missing preset {data!r}")
        page.preset_box.setCurrentIndex(index)

    def test_shipped_presets_and_restoration(self):
        settings = {"font_size": 27, "position": "Top"}
        _engine, page = self.make(settings)
        orig_style = page.current_style()
        orig_burn = page.current_burn()
        orig_action = page.start_btn.text()
        self.assertTrue(page.crop_warning.isHidden())
        for key, expected in vertical_output.PLATFORMS.items():
            self.select(page, ("vertical", key))
            self.assertEqual(page.current_style()["line_length"], expected.line_length)
            self.assertEqual(page.current_style()["font_size"], expected.size)
            self.assertFalse(page.preset_delete_btn.isEnabled())
        self.assertIn("outside the crop", page.crop_warning.text())
        self.assertIn("For the full frame", page.crop_warning.text())
        self.assertFalse(page.crop_warning.isHidden())
        self.assertIn("vertical", page.start_btn.text().lower())
        self.assertEqual(page.current_burn(), orig_burn)
        self.select(page, "")
        self.assertTrue(page.crop_warning.isHidden())
        self.assertEqual(page.current_style(), orig_style)
        self.assertEqual(page.start_btn.text(), orig_action)
        self.assertEqual(settings, {"font_size": 27, "position": "Top"})

    def test_custom_vertical_preset_can_share_name_with_horizontal_preset(self):
        settings = {"presets": {"Mine": {"font_size": 31}}}
        _engine, page = self.make(settings)
        self.select(page, ("vertical", "tiktok"))
        page.line_box.setValue(12)
        with mock.patch.object(QtWidgets.QInputDialog, "getText", return_value=("Mine", True)):
            page.save_preset()
        self.assertEqual(settings["presets"]["Mine"], {"font_size": 31})
        self.assertEqual(settings["vertical_presets"]["Mine"]["line_length"], 12)
        self.select(page, "Mine")
        self.assertEqual(page.size_box.value(), 31)
        self.select(page, ("custom_vertical", "Mine"))
        self.assertEqual(page.line_box.value(), 12)
        page.delete_preset()
        self.assertEqual(settings["vertical_presets"], {})
        self.assertEqual(page.preset_box.currentData(), ("vertical", "tiktok"))
        self.assertIn("Mine", settings["presets"])

    def test_one_click_exports_vertical_and_qa_sees_rendered_lines(self):
        settings = {"font_size": 27}
        engine, page = self.make(settings)
        video = Path(engine.tmp) / "input.mp4"
        srt = Path(engine.tmp) / "source.srt"
        target = Path(engine.tmp) / "output.mp4"
        for f in (video, srt, target):
            f.write_text("fixture", encoding="utf-8")
        page.set_inputs(str(video), str(srt))
        self.select(page, ("vertical", "reels"))
        page.line_box.setValue(15)
        rows = [[0.0, 1.0, "Line one\nLine two"]]
        engine.burn_vertical = mock.Mock(return_value=(str(target), rows))
        with mock.patch.object(delivery_qa, "check_delivery",
                               return_value={"verdict": delivery_qa.VERDICT_PASS, "checks": []}) as check:
            page.start_btn.click()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
            self.assertEqual(page.last_output, str(target))
            self.assertEqual(engine.burn_vertical.call_count, 1)
            self.assertEqual(engine.burn_vertical.call_args.args[-1]["vertical_platform"], "reels")
            self.assertEqual(check.call_args.kwargs["rendered_rows"], rows)
            self.assertEqual(check.call_args.kwargs["profile"]["cpl_max"], 15)
            page.check_btn.click()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
            self.assertEqual(check.call_count, 2)
        self.assertFalse(getattr(engine, "burn_calls", []))
        self.assertEqual(settings, {"font_size": 27})
