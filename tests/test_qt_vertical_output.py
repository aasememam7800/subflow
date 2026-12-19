"""The shipped presets are opt-in and don't change existing burn settings."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from subflow_qt import frozen

# الخرج الرأسي مقفول للمستخدم دلوقتي (subflow_qt/frozen.py). الاختبارات دي
# بتختبر السلوك اللي ورا القفل، فبتفتحه لنفسها؛ الغياب نفسه بيتأكد في
# tests/test_frozen_features.py. الفتح هنا في setUp مش على مستوى الموديول:
# اللي بيتفتح وقت الاستيراد بيفضل مفتوح لباقي الاختبارات في نفس العملية،
# وأي اختبار بعد كده بيتأكد إن القفل مقفول بيسقط - مش عشان هو غلط، عشان
# جاره سابه مفتوح.

import delivery_qa
import engine as real_engine
import i18n
from subflow_qt.pages_tools import BurnPage
from test_qt import FakeEngine, wait_until
import vertical_output
import video_clean


class QtVerticalOutputTest(unittest.TestCase):
    def setUp(self):
        frozen.UNLOCKED.add("vertical_output")

    def tearDown(self):
        frozen.UNLOCKED.discard("vertical_output")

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
        measured = {"Line one": (300, 400), "Line two": (305, 395)}
        engine.burn_vertical = mock.Mock(return_value=(str(target), rows, measured,
                                                       vertical_output.caption_layout(
                                                           vertical_output.preset("reels"))))
        with mock.patch.object(delivery_qa, "check_delivery",
                               return_value={"verdict": delivery_qa.VERDICT_PASS, "checks": []}) as check:
            page.start_btn.click()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
            self.assertEqual(page.last_output, str(target))
            self.assertEqual(engine.burn_vertical.call_count, 1)
            self.assertEqual(engine.burn_vertical.call_args.args[-1]["vertical_platform"], "reels")
            self.assertEqual(check.call_args.kwargs["rendered_rows"], rows)
            self.assertEqual(engine.burn_vertical.call_args.args[-1]["line_length"], 15)
            self.assertEqual(check.call_args.kwargs["rendered_rails"], (245, 835, measured))
            page.check_btn.click()
            self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
            self.assertEqual(check.call_count, 2)
        self.assertFalse(getattr(engine, "burn_calls", []))
        self.assertEqual(settings, {"font_size": 27})

    def test_caption_fit_refuses_once_then_smaller_font_passes_real_export_and_qa(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        clip = root / "source.mp4"
        ffmpeg = video_clean.tool_path("ffmpeg")
        self.assertTrue(ffmpeg and video_clean.tool_path("ffprobe"))
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                        "color=c=black:s=320x180:r=4:d=5", "-c:v", "libx264", str(clip)],
                       check=True, capture_output=True, timeout=60)
        # A wide, indivisible word in a Japanese cue pins the fit to real ink,
        # even when Windows and Linux choose different fallback fonts for kana.
        wide_word = "W" * 6
        wide_pair = " ".join([wide_word] * 2)
        scenarios = (
            ("en", "Quiet birds wait before flying south and leave the empty meadow behind them all."),
            ("ja", "はい " + " ".join([wide_word] * 4)),
        )

        def japanese_ink(style):
            layout = vertical_output.caption_layout(style)
            rail = vertical_output.WIDTH - layout.left - layout.right
            probe = vertical_output.CaptionFitProbe(
                ffmpeg, root, style, layout, lambda args, **kw: subprocess.run(args, check=True, **kw))
            fits = probe([wide_word, wide_pair])
            for candidate in (wide_word, wide_pair):
                self.assertIn(candidate, probe.bounds,
                              f"No caption ink measured at size {layout.size}; rail {rail} px")
            word = probe.bounds[wide_word][1] - probe.bounds[wide_word][0]
            pair = probe.bounds[wide_pair][1] - probe.bounds[wide_pair][0]
            detail = f"size {layout.size}: one word {word} px, pair {pair} px vs rail {rail} px"
            return fits, pair, rail, detail
        for language, cue in scenarios:
            with self.subTest(language=language):
                output = root / f"out-{language}"
                srt = root / f"{language}.srt"
                srt.write_text(f"1\n00:00:00,000 --> 00:00:04,700\n{cue}\n", encoding="utf-8")
                engine, page = self.make({"language": language})
                engine.burn_vertical = real_engine.burn_vertical
                engine.current_family = real_engine.current_family
                page.set_inputs(str(clip), str(srt))
                self.select(page, ("vertical", "tiktok"))
                overflow_detail = ""
                if language == "ja":
                    fits, pair, rail, overflow_detail = japanese_ink(page.current_style())
                    self.assertTrue(fits[wide_word], overflow_detail)
                    self.assertGreater(pair, rail, "Expected overflow, " + overflow_detail)
                    self.assertFalse(fits[wide_pair], "Expected overflow, " + overflow_detail)
                failures = []
                page.runner.failed.connect(failures.append)
                # Don't require this OS image to have the same Japanese font
                # coverage as Windows. Encode, layout and all other QA are real.
                glyphs_pass = delivery_qa._result("glyphs", delivery_qa.HARD, delivery_qa.PASS)
                reports = []

                def record(*args, **kwargs):
                    report = real_check(*args, **kwargs)
                    reports.append(report)
                    return report

                real_check = delivery_qa.check_delivery
                with mock.patch.object(video_clean, "OUT_DIR", str(output)), \
                        mock.patch.object(video_clean, "run_cmd", wraps=video_clean.run_cmd) as encode, \
                        mock.patch.object(delivery_qa, "check_glyphs", return_value=glyphs_pass), \
                        mock.patch.object(delivery_qa, "check_delivery", side_effect=record) as check:
                    page.start_btn.click()
                    self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
                    self.assertEqual(len(failures), 1, overflow_detail)
                    # The exact number can vary with the native fallback font.
                    self.assertRegex(failures[0], r"Cue 1 wraps to [4-9] lines")
                    self.assertIn("this vertical layout fits 3", failures[0])
                    result_text = page.result_text.text()
                    self.assertTrue(result_text.startswith("Export not started:"))
                    self.assertEqual(result_text.count("Cue 1"), 1)
                    self.assertIn("choose a smaller font", result_text)
                    self.assertNotIn("Cue 1", page.status.text())
                    for control in (page.open_dir_btn, page.open_btn, page.check_btn):
                        self.assertTrue(control.isHidden())
                    self.assertFalse([call for call in encode.call_args_list if "-c:v" in call.args[0]])
                    check.assert_not_called()
                    self.assertEqual(page.last_output, "")
                    self.assertFalse(output.exists())

                    # Same text fits at this smaller size and still takes more
                    # than three lines, the old hard-coded QA cap.
                    page.size_box.setValue(34)
                    fit_detail = ""
                    if language == "ja":
                        fits, pair, rail, fit_detail = japanese_ink(page.current_style())
                        self.assertLessEqual(pair, rail, "Expected fit, " + fit_detail)
                        self.assertTrue(fits[wide_pair], "Expected fit, " + fit_detail)
                        print(f"Japanese caption witness: overflow {overflow_detail}; fit {fit_detail}")
                    page.start_btn.click()
                    self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 12000))
                    self.assertEqual(len(failures), 1, fit_detail)
                    self.assertEqual(sum("-c:v" in call.args[0] for call in encode.call_args_list), 1, fit_detail)
                    check.assert_called_once()
                    self.assertTrue(Path(page.last_output).is_file())
                    self.assertFalse(page.open_btn.isHidden())
                    self.assertEqual(reports[0]["verdict"], delivery_qa.VERDICT_PASS)
                    self.assertEqual(reports[0]["profile"]["lines_max"], 5)
                    lines = next(item for item in reports[0]["checks"] if item["id"] == "lines")
                    self.assertIn(lines["value"], (4, 5), fit_detail)
                    self.assertEqual(lines["status"], delivery_qa.PASS)
