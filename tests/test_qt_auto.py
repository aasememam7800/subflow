# -*- coding: utf-8 -*-
"""خيارات المعالجة (ضوضاء/فيديو نضيف/صوت لوحده) والخطوات التلقائية بعد التفريغ."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from PySide6 import QtWidgets

import i18n
from subflow_qt import theme
from subflow_qt.window import MainWindow
from test_qt import FakeEngine, wait_until


class AutoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        i18n.set_language("en")
        theme.apply(cls.app, False)

    def make(self, behavior=None, settings=None):
        engine = FakeEngine(behavior or {})
        window = MainWindow(engine, engine.load_settings() if settings is None else settings)
        window.show()
        window.show_page(window.transcribe)
        self.app.processEvents()
        return engine, window.transcribe

    def test_the_three_toggles_are_saved_with_the_engine_keys(self):
        engine, page = self.make()
        page.denoise_cb.setChecked(True)
        page.clean_cb.setChecked(True)
        page.audio_cb.setChecked(False)
        settings = page._collect()
        self.assertTrue(settings["denoise"])
        self.assertTrue(settings["clean_video"])
        self.assertFalse(settings["audio_only"])

    def test_toggles_start_from_saved_settings(self):
        engine, page = self.make(settings={"denoise": True, "clean_video": False,
                                           "audio_only": True, "auto_flow": True})
        self.assertTrue(page.denoise_cb.isChecked())
        self.assertFalse(page.clean_cb.isChecked())
        self.assertTrue(page.audio_cb.isChecked())
        self.assertTrue(page.auto_cb.isChecked())

    def test_auto_language_and_burn_are_off_until_auto_is_on(self):
        engine, page = self.make()
        page.auto_cb.setChecked(False)
        page._sync_auto()
        self.assertFalse(page.auto_lang.isEnabled())
        self.assertFalse(page.auto_burn_cb.isEnabled())
        page.auto_cb.setChecked(True)
        page._sync_auto()
        self.assertTrue(page.auto_lang.isEnabled())
        self.assertTrue(page.auto_burn_cb.isEnabled())

    def test_auto_language_offers_no_translation_first(self):
        engine, page = self.make()
        self.assertEqual(page.auto_lang.itemData(0), "off")
        codes = [page.auto_lang.itemData(i) for i in range(page.auto_lang.count())]
        self.assertIn("ar", codes)
        page.auto_lang.setCurrentIndex(codes.index("ar"))
        settings = page._collect()
        self.assertEqual(settings["auto_translate_to"], "ar")

    def test_worker_runs_the_next_steps_and_the_result_says_so(self):
        engine, page = self.make()
        video = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"\0")
        page.add_paths([video])
        page.auto_cb.setChecked(True)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        self.assertEqual(len(getattr(engine, "auto_calls", [])), 1)
        self.assertTrue(engine.auto_calls[0][2].get("auto_flow"))
        text = page.result_text.text()
        self.assertIn("Burned: video_subtitled.mp4", text)
        self.assertIn("tidied", text)

    def test_next_steps_are_skipped_when_auto_is_off(self):
        engine, page = self.make()
        video = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"\0")
        page.add_paths([video])
        page.auto_cb.setChecked(False)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        self.assertEqual(getattr(engine, "auto_calls", []), [])

    def run_one(self, page):
        video = os.path.join(tempfile.mkdtemp(), "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"\0")
        page.add_paths([video])
        page.auto_cb.setChecked(True)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy(), 8000))
        return video

    def test_a_file_whose_translation_failed_is_not_reported_as_done(self):
        engine, page = self.make({"auto_notes": ["translate"]})
        self.run_one(page)
        self.assertIn("Done without translation", page.list.item(0).text())
        text = page.result_text.text()
        self.assertIn("Done: 0", text)
        self.assertIn("without translation: 1", text)
        self.assertIn("not all of them are complete", text)
        self.assertNotEqual(page.status.text(), "Done")

    def test_both_steps_failing_get_their_own_wording(self):
        engine, page = self.make({"auto_notes": ["translate", "burn"]})
        self.run_one(page)
        self.assertIn("Done without translation or burn", page.list.item(0).text())
        self.assertIn("without translation or burn: 1", page.result_text.text())

    def test_a_clean_file_still_says_done(self):
        engine, page = self.make()
        self.run_one(page)
        self.assertEqual(page.list.item(0).text(), "clip.mp4")
        self.assertEqual(page.status.text(), "Done")

    def test_a_failed_file_is_marked_failed_on_its_own_row(self):
        engine, page = self.make({"clip.mp4": "fail"})
        self.run_one(page)
        self.assertIn("Failed", page.list.item(0).text())
        self.assertIn("failed: 1", page.result_text.text())

    def test_a_suspect_transcript_is_not_plain_done(self):
        engine, page = self.make({"tail": "suspect"})
        self.run_one(page)
        self.assertIn("Done, but check the end of the file",
                      page.list.item(0).text())
        text = page.result_text.text()
        self.assertIn("done but check the end: 1", text)
        self.assertIn("Last line ends at 120 s of 600 s", text)
        self.assertNotEqual(page.status.text(), "Done")

    def test_a_suspect_transcript_keeps_its_skipped_step_visible(self):
        engine, page = self.make({"tail": "suspect", "auto_notes": ["translate"]})
        self.run_one(page)
        text = page.result_text.text()
        self.assertIn("Done, but check the end of the file", text)
        self.assertIn("Done without translation", text)

    def test_a_failed_file_with_a_saved_partial_is_not_counted_as_nothing(self):
        engine, page = self.make({"clip.mp4": "fail_after_srt"})
        self.run_one(page)
        text = page.result_text.text()
        self.assertIn("failed: 1", text)
        self.assertIn("of those, a partial subtitle was saved: 1", text)

    def test_summary_explains_what_was_skipped(self):
        engine, page = self.make()
        page.last_info = {"extras": ["/out/clip_audio.wav", "/out/clip_clean.mp4"],
                          "auto": {"lines": 2, "translated": "", "burned": "",
                                   "notes": ["model", "no_video"]}}
        lines = page._extra_lines()
        self.assertIn("2 line(s) tidied.", lines)
        self.assertIn("Translation skipped: the model is not downloaded.", lines)
        self.assertIn("Audio file, so the burn step was skipped.", lines)
        self.assertTrue(any("clip_audio.wav" in line for line in lines))
        self.assertTrue(any("clip_clean.mp4" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
