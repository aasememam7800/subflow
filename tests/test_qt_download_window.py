# -*- coding: utf-8 -*-
"""نافذة التنزيل: النسبة بالبايت، والوقف، والقفل اللي ما بيلغيش الشغل."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402

if HAVE_QT:
    from test_qt import QtCore, QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class DownloadWindowTest(unittest.TestCase):
    def setUp(self):
        import i18n
        i18n.load()
        i18n.set_language("en")
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from subflow_qt.download_window import DownloadWindow
        self.window = DownloadWindow()
        self.addCleanup(self.window.deleteLater)
        self.stops = []
        self.changes = []
        self.window.stopRequested.connect(lambda: self.stops.append(1))
        self.window.changeRequested.connect(lambda: self.changes.append(1))

    def test_the_percentage_is_bytes_not_a_guess(self):
        self.window.begin("C:/models/en-ar.part", total=80 * 1024 * 1024)
        self.window.progress(20 * 1024 * 1024, 80 * 1024 * 1024)
        self.assertIn("20.0 MB", self.window.bytes_line.text())
        self.assertIn("80.0 MB", self.window.bytes_line.text())
        self.assertIn("25%", self.window.bytes_line.text())
        self.assertEqual(25, self.window.bar.value())

    def test_it_shows_where_the_bytes_are_going(self):
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.assertIn("en-ar.part", self.window.path.text())

    def test_a_resumed_download_says_where_it_starts_from(self):
        self.window.begin("C:/models/en-ar.part", total=80 * 1024 * 1024,
                          already=40 * 1024 * 1024)
        self.assertIn("40.0 MB", self.window.state.text())
        self.assertIn("40.0 MB", self.window.bytes_line.text())

    def test_closing_the_window_does_not_cancel_the_download(self):
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.window.progress(500, 1000)
        self.window.close()
        self.assertEqual([], self.stops,
                         "closing the window stopped the download")
        self.assertFalse(self.window.isVisible(), "the window did not close")
        self.assertIn("does not stop", self.window.state.text().lower(),
                      "the window did not say the work carries on")

    def test_the_stop_button_is_the_thing_that_stops(self):
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.window.stop_btn.click()
        self.assertEqual([1], self.stops, "the stop button did not ask for a stop")
        self.assertFalse(self.window.stop_btn.isEnabled(),
                         "stop stayed clickable after it was pressed")
        self.assertIn("Stopping", self.window.state.text())

    def test_change_is_offered_but_not_while_it_is_downloading(self):
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.assertFalse(self.window.change_btn.isEnabled(),
                         "change was offered mid-download")
        self.window.finish()
        self.assertTrue(self.window.change_btn.isEnabled(),
                        "change was not offered once the download ended")
        self.window.change_btn.click()
        self.assertEqual([1], self.changes)

    def test_finishing_fills_the_bar_and_says_done(self):
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.window.progress(1000, 1000)
        self.window.finish()
        self.assertEqual(100, self.window.bar.value())
        self.assertFalse(self.window.stop_btn.isEnabled())

    def test_a_closed_window_keeps_updating(self):
        """القفل بيخبي النافذة بس: الشغل والعدّاد بيكملوا عليها."""
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.window.close()
        self.assertFalse(self.window.isVisible())
        self.window.progress(500, 1000)
        self.assertIn("50%", self.window.bytes_line.text(),
                      "a closed window stopped updating")
        self.assertEqual(50, self.window.bar.value())

    def test_the_percentage_waits_for_the_real_total(self):
        """التقدير مش نسبة: النسبة بتظهر لما التنزيل يقول حجمه الحقيقي."""
        self.window.begin("C:/models/en-ar.part", total=80 * 1024 * 1024,
                          already=40 * 1024 * 1024)
        self.assertIn("40.0 MB", self.window.bytes_line.text())
        self.assertNotIn("%", self.window.bytes_line.text(),
                         "a percentage was printed against the model-size estimate")
        self.assertEqual(0, self.window.bar.value())
        self.window.progress(41 * 1024 * 1024, 82 * 1024 * 1024)
        self.assertIn("50%", self.window.bytes_line.text())

    def test_the_percentage_never_passes_a_hundred(self):
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.window.progress(1200, 1000)
        self.assertIn("100%", self.window.bytes_line.text())
        self.assertNotIn("120%", self.window.bytes_line.text())

    def test_the_window_does_not_take_the_focus(self):
        calls = []
        original = self.window.activateWindow
        self.window.activateWindow = lambda: calls.append(1)
        self.addCleanup(setattr, self.window, "activateWindow", original)
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.assertEqual([], calls,
                         "starting a download pulls the focus out of whatever "
                         "the user is typing in")

    def test_it_is_modeless(self):
        self.window.begin("C:/models/en-ar.part", total=1000)
        self.assertFalse(self.window.isModal(),
                         "the download window is modal: it blocks the rest of the app")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WiringTest(WorkspaceFixture, unittest.TestCase):
    """التنزيل بيفتح نافذته، وقفلها ما بيلغيش الشغل."""

    class Runner(object):
        def __init__(self):
            self.cancelled = 0

        def cancel(self):
            self.cancelled += 1

    def test_starting_a_download_opens_the_window_modeless(self):
        _engine, window = self.make(behavior={}, lang="en")
        runner = self.Runner()
        window._download_start(["en-ar"], runner)
        shown = window._download_window
        self.assertIsNotNone(shown, "no download window was created")
        self.assertTrue(shown.isVisible(), "the download window did not open")
        self.assertFalse(shown.isModal(), "the download window is modal")
        self.assertIn("en-ar", shown.package.text(),
                      "the window does not name the package it is downloading")

    def test_closing_the_download_window_does_not_cancel_the_runner(self):
        _engine, window = self.make(behavior={}, lang="en")
        runner = self.Runner()
        window._download_start(["en-ar"], runner)
        shown = window._download_window
        shown.close()
        self.assertEqual(0, runner.cancelled,
                         "closing the window cancelled the download")
        self.assertFalse(shown.isVisible())

    def test_a_stop_is_not_reported_as_a_finished_download(self):
        """الوقفة ليها حالة نهائية بتقول اللي حصل للملف، ومش بتتقال «خلصت»."""
        _engine, window = self.make(behavior={}, lang="en")
        window._download_start(["en-ar"], self.Runner())
        shown = window._download_window
        shown.stop_btn.click()
        self.assertIn("Stopping", shown.state.text(),
                      "the window does not say it is stopping while it stops")
        window._download_stopped()
        stopped = shown.state.text()
        self.assertNotIn("Stopping", stopped,
                         "the in-progress text stayed after the download had stopped")
        self.assertIn("next attempt", stopped.lower(),
                      "the stopped state does not say what happened to the file: %r"
                      % (stopped,))
        self.assertNotIn("Done", stopped,
                         "a stop was reported as a finished download")
        window._download_finished()
        self.assertEqual(stopped, shown.state.text(),
                         "finishing the runner wrote over the stop text and told the "
                         "user the model is ready when it is not")

    def test_a_stop_does_not_leave_the_bar_saying_finished(self):
        """شريط على ١٠٠٪ معناه خلص: الوقفة بتقفله قبل كده."""
        _engine, window = self.make(behavior={}, lang="en")
        window._download_start(["en-ar"], self.Runner())
        shown = window._download_window
        shown.progress(1000, 1000)
        self.assertEqual(100, shown.bar.value())
        window._download_stopped()
        self.assertLess(shown.bar.value(), 100,
                        "the bar still said the download had finished after a stop")

    def test_the_caption_shows_the_models_directory_not_the_package(self):
        """"بيتنزّل في" بيوعد بمكان: القيمة لازم تكون المكان، والاسم سطره لوحده."""
        engine, window = self.make(behavior={}, lang="en")
        engine.models_dir = lambda: "C:/Users/someone/AppData/Roaming/SubFlow/models"
        window._download_start(["en-ar"], self.Runner())
        shown = window._download_window
        self.assertIn("models", shown.path.text(),
                      "the caption promises a destination and the value is not one")
        self.assertNotEqual("en-ar", shown.path.text(),
                            "the package name is sitting under a caption about a path")
        self.assertEqual("en-ar", shown.package.text(),
                         "the package name is not in the line that names the package")

    def test_a_hidden_window_still_reports_success(self):
        """نافذة مقفولة ما بتاكلش رسالة النجاح ولا بتفضل على حالة «مكمل»."""
        _engine, window = self.make(behavior={}, lang="en")
        window._download_start(["en-ar"], self.Runner())
        shown = window._download_window
        shown.close()
        self.assertFalse(shown.isVisible())
        window._models_ready()
        said = window.workspace.lines.strip_text.text()
        self.assertIn("installed", said.lower(),
                      "a hidden download window lost the success message: %r" % (said,))
        window._download_finished()
        self.assertTrue(shown.is_terminal(),
                        "a hidden window was left saying the work carries on after it finished")

    def test_each_package_counts_from_zero_and_the_window_names_it(self):
        """العدّاد والشريط بيتكلموا عن الحزمة اللي بتتنزّل دلوقتي، مش عن مجموع."""
        _engine, window = self.make(behavior={}, lang="en")
        # من غير تشغيل عامل حقيقي: العدّاد هنا هو اللي بنبعته، مش تيك من المحرك
        window._download_start(["en-ar", "ar-en"], self.Runner())
        signals = window._download_bytes_signals().read
        signals.emit("en-ar", 80 * 1024 * 1024, 100 * 1024 * 1024)
        self.app.processEvents()
        shown = window._download_window
        self.assertEqual(80, shown.bar.value())
        self.assertEqual("en-ar", shown.package.text(),
                         "the window does not name the package it is counting")
        signals.emit("ar-en", 10 * 1024 * 1024, 50 * 1024 * 1024)
        self.app.processEvents()
        self.assertEqual(20, shown.bar.value(),
                         "the second package did not start its own count")
        self.assertEqual(10 * 1024 * 1024, shown._read,
                         "the counter kept the previous package's bytes")
        self.assertEqual("ar-en", shown.package.text(),
                         "the window still names the package it finished")

    def test_the_window_opens_on_what_is_already_on_disk(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.model_download_state = lambda pair: {"bytes": 40 * 1024 * 1024,
                                                     "total": 80 * 1024 * 1024}
        window._download_start(["en-ar"], self.Runner())
        shown = window._download_window
        self.assertIn("40.0 MB", shown.state.text(),
                      "the window did not say it is resuming from the bytes on disk")
        self.assertIn("40.0 MB", shown.bytes_line.text())

    def test_progress_reaches_the_window_through_a_signal(self):
        import inspect
        _engine, window = self.make(behavior={}, lang="en")
        # من غير تشغيل عامل: التيك اللي بيوصل هنا هو اللي بنبعته، مش تيك المحرك
        window._download_start(["en-ar"], self.Runner())
        signals = getattr(window, "_download_bytes", None) or window._download_bytes_signals()
        self.assertIsNotNone(signals, "the byte counter is not routed through a signal")
        signals.read.emit("en-ar", 50 * 1024 * 1024, 100 * 1024 * 1024)
        self.app.processEvents()
        shown = window._download_window
        self.assertIn("50.0 MB", shown.bytes_line.text(),
                      "a byte update emitted as a signal never reached the window")
        source = inspect.getsource(window.download_translation_models)
        self.assertNotIn("_download_progress(", source,
                         "the download thread still calls the widget directly")

    def test_two_pairs_do_not_prime_the_counter_with_their_sum(self):
        """العدّاد جاي لكل زوج لوحده: بدايته بمجموع الاتنين بتنط بيه لورا."""
        engine, window = self.make(behavior={}, lang="en")
        engine.model_download_state = lambda pair: {"bytes": 40 * 1024 * 1024,
                                                     "total": 80 * 1024 * 1024}
        window._download_start(["en-ar", "ar-en"], self.Runner())
        shown = window._download_window
        self.assertEqual(0, shown._read,
                         "the counter started at the sum of both pairs' bytes")
        self.assertNotIn("80.0 MB", shown.bytes_line.text())

    def test_the_stop_button_asks_the_runner_to_cancel(self):
        _engine, window = self.make(behavior={}, lang="en")
        runner = self.Runner()
        window._download_start(["en-ar"], runner)
        window._download_window.stop_btn.click()
        self.assertEqual(1, runner.cancelled,
                         "the stop button did not reach the runner")


if __name__ == "__main__":
    unittest.main(verbosity=2)
