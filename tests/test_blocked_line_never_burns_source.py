# -*- coding: utf-8 -*-
"""السطر المحجوب ما يوصلش للمشاهد بنص المصدر.

البوابة بتحجب سطر لما ترجمته مش ترجمة (نسخة من المصدر، فاضية، سكربت غلط، قصيرة
أوي). القرار: الملف اللي المستخدم بيفتحه بيفضل فيه نص المصدر على السطر المحجوب،
عشان يشوف إيه اللي محتاج تصليح، والحرق بياخد نسخة السطور المحجوبة فيها فاضية:
المشاهد بيعدي صامت بدل ما يعدي بلغة مش لغته.

وكل السطور محجوبة معناها الترجمة فشلت، مش ترجمة فيها فراغات: مفيش حرق، والملف
بيفضل للتصليح، والسبب بيتقال.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "long_tr_acceptance_571.srt")
BLOCKED_INDEX = 412
SRC, DST = "tr", "ar"


def _empty_for_blocked(models, src, dst, batch, engine=None, progress=None,
                       cancel=None, log=None):
    """السطر المحجوب بيرجع فاضي، والباقي نص عربي بسيط."""
    out = []
    for index, row in enumerate(batch):
        if index == BLOCKED_INDEX:
            out.append([row[0], row[1], ""])
        else:
            out.append([row[0], row[1], "ترجمة السطر %d" % (index + 1)])
    return out


def _empty_everywhere(models, src, dst, batch, engine=None, progress=None,
                      cancel=None, log=None):
    return [[row[0], row[1], ""] for row in batch]


class ABlockedLineNeverReachesTheBurn(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.srt = os.path.join(self.folder, "input.srt")
        shutil.copyfile(FIXTURE, self.srt)
        self.rows = engine._subtitles.read_subs(FIXTURE)
        self._real_out = engine._vc.OUT_DIR
        engine._vc.OUT_DIR = os.path.join(self.folder, "out")
        os.makedirs(engine._vc.OUT_DIR, exist_ok=True)
        engine._TM_HANDLE.clear()
        self._real_memory_path = engine.memory_path
        engine.memory_path = lambda: os.path.join(self.folder, "tm.sqlite")
        engine._LAST_TRANSLATE.clear()

    def tearDown(self):
        engine._vc.OUT_DIR = self._real_out
        engine.memory_path = self._real_memory_path
        engine._TM_HANDLE.clear()
        burn_copy = engine._LAST_TRANSLATE.get("burn_copy")
        if burn_copy and os.path.exists(burn_copy):
            os.remove(burn_copy)
        engine._LAST_TRANSLATE.clear()
        shutil.rmtree(self.folder, ignore_errors=True)

    def fake_translate(self, blocked_index=BLOCKED_INDEX, every=False):
        """بيمشي بعقد translate_file: بيكتب الملف، وبيبني نسخة الحرق، وبيرجّع العدد."""
        rows = engine._subtitles.read_subs(self.srt)
        blocked = list(range(len(rows))) if every else [blocked_index]
        for index in blocked:
            rows[index][2] = "نص المصدر"
        engine._subtitles.write_srt(self.srt, rows)
        engine._LAST_TRANSLATE.clear()
        engine._LAST_TRANSLATE["blocked"] = blocked
        engine._LAST_TRANSLATE["all_blocked"] = len(blocked) >= len(rows)
        engine._LAST_TRANSLATE["blocked_cues"] = [
            {"index": index + 1, "start": rows[index][0], "end": rows[index][1]}
            for index in blocked]
        if not engine._LAST_TRANSLATE["all_blocked"]:
            handle, path = tempfile.mkstemp(prefix="burn-", suffix=".srt")
            os.close(handle)
            engine._subtitles.write_srt(path, engine.burn_copy_rows(rows, blocked))
            engine._LAST_TRANSLATE["burn_copy"] = path
        return self.srt, len(rows), len(blocked)

    def translate(self, fake=_empty_for_blocked):
        with patch.object(engine._translate, "translate_rows", fake), \
             patch.object(engine._translate, "translate_rows_with_fallback",
                          side_effect=AssertionError("no repair route in this run")):
            return engine.translate_file(self.srt, SRC, DST, "argos",
                                         lambda *a: None, lambda: False)

    def test_the_editor_file_keeps_the_source_text_and_the_burn_copy_does_not(self):
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1, "nothing was blocked, so the test proves nothing")
        written = engine._subtitles.read_subs(target)
        kept = [index for index, (source_row, written_row)
                in enumerate(zip(self.rows, written))
                if written_row[2] == source_row[2]]
        self.assertTrue(kept, "the editor's file lost the source text on blocked cues")
        burn_copy = engine._LAST_TRANSLATE.get("burn_copy")
        self.assertTrue(burn_copy and os.path.exists(burn_copy),
                        "no burn copy was built for a file with blocked cues")
        blanked = engine._LAST_TRANSLATE.get("blocked_cues") or []
        self.assertTrue(blanked, "the blocked cues were not recorded")
        editor_text = open(target, encoding="utf-8").read()
        burn_text = open(burn_copy, encoding="utf-8").read()
        sources = [row[2].strip() for row in self.rows if row[2].strip()]
        self.assertTrue([text for text in sources if text in editor_text],
                        "the editor's file carries no source text at all")
        leaked = [text for text in sources if text in burn_text]
        self.assertEqual(leaked, [],
                         "the burn copy still carries source text: %r" % leaked[:3])

    def test_the_burn_uses_the_blanked_copy_not_the_editor_file(self):
        calls = []
        with patch.object(engine, "translate_file", side_effect=lambda *a, **k: self.fake_translate()), \
             patch.object(engine, "has_video_stream", return_value=True), \
             patch.object(engine, "detected_language", return_value=SRC), \
             patch.object(engine, "burn",
                          side_effect=lambda video, source, *a, **k:
                          calls.append((video, source,
                                        open(source, encoding="utf-8").read())) or "out.mp4"):
            out = engine.auto_after("video.mp4", self.srt,
                                    {"auto_flow": True, "auto_translate_to": DST,
                                     "language": SRC, "auto_burn": True},
                                    lambda *a: None)
        self.assertEqual(len(calls), 1, "the burn did not run exactly once: %r" % (calls,))
        self.assertNotEqual(calls[0][1], self.srt,
                            "the burn used the editor's file, which carries the source text")
        burned = calls[0][2]
        listed = out.get("blocked_cues") or []
        self.assertTrue(listed, "the run record does not name the blanked cues")
        self.assertNotIn("نص المصدر", burned,
                         "the blocked cue's text reached the burn")

    def test_the_run_names_the_cues_it_blanked(self):
        with patch.object(engine, "translate_file", side_effect=lambda *a, **k: self.fake_translate()), \
             patch.object(engine, "has_video_stream", return_value=True), \
             patch.object(engine, "detected_language", return_value=SRC), \
             patch.object(engine, "burn", return_value="out.mp4"):
            out = engine.auto_after("video.mp4", self.srt,
                                    {"auto_flow": True, "auto_translate_to": DST,
                                     "language": SRC, "auto_burn": True},
                                    lambda *a: None)
        self.assertIn("blocked_cues", out.get("notes") or [],
                      "the run record does not say cues were blanked: %r" % (out,))
        listed = out.get("blocked_cues") or []
        self.assertTrue(listed, "the run record does not name the cues")
        for cue in listed:
            self.assertIn("index", cue)
            self.assertIn("start", cue)
            self.assertIn("end", cue)

    def test_a_file_with_every_cue_blocked_is_not_burned(self):
        calls = []
        with patch.object(engine, "translate_file",
                          side_effect=lambda *a, **k: self.fake_translate(every=True)), \
             patch.object(engine, "has_video_stream", return_value=True), \
             patch.object(engine, "detected_language", return_value=SRC), \
             patch.object(engine, "burn",
                          side_effect=lambda *a, **k: calls.append(a) or "out.mp4"):
            out = engine.auto_after("video.mp4", self.srt,
                                    {"auto_flow": True, "auto_translate_to": DST,
                                     "language": SRC, "auto_burn": True},
                                    lambda *a: None)
        self.assertEqual(calls, [], "a file with every cue blocked was burned")
        self.assertEqual(out.get("burned") or "", "")
        self.assertIn("blocked_cues", out.get("notes") or [],
                      "the run did not say everything was blocked: %r" % (out,))
