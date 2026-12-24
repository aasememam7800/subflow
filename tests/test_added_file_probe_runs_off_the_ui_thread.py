# -*- coding: utf-8 -*-
"""إضافة ملفات للطابور ما بتشغّلش ffprobe على خيط الواجهة.

الباب: «إضافة ملفات» / السحب (كلهم بيروحوا لـ`MainWindow.add_paths`).
كل ملف كان بيتقاس مرتين على خيط الواجهة: مرة في `add_paths` نفسها، ومرة
تانية جوّه `batch.estimate` اللي بينادي `video_hours` من الأول. عشرين ملف
يعني أربعين ffprobe، والنافذة واقفة طول ما هما بيجرّوا.

الاختبار بيسأل سؤال واحد: على أنهي خيط القياس بيحصل. القياس بيرجّع بعد تأخير
صغير بيقف مكان ffprobe الحقيقي.

الحارس كان بيسأل سؤال تاني: «`add_paths` رجعت في أقل من ٠.٥ ثانية». ده قياس
وقت على رَنَّر مشغول، وبيفشل لما الجهاز يبقى مزنوق مش لما الكود يبوظ - وحارس
بيفشل لأسباب ملهاش علاقة بالكود بيتشال بعد تالت مرة حد يشوفه حمرا. السؤال
الحقيقي هو الهوية: القياس اتنفّذ على خيط تاني غير الخيط اللي بيملك النافذة.
ده مش بيتغيّر مهما كان الرَنَّر بطيء. الوقت بيتطبع في رسالة الفشل كتشخيص بس.
"""
import os
import threading
import time
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, wait_until

if HAVE_QT:
    from PySide6 import QtCore


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class AddedFileProbeRunsOffTheUiThread(WorkspaceFixture, unittest.TestCase):
    def test_adding_files_does_not_probe_them_on_the_ui_thread(self):
        engine, window = self.make(lang="en")
        threads = []

        def slow_hours(path):
            threads.append((threading.current_thread(), QtCore.QThread.currentThread()))
            time.sleep(0.2)                 # ffprobe مش فوري
            return 0.5

        engine.video_hours = slow_hours
        folder, paths = self.files("one.mp4", "two.mp4", "three.mp4")

        widget_thread = self.app.thread()   # الخيط اللي بيملك النافذة
        started = time.monotonic()
        window.add_paths(paths)
        elapsed = time.monotonic() - started
        probed_at_return = len(threads)

        self.assertTrue(wait_until(self.app, lambda: len(threads) >= 3, timeout=15),
                        "the measurement never finished for all three files")
        on_widget = [index for index, (_py, qt) in enumerate(threads)
                     if qt is widget_thread]
        self.assertEqual(
            on_widget, [],
            "engine.video_hours ran on the thread that owns the window, which is "
            "the freeze (add_paths returned after %.2fs, %d of 3 probes had run by "
            "then)" % (elapsed, probed_at_return))
        self.assertTrue(
            all(py is not threading.main_thread() for py, _qt in threads),
            "engine.video_hours ran on the main thread, which is the UI thread")
        self.assertTrue(wait_until(
            self.app,
            lambda: all(entry.duration == 1800.0 for entry in window.batch.files),
            timeout=15),
            "the measured duration never reached the queue: %r"
            % [(entry.name, entry.duration) for entry in window.batch.files])

    def test_each_added_file_is_probed_once_not_twice(self):
        """نفس السبب: القياس التاني كان جوّه `batch.estimate`."""
        engine, window = self.make(lang="en")
        seen = []

        def hours(path):
            seen.append(path)
            return 0.5

        engine.video_hours = hours
        _folder, paths = self.files("one.mp4", "two.mp4")
        window.add_paths(paths)
        self.assertTrue(wait_until(self.app, lambda: len(seen) >= 2, timeout=15))
        for _ in range(20):
            self.app.processEvents()
        self.assertEqual(sorted(seen), sorted(paths),
                         "each added file was probed more than once: %r" % (seen,))

    def test_the_expected_time_follows_the_measured_length(self):
        """الحارس: الطول المقاس بيتحوّل لوقت متوقع بره الخيط، بنفس المعدل المقاس.

        الحالة دي بتعدّي على الكود القديم كمان (كان بيحسبه متزامن)، فقيمتها
        إنها بتمنع الإصلاح من إنه يسيّب الوقت المتوقع صفر أو يغيّر المعادلة.
        المعدل هنا مقاس من تشغيل خلص (٦٠ ثانية صوت في ٣٠ ثانية شغل)، مش الرقم
        الثابت اللي كان مكتوب بالإيد.
        """
        engine, window = self.make(lang="en")
        engine.video_hours = lambda path: 0.5
        window.batch.record_rate(60.0, 30.0)
        _folder, paths = self.files("one.mp4")
        window.add_paths(paths)
        entry = window.batch.files[0]
        self.assertTrue(wait_until(self.app, lambda: entry.expected > 0, timeout=15),
                        "the expected run time never came back from the measurement")
        self.assertAlmostEqual(entry.expected, 1800.0 / 2.0, delta=90.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
