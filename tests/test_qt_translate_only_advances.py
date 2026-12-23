# -*- coding: utf-8 -*-
"""«ترجمة فقط» بيمشي على الطابور كله، مش بيقف عند أول ملف.

وضع الترجمة بيعمل كل الصفوف RUNNING وبعدين بيبدأ الأول. لما الأول يخلص،
`_translated` بيسجّل النتيجة وبس - مش بينادي اللي بعده. اللي بينادي اللي بعده
هم `_on_task_result` و`_on_task_failed`، ومفيش حاجة موصّلة عليهم. فالصف التاني
بيفضل RUNNING للأبد، و`_on_task_finished` بيرفض يفكّ `busy` لأن فيه صف لسه
شغال: الطابور واقف والزرار مقفول.

الاختبار بيدخل من الباب الحقيقي: `start_batch()` بوضع الترجمة على ملفين عندهم
ترجمة جنبهم، وبيقيس حالة الصفوف بعد ما التشغيل يخلص.
"""
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import test_qt  # noqa: E402
from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402

if HAVE_QT:
    from subflow_qt.queue import DONE, FAILED, RUNNING  # noqa: E402
    from subflow_qt.window import MODE_TRANSLATE  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TranslateOnlyQueueTest(WorkspaceFixture, unittest.TestCase):
    def subtitle_beside(self, clip):
        path = os.path.splitext(clip)[0] + ".srt"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:01,000 --> 00:00:02,000\nhello\n")
        return path

    def run_until(self, window, done, seconds=30):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.processEvents()
            if done():
                return True
            time.sleep(0.02)
        return False

    def test_two_files_both_finish_and_the_window_lets_go(self):
        engine, window = self.make(behavior={}, lang="en")
        folder = tempfile.mkdtemp()
        clips = [test_qt.make_video(folder, "one.mp4"), test_qt.make_video(folder, "two.mp4")]
        for clip in clips:
            self.subtitle_beside(clip)
        window.add_paths(clips)
        window.batch.mode = MODE_TRANSLATE

        self.assertTrue(window.start_batch(), "a started translate-only batch read as a refusal")
        finished = self.run_until(
            window, lambda: all(entry.state == DONE for entry in window.batch.files))
        self.assertTrue(
            finished,
            "translate-only stopped after the first file: states %r, busy %r, "
            "translations run %d"
            % ([entry.state for entry in window.batch.files], window.busy,
               len(getattr(engine, "translated", []))))
        self.assertFalse(window.busy, "the window stayed busy after the queue finished")
        self.every_clip_has_its_own_translation(clips, window)

    def every_clip_has_its_own_translation(self, clips, window):
        """الترجمة نفسها، مش حالة الصف: ملف مكتوب، وبمحتوى بيخص كل فيلم.

        من غير الباب ده الاختبار بيعدّي لو المنتج بطّل يكتب أي ناتج خالص.
        """
        written = []
        for clip, entry in zip(clips, window.batch.files):
            path = entry.translated
            self.assertTrue(path, "a finished row carries no translated file")
            self.assertTrue(os.path.exists(path),
                            "the translated file was never written: %r" % (path,))
            with open(path, encoding="utf-8") as handle:
                body = handle.read()
            stem = os.path.splitext(os.path.basename(clip))[0]
            self.assertIn(stem, body,
                          "the translation does not belong to %s: %r"
                          % (stem, body))
            written.append(body)
        self.assertNotEqual(written[0], written[1],
                            "the second file carries the first file's translation")

    def test_a_file_with_no_subtitle_does_not_stop_the_one_behind_it(self):
        engine, window = self.make(behavior={}, lang="en")
        folder = tempfile.mkdtemp()
        clips = [test_qt.make_video(folder, "one.mp4"), test_qt.make_video(folder, "two.mp4")]
        self.subtitle_beside(clips[1])          # الأول من غير ترجمة، التاني معاه
        window.add_paths(clips)
        window.batch.mode = MODE_TRANSLATE

        self.assertTrue(window.start_batch())
        finished = self.run_until(
            window, lambda: all(entry.state in (DONE, FAILED) for entry in window.batch.files))
        self.assertTrue(
            finished,
            "a file with no subtitle stopped the queue: states %r"
            % ([entry.state for entry in window.batch.files],))
        self.assertEqual(window.batch.files[0].state, FAILED)
        self.assertEqual(window.batch.files[1].state, DONE,
                         "the file behind a failure never ran")


if __name__ == "__main__":
    unittest.main(verbosity=2)
