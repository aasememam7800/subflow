# -*- coding: utf-8 -*-
"""مستند الترجمة ومصدر كل سطر: مين اللي كتب النص ده، المستخدم بإيده ولا المحرك؟

المشكلة اللي الموديول ده بيحلها: إعادة الترجمة كانت بتكتب ترجمة المحرك فوق
كل سطر، فأي سطر المستخدم صحّحه بإيده كان يضيع. دلوقتي كل سطر بيعرف أصله:

- machine: نص جاي من المحرك، إعادة الترجمة تحدّثه عادي.
- human: المستخدم عدّله بإيده، إعادة الترجمة ما تلمسوش خالص.
- stale: سطر المستخدم عدّله، بس النص الأصلي اللي اترجم منه اتغيّر بعده،
  فالترجمة القديمة مش صحيحة. بنسيبه زي ما هو (مش بنمسح شغل حد)، وبنقول
  للمستخدم بصراحة إنه قديم، ومش بنقول عليه «محمي» كأنه سليم.

قواعد مقصودة:
- الأصل والحالة بيتحفظوا في ملف جانبي جنب الترجمة: `<file>.srt.edits.json`،
  فالتعديل بيفضل معروف بعد ما البرنامج يتقفل ويقوم تاني.
- الملف الجانبي بيسجّل بصمة نص كل سطر وقت ما إحنا كتبناه آخر مرة. لو النص في
  الملف اتغيّر من بره (محرر تاني)، بنكتشفه ونعتبره تعديل يدوي محمي، بدل ما
  نكتب فوقه وإحنا فاكرينه نص محرك.
- بنسجّل بصمة النص الأصلي اللي اترجم منه (لكل سطر لو الأعداد متطابقة،
  وللملف كله على الأقل)، عشان «الأصل اتغيّر» تبقى حقيقة معروفة مش تخمين.
- لو عدد السطور في الملف مش زي عدد السطور في المستند، بنرفض الدمج ونقول
  كده: مش بنخمّن مين يقابل مين. ملف المستخدم يفضل زي ما هو.
- الموديول ده مفيش فيه أي Qt ولا أي محرك ترجمة: بيتقرا ويتكتب من الاختبارات
  ومن غير واجهة.
"""

import hashlib
import json
import os

FORMAT = "subflow-edits"
VERSION = 1
SUFFIX = ".edits.json"

MACHINE = "machine"
HUMAN = "human"

FRESH = "fresh"
EDITED = "edited"
STALE = "stale"

_DIGEST_CHARS = 12


def digest(text):
    """بصمة قصيرة لنص السطر. مش تشفير، بس تمييز: النص اتغيّر ولا لأ."""
    value = " ".join(str(text or "").split())
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:_DIGEST_CHARS]


def source_digest(rows):
    """بصمة النص الأصلي كله: بتقول إن الملف الأصلي اتغيّر، من غير ما تقول فين."""
    parts = [" ".join(str(row[2]).split()) for row in rows or []]
    return hashlib.sha1("\n".join(parts).encode("utf-8")).hexdigest()[:_DIGEST_CHARS]


class Cue(object):
    """سطر واحد في الترجمة: التوقيت والنص، ومين كتب النص، وأصله."""

    __slots__ = ("start", "end", "text", "source", "origin", "stale", "mark",
                 "blocked")

    def __init__(self, start=0.0, end=0.0, text="", source="", origin=MACHINE,
                 stale=False, mark=None, blocked=False):
        self.start = float(start)
        self.end = float(end)
        self.text = str(text or "")
        self.source = str(source or "")
        self.origin = HUMAN if str(origin) == HUMAN else MACHINE
        self.stale = bool(stale)
        self.mark = mark or digest(self.text)
        # محجوب: البوابة رفضت الترجمة، والحرق لازم يعدّي على السطر صامت.
        # العلامة دي بتسافر مع المستند نفسه، فكل حفظ بيعدي على المستند
        # بيحملها، ومفيش مسار محتاج يفتكر يمررها.
        self.blocked = bool(blocked)

    def state(self):
        if self.stale:
            return STALE
        return EDITED if self.origin == HUMAN else FRESH

    def protected(self):
        return self.origin == HUMAN

    def to_row(self):
        return [self.start, self.end, self.text]

    def to_json(self):
        record = {"h": self.mark, "o": self.origin}
        if self.origin == HUMAN:
            record["s"] = self.source
        if self.stale:
            record["stale"] = True
        if self.blocked:
            record["b"] = True
        return record

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict):
            return None
        return cls(origin=data.get("o"), source=data.get("s") or "",
                   stale=bool(data.get("stale")), mark=data.get("h"),
                   blocked=bool(data.get("b")))


class MergeReport(object):
    """نتيجة الدمج: إيه اللي اتحفظ وإيه اللي اتحدّث وإيه اللي شكله قديم.

    aligned=False معناها إننا رفضنا نلمس الملف: عدد السطور مختلف، فمفيش
    مقابلة مضمونة بين سطر وسطر. المستخدم لازم يعرف ده، مش يتقال له «تم».
    """

    def __init__(self, aligned=True, reason=""):
        self.aligned = bool(aligned)
        self.reason = reason
        self.total = 0
        self.kept = 0            # سطر المستخدم زي ما هو
        self.refreshed = 0       # سطر محرك اتحدّث
        self.stale = 0           # سطر محمي والأصل بتاعه اتغيّر
        self.translated = 0      # سطر محمي اترجم بالقوة لما المستخدم طلب
        self.unverified = 0      # سطر محمي ومش عارفين نأكد إن أصله زي ما هو

    def __repr__(self):
        return ("MergeReport(aligned=%r kept=%d refreshed=%d stale=%d "
                "translated=%d unverified=%d)"
                % (self.aligned, self.kept, self.refreshed, self.stale,
                   self.translated, self.unverified))

    def changed(self):
        return bool(self.aligned and (self.refreshed or self.translated
                                      or self.stale or self.kept))

    def to_dict(self):
        return {"aligned": self.aligned, "reason": self.reason,
                "total": self.total, "kept": self.kept,
                "refreshed": self.refreshed, "stale": self.stale,
                "translated": self.translated, "unverified": self.unverified}


class Document(object):
    """ترجمة واحدة: سطورها، ومصدر كل سطر، والنص الأصلي اللي اترجمت منه."""

    def __init__(self, cues=None, source_file="", target_lang="", target_file="",
                 src_digest="", provenance_ok=True):
        self.cues = list(cues or [])
        self.source_file = str(source_file or "")
        self.target_lang = str(target_lang or "")
        self.target_file = str(target_file or "")
        self.src_digest = str(src_digest or "")
        self.provenance_ok = bool(provenance_ok)

    # ---- بناء ----
    @classmethod
    def from_rows(cls, rows, sources=None, origin=MACHINE):
        cues = []
        for position, row in enumerate(rows or []):
            source = sources[position] if sources and position < len(sources) else ""
            cues.append(Cue(row[0], row[1], row[2], source=source, origin=origin))
        return cls(cues)

    def rows(self):
        return [cue.to_row() for cue in self.cues]

    def __len__(self):
        return len(self.cues)

    # ---- سؤال ----
    def state_of(self, index):
        if 0 <= int(index) < len(self.cues):
            return self.cues[int(index)].state()
        return FRESH

    def protected(self):
        return [index for index, cue in enumerate(self.cues) if cue.protected()]

    def stale_cues(self):
        return [index for index, cue in enumerate(self.cues) if cue.stale]

    def states(self):
        return [cue.state() for cue in self.cues]

    # ---- تعديل المستخدم ----
    def set_text(self, index, text):
        cue = self.cues[int(index)]
        cue.text = str(text or "")
        cue.mark = digest(cue.text)
        if cue.origin != HUMAN:
            cue.origin = HUMAN
            cue.stale = False
        # اللي بيكتب ترجمة بنفسه معناه إن السطر مش محجوب خلاص
        cue.blocked = False
        return cue

    def set_times(self, index, start, end):
        cue = self.cues[int(index)]
        cue.start, cue.end = float(start), float(end)
        return cue

    def accept(self, indices):
        """«السطر ده صح زي ما هو»: بيشيل الحجب من غير ما يغيّر نص.

        الترجمة الصح ممكن تكون نفس نص المصدر (اسم، رقم، "OK")، فمفيش حاجة
        تتكتب - والفعل ده هو اللي بيقول إن السطر سليم.
        """
        cleared = 0
        for index in sorted({int(value) for value in indices or []}):
            if 0 <= index < len(self.cues) and self.cues[index].blocked:
                self.cues[index].blocked = False
                cleared += 1
        return cleared

    def blocked(self):
        return [index for index, cue in enumerate(self.cues) if cue.blocked]

    def set_blocked(self, indices):
        """يعلّم الحجب على السطور: الحقيقة على السطر، وبتسافر مع المستند."""
        wanted = {int(value) for value in indices or []}
        for index, cue in enumerate(self.cues):
            cue.blocked = index in wanted
        return self.blocked()

    def release(self, indices):
        """«اترجمه بالرغم من كده»: السطر يرجع نص محرك، فالمرة الجاية بيتحدّث.

        النص اللي في الملف ما بيتغيّرش دلوقتي؛ اللي بيتغيّر إنه بقى مش محمي.
        """
        freed = []
        for index in sorted(set(int(value) for value in indices or [])):
            if 0 <= index < len(self.cues):
                self.cues[index].origin = MACHINE
                self.cues[index].stale = False
                freed.append(index)
        return freed

    def sync(self, rows):
        """مطابقة المستند مع السطور اللي في الملف بعد أي تعديل في المحرر.

        السطر اللي نصه اتغيّر عن اللي إحنا عارفينه بقى تعديل يدوي. السطور
        الزيادة (المستخدم ضافها) تعديل يدوي كمان. السطر اللي نصه زي ما هو
        بيفضل على أصله، فالترجمة الآلية لسه بتحدّثه في المرة الجاية.

        لو عدد السطور اتغيّر (مسح سطر أو زوّد سطر)، المطابقة بالنص مش بالموضع:
        وإلا كل سطر بعد السطر اللي اتشال كان هيبقى «تعديل يدوي» بالغلط،
        وإعادة الترجمة كانت هتسيب ترجمة المحرك القديمة كلها.
        """
        rows = list(rows or [])
        if len(rows) == len(self.cues):
            for position, row in enumerate(rows):
                cue = self.cues[position]
                text = str(row[2] or "")
                cue.start, cue.end = float(row[0]), float(row[1])
                cue.text = text
                if digest(text) != cue.mark:
                    cue.mark = digest(text)
                    cue.origin = HUMAN
                    cue.stale = False
                    cue.blocked = False
            return self
        buckets = {}
        for cue in self.cues:
            buckets.setdefault(cue.mark, []).append(cue)
        cues = []
        for row in rows:
            text = str(row[2] or "")
            bucket = buckets.get(digest(text))
            if bucket:
                cue = bucket.pop(0)
                cue.start, cue.end, cue.text = float(row[0]), float(row[1]), text
                cues.append(cue)
            else:
                cues.append(Cue(row[0], row[1], text, origin=HUMAN))
        self.cues = cues
        return self

    # ---- تراجع المحرر ----
    def snapshot(self):
        """حالة كاملة ترجع بالتراجع في المحرر، بالحماية اللي كانت ساعتها."""
        return [(cue.start, cue.end, cue.text, cue.source, cue.origin,
                 cue.stale, cue.mark) for cue in self.cues]

    def restore(self, snapshot):
        self.cues = [Cue(*item) for item in (snapshot or [])]
        return self

    # ---- الدمج مع ترجمة جديدة ----
    def apply_machine(self, texts, sources, translate_edited=False, src_changed=None):
        """بيدمج ترجمة المحرك الجديدة في المستند ويحترم اللي المستخدم عدّله.

        texts: نص المحرك لكل سطر (None معناه إن السطر مش من حق المحرك).
        sources: النص الأصلي الحالي لكل سطر.
        translate_edited: المستخدم طلب صراحةً يترجم المعدّل كمان.
        src_changed: هل الملف الأصلي اتغيّر؟ (لما مفيش نص أصلي لكل سطر)
        """
        report = MergeReport()
        report.total = len(self.cues)
        if not self.provenance_ok:
            return MergeReport(False, "provenance")
        if len(texts or []) != len(self.cues) or len(sources or []) != len(self.cues):
            return MergeReport(False, "count")
        whole_file_changed = None if src_changed is None else bool(src_changed)
        for index, cue in enumerate(self.cues):
            new_text = texts[index]
            source = str(sources[index] or "")
            if cue.origin == HUMAN:
                if translate_edited and new_text is not None:
                    cue.text = str(new_text)
                    cue.origin = MACHINE
                    cue.stale = False
                    report.translated += 1
                elif cue.source:
                    cue.stale = cue.source != source
                    if cue.stale:
                        report.stale += 1
                    else:
                        report.kept += 1
                else:
                    # مفيش نص أصلي مسجّل للسطر ده: الحكم من الملف كله.
                    cue.stale = bool(whole_file_changed)
                    if cue.stale:
                        report.stale += 1
                    else:
                        report.kept += 1
                        if whole_file_changed is None:
                            report.unverified += 1
            else:
                if new_text is not None and str(new_text) != cue.text:
                    cue.text = str(new_text)
                cue.stale = False
                report.refreshed += 1
            if source:
                cue.source = source
            cue.mark = digest(cue.text)
        return report

    # ---- تخزين ----
    def to_json(self):
        return {"format": FORMAT, "version": VERSION,
                "source_file": self.source_file,
                "target_lang": self.target_lang,
                "src_digest": self.src_digest,
                "cue_count": len(self.cues),
                "cues": [cue.to_json() for cue in self.cues]}

    @classmethod
    def from_json(cls, data, provenance_ok=True):
        if not isinstance(data, dict) or str(data.get("format") or "") != FORMAT:
            return None
        try:
            version = int(data.get("version"))
        except (TypeError, ValueError):
            return None
        if version > VERSION:
            return None
        records = data.get("cues")
        if not isinstance(records, list):
            return None
        cues = []
        for record in records:
            cue = Cue.from_json(record)
            if cue is not None:
                cues.append(cue)
        count = data.get("cue_count")
        aligned = provenance_ok
        if count is not None:
            try:
                aligned = int(count) == len(cues)
            except (TypeError, ValueError):
                aligned = False
        return cls(cues, source_file=data.get("source_file") or "",
                   target_lang=data.get("target_lang") or "",
                   src_digest=data.get("src_digest") or "",
                   provenance_ok=aligned)


# ---------- تشغيل إعادة الترجمة ----------

def carry_blocks(document, fresh):
    """حجب الترجمة الجديدة بيسافر للمستند المدموج، على سطور المحرك بس.

    من غير كده إعادة الترجمة بتمسح حكم البوابة: المستند القديم مالوش فكرة عن
    السطور اللي الترجمة الجديدة فشلت فيها، فالسطر كان هيطلع للنار بنص مش
    مقروء. سطور المستخدم ما بتتحجبش من ملف ترجمة تاني: النص اللي هو شايفه هو
    اللي بيتحرق.
    """
    if fresh is None or len(fresh.cues) != len(document.cues):
        return document
    wanted = set(fresh.blocked())
    for index, cue in enumerate(document.cues):
        if cue.origin == MACHINE:
            cue.blocked = index in wanted
    return document


def merge_translation(document, machine_rows, source_rows, write,
                      translate_edited=False, source_file="", target_lang="",
                      machine_file=""):
    """بيدمج ترجمة المحرك الجديدة في مستند المستخدم ويكتب الناتج.

    write: دالة بتكتب السطور وبترجّع المسار اللي اتكتب فعلاً (المحرك عنده
    write_subs اللي بيعمل .bak). لو الدمج مش مضمون (عدد سطور مختلف) الدالة
    دي مش بتنادي write خالص: ملف المستخدم يفضل زي ما هو.
    """
    texts = [str(row[2]) for row in machine_rows or []]
    sources = [str(row[2]) for row in source_rows or []]
    changed = None
    if document.src_digest:
        changed = source_digest(source_rows) != document.src_digest
    report = document.apply_machine(texts, sources,
                                    translate_edited=translate_edited,
                                    src_changed=changed)
    if not report.aligned:
        return report
    path = write(document.rows())
    document.target_file = str(path or document.target_file)
    if source_file:
        document.source_file = os.path.abspath(str(source_file))
    if target_lang:
        document.target_lang = str(target_lang)
    if document.src_digest:
        document.src_digest = source_digest(source_rows)
    # حجب الترجمة اللي لسه بندمجها هو الحكم الجديد على سطورها. المستند اللي
    # جنب ملفها هو مكانه، فبنقراه من هناك بدل ما كل مسار يفتكر يمرره.
    if machine_file:
        carry_blocks(document, load_sidecar(machine_file))
    # الكتابة اللي فشلت في صمت معناها إن الحماية مش هتشتغل المرة الجاية،
    # فالفشل بيتقال في التقرير بدل ما يتخزن في الفراغ
    report.sidecar_saved = bool(save_sidecar(document, document.target_file))
    return report


def record_translation(rows, source_rows, source_file="", target_lang="", target_file=""):
    """مستند لترجمة جديدة كلها من المحرك، ومعاه بصمة الأصل بتاعها."""
    sources = None
    if source_rows and len(rows) == len(source_rows):
        sources = [str(row[2]) for row in source_rows]
    document = Document.from_rows(rows, sources)
    document.target_file = str(target_file or "")
    if source_file:
        document.source_file = os.path.abspath(str(source_file))
    document.target_lang = str(target_lang or "")
    if source_rows:
        document.src_digest = source_digest(source_rows)
    return document


# ---------- الملف الجانبي ----------

def sidecar_path(target_path):
    return str(target_path or "") + SUFFIX


def save_sidecar(document, target_path=""):
    """كتابة ذرّية: ملف مؤقت جنبه وبعدين os.replace، زي ملف المشروع."""
    path = sidecar_path(target_path or document.target_file)
    if not path or path == SUFFIX:
        return ""
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            return ""
    text = json.dumps(document.to_json(), ensure_ascii=False, indent=1)
    temp = path + ".tmp"
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(temp, path)
    except OSError:
        try:
            os.remove(temp)
        except OSError:
            pass
        return ""
    return path


def load_sidecar(target_path):
    """بيقرا الملف الجانبي. ملف تالف أو مش موجود مش بيمنع فتح الترجمة."""
    path = sidecar_path(target_path)
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return Document.from_json(data)


def attach(target_path, rows, source_file="", target_lang="", src_digest=""):
    """مستند للترجمة دي: النصوص من الملف، والأصل من الملف الجانبي.

    لو الملف اتغيّر من بره (سطر مش زي البصمة اللي سجّلناها)، السطر ده بيتحسب
    تعديل يدوي. إحنا مش بنكتب فوق نص مش عارفينه.
    """
    document = load_sidecar(target_path)
    if document is None:
        document = Document.from_rows(rows)
    else:
        document.sync(rows)
    document.target_file = str(target_path or "")
    if source_file:
        document.source_file = str(source_file)
    if target_lang:
        document.target_lang = str(target_lang)
    if src_digest:
        document.src_digest = str(src_digest)
    return document


def _norm(path):
    return os.path.normcase(os.path.abspath(str(path or ""))) if path else ""


def find_document(folder, source_file, target_lang, exclude=""):
    """بيوّر على ترجمة قديمة لنفس الملف الأصلي ونفس اللغة الهدف.

    الاختيار بالأحدث وقت تعديل. لو لقى أكتر من واحدة بنرجّع الأحدث، والواجهة
    بتقول للمستخدم اسم الملف اللي اشتغلنا عليه.

    exclude: ملف الترجمة اللي لسه المحرك كاتبه. مستنده بيوصف السطور الجديدة،
    فمش هو «الترجمة القديمة اللي المستخدم عدّلها» اللي بندوّر عليها.
    """
    folder = str(folder or "")
    skip = _norm(exclude)
    wanted = _norm(source_file)
    if not folder or not os.path.isdir(folder):
        return None
    newest, newest_time = None, None
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    for name in names:
        if not name.lower().endswith(SUFFIX):
            continue
        path = os.path.join(folder, name)
        target = path[:-len(SUFFIX)]
        if not os.path.isfile(target):
            continue
        if skip and _norm(target) == skip:
            continue
        try:
            stamp = os.path.getmtime(target)
        except OSError:
            continue
        document = load_sidecar(target)
        if document is None or not document.cues:
            continue
        if wanted and _norm(document.source_file) != wanted:
            continue
        if target_lang and document.target_lang and document.target_lang != target_lang:
            continue
        if newest_time is None or stamp > newest_time:
            newest, newest_time = target, stamp
    return newest
