# -*- coding: utf-8 -*-
"""السطر المحجوب ما يوصلش للمشاهد بنص المصدر.

البوابة بتحجب سطر لما ترجمته مش ترجمة (نسخة من المصدر، فاضية، سكربت غلط، قصيرة
أوي). القرار: الملف اللي المستخدم بيفتحه بيفضل فيه نص المصدر على السطر المحجوب،
عشان يشوف إيه اللي محتاج تصليح، والحرق بياخد نسخة السطور المحجوبة فيها فاضية:
المشاهد بيعدي صامت بدل ما يعدي بلغة مش لغته.

المعرفة بتاعة «أنهي سطور محجوبة» بتتكتب جنب الملف اللي اتكتب (blocked.json)،
وبتخص الملف ده بعينه: بصمة الملف جزء من السجل. ملف اتعدّل أو اتبدّل تحت نفس
الاسم سجله ما يبقاش صالح، والحرق بيمشي على الملف زي ما هو - والسبب بيتكتب في
سجل التشغيل. ملف ملهوش سجل خالص بيتحرق زي ما هو من غير كلام: ما كانش ليه
الحماية دي أصلًا.

وكل السطور محجوبة معناها الترجمة فشلت، مش ترجمة فيها فراغات: مفيش حرق، والملف
بيفضل للتصليح، والسبب بيتقال.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402

from test_qt import HAVE_QT  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "long_tr_acceptance_571.srt")
BLOCKED_INDEX = 412
SRC, DST = "tr", "ar"
MARK = "ترجمة رقم %d"


def _empty_for_blocked(models, src, dst, batch, engine=None, progress=None,
                       cancel=None, log=None):
    """السطر المحجوب بيرجع فاضي، والباقي نص عربي بسيط."""
    out = []
    for index, row in enumerate(batch):
        if index == BLOCKED_INDEX:
            out.append([row[0], row[1], ""])
        else:
            out.append([row[0], row[1], MARK % (index + 1)])
    return out


def _empty_everywhere(models, src, dst, batch, engine=None, progress=None,
                      cancel=None, log=None):
    return [[row[0], row[1], ""] for row in batch]


def _empty_first(models, src, dst, batch, engine=None, progress=None,
                 cancel=None, log=None):
    """الصف الأول بس محجوب - الباقي عليه علامة بتفرّقه عن نص المصدر."""
    out = []
    for index, row in enumerate(batch):
        out.append([row[0], row[1], "" if index == 0 else MARK % (index + 1)])
    return out


def _stamp(seconds):
    whole = int(seconds)
    return "00:%02d:%02d,%03d" % (whole // 60, whole % 60, int(round((seconds - whole) * 1000)))


def _cues_in_order(path):
    """نصوص الكروت بترتيبها في الملف، من غير ما نشيل الفاضي."""
    with open(path, encoding="utf-8") as handle:
        raw = handle.read()
    blocks = [block for block in raw.split("\n\n") if block.strip()]
    texts = []
    for block in blocks:
        lines = block.strip("\n").split("\n")
        body = [line for line in lines[2:] if line.strip()]
        texts.append(" ".join(body) if body else " ")
    return texts


def _write_srt(path, rows):
    with open(path, "w", encoding="utf-8") as handle:
        for index, (start, end, text) in enumerate(rows, start=1):
            handle.write("%d\n%s --> %s\n%s\n\n" % (index, _stamp(start), _stamp(end), text))


class BlockedLineBase(unittest.TestCase):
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
        self.lines = []
        self.temp_before = set(self.temp_files())
        self._real_log = engine._vc.log
        engine._vc.log = lambda text: self.lines.append(str(text))
        engine._LAST_TRANSLATE.clear()

    def tearDown(self):
        engine._vc.OUT_DIR = self._real_out
        engine.memory_path = self._real_memory_path
        engine._vc.log = self._real_log
        engine._TM_HANDLE.clear()
        engine._LAST_TRANSLATE.clear()
        shutil.rmtree(self.folder, ignore_errors=True)

    def translate(self, fake=_empty_for_blocked, path=None):
        with patch.object(engine._translate, "translate_rows", fake), \
             patch.object(engine._translate, "translate_rows_with_fallback",
                          side_effect=AssertionError("no repair route in this run")):
            return engine.translate_file(path or self.srt, SRC, DST, "argos",
                                         lambda *a: None, lambda: False)

    def record(self, target):
        path = engine.blocked_record_path(target)
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def temp_files(self):
        """نسخ الحرق المؤقتة اللي اتولدت من التست ده ولسه موجودة."""
        now = {name for name in os.listdir(tempfile.gettempdir())
               if name.startswith("burn-") and name.endswith(".srt")}
        return sorted(now - getattr(self, "temp_before", set()))


class ABlockedLineNeverReachesTheBurn(BlockedLineBase):
    def test_the_editor_file_keeps_the_source_text_and_the_burn_copy_does_not(self):
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1, "nothing was blocked, so the test proves nothing")
        written = engine._subtitles.read_subs(target)
        kept = [index for index, (source_row, written_row)
                in enumerate(zip(self.rows, written))
                if written_row[2] == source_row[2]]
        self.assertTrue(kept, "the editor's file lost the source text on blocked cues")
        source_path, temp, reason = engine.burn_source(target)
        self.assertEqual(reason, "", "the record beside the written file was not usable")
        self.assertTrue(temp and os.path.exists(temp),
                        "no burn copy was built for a file with blocked cues")
        try:
            with open(target, encoding="utf-8") as handle:
                editor_text = handle.read()
            with open(temp, encoding="utf-8") as handle:
                burn_text = handle.read()
            sources = [row[2].strip() for row in self.rows if row[2].strip()]
            self.assertTrue([text for text in sources if text in editor_text],
                            "the editor's file carries no source text at all")
            leaked = [text for text in sources if text in burn_text]
            self.assertEqual(leaked, [],
                             "the burn copy still carries source text: %r" % leaked[:3])
        finally:
            engine._discard(temp)

    def test_the_burn_uses_the_blanked_copy_not_the_editor_file(self):
        target, _count, _blocked = self.translate()
        seen = []

        def fake_burn(video, srt, job, on_status, style, top=False):
            with open(srt, encoding="utf-8") as handle:
                seen.append((srt, handle.read()))
            return "out.mp4"

        with patch.object(engine._vc, "burn_subs", side_effect=fake_burn):
            engine.burn("video.mp4", target, None, lambda *a: None, "style")
        self.assertEqual(len(seen), 1, "the burn did not run exactly once: %r" % (seen,))
        self.assertNotEqual(seen[0][0], target,
                            "the burn used the editor's file, which carries the source text")
        sources = [row[2].strip() for row in self.rows if row[2].strip()]
        leaked = [text for text in sources if text in seen[0][1]]
        self.assertEqual(leaked, [], "source text reached the burn: %r" % (leaked[:3],))

    def test_the_run_names_the_cues_it_blanked(self):
        target, _count, _blocked = self.translate()
        with patch.object(engine, "translate_file", return_value=(target, 0, 1)), \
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

    def _record_every_line(self):
        """ملف كله محجوب: بيتكتب مباشرة، لأن المحرك بيرفض ترجمة كلها فاضية."""
        target = os.path.join(engine._vc.OUT_DIR, "all_blocked.srt")
        rows = engine._subtitles.read_subs(self.srt)[:5]
        engine._subtitles.write_srt(target, rows)
        engine._write_blocked_record(target, rows,
                                     [(index, round(float(row[0]), 3), round(float(row[1]), 3))
                                      for index, row in enumerate(rows)])
        return target

    def test_a_file_with_every_cue_blocked_is_not_burned(self):
        target = self._record_every_line()
        calls = []
        with patch.object(engine, "translate_file", return_value=(target, 0, 1)), \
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
        with self.assertRaises(RuntimeError):
            engine.burn("video.mp4", target, None, lambda *a: None, "style")


class ARecordThatCannotBeTrusted(BlockedLineBase):
    def _recorded(self):
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1)
        return target

    def test_a_valid_record_blanks_only_the_marked_lines(self):
        target = self._recorded()
        record = self.record(target)
        marked = {cue["index"] for cue in record["cues"]}
        source, temp, reason = engine.burn_source(target)
        try:
            self.assertEqual(reason, "")
            self.assertTrue(temp)
            with open(target, encoding="utf-8") as handle:
                before = handle.read().count(" --> ")
            with open(temp, encoding="utf-8") as handle:
                after = handle.read().count(" --> ")
            self.assertEqual(before, after,
                             "blanking changed how many cues the file has")
            # القارئ بيسيب الكارت الفاضي بره، فبنقرا الملف كتل: الكارت اللي
            # اتسجّل محجوب لازم يكون فاضي في مكانه، والباقي زي ما هو.
            copy_cues = _cues_in_order(temp)
            kept_cues = _cues_in_order(target)
            self.assertEqual(len(copy_cues), len(kept_cues),
                             "blanking changed how many cues the file has")
            for index, text in enumerate(copy_cues, start=1):
                if index in marked:
                    self.assertEqual(text.strip(), "",
                                     "line %d is named blocked but still carries text" % index)
                else:
                    self.assertEqual(text, kept_cues[index - 1],
                                     "line %d was not blocked and was changed" % index)
            self.assertEqual(len(self.temp_files()), 1,
                             "no temporary copy was made for the burn")
        finally:
            engine._discard(temp)
        self.assertEqual(self.temp_files(), [], "the temporary copy was left behind")

    def test_an_edited_file_invalidates_the_record_and_burns_as_it_is(self):
        target = self._recorded()
        rows = engine._subtitles.read_subs(target)
        rows[1][2] = "سطر المستخدم بعد الترجمة"
        engine._subtitles.write_srt(target, rows)
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target, "an edited file was burned from a stale record")
        self.assertEqual(temp, "")
        self.assertIn("the file changed since the blocked set was recorded", reason)
        self.assertTrue([line for line in self.lines if "blocked set could not be applied" in line],
                        "the run record did not say the blocked set was not applied: %r" % (self.lines,))

    def test_a_replaced_file_invalidates_the_record_the_same_way(self):
        target = self._recorded()
        rows = engine._subtitles.read_subs(target)
        engine._subtitles.write_srt(target, rows)      # same name, written again
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target)
        self.assertEqual(temp, "")
        self.assertIn("the file changed", reason)

    def test_a_malformed_record_burns_as_it_is_and_says_so(self):
        target = self._recorded()
        with open(engine.blocked_record_path(target), "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target)
        self.assertEqual(temp, "")
        self.assertIn("unreadable", reason)
        self.assertTrue([line for line in self.lines if "blocked set could not be applied" in line])

    def test_a_file_with_no_record_burns_as_it_is_and_says_nothing(self):
        target = self._recorded()
        os.remove(engine.blocked_record_path(target))
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target)
        self.assertEqual(temp, "")
        self.assertEqual(reason, "")
        self.assertEqual([line for line in self.lines if "blocked" in line], [],
                         "a file that never had a record was talked about: %r" % (self.lines,))


class TheRecordDescribesTheFileItBelongsTo(BlockedLineBase):
    """إعادة التقطيع بتقسّم والتوازن بيلم: السجل لازم يوصف الملف النهائي."""

    def _small_file(self, first_text, second_text):
        path = os.path.join(self.folder, "small.srt")
        _write_srt(path, [[1.0, 4.0, first_text], [4.1, 4.6, second_text]])
        return path

    def _blocked_lines_in(self, target):
        """السطور اللي مش ترجمة: العلامة بتفرّقهم عن نص المصدر."""
        rows = engine._subtitles.read_subs(target)
        return [index for index, row in enumerate(rows)
                if not row[2].startswith("ترجمة رقم")]

    def test_a_split_blocked_line_is_recorded_as_two_lines(self):
        long_text = ("This is a long source line that has to be split into more than one "
                     "card because it cannot be read in the time it has on screen at all")
        path = self._small_file(long_text, "short line")
        _write_srt(path, [[1.0, 9.0, long_text], [9.1, 9.6, "short line"]])
        target, _count, blocked = self.translate(fake=_empty_first, path=path)
        self.assertEqual(blocked, 1)
        rows = engine._subtitles.read_subs(target)
        blocked_rows = self._blocked_lines_in(target)
        self.assertGreater(len(blocked_rows), 1,
                           "the blocked line was not split, so the test proves nothing: %r"
                           % ([row[2] for row in rows],))
        record = self.record(target)
        self.assertEqual([cue["index"] - 1 for cue in record["cues"]], blocked_rows,
                         "the record does not name the lines the blocked text landed on")
        for cue in record["cues"]:
            row = rows[cue["index"] - 1]
            self.assertAlmostEqual(float(row[0]), cue["start"], places=3)
            self.assertAlmostEqual(float(row[1]), cue["end"], places=3)

    def test_a_blocked_line_that_would_be_merged_stays_its_own_line(self):
        path = self._small_file("ok", "yes")
        target, _count, blocked = self.translate(fake=_empty_first, path=path)
        self.assertEqual(blocked, 1)
        rows = engine._subtitles.read_subs(target)
        blocked_rows = self._blocked_lines_in(target)
        self.assertEqual(len(blocked_rows), 1,
                         "the blocked line was merged away, so the record cannot name it: %r"
                         % ([row[2] for row in rows],))
        record = self.record(target)
        self.assertEqual([cue["index"] - 1 for cue in record["cues"]], blocked_rows)
        self.assertEqual(rows[blocked_rows[0]][2].strip(), "ok",
                         "the blocked line lost its source text in the editor's file")


class TheRecordNamesRowsThatAreGone(BlockedLineBase):
    def test_a_record_that_names_a_line_the_file_no_longer_has_is_rejected_whole(self):
        """سطر واحد مش موجود = السجل كله مش صالح: مفيش تفضيض جزئي ولا ثقة جزئية."""
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1)
        path = engine.blocked_record_path(target)
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        record["cues"].append({"index": len(engine._subtitles.read_subs(target)) + 5,
                               "start": 1.0, "end": 2.0})
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target, "a partial record was used to blank lines")
        self.assertEqual(temp, "")
        self.assertIn("does not have", reason)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheEditorCarriesTheBlockOnTheRow(BlockedLineBase):
    """الحجب حقيقة على السطر: بيتشال بالكتابة أو بفعل صريح، مش بمقارنة نص."""

    def _recorded(self):
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1)
        return target

    def lineset(self, target):
        from subflow_qt.state import LineSet
        lines = LineSet(engine, target)
        lines.load(target)
        return lines

    def blanked(self, target):
        """أرقام السطور اللي طلعت فاضية في النسخة اللي الحرق بيقراها (من 1)."""
        source, temp, reason = engine.burn_source(target)
        try:
            self.assertEqual(reason, "", "the record was not usable: %s" % reason)
            self.assertTrue(temp)
            return {index for index, text in enumerate(_cues_in_order(temp), start=1)
                    if not text.strip()}
        finally:
            engine._discard(temp)

    def test_a_timing_edit_keeps_the_block(self):
        """تحريك الوقت مش تغيير في الترجمة: الحجب بيفضل."""
        target = self._recorded()
        lines = self.lineset(target)
        blocked = lines.blocked_indexes()
        first = blocked[0]
        # بداية بعد النهاية بتحرّك النهاية معاها، فالصفوف بتتعاد بناؤها: ده
        # المسار اللي بيفقد الحجب لو الحجب مش محمول على السطر نفسه.
        lines.set_time(first, "start", lines.at(first).end - 0.1)
        self.assertTrue(lines.at(first).blocked,
                        "moving the time dropped the block before the save")
        self.assertTrue(lines.save())
        self.assertIn(first + 1, self.blanked(target),
                      "a blocked line stopped being blanked after a timing edit")

    def test_typing_a_translation_clears_the_block(self):
        """اللي بيكتب ترجمة بنفسه معناه إن السطر مش محجوب خلاص."""
        target = self._recorded()
        lines = self.lineset(target)
        first = lines.blocked_indexes()[0]
        lines.set_text(first, "ترجمة كتبها المستخدم")
        self.assertTrue(lines.save())
        self.assertNotIn(first + 1, self.blanked(target),
                         "a line the person translated was still blanked in the burn")

    def test_accepting_the_line_clears_the_block_without_touching_the_text(self):
        """الترجمة الصح اللي هي نفس نص المصدر: فعل واحد بيقول إنها سليمة."""
        target = self._recorded()
        lines = self.lineset(target)
        first = lines.blocked_indexes()[0]
        before = lines.at(first).text
        self.assertEqual(lines.accept_rows([first]), 1)
        self.assertEqual(lines.at(first).text, before,
                         "accepting a line changed its text")
        self.assertTrue(lines.save())
        self.assertNotIn(first + 1, self.blanked(target),
                         "a line the person accepted was still blanked")

    def test_the_save_writes_the_record_the_burn_reads(self):
        """المسار كامل: ترجمة، تعديل، حفظ، حرق - والسجل اللي الحرق بيقراه هو بتاع الحفظ."""
        target = self._recorded()
        lines = self.lineset(target)
        blocked = lines.blocked_indexes()
        self.assertGreaterEqual(len(blocked), 2, "not enough blocked lines to prove anything")
        lines.set_text(blocked[0], "ترجمة المستخدم")
        lines.set_time(blocked[1], "start", lines.at(blocked[1]).start + 0.3)
        self.assertTrue(lines.save())
        record = self.record(target)
        fingerprint = engine._file_fingerprint(target)
        self.assertEqual(record["sha256"], fingerprint["sha256"],
                         "the record the save wrote does not describe the file it saved")
        blanked = self.blanked(target)
        self.assertNotIn(blocked[0] + 1, blanked)
        self.assertIn(blocked[1] + 1, blanked,
                      "a line whose timing moved lost its block")


class TheSplitLineKeepsItsOwnSourceRow(unittest.TestCase):
    """عيب في _reflow: حلقة التقسيم كانت بترجّع فهرس القطعة بدل فهرس الصف."""

    def test_both_pieces_of_a_split_line_point_at_the_same_source_row(self):
        long_text = ("This line is long enough that it has to be split into more than one "
                     "card, and it keeps going so that one card can never hold it all, "
                     "and it still keeps going because that is the whole point of the line")
        rows = [[1.0, 12.0, long_text]]
        pieces, sources = engine._subtitles.reflow_with_source(rows, "arabic")
        self.assertGreater(len(pieces), 1, "the long line was not split: %r" % (pieces,))
        self.assertEqual(sources, [0] * len(pieces),
                         "a piece of the split line claimed a different source row: %r" % (sources,))


class TheTemporaryCopyIsAlwaysCleaned(BlockedLineBase):
    def _ready(self):
        target, _count, _blocked = self.translate()
        self.assertEqual(self.temp_files(), [], "a copy was left behind by the translation")
        return target

    def test_the_copy_is_removed_on_success(self):
        target = self._ready()
        with patch.object(engine._vc, "burn_subs", return_value="out.mp4"):
            engine.burn("video.mp4", target, None, lambda *a: None, "style")
        self.assertEqual(self.temp_files(), [], "the copy survived a successful burn")

    def test_the_copy_is_removed_when_the_burn_is_cancelled(self):
        target = self._ready()
        with patch.object(engine._vc, "burn_subs", side_effect=engine._vc.Cancelled()):
            with self.assertRaises(engine._vc.Cancelled):
                engine.burn("video.mp4", target, None, lambda *a: None, "style")
        self.assertEqual(self.temp_files(), [], "the copy survived a cancelled burn")

    def test_the_copy_is_removed_when_the_burn_fails(self):
        target = self._ready()
        with patch.object(engine._vc, "burn_subs", side_effect=RuntimeError("ffmpeg died")):
            with self.assertRaises(RuntimeError):
                engine.burn("video.mp4", target, None, lambda *a: None, "style")
        self.assertEqual(self.temp_files(), [], "the copy survived a failed burn")

    def test_no_copy_is_made_when_the_burn_is_off(self):
        target, _count, _blocked = self.translate()
        with patch.object(engine, "translate_file", return_value=(target, 0, 1)), \
             patch.object(engine, "has_video_stream", return_value=True), \
             patch.object(engine, "detected_language", return_value=SRC), \
             patch.object(engine, "burn") as never:
            engine.auto_after("video.mp4", self.srt,
                              {"auto_flow": True, "auto_translate_to": DST,
                               "language": SRC, "auto_burn": False},
                              lambda *a: None)
        self.assertFalse(never.called)
        self.assertEqual(self.temp_files(), [], "a copy was made for a run that did not burn")


if __name__ == "__main__":
    unittest.main()
