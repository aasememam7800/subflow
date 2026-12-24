# -*- coding: utf-8 -*-
"""إضافة ملفات للطابور ما بتشغّلش ffprobe على خيط الواجهة.

الباب: «إضافة ملفات» / السحب (كلهم بيروحوا لـ`MainWindow.add_paths`).
كل ملف كان بيتقاس مرتين على خيط الواجهة: مرة في `add_paths` نفسها، ومرة
تانية جوّه `batch.estimate` اللي بينادي `video_hours` من الأول. عشرين ملف
يعني أربعين ffprobe، والنافذة واقفة طول ما هما بيجرّوا.

الاختبار بيسأل سؤالين: على أنهي خيط القياس بيحصل، وهل `add_paths` رجعت قبل
ما القياس يخلص. القياس بيرجّع بعد تأخير صغير بيقف مكان ffprobe الحقيقي.
"""
import os
import threading
import time
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, wait_until


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class AddedFileProbeRunsOffTheUiThread(WorkspaceFixture, unittest.TestCase):
    def test_adding_files_does_not_probe_them_on_the_ui_thread(self):
        engine, window = self.make(lang="en")
        threads = []

        def slow_hours(path):
            threads.append(threading.current_thread())
            time.sleep(0.2)                 # ffprobe مش فوري
            return 0.5

        engine.video_hours = slow_hours
        folder, paths = self.files("one.mp4", "two.mp4", "three.mp4")

        started = time.monotonic()
        window.add_paths(paths)
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, 0.5,
                        "add_paths took %.2fs for three files, so the window "
                        "waited for the probes" % elapsed)
        self.assertTrue(wait_until(self.app, lambda: len(threads) >= 3, timeout=15),
                        "the measurement never finished for all three files")
        self.assertTrue(
            all(thread is not threading.main_thread() for thread in threads),
            "engine.video_hours ran on the UI thread, which is the freeze")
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
