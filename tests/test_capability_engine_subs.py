# -*- coding: utf-8 -*-
"""عائلة subs: كل معرّف في الصف بيتنفّذ من مدخل المحرك، والنتيجة بتتقاس.

الصف بيقول: «ملفات الترجمة بتتحمّل وبتتحفظ من غير ما سطر أو توقيت أو ترميز
يضيع». الفحص هنا بيمشي على كل عضو في الصف (11 عضو) ويثبت سلوكه هو، مش وجود
اسمه: ملف عربي بيتقرا وبيتحفظ وبيتقارن، والتخطيط بيعلن اللي هيتغيّر قبل ما
يتغيّر، والمزامنة بتقول ليه مقفولة.
"""
import os
import shutil
import sys
import tempfile
import unittest

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.subs"]
_real_missing = engine.missing_packages

ARABIC = "السلام عليكم، إزيك النهارده؟"


def srt_text(rows):
    def stamp(seconds):
        millis = int(round(float(seconds) * 1000))
        hours, millis = divmod(millis, 3600000)
        minutes, millis = divmod(millis, 60000)
        secs, millis = divmod(millis, 1000)
        return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)
    out = ""
    for index, (start, end, body) in enumerate(rows, 1):
        out += "%d\n%s --> %s\n%s\n\n" % (index, stamp(start), stamp(end), body)
    return out


class SubtitleFamilySweep(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def path(self, name, body=None, mode="w"):
        target = os.path.join(self.folder, name)
        if body is not None:
            if "b" in mode:
                with open(target, mode) as handle:
                    handle.write(body.encode("utf-8") if isinstance(body, str) else body)
            else:
                with open(target, mode, encoding="utf-8") as handle:
                    handle.write(body)
        return target

    # ---- الأعضاء ----

    def read_subs(self):
        source = self.path("episode.srt", srt_text([
            (1.0, 2.5, ARABIC),
            (3.0, 4.25, "سطر تاني"),
        ]))
        rows = engine.read_subs(source)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(rows[0][0], 1.0, places=3)
        self.assertAlmostEqual(rows[0][1], 2.5, places=3)
        self.assertIn("السلام", rows[0][2])
        self.assertEqual(rows[1][2], "سطر تاني")

    def save_subs(self):
        source = self.path("edit.srt", srt_text([(1.0, 2.0, ARABIC)]))
        rows = engine.read_subs(source)
        rows[0][2] = ARABIC + " وزيادة"
        engine.save_subs(source, rows)
        with open(source, encoding="utf-8") as handle:
            written = handle.read()
        self.assertIn("وزيادة", written)
        again = engine.read_subs(source)
        self.assertEqual(again[0][2], rows[0][2])
        self.assertAlmostEqual(again[0][0], rows[0][0], places=3)
        # الحفظ التاني بيسيب نسخة من اللي كان، عشان غلطة ما تضيعش الملف
        engine.save_subs(source, rows)
        self.assertTrue(os.path.exists(source + ".bak"))
        with open(source + ".bak", encoding="utf-8") as handle:
            self.assertIn("وزيادة", handle.read())
        # vtt برضه بيتحفظ، ومن غير ما يغيّر التوقيت
        vtt = self.path("edit.vtt")
        engine.save_subs(vtt, rows)
        self.assertEqual(engine.read_subs(vtt)[0][2], rows[0][2])

    def render(self):
        self.assertEqual(engine.render("نص عادي"), "نص عادي")
        translated = engine.render(("installed", ()))
        self.assertTrue(translated)
        self.assertNotEqual(translated, "installed")

    def tidy_plan(self):
        rows = [[0.0, 9.0, "سطر طويل جدًا " * 12]]
        plan = engine.tidy_plan(rows, "arabic")
        for key in ("rows", "before", "after", "merged", "split", "retimed", "changed"):
            self.assertIn(key, plan)
        self.assertEqual(plan["before"], 1)
        self.assertEqual(len(plan["rows"]), plan["after"])
        # الخطة هي نفسها اللي التنفيذ بيعمله: المعاينة مش وعد تاني
        self.assertEqual([list(row) for row in plan["rows"]],
                         [list(row) for row in engine.tidy_rows(rows, "arabic")])
        self.assertTrue(plan["changed"])

    def fix_missing(self):
        installed = []
        real_run = engine._vc.run_cmd
        engine._vc.run_cmd = lambda *a, **k: installed.append(a) or ""
        try:
            engine.missing_packages = lambda: []
            self.assertEqual(engine.fix_missing(), "")
            self.assertEqual(installed, [], "nothing was missing and pip still ran")
            engine.missing_packages = lambda: ["pysubs2"]
            frozen = engine._vc.FROZEN
            engine._vc.FROZEN = True
            try:
                with self.assertRaises(RuntimeError) as caught:
                    engine.fix_missing()
                self.assertTrue(str(caught.exception).strip())
                self.assertEqual(installed, [], "a frozen build tried to install")
            finally:
                engine._vc.FROZEN = frozen
        finally:
            engine._vc.run_cmd = real_run
            engine.missing_packages = _real_missing

    def parse_corrections(self):
        text = "# تعليق\nني يان=نيان\nني يان الكبرى=نيان الكبرى\n\nغلط=\n"
        pairs = engine.parse_corrections(text)
        self.assertEqual(pairs, [("ني يان الكبرى", "نيان الكبرى"), ("ني يان", "نيان")])

    def remembered_encoding(self):
        source = self.path("legacy.srt", "x" * 10)
        settings = {}
        self.assertEqual(engine.remembered_encoding(settings, source), "")
        engine.remember_encoding(settings, source, "cp1256")
        self.assertEqual(engine.remembered_encoding(settings, source), "cp1256")
        # نفس الاسم بمحتوى مختلف = سؤال تاني، مش ترميز قديم على ملف جديد
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("y" * 40)
        self.assertEqual(engine.remembered_encoding(settings, source), "")
        engine.remember_encoding(settings, source, "")
        self.assertEqual(engine.remembered_encoding(settings, source), "")

    def sync_available(self):
        real = engine._vc.ffsubsync_available
        try:
            engine._vc.ffsubsync_available = lambda: False
            self.assertFalse(engine.sync_available())
            self.assertTrue(engine.sync_reason())
            engine._vc.ffsubsync_available = lambda: True
            self.assertTrue(engine.sync_available())
            self.assertEqual(engine.sync_reason(), "")
        finally:
            engine._vc.ffsubsync_available = real

    def sync_reason(self):
        real = engine._vc.ffsubsync_available
        try:
            engine._vc.ffsubsync_available = lambda: False
            reason = engine.sync_reason()
            self.assertTrue(reason.strip())
            self.assertIn("ffsubsync", reason)
        finally:
            engine._vc.ffsubsync_available = real

    def sync_with_video(self):
        source = self.path("movie.srt", srt_text([(1.0, 2.0, ARABIC)]))
        video = self.path("movie.mp4", "v", "wb")
        real_available = engine._vc.ffsubsync_available
        real_run = engine._vc.run_cmd
        commands = []

        def fake_run(command, job, **kwargs):
            commands.append(list(command))
            target = command[command.index("-o") + 1]
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(srt_text([(1.5, 2.0, ARABIC)]))
            return ""

        try:
            engine._vc.ffsubsync_available = lambda: False
            with self.assertRaises(RuntimeError) as caught:
                engine.sync_with_video(source, video)
            self.assertIn("ffsubsync", str(caught.exception))
            self.assertEqual(commands, [], "sync ran without the tool it needs")

            engine._vc.ffsubsync_available = lambda: True
            engine._vc.run_cmd = fake_run
            result = engine.sync_with_video(source, video)
            self.assertEqual(result, source + ".synced.srt")
            self.assertTrue(os.path.exists(result))
            self.assertEqual(engine.read_subs(result)[0][2], ARABIC)
            self.assertEqual(len(commands), 1)
            self.assertIn(video, commands[0])
            self.assertIn(source, commands[0])
        finally:
            engine._vc.ffsubsync_available = real_available
            engine._vc.run_cmd = real_run

    # ---- الفحص ----

    def test_engine_read_subs(self):
        check_member('family.subs', 'engine:read_subs', self.read_subs)

    def test_engine_save_subs(self):
        check_member('family.subs', 'engine:save_subs', self.save_subs)

    def test_engine_render(self):
        check_member('family.subs', 'engine:render', self.render)

    def test_engine_tidy_plan(self):
        check_member('family.subs', 'engine:tidy_plan', self.tidy_plan)

    def test_engine_fix_missing(self):
        check_member('family.subs', 'engine:fix_missing', self.fix_missing)

    def test_engine_parse_corrections(self):
        check_member('family.subs', 'engine:parse_corrections', self.parse_corrections)

    def test_engine_remember_encoding(self):
        check_member('family.subs', 'engine:remember_encoding', self.remembered_encoding)

    def test_engine_remembered_encoding(self):
        check_member('family.subs', 'engine:remembered_encoding', self.remembered_encoding)

    def test_engine_sync_available(self):
        check_member('family.subs', 'engine:sync_available', self.sync_available)

    def test_engine_sync_reason(self):
        check_member('family.subs', 'engine:sync_reason', self.sync_reason)

    def test_engine_sync_with_video(self):
        check_member('family.subs', 'engine:sync_with_video', self.sync_with_video)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        # أعضاء جت للعائلة من مراجعة التجميع وفحصها في ملف تاني بيتكتبوا هنا
        # بفحصهم، عشان الحارس يفضل بيسأل «كل عضو له فحص؟» مش «كل عضو في الملف ده؟»
        ELSEWHERE = {
            "ui-control:model_by_language_cb":
                "tests/test_capability_window_preflight.py::PreflightSwitchesTest::test_ui_control_model_by_language_cb",
            "ui-control:precise_cb":
                "tests/test_capability_window_preflight.py::PreflightSwitchesTest::test_ui_control_precise_cb",
        }

        def test_the_cases_cover_the_whole_family(self):
            import os
            for runner in self.ELSEWHERE.values():
                path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), runner.split('::')[0])
                self.assertTrue(os.path.isfile(path), 'the cited check file is missing: %s' % runner)
            self.assertEqual(sorted(['engine:fix_missing', 'engine:parse_corrections', 'engine:read_subs', 'engine:remember_encoding', 'engine:remembered_encoding', 'engine:render', 'engine:save_subs', 'engine:sync_available', 'engine:sync_reason', 'engine:sync_with_video', 'engine:tidy_plan'] + sorted(self.ELSEWHERE)), sorted(members('family.subs')))

if __name__ == "__main__":
    unittest.main()
