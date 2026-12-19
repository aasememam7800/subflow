# -*- coding: utf-8 -*-
"""عائلة export: الملفات اللي الشخص طلبها بتتكتب، والفولدر بيفتح عليها.

الصف بيقول: «التصدير بيكتب الملفات اللي الشخص طلبها، والفولدر بيفتح عليها».
الفحص بيمشي على كل عضو (7 أعضاء): كل صيغة بتتصدّر فعلًا وبتتقرا، وكل مدخل
بيفتح المسار اللي اتداله - والفولدر اللي بيتفتح هو فولدر الملف مش حاجة تانية.
"""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.export"]

ARABIC = "السلام عليكم"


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


class ExportFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.out = os.path.join(self.home, "output")
        self.work = os.path.join(self.home, "work")
        os.makedirs(self.out, exist_ok=True)
        os.makedirs(self.work, exist_ok=True)
        self._real = (video_clean.OUT_DIR, video_clean.WORK_DIR, video_clean.APP_DATA,
                      video_clean.load_settings, list(engine._TM_HANDLE))
        video_clean.OUT_DIR = self.out
        video_clean.WORK_DIR = self.work
        video_clean.APP_DATA = os.path.join(self.home, "app")
        os.makedirs(video_clean.APP_DATA, exist_ok=True)
        video_clean.load_settings = lambda: {}
        engine._TM_HANDLE[:] = []
        self.addCleanup(self._restore)

    def _restore(self):
        (video_clean.OUT_DIR, video_clean.WORK_DIR, video_clean.APP_DATA,
         video_clean.load_settings, handles) = self._real
        engine._TM_HANDLE[:] = handles
        for handle in list(engine._TM_HANDLE):
            if handle is not None:
                try:
                    handle.conn.close()
                except Exception:
                    pass

    def subtitle(self, name="episode.srt"):
        path = os.path.join(self.home, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(srt_text([(1.0, 2.5, ARABIC), (3.0, 4.0, "سطر تاني")]))
        return path

    # ---- الأعضاء ----

    def export_subs(self):
        source = self.subtitle()
        wanted = ("vtt", "ass", "ssa", "txt", "docx", "pdf")
        written = {}
        for kind in wanted:
            with self.subTest(kind=kind):
                if kind == "pdf" and not engine.pdf_available():
                    with self.assertRaises(RuntimeError) as caught:
                        engine.export_subs(source, kind)
                    self.assertTrue(str(caught.exception).strip(),
                                    "pdf was refused without saying why")
                    continue
                path, count = engine.export_subs(source, kind)
                self.assertEqual(count, 2)
                self.assertTrue(os.path.exists(path), "%s produced no file" % kind)
                self.assertGreater(os.path.getsize(path), 0)
                written[kind] = path
        self.assertIn("vtt", written)
        with open(written["vtt"], encoding="utf-8") as handle:
            self.assertTrue(handle.read().startswith("WEBVTT"))
        with open(written["txt"], encoding="utf-8") as handle:
            self.assertIn(ARABIC, handle.read())
        with open(written["pdf"], "rb") as handle:
            self.assertTrue(handle.read(5).startswith(b"%PDF"))
        with self.assertRaises(RuntimeError):
            engine.export_subs(source, "flv")

    def export_glossary(self):
        settings = {"glossary_text": "Apple=تفاحة\nPear=كمثرى\n"}
        path = os.path.join(self.home, "glossary.csv")
        count = engine.export_glossary(path, settings)
        self.assertEqual(count, 2)
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("تفاحة", body)
        with self.assertRaises(Exception):
            engine.export_glossary(os.path.join(self.home, "empty.csv"), {"glossary_text": ""})

    def export_tm(self):
        memory = engine.tm_memory()
        self.assertIsNotNone(memory, "the translation memory did not open")
        memory.put("hello", "أهلا", "")
        self.assertGreaterEqual(engine.tm_stats()["entries"], 1)
        path = os.path.join(self.home, "tm.csv")
        count = engine.export_tm(path)
        self.assertEqual(count, 1)
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("hello", body)
        self.assertIn("أهلا", body)

    def outputs_for(self):
        audio = os.path.join(self.work, "audio.wav")
        clean = os.path.join(self.work, "speech_clean.wav")
        vocals = os.path.join(self.work, "sep", "htdemucs", "audio", "vocals.wav")
        os.makedirs(os.path.dirname(vocals), exist_ok=True)
        srt = self.subtitle()
        txt = os.path.join(self.home, "episode.txt")
        burned = os.path.join(self.home, "episode_subtitled.mp4")
        for path in (audio, clean, vocals, txt, burned):
            with open(path, "wb") as handle:
                handle.write(b"x")
        listed = engine.outputs_for(os.path.join(self.home, "episode.mp4"), srt, txt,
                                    extras=[clean], burned=burned)
        kinds = {item["kind"] for item in listed}
        self.assertIn("audio", kinds)
        self.assertIn("vocals", kinds)
        self.assertIn("srt", kinds)
        self.assertIn("txt", kinds)
        self.assertIn("burned", kinds)
        self.assertNotIn("music", kinds, "a file that is not there was listed")
        for item in listed:
            self.assertTrue(os.path.isfile(item["path"]), item["path"])

    def open_folder(self):
        opened = []
        with mock.patch.object(video_clean, "open_folder_path", opened.append):
            engine.open_folder(self.out)
        self.assertEqual(opened, [self.out])

    def reveal(self):
        target = self.subtitle()
        opened = []
        with mock.patch.object(video_clean, "open_folder_path", opened.append):
            engine.reveal(target)
            engine.reveal(self.home)
        self.assertEqual(opened, [self.home, self.home])

    def open_in_subtitle_edit(self):
        target = self.subtitle()
        with mock.patch.object(video_clean, "find_subtitle_edit", lambda: ""):
            said = engine.open_in_subtitle_edit(target)
            self.assertTrue(str(said or "").strip(),
                            "the editor is missing and the app said nothing")
        launched = []

        class FakePopen(object):
            def __init__(self, command, **kwargs):
                launched.append(list(command))

        with mock.patch.object(video_clean, "find_subtitle_edit", lambda: "/opt/SubtitleEdit"):
            with mock.patch.object(video_clean.subprocess, "Popen", FakePopen):
                said = engine.open_in_subtitle_edit(target)
        self.assertEqual(said, "")
        self.assertEqual(launched, [["/opt/SubtitleEdit", target]])

    # ---- الفحص ----

    def test_engine_export_subs(self):
        check_member('family.export', 'engine:export_subs', self.export_subs)

    def test_engine_export_glossary(self):
        check_member('family.export', 'engine:export_glossary', self.export_glossary)

    def test_engine_export_tm(self):
        check_member('family.export', 'engine:export_tm', self.export_tm)

    def test_engine_outputs_for(self):
        check_member('family.export', 'engine:outputs_for', self.outputs_for)

    def test_engine_open_folder(self):
        check_member('family.export', 'engine:open_folder', self.open_folder)

    def test_engine_reveal(self):
        check_member('family.export', 'engine:reveal', self.reveal)

    def test_engine_open_in_subtitle_edit(self):
        check_member('family.export', 'engine:open_in_subtitle_edit', self.open_in_subtitle_edit)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        self.assertEqual(sorted(['engine:export_glossary', 'engine:export_subs', 'engine:export_tm', 'engine:open_folder', 'engine:open_in_subtitle_edit', 'engine:outputs_for', 'engine:reveal']), sorted(members('family.export')))

if __name__ == "__main__":
    unittest.main()
