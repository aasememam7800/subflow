# -*- coding: utf-8 -*-
"""محاولة مكمّلة بتكتب فوق اللي خلص قبلها: نقطة الاستكمال بترجع للذيل.

العيب: `_SavingSegments` بيتبني بالسطور الجديدة بس، ونقطة الاستكمال بتتكتب من
`self.rows` - فالانهيار التاني بيسجّل السطور الجديدة كأنها كل الشغل. المخرج
النهائي بعد كده بيطلع ذيل: أول 500 سطر اتمسحوا من العلامة، والمحاولة اللي بعدها
بتكمّل من 20.

الاختبار بيسأل عن المحتوى، مش عن النداء: بعد انهيار في محاولة مكمّلة، العلامة
لازم تحتوي اللي كان محفوظ **وكمان** الجديد - ولو الحدود دي اتشالت، الأرقام
بتختلف والتست بيفشل.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import resume_marker  # noqa: E402
import video_clean  # noqa: E402


class Segment(object):
    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text
        self.words = []
        self.language = "ar"


class AResumedRunKeepsThePrefix(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.video = os.path.join(self.folder, "talk.mp4")
        with open(self.video, "wb") as handle:
            handle.write(b"\0" * 2048)
        self.settings = {"language": "ar", "timing": False, "denoise": False,
                         "clean_video": False, "model": "small", "engine": "faster"}
        self.saved = [(0.0, 1.0, "first"), (1.0, 2.0, "second"), (2.0, 3.0, "third")]

    def test_the_checkpoint_of_a_resumed_attempt_keeps_the_saved_rows(self):
        written = []

        def capture(video, settings, rows, complete=False, signals=None):
            written.append(list(rows))
            return True

        original = video_clean._save_checkpoint
        video_clean._save_checkpoint = capture
        self.addCleanup(lambda: setattr(video_clean, "_save_checkpoint", original))

        def segments():
            yield Segment(3.0, 4.0, "fourth")
            raise RuntimeError("the model fell over mid-way")

        saving = video_clean._SavingSegments(segments(), self.video, self.settings,
                                             saved_rows=self.saved, saved_signals=[])
        try:
            for segment in saving:
                saving.keep((segment.start, segment.end, segment.text))
        except RuntimeError:
            pass

        self.assertTrue(written, "nothing was checkpointed when the attempt fell over")
        last = written[-1]
        texts = [str(row[2]) for row in last]
        self.assertEqual(["first", "second", "third", "fourth"], texts,
                         "the checkpoint of a resumed attempt did not keep the rows "
                         "the previous attempt had already transcribed")

    def test_the_marker_on_disk_holds_the_prefix_after_a_second_crash(self):
        """العلامة اللي على القرص، مش اللي في الذاكرة."""
        def segments():
            yield Segment(3.0, 4.0, "fourth")
            raise RuntimeError("the model fell over mid-way")

        saving = video_clean._SavingSegments(segments(), self.video, self.settings,
                                             saved_rows=self.saved, saved_signals=[])
        try:
            for segment in saving:
                saving.keep((segment.start, segment.end, segment.text))
        except RuntimeError:
            pass

        marker = resume_marker.read(video_clean.WORK_DIR, self.video)
        rows = resume_marker.rows(marker)
        self.assertEqual(["first", "second", "third", "fourth"],
                         [str(row[2]) for row in rows],
                         "a second crash left a marker that says only the tail was done")
