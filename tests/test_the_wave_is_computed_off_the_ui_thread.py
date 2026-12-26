# -*- coding: utf-8 -*-
"""موجة الكارت بتتحسب على خيط تاني، مش على خيط الواجهة.

الباب: `MainWindow.show_file` بينادي `_load_peaks`، و`_load_peaks` بينادي
`engine.audio_peaks`، و`engine.audio_peaks` بيشغّل ffmpeg على الملف كله.
لو النداء ده رجع على خيط الواجهة، النافذة بتقف مستنية ffmpeg كل ما المستخدم
يفتح ملف - وده بالظبط اللي بند ٧ في ورقة عاصم بيقوله.

الاختبار بيسأل سؤال واحد: على أنهي خيط النداء اتنفّذ. النداء المزيّف بيقف
مكان ffmpeg الحقيقي بتأخير صغير، والهوية هي اللي بتتحاكم، مش الوقت: الهوية
مش بتتغيّر لما الجهاز يبقى بطيء.

اللي الاختبار ما بيقولهوش: إن ffmpeg سريع، ولا إن الحساب بيتلغي لما المستخدم
يقفل الملف - دول في tests/test_cue_peaks_are_bounded_and_cancellable.py.
وما بيقولهوش كمان إن الموجة بتوصل للكارت بشكل صحيح، بس إنها وصلت.

الطفرة اللي بتحوّله أحمر: `_load_peaks` بينادي `self.engine.audio_peaks`
مباشرة بدل ما يحطّه في `work` اللي بيتشغّل في `_spawn_runner`.
"""
import threading
import time
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, wait_until

if HAVE_QT:
    from PySide6 import QtCore


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheWaveIsComputedOffTheUiThread(WorkspaceFixture, unittest.TestCase):
    def test_the_peaks_are_computed_on_a_worker_thread(self):
        engine, window = self.make(lang="en")
        calls = []

        def slow_peaks(path, buckets=220, should_stop=None):
            calls.append((threading.current_thread(), QtCore.QThread.currentThread()))
            time.sleep(0.2)                     # ffmpeg مش فوري
            return [0.5] * buckets

        engine.audio_peaks = slow_peaks
        _folder, paths = self.files("clip.mp4")
        window.add_paths(paths)
        entry = window.batch.files[0]
        entry._peaks = None                     # من غير كاش: النداء لازم يحصل

        widget_thread = self.app.thread()       # الخيط اللي بيملك النافذة
        window._load_peaks(entry)

        self.assertTrue(wait_until(self.app, lambda: calls, timeout=15),
                        "the wave was never computed for the open file")
        on_widget = [index for index, (_py, qt) in enumerate(calls)
                     if qt is widget_thread]
        self.assertEqual(
            on_widget, [],
            "engine.audio_peaks ran on the thread that owns the window, so the "
            "window waits for ffmpeg while the wave is read")
        self.assertTrue(
            all(py is not threading.main_thread() for py, _qt in calls),
            "engine.audio_peaks ran on the main thread, which is the UI thread")
        self.assertTrue(wait_until(self.app, lambda: entry._peaks, timeout=15),
                        "the wave was computed but never reached the card")


if __name__ == "__main__":
    unittest.main(verbosity=2)
