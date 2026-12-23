# -*- coding: utf-8 -*-
"""السطر المحجوب ما يوصلش للمشاهد بنص المصدر.

البوابة بتحجب سطر لما ترجمته مش ترجمة (نسخة من المصدر، فاضية، سكربت غلط، قصيرة
أوي). القرار: الملف اللي المستخدم بيفتحه بيفضل فيه نص المصدر على السطر المحجوب،
عشان يشوف إيه اللي محتاج تصليح، والحرق بياخد نسخة السطور المحجوبة فيها فاضية:
المشاهد بيعدي صامت بدل ما يعدي بلغة مش لغته.

المعرفة بتاعة «أنهي سطور محجوبة» حقيقة على السطر في مستند الترجمة اللي جنب
الملف (`<file>.srt.edits.json`، editor_document)، مش ملف تاني جنبه ومش باراميتر
لازم كل مسار حفظ يفتكر يمرره. المستند بيسافر مع الملف في كل حفظ بيعدي عليه،
فالحفظ من صفحة المحرر ومن المحرر السريع ومن تصدير الدفعة كلهم بيحملوه.

المستند اللي ما بيوصفش الملف ده ما بيتصدقش كله: سطر محجوب اتغيّر نصه من بره،
أو عدد سطور مختلف، معناه مفيش تفضيض جزئي - والسبب بيتكتب في سجل التشغيل مرة
واحدة. ملف ملهوش مستند خالص بيتحرق زي ما هو من غير كلام: ما كانش ليه الحماية
دي أصلًا.

وكل السطور محجوبة معناها الترجمة فشلت، مش ترجمة فيها فراغات: مفيش حرق، والملف
بيفضل للتصليح، والسبب بيتقال.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import editor_document  # noqa: E402
import engine  # noqa: E402

from test_qt import HAVE_QT  # noqa: E402

BLOCKED_INDEX = 5
# ملف صغير عن قصد: كل تست هنا بيترجم الملف كله، والـ571 سطر بتوع الـfixture
# كانوا بيخلّوا الملف يعدّي مهلة الـ300 ثانية على ويندوز (شرد 2، 23 ديسمبر).
ROWS = 12
SRC, DST = "tr", "ar"
MARK = "ترجمة رقم %d"


def _empty_for_blocked(models, src, dst, batch, engine=None, progress=None,
                       cancel=None, log=None):
    """السطر المحجوب بيرجع فاضي، والباقي نص عربي بسيط."""
    out = []
    for index, row in enumerate(batch):
        # سطرين ورا بعض محجوبين: تستات الحفظ بتقارن أكتر من سطر، وواحد لوحده
        # كان بيخلي المقارنة تدور على نفسها.
        if index in (BLOCKED_INDEX, BLOCKED_INDEX + 1):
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
    blocks = [block for block in raw.replace("\r\n", "\n").split("\n\n") if block.strip()]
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
        _write_srt(self.srt, [[float(index), float(index) + 0.9, "source line %d" % (index + 1)]
                              for index in range(ROWS)])
        self.rows = engine._subtitles.read_subs(self.srt)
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

    def document(self, target):
        """مستند الترجمة اللي جنب الملف، زي ما الحرق والمحرر بيقروه."""
        document = editor_document.load_sidecar(target)
        self.assertIsNotNone(document, "the translation left no document beside the file")
        return document

    def blocked(self, target):
        """أرقام السطور المحجوبة في المستند (من الصفر)."""
        return self.document(target).blocked()

    def temp_files(self):
        """نسخ الحرق المؤقتة اللي اتولدت من التست ده ولسه موجودة."""
        now = {name for name in os.listdir(tempfile.gettempdir())
               if name.startswith("burn-") and name.endswith(".srt")}
        return sorted(now - getattr(self, "temp_before", set()))

    def blanked(self, target):
        """أرقام السطور اللي طلعت فاضية في النسخة اللي الحرق بيقراها (من 1)."""
        source, temp, reason = engine.burn_source(target)
        try:
            self.assertEqual(reason, "", "the record was not usable: %s" % reason)
            if not temp:
                # مفيش سطر محجوب: مفيش نسخة، والحرق بيقرا الملف زي ما هو
                return set()
            return {index for index, text in enumerate(_cues_in_order(temp), start=1)
                    if not text.strip()}
        finally:
            engine._discard(temp)


class ABlockedLineNeverReachesTheBurn(BlockedLineBase):
    def test_the_editor_file_keeps_the_source_text_and_the_burn_copy_does_not(self):
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1, "nothing was blocked, so the test proves nothing")
        written = [row[2].strip() for row in engine._subtitles.read_subs(target)]
        sources = [row[2].strip() for row in self.rows]
        kept = [text for text in sources if text in written]
        self.assertTrue(kept, "the editor's file lost the source text on blocked cues")
        source_path, temp, reason = engine.burn_source(target)
        self.assertEqual(reason, "", "the document beside the written file was not usable")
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
        rows = engine._subtitles.read_subs(target)
        for number in listed:
            self.assertIsInstance(number, int)
            self.assertTrue(1 <= number <= len(rows),
                            "the run record names a line the file does not have: %r" % (number,))

    def _all_blocked_file(self):
        """ملف كله محجوب: بيتكتب مباشرة، لأن المحرك بيرفض ترجمة كلها فاضية."""
        target = os.path.join(engine._vc.OUT_DIR, "all_blocked.srt")
        rows = engine._subtitles.read_subs(self.srt)[:5]
        engine._subtitles.write_srt(target, rows)
        document = editor_document.Document.from_rows(rows)
        document.target_file = target
        document.set_blocked(range(len(rows)))
        self.assertTrue(editor_document.save_sidecar(document, target))
        return target

    def test_a_file_with_every_cue_blocked_is_not_burned(self):
        target = self._all_blocked_file()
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


class TheBlockTravelsInTheTranslationDocument(BlockedLineBase):
    """الحجب حقيقة على السطر في مستند الترجمة، مش ملف تاني جنبه."""

    def test_the_translation_records_the_block_in_the_document_it_already_writes(self):
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1)
        self.assertTrue(os.path.exists(editor_document.sidecar_path(target)),
                        "the translation wrote no document beside the file")
        self.assertFalse(os.path.exists(str(target) + ".blocked.json"),
                         "a second record beside the file can disagree with the document")
        written = engine._subtitles.read_subs(target)
        marked = set(self.blocked(target))
        self.assertGreaterEqual(len(marked), blocked,
                                "fewer lines are marked than the run reported blocked")
        for index in marked:
            self.assertFalse(written[index][2].startswith("ترجمة رقم"),
                             "line %d is marked blocked but carries a translation" % (index + 1))

    def test_a_valid_record_blanks_only_the_marked_lines(self):
        target, _count, _blocked = self.translate()
        marked = {index + 1 for index in self.blocked(target)}
        self.assertTrue(marked)
        source, temp, reason = engine.burn_source(target)
        try:
            self.assertEqual(reason, "")
            self.assertTrue(temp)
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

    def test_a_blocked_row_edited_in_the_file_rejects_the_whole_record(self):
        target, _count, _blocked = self.translate()
        rows = engine._subtitles.read_subs(target)
        rows[self.blocked(target)[0]][2] = "سطر المستخدم بعد الترجمة"
        engine._subtitles.write_srt(target, rows)
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target, "a stale record was used to blank lines")
        self.assertEqual(temp, "")
        self.assertIn("does not describe this file", reason)
        self.assertTrue([line for line in self.lines if "blocked set could not be applied" in line],
                        "the run record did not say the blocked set was not applied: %r" % (self.lines,))

    def test_editing_a_row_that_is_not_blocked_keeps_the_record_usable(self):
        """السطر اللي اتغيّر مش محجوب: الترجمة اتغيّرت، حكم الحجب لسه بيوصف الملف."""
        target, _count, _blocked = self.translate()
        blocked = set(self.blocked(target))
        free = [index for index in range(len(engine._subtitles.read_subs(target)))
                if index not in blocked][0]
        rows = engine._subtitles.read_subs(target)
        rows[free][2] = "سطر المستخدم في مكان تاني"
        engine._subtitles.write_srt(target, rows)
        self.assertEqual(self.blanked(target), {index + 1 for index in blocked},
                         "a blocked line lost its blanking because another line changed")

    def test_a_record_that_describes_a_different_number_of_lines_is_rejected(self):
        target, _count, _blocked = self.translate()
        rows = engine._subtitles.read_subs(target)
        engine._subtitles.write_srt(target, rows[:-1])
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target, "a partial record was used to blank lines")
        self.assertEqual(temp, "")
        self.assertIn("different number of lines", reason)

    def test_a_malformed_record_burns_as_it_is_and_says_so(self):
        target, _count, _blocked = self.translate()
        with open(editor_document.sidecar_path(target), "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target)
        self.assertEqual(temp, "")
        self.assertIn("unreadable", reason)
        self.assertTrue([line for line in self.lines if "blocked set could not be applied" in line])

    def test_a_file_with_no_record_burns_as_it_is_and_says_nothing(self):
        target, _count, _blocked = self.translate()
        os.remove(editor_document.sidecar_path(target))
        self.lines[:] = []
        source, temp, reason = engine.burn_source(target)
        self.assertEqual(source, target)
        self.assertEqual(temp, "")
        self.assertEqual(reason, "")
        self.assertEqual([line for line in self.lines if "blocked" in line], [],
                         "a file that never had a record was talked about: %r" % (self.lines,))


class TheRecordDescribesTheFileItBelongsTo(BlockedLineBase):
    """إعادة التقطيع بتقسّم والتوازن بيلم: المستند لازم يوصف الملف النهائي."""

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
        self.assertEqual(self.blocked(target), blocked_rows,
                         "the document does not name the lines the blocked text landed on")
        self.assertEqual(self.blanked(target), {index + 1 for index in blocked_rows},
                         "the burn did not blank every piece of the split line")

    def test_a_blocked_line_that_would_be_merged_stays_its_own_line(self):
        path = self._small_file("ok", "yes")
        target, _count, blocked = self.translate(fake=_empty_first, path=path)
        self.assertEqual(blocked, 1)
        rows = engine._subtitles.read_subs(target)
        blocked_rows = self._blocked_lines_in(target)
        self.assertEqual(len(blocked_rows), 1,
                         "the blocked line was merged away, so the record cannot name it: %r"
                         % ([row[2] for row in rows],))
        self.assertEqual(self.blocked(target), blocked_rows)
        self.assertEqual(rows[blocked_rows[0]][2].strip(), "ok",
                         "the blocked line lost its source text in the editor's file")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheEditorCarriesTheBlockOnTheRow(BlockedLineBase):
    """الحجب حقيقة على السطر: بيتشال بالكتابة أو بفعل صريح، مش بمقارنة نص."""

    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def _recorded(self):
        target, _count, blocked = self.translate()
        self.assertGreaterEqual(blocked, 1)
        return target

    def lineset(self, target):
        from subflow_qt.state import LineSet
        lines = LineSet(engine, target)
        lines.load(target)
        return lines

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
        """المسار كامل: ترجمة، تعديل، حفظ، حرق - والمستند اللي الحرق بيقراه هو بتاع الحفظ."""
        target = self._recorded()
        lines = self.lineset(target)
        blocked = lines.blocked_indexes()
        self.assertGreaterEqual(len(blocked), 2, "not enough blocked lines to prove anything")
        lines.set_text(blocked[0], "ترجمة المستخدم")
        lines.set_time(blocked[1], "start", lines.at(blocked[1]).start + 0.3)
        self.assertTrue(lines.save())
        self.assertEqual(self.blocked(target), sorted(set(blocked) - {blocked[0]}),
                         "the document the save wrote does not carry the block that is left")
        blanked = self.blanked(target)
        self.assertNotIn(blocked[0] + 1, blanked)
        self.assertIn(blocked[1] + 1, blanked,
                      "a line whose timing moved lost its block")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheEditorPageSaveCarriesTheBlock(BlockedLineBase):
    """العيب اللي التصميم ده اتكتب عشانه: حفظ صفحة المحرر الحقيقية.

    الصفحة بتكتب الملف من صفوفها، مش من المستند. لو الحجب كان في ملف تاني أو في
    باراميتر، الصفحة كانت بتحفظ السطور وتسيب الحجب وراها. التست ده بيدوّر
    الصفحة الحقيقية ويكتب نفس الصفوف بترميز مختلف (بايتات مختلفة، نفس المعنى)
    ويتأكد إن الحجب زي ما هو.
    """

    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()

    def _ten_lines(self):
        path = os.path.join(self.folder, "ten.srt")
        _write_srt(path, [[float(index), float(index) + 0.8, "line %d" % (index + 1)]
                          for index in range(10)])
        return path

    def _page(self):
        from subflow_qt import pages_editor
        page = pages_editor.EditorPage(engine, {})
        page.retranslate()
        return page

    def test_the_page_save_keeps_the_block_when_the_bytes_change(self):
        path = self._ten_lines()
        target, _count, blocked = self.translate(fake=_empty_first, path=path)
        self.assertEqual(blocked, 1)
        self.assertEqual(self.blocked(target), [0], "the first line is not the blocked one")

        # نفس السطور بالظبط، بترميز مختلف: بايتات زيادة في أول الملف. ده اللي
        # كان بيوقّع الحجب لما المستند كان بيقارن بصمة الملف كله: الحادثة
        # الحقيقية كانت عشرة بايت، وأي بايت كان كفاية.
        with open(target, "rb") as handle:
            raw = handle.read()
        rows_before = engine._subtitles.read_subs(target)
        with open(target, "wb") as handle:
            handle.write(b"\xef\xbb\xbf" + raw)
        reserialised = os.path.getsize(target)
        self.assertNotEqual(reserialised, len(raw),
                            "the file was not rewritten with different bytes")
        self.assertEqual(engine._subtitles.read_subs(target), rows_before,
                         "the rewritten file is not logically the same file")

        page = self._page()
        page.load_file(target)
        self.app.processEvents()
        self.assertTrue(page.save(), "the page refused to save a loaded file: %s"
                        % page.status.text())
        self.app.processEvents()
        self.assertNotEqual(os.path.getsize(target), reserialised,
                            "the page save did not rewrite the file at all")
        self.assertEqual(self.blocked(target), [0],
                         "the page save dropped the blocked line")
        self.assertEqual(self.blanked(target), {1},
                         "after the page save the blocked line burned as source text")

    def test_the_page_save_writes_the_record_when_a_blocked_line_is_typed_over(self):
        """الحفظ لازم يكتب المستند من صفوفه، مش يسيب المستند القديم زي ما هو.

        لو الصفحة كتبت الملف وسابت المستند اللي في الذاكرة، السطر اللي المستخدم
        كتبه كان هيفضل متعلّم محجوب في المستند ويتحرق فاضي.
        """
        path = self._ten_lines()
        target, _count, blocked = self.translate(fake=_empty_first, path=path)
        self.assertEqual(blocked, 1)
        self.assertEqual(self.blocked(target), [0])
        page = self._page()
        page.load_file(target)
        self.app.processEvents()
        page.rows[0][2] = "ترجمة كتبها المستخدم"
        self.assertTrue(page.save(), "the page refused to save: %s" % page.status.text())
        self.app.processEvents()
        self.assertEqual(self.blocked(target), [],
                         "the page save left a line the person translated marked blocked")
        self.assertEqual(self.blanked(target), set(),
                         "the line the person translated was still blanked in the burn")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TwoAdjacentRowsOneBlocked(BlockedLineBase):
    """الحجب على السطر الصح: المستند بيرقّم من صفر والواجهة من واحد.

    سطر محجوب لوحده في الملف بيخفي الغلطة: لو الرقم بيتزح، السطر اللي قبله هو
    اللي بيتعلّم، والسطر المحجوب بيتحرق بنص المصدر. سطرين ورا بعض بيوضحوها.
    """

    @classmethod
    def setUpClass(cls):
        from PySide6 import QtWidgets
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def _two_rows_second_blocked(self):
        path = os.path.join(self.folder, "adjacent.srt")
        rows = [[0.0, 1.0, "ترجمة واحدة"], [1.1, 2.0, "Source two"]]
        _write_srt(path, rows)
        document = editor_document.record_translation(
            rows, [[0.0, 1.0, "one"], [1.1, 2.0, "two"]],
            source_file=os.path.join(self.folder, "adjacent_source.srt"),
            target_lang=DST, target_file=path)
        document.set_blocked([1])
        self.assertTrue(editor_document.save_sidecar(document, path))
        return path

    def test_the_burn_blanks_the_second_row_and_leaves_the_first(self):
        target = self._two_rows_second_blocked()
        self.assertEqual(self.blanked(target), {2},
                         "the burn blanked the wrong row of two adjacent rows")

    def test_the_editor_marks_the_second_row_and_not_the_first(self):
        from subflow_qt.state import LineSet
        target = self._two_rows_second_blocked()
        lines = LineSet(engine, target)
        lines.load(target)
        self.assertEqual(lines.blocked_indexes(), [1],
                         "the editor marked the row before the blocked one")
        self.assertFalse(lines.at(0).blocked)

    def test_the_vertical_burn_reads_the_blanked_copy(self):
        """الحرق العمودي طريق تانية للحرق: لازم يقرا نفس القارئ الواحد."""
        target = self._two_rows_second_blocked()
        seen = []

        def fake_vertical(video, srt, job, on_status, style):
            with open(srt, encoding="utf-8") as handle:
                seen.append(handle.read())
            return "out.mp4", [], {}

        with patch.object(engine._vc, "burn_vertical", side_effect=fake_vertical):
            engine.burn_vertical("video.mp4", target, None, lambda *a: None,
                                 {"vertical_platform": "reels"})
        self.assertEqual(len(seen), 1, "the vertical burn did not run: %r" % (seen,))
        self.assertNotIn("Source two", seen[0],
                         "the vertical burn read the source text of the blocked row")
        self.assertIn("ترجمة واحدة", seen[0],
                      "the vertical burn lost the row that was not blocked")
        self.assertEqual(self.temp_files(), [], "the vertical burn left its copy behind")


class TheAutomaticTidyKeepsTheBlock(BlockedLineBase):
    """الترتيب التلقائي بيعيد بناء الصفوف: الحجب لازم يفضل على السطر اللي طلع منه.

    من غير كده المستند ما بقاش يوصف الملف، والحرق بيرفضه كله ويمشي بنص المصدر -
    نفس العيب الأولاني، على المسار اللي محدش بيبص له.
    """

    LONG = ("Hello there this is a long source line that has to be split into more than "
            "one card because it cannot be read in the time it has on screen at all")

    def _file_with_a_blocked_long_line(self):
        path = os.path.join(self.folder, "tidy.srt")
        rows = [[0.0, 9.0, self.LONG], [9.1, 9.8, "ترجمة رقم 2"]]
        _write_srt(path, rows)
        document = editor_document.record_translation(
            rows, [[0.0, 9.0, "source one"], [9.1, 9.8, "source two"]],
            source_file=os.path.join(self.folder, "tidy_source.srt"),
            target_lang=DST, target_file=path)
        document.set_blocked([0])
        self.assertTrue(editor_document.save_sidecar(document, path))
        return path

    def test_the_automatic_flow_tidies_the_file_and_the_burn_still_hides_the_blocked_line(self):
        target = self._file_with_a_blocked_long_line()
        before = engine._subtitles.read_subs(target)
        self.assertEqual(len(before), 2, "the file did not start with two lines: %r" % (before,))
        self.assertEqual(self.blocked(target), [0])

        seen = []

        def fake_burn(video, srt, job, on_status, style, top=False):
            with open(srt, encoding="utf-8") as handle:
                seen.append(handle.read())
            return "out.mp4"

        with patch.object(engine, "translate_file", return_value=(target, len(before), 1)), \
             patch.object(engine, "has_video_stream", return_value=True), \
             patch.object(engine, "detected_language", return_value=SRC), \
             patch.object(engine._vc, "burn_subs", side_effect=fake_burn):
            engine.auto_after("video.mp4", target,
                              {"auto_flow": True, "auto_translate_to": DST,
                               "language": SRC, "auto_burn": True},
                              lambda *a: None)

        after = engine._subtitles.read_subs(target)
        self.assertGreater(len(after), len(before),
                           "the automatic tidy did not reflow the file: %r" % (after,))
        self.assertTrue(self.blocked(target),
                        "the tidy lost the block when it rebuilt the lines: %r" % (after,))
        with open(target, encoding="utf-8") as handle:
            self.assertIn("Hello there", handle.read(),
                          "the file the person opens lost the source text on the blocked line")
        self.assertEqual(len(seen), 1, "the burn did not run: %r" % (seen,))
        self.assertNotIn("Hello there", seen[0],
                         "the automatic flow burned the source text of the blocked line")


class AReTranslationCarriesTheNewVerdict(unittest.TestCase):
    """إعادة الترجمة على ملف المستخدم: حكم البوابة الجديد بيسافر مع الدمج.

    من غير كده السطر اللي الترجمة الجديدة فشلت فيه بيطلع للنار بنص مش مقروء،
    لأن المستند القديم مالوش فكرة عن الترجمة الجديدة.
    """

    def test_the_new_runs_blocked_lines_land_on_machine_lines_only(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        source_rows = [[0.0, 1.0, "one"], [1.0, 2.0, "two"], [2.0, 3.0, "three"]]
        user_rows = [[0.0, 1.0, "واحد"], [1.0, 2.0, "اتنين بإيدي"], [2.0, 3.0, "تلاتة"]]
        target = os.path.join(folder, "clip_ar.srt")
        _write_srt(target, user_rows)
        document = editor_document.record_translation(
            user_rows, source_rows, source_file="clip.srt", target_lang="ar",
            target_file=target)
        document.set_text(1, "اتنين بإيدي")
        self.assertTrue(editor_document.save_sidecar(document, target))

        # الترجمة الجديدة: السطر التالت فشل، فحمل نص المصدر وحكم البوابة عليه
        machine = os.path.join(folder, "clip_ar (2).srt")
        machine_rows = [[0.0, 1.0, "آلة واحد"], [1.0, 2.0, "آلة اتنين"], [2.0, 3.0, "three"]]
        _write_srt(machine, machine_rows)
        fresh = editor_document.record_translation(
            machine_rows, source_rows, source_file="clip.srt", target_lang="ar",
            target_file=machine)
        fresh.set_blocked([1, 2])
        self.assertTrue(editor_document.save_sidecar(fresh, machine))

        loaded = editor_document.attach(target, user_rows)
        report = editor_document.merge_translation(
            loaded, machine_rows, source_rows,
            write=lambda rows: _write_srt(target, rows),
            source_file="clip.srt", target_lang="ar", machine_file=machine)
        self.assertTrue(report.aligned, report.reason)

        written = engine._subtitles.read_subs(target)
        self.assertEqual(written[1][2], "اتنين بإيدي",
                         "the merge did not keep the line the person wrote")
        self.assertEqual(written[2][2], "three",
                         "the merge did not carry the source text on the blocked line")
        self.assertEqual(editor_document.load_sidecar(target).blocked(), [2],
                         "the new run's verdict did not reach the merged document, "
                         "or it blocked a line the person wrote")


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
