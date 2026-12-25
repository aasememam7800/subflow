# -*- coding: utf-8 -*-
"""حالة الشاشة الواحدة: الطابور، السطور، وقالب العميل.

الفكرة إن الواجهة ترسم من هنا وبس: مفيش ويدجت بيحتفظ بحالة الشغل في نفسه،
فالطابور والسطور والقاالب بيتقروا من مكان واحد، وأي تغيير بيطلع إشارة.
"""
import os

from PySide6 import QtCore

import langs

from . import bidi, stages

WAITING = "waiting"
RUNNING = "running"
REVIEW = "review"
DONE = "done"
FAILED = "failed"

LOW_CONFIDENCE = 0.85        # أقل من كده يبقى محتاج مراجعة
MEDIUM_CONFIDENCE = 0.75     # بين 0.75 و0.85 كهرماني، وتحت كده أحمر

MODE_TRANSCRIBE = "transcribe"
MODE_TRANSCRIBE_TRANSLATE = "transcribe_translate"
MODE_TRANSLATE = "translate"
# التفريغ ← الترجمة ← الحرق في تشغيل واحد (زي «اعمل الخطوات الجاية» + الحرق في Tk)
MODE_TRANSCRIBE_TRANSLATE_BURN = "transcribe_translate_burn"


def confidence_level(value):
    """أخضر / كهرماني / أحمر حسب حدود التصميم (0.85 و0.75)."""
    if value is None:
        return ""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return ""
    if value >= LOW_CONFIDENCE:
        return "good"
    if value >= MEDIUM_CONFIDENCE:
        return "medium"
    return "bad"


class Line(object):
    """سطر ترجمة واحد. التايم كود بالثواني، والنص زي ما هو في الملف."""

    __slots__ = ("start", "end", "text", "confidence", "flagged", "blocked")

    def __init__(self, start=0.0, end=0.0, text="", confidence=None, flagged=False,
                 blocked=False):
        self.start = float(start or 0.0)
        self.end = float(end or 0.0)
        self.text = str(text or "")
        self.confidence = confidence
        self.flagged = bool(flagged)
        # السطر محجوب: البوابة رفضت ترجمته، والحرق لازم يعدّي عليه صامت.
        # الحقيقة دي على السطر نفسه، مش مستنتجة من النص: ترجمة صح ممكن تكون
        # هي نص المصدر بالظبط (اسم، رقم، "OK")، وما ينفعش تتخلط بسطر فشل.
        self.blocked = bool(blocked)

    @property
    def level(self):
        return confidence_level(self.confidence)

    @property
    def low(self):
        return self.confidence is not None and float(self.confidence) < LOW_CONFIDENCE

    def copy(self):
        return Line(self.start, self.end, self.text, self.confidence, self.flagged,
                    self.blocked)


def read_confidence(path):
    """خريطة الثقة جنب الترجمة لو المحرك كتبها: <srt>.confidence.json

    المحرك الحالي مش بيكتب درجات ثقة لكل سطر، فالدالة دي بترجع {} وواجهة
    المستخدم بتعرض الشيب من غير رقم. أول ما المحرك يطلّع الملف ده الشيب
    بيشتغل من غير أي تغيير في الواجهة.
    """
    import json
    for candidate in (str(path) + ".confidence.json",
                      os.path.splitext(str(path))[0] + ".confidence.json"):
        if os.path.isfile(candidate):
            try:
                with open(candidate, encoding="utf-8") as handle:
                    data = json.load(handle)
            except Exception:
                return {}
            if isinstance(data, dict):
                data = data.get("lines") or data.get("scores") or []
            if isinstance(data, list):
                out = {}
                for index, value in enumerate(data, 1):
                    try:
                        out[index] = float(value)
                    except (TypeError, ValueError):
                        continue
                return out
    return {}


def load_lines(path):
    """srt/ass → سطور الواجهة (بثقة لو موجودة، وبالحجب من مستند الترجمة اللي جنبه)."""
    import engine
    import editor_document
    rows = engine.read_subs(path)
    scores = read_confidence(path)
    try:
        blocked = set(editor_document.attach(path, rows).blocked())
    except Exception:
        blocked = set()
    lines = []
    # المستند بيرقّم من صفر والثقة من واحد: الحجب بيتقارن بصفر، وإلا السطر
    # اللي قبل المحجوب هو اللي بيتعلّم.
    for index, row in enumerate(rows, 1):
        lines.append(Line(row[0], row[1], row[2], scores.get(index),
                          blocked=(index - 1) in blocked))
    return lines


class LineSet(QtCore.QObject):
    protectionChanged = QtCore.Signal()
    """السطور المعروضة + التعديل في مكانه + تراجع + حفظ تلقائي.

    كل تعديل بيتسجّل في مكدس تراجع، والحفظ بيمشي لوحده بعد ما المستخدم يبطّل
    كتابة (مفيش زرار حفظ في التصميم الجديد). مفيش خطوة "حفظ" يدوية أصلًا.
    """

    changed = QtCore.Signal()                 # أي حاجة اتغيّرت (الرسم)
    saved = QtCore.Signal(str)                # اتحفظ في المسار ده
    saveFailed = QtCore.Signal(str)           # رسالة المشكلة
    selectionChanged = QtCore.Signal(int)     # رقم السطر المختار (0 = مفيش)
    flaggedChanged = QtCore.Signal(int)

    AUTOSAVE_MS = 700

    def __init__(self, engine, path=""):
        super().__init__()
        self.engine = engine
        self.path = str(path or "")
        self.lines = []
        self.selected = 0
        self.edits = 0                 # عدد السطور اللي اتغيّرت في الجلسة دي
        self.last_edit = 0             # آخر سطر اتغيّر
        self._undo = []
        self._redo = []
        self._dirty = False
        self._doc = None
        self.protected_indexes = set()
        # سطور التفريغ الجاري: للقراءة بس. مفيش مسار يتكتب فيه، فأي تعديل هنا
        # كان بيتوه أول ما الملف الحقيقي يوصل.
        self.live = False
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.AUTOSAVE_MS)
        self._timer.timeout.connect(self.save)

    # ---------- تحميل ----------
    def load(self, path):
        self.live = False
        self.path = str(path or "")
        try:
            self.lines = load_lines(self.path) if self.path else []
        except Exception as error:
            self.lines = []
            self.saveFailed.emit(str(error))
        else:
            # ملف موجود ومقروء بس مفيش منه ولا سطر: الترجمة مش سليمة،
            # ومحرر فاضي من غير سبب مش بيقول للمستخدم حاجة
            if self.path and not self.lines:
                from .strings import tr
                self.saveFailed.emit(tr("editor_broken_file") % os.path.basename(self.path))
        self.selected = 0
        self.edits = 0
        self.last_edit = 0
        self._undo = []
        self._redo = []
        self._dirty = False
        self._doc = None
        self._refresh_protection()
        self._timer.stop()
        self.changed.emit()
        self.selectionChanged.emit(0)
        return self.lines

    def clear(self):
        self.load("")

    def show_live(self, cues):
        """سطور التفريغ الجاري: للعرض بس، مفيش مسار ومفيش حفظ تلقائي.

        التعديل والتراجع بيتقفلوا هنا: السطر لسه بيتولّد، والكتابة فيه هتتوه
        أول ما الملف الحقيقي يوصل. لما التفريغ يخلص، load(path) بياخد مكانها.
        """
        self.path = ""
        self.live = True
        self.lines = [Line(start, end, text) for start, end, text in list(cues or [])]
        self.selected = 0
        self.edits = 0
        self.last_edit = 0
        self._undo = []
        self._redo = []
        self._dirty = False
        self._doc = None
        self.protected_indexes = set()
        self._timer.stop()
        self.changed.emit()

    # ---------- قراءة ----------
    def __len__(self):
        return len(self.lines)

    def at(self, index):
        if 0 <= index < len(self.lines):
            return self.lines[index]
        return None

    def low_count(self):
        return sum(1 for line in self.lines if line.low)

    def flagged_count(self):
        return sum(1 for line in self.lines if line.flagged)

    def filtered(self, mode="all"):
        """فهرس السطور اللي بتظهر مع فلتر معيّن."""
        if mode == "low":
            return [i for i, line in enumerate(self.lines) if line.low]
        if mode == "flagged":
            return [i for i, line in enumerate(self.lines) if line.flagged]
        return list(range(len(self.lines)))

    # ---------- تعديل ----------
    def select(self, index):
        index = int(index or 0)
        if index == self.selected:
            return
        self.selected = index
        self.selectionChanged.emit(index)

    def set_text(self, index, text, commit=True):
        if self.live:
            return False
        line = self.at(index)
        if line is None:
            return False
        text = str(text or "").strip()
        if text == line.text:
            return False
        self._push(("text", index, line.text, text))
        line.text = text
        # اللي بيكتب ترجمة بنفسه معناه إن السطر ده مش محجوب خلاص. الحجب
        # بيتشال بالكتابة، مش بمقارنة النص - "OK" ممكن تكون ترجمة صح.
        line.blocked = False
        self._touch(index)
        if commit:
            self._timer.start()
        self.changed.emit()
        return True

    def accept_rows(self, indexes):
        """«السطر ده صح زي ما هو»: بيشيل الحجب من غير ما يغيّر نص.

        الحالة اللي بتحتاجها: الترجمة الصح هي نفس نص المصدر (اسم، رقم، "OK")،
        فمفيش حاجة تتكتب. من غير الفعل ده المستخدم مالوش طريقة يقول إن السطر
        سليم، والحرق بيفضّيه - نفس العيب من الاتجاه التاني.
        """
        cleared = 0
        for index in {int(index) for index in indexes}:
            line = self.at(index)
            if line is not None and line.blocked:
                line.blocked = False
                cleared += 1
        if cleared:
            self._dirty = True
            self._timer.start()
            self.changed.emit()
        return cleared

    def blocked_indexes(self):
        return [index for index, line in enumerate(self.lines) if line.blocked]

    def set_time(self, index, field, seconds):
        if self.live:
            return False
        line = self.at(index)
        if line is None or field not in ("start", "end"):
            return False
        seconds = max(0.0, float(seconds or 0.0))
        if abs(getattr(line, field) - seconds) < 0.0005:
            return False
        # النهاية لازم تفضل بعد البداية: تعديل البداية لآخر النهاية بيزق
        # النهاية بعده، وإلا السطر بيبقى مقلوب ومحدش بياخد باله
        other = line.end if field == "start" else line.start
        needs_push = (other < seconds + 0.2) if field == "start" else (other > seconds - 0.2)
        if needs_push:
            rows = [list(row) for row in self._rows()]
            if field == "start":
                rows[index] = [seconds, round(seconds + 0.2, 3), rows[index][2]]
            else:
                rows[index] = [max(0.0, round(seconds - 0.2, 3)), seconds, rows[index][2]]
            return self._apply_rows(rows, index, keep_index=index)
        self._push(("time", index, field, getattr(line, field), seconds))
        setattr(line, field, seconds)
        self._touch(index)
        self._timer.start()
        self.changed.emit()
        return True

    def toggle_flag(self, index):
        line = self.at(index)
        if line is None:
            return False
        self._push(("flag", index, line.flagged, not line.flagged))
        line.flagged = not line.flagged
        self._touch(index)
        self._timer.start()
        self.changed.emit()
        self.flaggedChanged.emit(index)
        return True

    # ---------- الحماية: السطور اللي كتبها المستخدم ما بيعملش عليها المحرك ----------
    def _document(self):
        """مستند الحماية (editor_document) للترجمة المفتوحة — نفس اللي المحرك بيدمج عليه."""
        if self._doc is None:
            import editor_document
            try:
                self._doc = editor_document.attach(self.path, self._rows())
            except Exception:
                self._doc = editor_document.Document.from_rows(self._rows())
                self._doc.target_file = self.path
        return self._doc

    def _refresh_protection(self):
        self.protected_indexes = set()
        if not self.path:
            return
        try:
            flags = [bool(cue.protected()) for cue in self._document().cues]
        except Exception:
            return
        self.protected_indexes = {index for index, flag in enumerate(flags) if flag}

    def is_protected(self, index):
        return int(index) in self.protected_indexes

    def protected_count(self):
        return len(self.protected_indexes)

    def _save_protection(self):
        import editor_document
        document = self._document()
        document.target_file = self.path
        editor_document.save_sidecar(document, self.path)
        self._refresh_protection()
        self.protectionChanged.emit()

    def write_document(self, target, rows):
        """مستند الترجمة اللي جنب الملف: السطور والحجب اللي عليها، مكتوبين مع بعض.

        الحجب حقيقة على السطر في المستند، مش ملف تاني ومش باراميتر لاختياري:
        كل حفظ بيعدي من هنا، فمفيش مسار بيحفظ السطور ويسيب الحجب وراه.
        """
        import editor_document
        document = self._document()
        document.target_file = target
        document.sync(rows)
        document.set_blocked(self.blocked_indexes())
        if not editor_document.save_sidecar(document, target):
            from .strings import tr
            raise IOError(tr("editor_document_failed") % os.path.basename(target))
        self._doc = document

    def toggle_protection(self, indexes):
        """يقفل السطور المطلوبة أو يشيل القفل. بيرجّع الحالة الجديدة."""
        wanted = sorted({int(index) for index in indexes if 0 <= int(index) < len(self.lines)})
        if not wanted:
            return None
        document = self._document()
        all_protected = all(index in self.protected_indexes for index in wanted)
        if all_protected:
            document.release(wanted)
            state = False
        else:
            for index in wanted:
                document.set_text(index, self.lines[index].text)
            state = True
        # القفل خطوة قابلة للتراجع زي النص: التراجع بيرجّع النص والقفل مع بعض
        self._push(("protect", wanted, state))
        self._save_protection()
        return state

    def clear_protection(self):
        """يشيل كل الأقفال في الملف. بيرجّع عدد اللي اتشال."""
        if not self.protected_indexes:
            return 0
        removed = len(self.protected_indexes)
        released = sorted(self.protected_indexes)
        self._push(("protect", released, False))
        self._document().release(released)
        self._save_protection()
        return removed

    # ---------- عمليات السطور: تنفيذ واحد في subtitles.py ----------
    def _rows(self):
        return [[line.start, line.end, line.text] for line in self.lines]

    def _apply_rows(self, rows, index=None, keep_index=None, derived=()):
        """يحط السطور الجديدة كخطوة واحدة قابلة للتراجع، وبتحفظ الثقة والعلامات.

        derived: السطور اللي اتولدت من السطر اللي في keep_index (التقسيم).
        السطر الجديد نصه وتوقيته جداد، فمش بيطابق حاجة في `known`، وكان
        بيتولد من غير ثقة ومن غير علامة — يعني تقسيم سطر ضعيف الثقة كان
        بيمسح النقطة عن نصه التاني وبيقلّل عدّاد السطور الضعيفة من غير ما
        حد يصلّح حاجة. السطرين نص واحد، فاللي بيخص السطر بيخص الاتنين.
        """
        before = [line.copy() for line in self.lines]
        # الثقة والعلامة بيتبعوا السطر نفسه مش رقمه: السطر اللي نصه وتوقيته زي ما هم
        # بياخد ثقته القديمة، والسطر الجديد أو المعدّل بيتولد من غير ثقة
        known = {}
        for line in self.lines:
            known[(round(line.start, 3), round(line.end, 3), line.text)] = (line.confidence, line.flagged)
        after = []
        for row in rows:
            fresh = Line(row[0], row[1], row[2])
            saved = known.get((round(float(row[0]), 3), round(float(row[1]), 3), str(row[2])))
            if saved is not None:
                fresh.confidence, fresh.flagged = saved
            after.append(fresh)
        if keep_index is not None and 0 <= keep_index < len(before) and 0 <= keep_index < len(after):
            # السطر اللي اتحرر (بداية/نهاية، دمج، تقسيم) هو نفسه: ثقته وعلامته
            # وحجبه بيفضلوا. تحريك الوقت مش تغيير في الترجمة.
            after[keep_index].confidence = before[keep_index].confidence
            after[keep_index].flagged = before[keep_index].flagged
            after[keep_index].blocked = before[keep_index].blocked
            for position in derived:
                if 0 <= position < len(after):
                    after[position].confidence = before[keep_index].confidence
                    after[position].flagged = before[keep_index].flagged
                    after[position].blocked = before[keep_index].blocked
        else:
            for position, line in enumerate(after):
                if position < len(before) and before[position].text == line.text:
                    # نفس النص في نفس المكان: نفس السطر، فحجبه بيفضل
                    line.blocked = before[position].blocked
        if [(l.start, l.end, l.text) for l in after] == [(l.start, l.end, l.text) for l in before]:
            return False
        self._push(("snapshot", before, after))
        self.lines = after
        self._touch(index if index is not None else 0)
        self._timer.start()
        self.changed.emit()
        return True

    def add_row(self, index):
        if self.live:
            return False
        import subtitles
        return self._apply_rows(subtitles.add_row(self._rows(), index), index)

    def delete_rows(self, indexes):
        if self.live:
            return False
        import subtitles
        rows, removed = subtitles.delete_rows(self._rows(), indexes)
        if not removed:
            return False
        return self._apply_rows(rows, min(indexes) if indexes else 0)

    def merge_with_next(self, index):
        if self.live:
            return False
        import subtitles
        rows, ok = subtitles.merge_with_next(self._rows(), index)
        return self._apply_rows(rows, index, keep_index=index) if ok else False

    def split_row(self, index):
        if self.live:
            return False
        import subtitles
        rows, ok = subtitles.split_row(self._rows(), index)
        if not ok:
            return False
        # النص التاني هو نفس السطر: بياخد ثقته وعلامته كمان
        return self._apply_rows(rows, index, keep_index=index,
                                derived=(index + 1,))

    def set_boundary(self, index, which, seconds):
        """علامة in/out بتحط بداية أو نهاية السطر المختار."""
        import subtitles
        rows, ok = subtitles.set_boundary(self._rows(), index, which, seconds)
        return self._apply_rows(rows, index, keep_index=index) if ok else False

    def shift_all(self, delta):
        if self.live:
            return False
        """إزاحة كل السطور: بترفض الكل لو سطر واحد هيعدّي الصفر."""
        import subtitles
        rows, blocked, largest = subtitles.shift_rows(self._rows(), delta)
        if blocked:
            return blocked, largest
        self._apply_rows(rows, 0)
        return 0, largest

    def nudge(self, seconds):
        if self.live:
            return False
        """تحريك السطر المختار ٠.١ ثانية قبل أو بعد، والبداية مش بتنزل تحت الصفر."""
        index = self.selected
        if index is None or index < 0 or index >= len(self.lines):
            return False
        rows = [list(row) for row in self._rows()]
        start, end, text = rows[index][:3]
        start = max(0.0, float(start) + float(seconds))
        end = max(start + 0.2, float(end) + float(seconds))
        rows[index] = [round(start, 3), round(end, 3), text]
        return self._apply_rows(rows, index, keep_index=index)

    def save_as(self, path):
        """حفظ باسم: الملف الجديد بيبقى هو المفتوح، والمحتوى بيتكتب فورًا.

        الحفظ التلقائي مش بديل: ده بيختار مسار جديد للمستخدم، والملف اللي
        اتفتح منه ما بيتغيّرش.
        """
        if not path or not self.lines:
            return False
        rows = [list(row) for row in self._rows()]
        try:
            target = self.engine.save_subs(path, rows)
            self.write_document(target or path, rows)
        except Exception as error:
            self.saveFailed.emit(str(error))
            return False
        self.path = target or path
        self._dirty = False
        self._doc = None
        self.saved.emit(self.path)
        return True

    def find_next(self, needle, start=0, match_case=False):
        import subtitles
        return subtitles.find_row(self._rows(), needle, start, match_case)

    def replace_all(self, before, after):
        if self.live:
            return False
        """استبدال نص في كل السطور كخطوة واحدة قابلة للتراجع."""
        changed = []
        for index, line in enumerate(self.lines):
            if before and before in line.text:
                changed.append((index, line.text))
                line.text = line.text.replace(before, after)
        if not changed:
            return 0
        self._undo.append(("bulk", changed))
        self._redo = []
        for index, _old in changed:
            self._touch(index)
        self._timer.start()
        self.changed.emit()
        return len(changed)

    def tidy(self, family=None):
        if self.live:
            return False
        """ترتيب السطور من المحرك (نفس نداء المحرر القديم، مش إعادة كتابة)."""
        rows = [[line.start, line.end, line.text] for line in self.lines]
        if not rows:
            return 0
        try:
            tidied = self.engine.tidy_rows(rows, family)
        except Exception as error:
            self.saveFailed.emit(str(error))
            return 0
        if len(tidied) == len(rows) and all(
                abs(float(a[0]) - float(b[0])) < 0.0005 and abs(float(a[1]) - float(b[1])) < 0.0005
                and str(a[2]) == str(b[2]) for a, b in zip(rows, tidied)):
            return 0
        before = [(line.start, line.end, line.text) for line in self.lines]
        self.lines = [Line(row[0], row[1], row[2],
                           self.lines[i].confidence if i < len(self.lines) else None,
                           self.lines[i].flagged if i < len(self.lines) else False)
                      for i, row in enumerate(tidied)]
        self._undo.append(("rows", before, [(l.start, l.end, l.text) for l in self.lines]))
        self._redo = []
        self.edits += 1
        self.last_edit = 1
        self._timer.start()
        self.changed.emit()
        return len(self.lines)

    # ---------- تراجع ----------
    def can_undo(self):
        if self.live:
            return False
        return bool(self._undo)

    def can_redo(self):
        if self.live:
            return False
        return bool(self._redo)

    def undo(self):
        if not self._undo:
            return False
        op = self._undo.pop()
        self._apply(op, forward=False)
        self._redo.append(op)
        self._timer.start()
        self.changed.emit()
        return True

    def redo(self):
        if not self._redo:
            return False
        op = self._redo.pop()
        self._apply(op, forward=True)
        self._undo.append(op)
        self._timer.start()
        self.changed.emit()
        return True

    def _apply(self, op, forward):
        kind = op[0]
        if kind == "text":
            _, index, before, after = op
            line = self.at(index)
            if line is not None:
                line.text = after if forward else before
                self.last_edit = index + 1
        elif kind == "time":
            _, index, field, before, after = op
            line = self.at(index)
            if line is not None:
                setattr(line, field, after if forward else before)
                self.last_edit = index + 1
        elif kind == "flag":
            _, index, before, after = op
            line = self.at(index)
            if line is not None:
                line.flagged = after if forward else before
        elif kind == "bulk":
            _, changed = op
            for index, old in changed:
                line = self.at(index)
                if line is not None:
                    line.text = old if forward else self._replaced(old)
        elif kind == "rows":
            _, before, after = op
            data = after if forward else before
            self.lines = [Line(row[0], row[1], row[2]) for row in data]
        elif kind == "protect":
            _, indexes, state = op
            want = state if forward else not state
            self._set_protection(indexes, want)
        elif kind == "snapshot":
            # صورة كاملة للسطور: بتحفظ الثقة والعلامات مع التراجع
            _, before, after = op
            self.lines = [line.copy() for line in (after if forward else before)]

    def _set_protection(self, indexes, state):
        """بيرجّع/بيشيل القفل من غير ما يبعت خطوة تراجع جديدة (بيتنده من التراجع)."""
        document = self._document()
        wanted = [int(index) for index in indexes if 0 <= int(index) < len(self.lines)]
        if not wanted:
            return
        if state:
            for index in wanted:
                document.set_text(index, self.lines[index].text)
        else:
            document.release(wanted)
        self._save_protection()

    def _replaced(self, old):
        return old

    def _push(self, op):
        self._undo.append(op)
        self._redo = []

    def _touch(self, index):
        self.edits += 1
        self.last_edit = index + 1
        self._dirty = True

    # ---------- حفظ ----------
    def has_unsaved(self):
        return bool(self._dirty)

    def save(self):
        """حفظ تلقائي. المحرك بيعمل نسخة .bak قبل ما يكتب (نفس محرر Tk)."""
        if not self._dirty or not self.path or not self.lines:
            return False
        rows = [[line.start, line.end, line.text] for line in self.lines]
        try:
            target = self.engine.save_subs(self.path, rows)
            self.write_document(target or self.path, rows)
        except Exception as error:
            self.saveFailed.emit(str(error))
            return False
        self._dirty = False
        self.path = target or self.path
        self.saved.emit(self.path)
        return True

    def flush(self):
        """قبل ما نقفل أو نصدّر: نكتب أي تعديل لسه في المهلة."""
        if self._timer.isActive():
            self._timer.stop()
        return self.save()


# علامة «الملفات مش على لغة واحدة». بتتعرض في بطاقة القالب وبس: مش لغة، فمش
# بتنزل في القالب ولا في الإعدادات ولا توصل للمحرك كلغة مصدر.
MIXED_SOURCE = "\x00mixed"


class Preset(object):
    """قالب العميل: الاسم، زوج اللغات، المحرك، الأسلوب، مجلد الإخراج، التسمية."""

    def __init__(self, name="", src="ar", dst="en", engine_name="", style=None,
                 out_dir="", naming="{name}_{lang}", engine_chosen=False):
        self.name = str(name or "")
        self.src = str(src or "ar")
        self.dst = str(dst or "en")
        self.engine_name = str(engine_name or "argos")
        self.style = dict(style or {})
        self.out_dir = str(out_dir or "")
        self.naming = str(naming or "{name}_{lang}")
        # «المستخدم اختار المحرك» مش زي «القالب شايل قيمة». القالب بيشيل
        # افتراضي من أول لحظة، والافتراضي ما يكتبش فوق اختيار صفحة الأدوات.
        self.engine_chosen = bool(engine_chosen)

    def as_dict(self):
        return {"name": self.name, "src": self.src, "dst": self.dst,
                "engine": self.engine_name, "style": dict(self.style),
                "out_dir": self.out_dir, "naming": self.naming,
                "engine_chosen": self.engine_chosen}

    @classmethod
    def from_dict(cls, data):
        data = dict(data or {})
        return cls(data.get("name", ""), data.get("src", "ar"), data.get("dst", "en"),
                   data.get("engine", ""), data.get("style") or {},
                   data.get("out_dir", ""), data.get("naming", "{name}_{lang}"),
                   data.get("engine_chosen", False))

    def output_name(self, source_path):
        """تسمية الملف الناتج من قالب التسمية، والامتداد بيتحسب بعدين.

        القالب بيكتبه المستخدم، ولو فيه فاصل مجلدات أو `..` كان الاسم بيخرج من
        فولدر الخرج ويكتب في مكان محدش طلبه. الاسم هنا اسم ملف وبس: آخر جزء من
        اللي القالب طلعه، ومن غير `..`.
        """
        base = os.path.splitext(os.path.basename(str(source_path or "")))[0]
        try:
            name = self.naming.format(name=base, lang=self.dst, src=self.src)
        except Exception:
            name = base
        return _as_filename(name) or _as_filename(base) or "output"


def _as_filename(name):
    """اسم الملف من نص المستخدم: مفيش فولدرات ومفيش `..`، مهما كتب.

    `sub/name` بيبقى `name`، و`../escaped` بيبقى `escaped`. الاسم اللي بيطلع
    فاضي (`.`) بيرجع فاضي، واللي بينادي عليه بيدوّر على بديل.
    """
    text = str(name or "").replace("\\", "/")
    text = text.split("/")[-1].strip()
    if text in ("", ".", ".."):
        return ""
    return text


PHASE_KEYS = {
    # الشيب بياخد الكلمة القصيرة، والجملة الكاملة (state_no_speech) هي اللي
    # سطر الأعداد بيقولاها. الجملة في الشيب كانت بتتقص هي واسم الملف.
    "no_speech": "state_no_speech_short",
    "done_without_translation": "state_without_translation",
    "done_without_burn": "state_without_burn",
    "done_without_translation_and_burn": "state_without_translation_and_burn",
    "done_check_tail": "state_check_tail",
    "failed": "state_failed",
    "done": "state_done",
    "delivery_failed": "state_delivery_failed",
    "delivery_unverified": "state_delivery_unverified",
}


class BatchFile(object):
    """ملف في الطابور بحالته الحقيقية: فشل، بيتنسخ، محتاج مراجعة، خلص، مستني."""

    def __init__(self, path):
        self.path = str(path)
        self.state = WAITING
        self.progress = 0
        self.eta = ""
        self.duration = 0.0
        self.size = 0
        self.language = ""
        # True/False من ffprobe، وNone معناها إن السؤال ما اتقاسش لسه أو
        # ffprobe ما قدرش يجيب إجابة.
        self.video_track = None
        self.error = ""
        self.log_path = ""
        self.srt = ""
        # ترجمة وصلت مع الفيديو في نفس الدروب. عرض بس: الصف بيقول كده
        # عشان اللي بيبص على الطابور يعرف إن ترجمة جت مع الفيديو، ومفيش
        # حاجة في التشغيل بتقراها - البدء بيعمل زي ما بيعمل من غيرها.
        self.sibling_srt = ""
        self.txt = ""
        self.rows = 0
        self.low = 0
        self.expected = 0.0          # الوقت المتوقع بالثواني
        self.translated = ""
        self.burned = ""
        # ترجمة لوحدها (من غير فيديو): الفيديو اللي المستخدم بيربطها بيه
        # للحرق أو المزامنة بيتحفظ هنا، وpath بيفضل فاضي
        self.video = ""
        # حالة الملف بالمصطلح اللي main بيحسبه (filestate): تم / تم من غير ترجمة /
        # تم من غير حرق / راجع آخر الملف — عشان الواجهة ما تدّيش "تم" وهي مش تامة
        self.phase = ""
        self.tail = {}
        self.pipeline = stages.Pipeline()
        self.outputs = []
        try:
            self.size = os.path.getsize(self.path)
        except OSError:
            self.size = 0

    @property
    def name(self):
        return os.path.basename(self.path)

    def plan(self, settings, mode, has_video=None):
        """مراحل التشغيل الحالي: اللي مش جزء منه مش بيتعرض خالص.

        `has_video` تلات حالات: True، False، وNone معناها «مش مقاس لسه».
        None بتحط المراحل اللي بتعتمد على وجود فيديو، عشان المرحلة تتعرض لو
        حصلت فعلًا، والواجهة بتقول إن المسار مش معروف بدل ما تعلن إجابة.
        """
        self.video_track = has_video
        self.pipeline = stages.Pipeline(stages.plan(settings, mode, has_video))
        return self.pipeline

    def stage_message(self, value, rendered=""):
        return self.pipeline.apply_message(value, rendered)

    def state_key(self):
        """مفتاح الحالة اللي بيترجم لنص الشيب.

        لو المحرك حسب حالة أدق (filestate) بنقولها هي، مش "تم" على طول.
        """
        if self.phase in PHASE_KEYS:
            return PHASE_KEYS[self.phase]
        return {WAITING: "state_waiting", RUNNING: "state_running", REVIEW: "state_review",
                DONE: "state_done", FAILED: "state_failed"}.get(self.state, "state_waiting")


class Batch(QtCore.QObject):
    """الطابور كله: الملفات، الوضع، والقالب. الواجهة بتسمع منه وبس."""

    changed = QtCore.Signal()
    fileChanged = QtCore.Signal(int)

    def __init__(self, engine, settings=None):
        super().__init__()
        self.engine = engine
        self.settings = settings if settings is not None else {}
        self.files = []
        self.index = 0
        self.mode = MODE_TRANSCRIBE
        self.preset = self._load_preset()
        self.total_eta = 0.0

    # ---------- القالب ----------
    def _load_preset(self):
        # الاتجاه مكان واحد: القالب. المفاتيح القديمة بتتشال عند التحميل كمان
        # مش عند الحفظ بس، فأول حفظ بعد الترقية بيمسحها من الملف.
        langs.forget_stale_pair(self.settings)
        saved = self.settings.get("client_preset")
        if isinstance(saved, dict) and saved:
            return Preset.from_dict(saved)
        preset = Preset(name=self.settings.get("client_name", "") or "",
                        out_dir=self.settings.get("out_dir") or self._default_out())
        preset.src, preset.dst = langs.preset_pair(self.settings)
        preset.engine_name = self.settings.get("preset_engine") or self.default_engine()
        preset.naming = self.settings.get("preset_naming") or "{name}_{lang}"
        return preset

    def default_engine(self):
        """المحرك الافتراضي من المحرك نفسه (DEFAULT_ENGINE) — بيتغيّر معاه."""
        try:
            return str(self.engine.default_engine() or "")
        except Exception:
            return ""

    def _default_out(self):
        try:
            return self.engine.output_dir()
        except Exception:
            return ""

    def save_preset(self):
        # القالب بيتحفظ بلغة حقيقية. العلامة دي لو وصلت هنا (مسار المفروض ما
        # يحصلش، و`_collect` بيمنعه) بترجع آخر لغة حقيقية محفوظة، ومفيش لغة
        # محفوظة يعني "auto": «كل ملف بلغته» — مش نص بيشبه لغة.
        if str(self.preset.src or "") == MIXED_SOURCE:
            stored = str(self.settings.get("preset_src") or "")
            self.preset.src = stored if stored and stored != MIXED_SOURCE else "auto"
        self.settings["client_preset"] = self.preset.as_dict()
        self.settings["preset_src"] = self.preset.src
        self.settings["preset_dst"] = self.preset.dst
        self.settings["preset_engine"] = self.preset.engine_name
        self.settings["preset_naming"] = self.preset.naming
        self.settings["client_name"] = self.preset.name
        langs.forget_stale_pair(self.settings)
        try:
            self.engine.save_settings(self.settings)
        except Exception:
            self.engine.log_exception("saving the client preset failed")
        self.changed.emit()

    def run_engine(self):
        """المحرك اللي التشغيل بيمشي بيه فعلًا.

        الترتيب: اختيار المستخدم في البطاقة، وإلا المحرك المحفوظ في صفحة
        الأدوات، وإلا الافتراضي. القالب بيشيل افتراضي من أول لحظة، فمن غير
        التمييز ده الافتراضي كان بيكتب فوق اختيار المستخدم المحفوظ: صفحة
        الأدوات على Google والقالب على Argos الافتراضي، والتشغيل يمشي Argos.
        """
        if getattr(self.preset, "engine_chosen", False) and self.preset.engine_name:
            return self.preset.engine_name
        saved = str(self.settings.get("translate_engine") or "")
        return saved or self.preset.engine_name or self.default_engine()

    def presets(self):
        """قوالب محفوظة بأسماء (settings["client_presets"]) للتبديل من شريط العنوان."""
        saved = self.settings.get("client_presets")
        if not isinstance(saved, dict):
            saved = {}
        return dict(saved)

    def store_preset(self, preset):
        saved = self.presets()
        if preset.name:
            saved[preset.name] = preset.as_dict()
            self.settings["client_presets"] = saved
            self.settings["client_preset"] = preset.as_dict()
            self.preset = preset
            try:
                self.engine.save_settings(self.settings)
            except Exception:
                self.engine.log_exception("storing the client preset failed")
            self.changed.emit()
        return preset

    def switch_preset(self, name):
        saved = self.presets()
        if name in saved:
            self.preset = Preset.from_dict(saved[name])
            self.settings["client_preset"] = self.preset.as_dict()
            try:
                self.engine.save_settings(self.settings)
            except Exception:
                self.engine.log_exception("switching the client preset failed")
            self.changed.emit()
            return True
        return False

    # ---------- الطابور ----------
    SUBTITLE_EXTS = (".srt", ".ass")

    def add(self, paths):
        exts = tuple(getattr(self.engine, "INPUT_EXTS", ()))
        added = []
        for path in paths or []:
            path = os.path.abspath(path)
            found = []
            if os.path.isdir(path):
                try:
                    names = sorted(os.listdir(path))
                except OSError:
                    names = []
                found = [os.path.join(path, name) for name in names
                         if name.lower().endswith(exts) and os.path.isfile(os.path.join(path, name))]
            elif os.path.isfile(path) and (
                    not exts or path.lower().endswith(exts)
                    or path.lower().endswith(self.SUBTITLE_EXTS)):
                found = [path]
            for item in found:
                if any(existing.path == item or existing.srt == item for existing in self.files):
                    continue
                entry = BatchFile(item)
                # ترجمة لوحدها: بتدخل المحرر زي ما هي، والفيديو بيتختار بعدين
                if item.lower().endswith(self.SUBTITLE_EXTS):
                    entry.srt = item
                    entry.path = ""
                self.files.append(entry)
                added.append(entry)
        if added:
            self.changed.emit()
        return added

    def remove(self, index):
        if 0 <= index < len(self.files):
            del self.files[index]
            self.changed.emit()

    def clear(self):
        """يفضّي الطابور. بيرجّع عدد الملفات اللي اتشالت (صفر = مفيش حاجة)."""
        count = len(self.files)
        self.files = []
        self.index = 0
        self.changed.emit()
        return count

    def current(self):
        if 0 <= self.index < len(self.files):
            return self.files[self.index]
        return None

    def find(self, path):
        for index, entry in enumerate(self.files):
            if entry.path == path:
                return index
        return -1

    def counts(self):
        """أعداد الحالات — كل الأرقام اللي بتظهر في رأس الطابور بتتحسب هنا."""
        out = {WAITING: 0, RUNNING: 0, REVIEW: 0, DONE: 0, FAILED: 0}
        for entry in self.files:
            out[entry.state] = out.get(entry.state, 0) + 1
        return out

    def phases(self):
        """عدد الملفات لكل حالة filestate — سطر الأعداد في رأس الطابور."""
        counted = {}
        for entry in self.files:
            if entry.phase:
                counted[entry.phase] = counted.get(entry.phase, 0) + 1
        return counted

    def total_duration(self):
        return sum(entry.duration for entry in self.files if entry.duration)

    def remaining(self):
        """الوقت الفاضل: المتوقع للملفات اللي لسه، ونسبة اللي بيتنسخ دلوقتي."""
        total = 0.0
        for entry in self.files:
            if entry.state == WAITING:
                total += entry.expected or 0.0
            elif entry.state == RUNNING:
                left = max(0.0, 1.0 - (entry.progress / 100.0))
                total += (entry.expected or 0.0) * left
        return total

    def low_total(self):
        return sum(entry.low for entry in self.files)

    def finished_count(self):
        return sum(1 for entry in self.files if entry.state in (DONE, REVIEW))

    def set_state(self, index, state, **fields):
        entry = self.files[index] if 0 <= index < len(self.files) else None
        if entry is None:
            return
        entry.state = state
        for key, value in fields.items():
            if hasattr(entry, key):
                setattr(entry, key, value)
        self.fileChanged.emit(index)
        self.changed.emit()

    def estimate(self, path, settings=None):
        """الوقت المتوقع لملف: طوله المقاس ÷ المعدل المقاس. صفر لو مفيش معدل.

        الرقم القديم (ساعة تفريغ ≈ ساعة وربع فيديو) كان ثابت مكتوب بالإيد،
        مش مقاس على أي تشغيل.
        """
        try:
            hours = float(self.engine.video_hours(path) or 0.0)
        except Exception:
            hours = 0.0
        return self.estimate_from_hours(hours, settings)

    def estimate_from_hours(self, hours, settings=None):
        """الوقت المتوقع من طول مقاس ومن معدل اتقاس فعلًا، أو صفر.

        الرقم القديم كان ١٫٢٥ ساعة لكل ساعة فيديو (و٢ و٣ للموديلات الأكبر):
        أرقام مكتوبة بالإيد، مش مقاسة. تقرير Serag قاس ٢٩:٣٥ متوقع لتشغيل خلص
        في ٢٫٥ دقيقة، و٢٦:٣٨ لحلقة ٢١:١٨.

        الصفر معناه «مش عارف»: الواجهة بتقول كده بدل ما تخترع رقم. الرقم
        بيرجع أول ما يبقى فيه معدل مقاس من تشغيل حقيقي.
        """
        settings = settings or self.settings
        rate = self.rate(settings)
        if not rate:
            return 0.0
        return float(hours or 0.0) * 3600.0 / rate

    def rate(self, settings=None):
        """ثواني صوت لكل ثانية شغل، من آخر تشغيل مقاس بنفس الإعدادات."""
        settings = settings or self.settings
        rates = settings.get("measured_rates") or {}
        if not isinstance(rates, dict):
            return 0.0
        try:
            return float(rates.get(self.rate_key(settings)) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def rate_key(settings):
        """المفتاح اللي المعدل بيتحفظ تحته: المحرك والموديل والجهاز."""
        settings = settings or {}
        return "%s|%s|%s" % (str(settings.get("translate_engine") or ""),
                             str(settings.get("quality") or "small"),
                             str(settings.get("device") or "cpu"))

    def record_rate(self, audio_seconds, wall_seconds, settings=None):
        """تشغيل حقيقي خلص: المعدل المقاس بيتحفظ، والتقدير الجاي منه."""
        settings = settings or self.settings
        try:
            audio_seconds = float(audio_seconds or 0.0)
            wall_seconds = float(wall_seconds or 0.0)
        except (TypeError, ValueError):
            return 0.0
        if audio_seconds <= 0 or wall_seconds <= 0:
            return 0.0
        rate = audio_seconds / wall_seconds
        rates = dict(settings.get("measured_rates") or {})
        rates[self.rate_key(settings)] = round(rate, 4)
        settings["measured_rates"] = rates
        return rate
