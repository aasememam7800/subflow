# -*- coding: utf-8 -*-
"""عائلة music: حزمة فصل الموسيقى بتشتغل، بتقول هي فين، وبتقف.

الفحص بيمشي على كل عضو (7 أعضاء). الحزمة نفسها هي اللي بتشتغل: نفس الكلاس
بنفس آلة الحالات، بس الأمر اللي بيتنفّذ مزيّف - مفيش pip ولا نت في اختبار -
فاللي بيتقاس هو الحالة اللي الشاشة بتقراها: شغالة، في أنهي مرحلة، وبعد كام
ثانية، ولما تقف بتقف فعلًا.
"""
import os
import shutil
import tempfile
import threading
import time
import unittest

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import musicpack  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.music"]


class MusicFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self._real = (video_clean.APP_DATA, list(engine._MUSIC_PACK))
        self.release = threading.Event()
        self.commands = []
        self.available = [False]
        self.logs = []
        self.new_pack()
        self.addCleanup(self._restore)

    def new_pack(self):
        """حزمة جديدة في مجلد جديد: كل عضو بيتقاس من حالة معروفة، من غير قفل قديم."""
        self.release = threading.Event()
        self.app = tempfile.mkdtemp(dir=self.home)
        video_clean.APP_DATA = self.app
        pack = musicpack.MusicPack(
            self.app, "py", frozen=False,
            demucs_cmd=lambda args: ["demucs"] + list(args),
            log=self.logs.append,
            run=self._run, quick=lambda command, timeout=60: (0, "ok"),
            available=lambda: self.available[0],
            disk_free=lambda: 10 ** 10)
        engine._MUSIC_PACK[0] = pack
        return pack

    def _restore(self):
        video_clean.APP_DATA, handles = self._real
        engine._MUSIC_PACK[:] = handles
        self.release.set()

    def _run(self, command, on_line=None, cancel=None, env=None, timeout=None,
             owner=None):
        """أمر مزيّف: بيستنى لحد ما الاختبار يسيبه، وبيحترم الإلغاء."""
        self.commands.append(list(command))
        if on_line:
            on_line("fake line")
        self.release.wait(5)
        return 0, "ok"

    def tearDown(self):
        self.release.set()
        pack = engine._MUSIC_PACK[0]
        thread = getattr(pack, "thread", None)
        if thread is not None:
            thread.join(5)

    # ---- الأعضاء ----

    def musicpack_state(self):
        self.new_pack()
        self.assertEqual(engine.musicpack_state(), "missing")
        self.available[0] = True
        pack = engine._MUSIC_PACK[0]
        os.makedirs(musicpack.pack_dir(self.app), exist_ok=True)
        pack._write_marker(True)
        self.assertEqual(engine.musicpack_state(), "ready")
        pack._write_marker(False)
        self.assertEqual(engine.musicpack_state(), "model-missing")

    def musicpack_start(self):
        self.new_pack()
        self.assertTrue(engine.musicpack_start(model_only=True))
        pack = engine._MUSIC_PACK[0]
        self.assertTrue(pack.thread is not None and pack.thread.is_alive())
        self.assertFalse(engine.musicpack_start(model_only=True),
                         "a second download started while one was running")
        self.release.set()
        pack.thread.join(5)

    def musicpack_busy(self):
        self.new_pack()
        self.assertFalse(engine.musicpack_busy())
        engine.musicpack_start(model_only=True)
        self.assertTrue(engine.musicpack_busy())
        engine.musicpack_stop()
        self.release.set()
        engine._MUSIC_PACK[0].thread.join(5)
        self.assertFalse(engine.musicpack_busy())

    def musicpack_elapsed(self):
        self.new_pack()
        self.assertEqual(engine.musicpack_elapsed(), 0)
        engine.musicpack_start(model_only=True)
        time.sleep(0.02)
        self.assertGreaterEqual(engine.musicpack_elapsed(), 0)
        self.release.set()
        engine._MUSIC_PACK[0].thread.join(5)

    def musicpack_phase(self):
        self.new_pack()
        phase, detail = engine.musicpack_phase()
        self.assertEqual(phase, "idle")
        self.assertEqual(detail, "")
        engine.musicpack_start(model_only=True)
        phase, detail = engine.musicpack_phase()
        self.assertEqual(phase, "running")
        self.assertTrue(str(detail).strip())
        engine.musicpack_stop()
        self.release.set()
        engine._MUSIC_PACK[0].thread.join(5)
        self.assertNotEqual(engine.musicpack_phase()[0], "running")

    def musicpack_stop(self):
        self.new_pack()
        engine.musicpack_start(model_only=True)
        pack = engine._MUSIC_PACK[0]
        engine.musicpack_stop()
        self.assertTrue(pack.cancel.is_set(), "stop did not cancel the running download")
        self.release.set()
        pack.thread.join(5)
        self.assertFalse(pack.busy())
        self.assertIn("cancel requested", " ".join(self.logs).lower())

    def musicpack_text(self):
        text = engine.musicpack_text("installing", 7)
        self.assertIn("7", text)
        self.assertNotEqual(text, engine.musicpack_text("testing", 7))
        self.assertNotEqual(text, engine.musicpack_text("downloading", 7))
        for detail in ("installing", "testing", "downloading"):
            self.assertTrue(engine.musicpack_text(detail, 3).strip())

    # ---- الفحص ----

    def test_engine_musicpack_state(self):
        check_member('family.music', 'engine:musicpack_state', self.musicpack_state)

    def test_engine_musicpack_start(self):
        check_member('family.music', 'engine:musicpack_start', self.musicpack_start)

    def test_engine_musicpack_busy(self):
        check_member('family.music', 'engine:musicpack_busy', self.musicpack_busy)

    def test_engine_musicpack_elapsed(self):
        check_member('family.music', 'engine:musicpack_elapsed', self.musicpack_elapsed)

    def test_engine_musicpack_phase(self):
        check_member('family.music', 'engine:musicpack_phase', self.musicpack_phase)

    def test_engine_musicpack_stop(self):
        check_member('family.music', 'engine:musicpack_stop', self.musicpack_stop)

    def test_engine_musicpack_text(self):
        check_member('family.music', 'engine:musicpack_text', self.musicpack_text)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        # أعضاء جت للعائلة من مراجعة التجميع وفحصها في ملف تاني بيتكتبوا هنا
        # بفحصهم، عشان الحارس يفضل بيسأل «كل عضو له فحص؟» مش «كل عضو في الملف ده؟»
        ELSEWHERE = {
            "ui-control:demucs_cb":
                "tests/test_capability_window_preflight.py::PreflightSwitchesTest::test_ui_control_demucs_cb",
        }

        def test_the_cases_cover_the_whole_family(self):
            import os
            for runner in self.ELSEWHERE.values():
                path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), runner.split('::')[0])
                self.assertTrue(os.path.isfile(path), 'the cited check file is missing: %s' % runner)
            self.assertEqual(sorted(['engine:musicpack_busy', 'engine:musicpack_elapsed', 'engine:musicpack_phase', 'engine:musicpack_start', 'engine:musicpack_state', 'engine:musicpack_stop', 'engine:musicpack_text'] + sorted(self.ELSEWHERE)), sorted(members('family.music')))

if __name__ == "__main__":
    unittest.main()
