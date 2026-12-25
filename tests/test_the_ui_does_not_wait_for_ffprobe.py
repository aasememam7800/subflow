# -*- coding: utf-8 -*-
"""قراءة مسار الفيديو بتحصل في خيط الشغل، والشاشة بترجع قبل ما تخلص.

العيب: `start_batch` كان بينادي `engine.has_video_stream` لكل ملف قبل ما
الخيط يبدأ. الدالة دي بتشغّل ffprobe بـ`subprocess.run(..., timeout=30)` على
خيط الواجهة، فملف بطيء أو تالف بيجمّد النافذة لحد ٣٠ ثانية - مرة لكل ملف
في الدفعة - وويندوز بيقول «مش بيستجيب».

السؤال مش «هل الدالة اتنادت» بل «على أنهي خيط»، و«الشاشة رجعت قبل ما
القياس يخلص». التوقيت بيتطبع في رسالة الفشل كتشخيص، والحارس على الهوية.
"""
import threading
import time
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, wait_until

if HAVE_QT:
    from PySide6 import QtCore

from subflow_qt import stages as stage_defs
from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE_BURN
from subflow_qt.strings import tr


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheUiDoesNotWaitForFfprobe(WorkspaceFixture, unittest.TestCase):
    def _start(self, answer, probe_seconds=0.0):
        engine, window = self.make(lang="en")
        # وضع فيه حرق: المرحلة دي هي اللي بتعتمد على إجابة ffprobe
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE_BURN
        seen, finished = [], threading.Event()

        def track(path):
            seen.append((threading.current_thread(), QtCore.QThread.currentThread()))
            time.sleep(probe_seconds)
            finished.set()
            return answer

        engine.video_track = track
        _folder, paths = self.files("one.mp4")
        window.add_paths(paths)
        return engine, window, seen, finished

    def test_start_batch_returns_before_the_probe_has_finished(self):
        _engine, window, seen, finished = self._start(True, probe_seconds=0.6)
        widget_thread = self.app.thread()
        started = time.monotonic()
        self.assertTrue(window.start_batch())
        elapsed = time.monotonic() - started
        still_running = not finished.is_set()

        self.assertTrue(wait_until(self.app, finished.is_set, timeout=15),
                        "the probe never finished, so nothing was measured")
        on_widget = [index for index, (_py, qt) in enumerate(seen) if qt is widget_thread]
        self.assertEqual(
            on_widget, [],
            "engine.video_track ran on the thread that owns the window, which is the "
            "freeze (start_batch returned after %.2fs)" % elapsed)
        self.assertTrue(
            still_running,
            "start_batch waited for ffprobe: it returned after %.2fs with the probe "
            "already finished" % elapsed)

    def _plan_after_the_run(self, answer):
        _engine, window, _seen, _finished = self._start(answer)
        self.assertTrue(window.start_batch())
        entry = window.batch.files[0]
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20),
                        "the run never finished")
        return entry

    def test_a_video_file_keeps_the_burn_stage(self):
        entry = self._plan_after_the_run(True)
        self.assertIs(entry.video_track, True)
        self.assertIn(stage_defs.BURN, entry.pipeline.ids())

    def test_an_audio_file_drops_the_burn_stage(self):
        entry = self._plan_after_the_run(False)
        self.assertIs(entry.video_track, False)
        self.assertNotIn(stage_defs.BURN, entry.pipeline.ids(),
                         "an audio file still shows a burn stage")

    def test_an_unanswerable_probe_is_recorded_as_unknown_not_as_a_video(self):
        """ffprobe ما قدرش يقول: مش «فيه فيديو» ومش «مفيش فيديو»."""
        entry = self._plan_after_the_run(None)
        self.assertIsNone(entry.video_track,
                          "a probe that could not answer was recorded as %r"
                          % (entry.video_track,))
        self.assertIn(stage_defs.BURN, entry.pipeline.ids(),
                      "the burn stage disappeared on a file we know nothing about")
        self.assertEqual(entry.pipeline.get(stage_defs.BURN).result,
                         tr("video_track_unknown"),
                         "the unknown answer is not visible on the stage it affects")


if __name__ == "__main__":
    unittest.main(verbosity=2)
