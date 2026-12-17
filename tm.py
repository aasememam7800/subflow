# -*- coding: utf-8 -*-
"""Translation Memory: ترجمات معتمدة بتتخزن وتُرجع لو الجملة اتكررت.

المفتاح مش الجملة لوحدها: (جملة مطبّعة + محرك + صيغة مخاطبة + نوع المحتوى)،
عشان نفس الجملة في مشهدين مختلفين ما تاخدش ترجمة مش مناسبة.
التطابق تام على النص المطبّع في الأول — المطابقة التقريبية بتيجي لما نعرف
إن المعدل بيستحق.
"""
import hashlib
import os
import re
import sqlite3
import threading
import unicodedata

DIACRITICS = re.compile(r"[\u064b-\u0652\u0670\u06d6-\u06ed]")
SPACES = re.compile(r"\s+")
PUNCT = {0x060c: ",", 0x061b: ";", 0x061f: "?", 0x2013: "-", 0x2014: "-",
         0x201c: '"', 0x201d: '"', 0x2018: "'", 0x2019: "'"}
# علامات الترقيم بتتشال خالص من مفتاح المقارنة: «Hello, world!» و«Hello world»
# لازم يبقوا نفس الجملة، وإلا الـTM مش هيلقط حاجة من تفريغ آلي.
PUNCT_CHARS = ".,!?;:'\"«»-–—()[]{}…"
PUNCT_STRIP = re.compile("[" + re.escape(PUNCT_CHARS) + "]+")


# توحيد الحروف اللي التفريغ الآلي بيكتبها بأشكال مختلفة (همزات، تاء مربوطة، ألف مقصورة)
LETTER_FOLD = {"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627",
               "\u0671": "\u0627", "\u0649": "\u064a", "\u0629": "\u0647",
               "\u0624": "\u0648", "\u0626": "\u064a"}


def normalize(text):
    """تطبيع للمقارنة: تشكيل، ترقيم عربي، مسافات، وحروف لاتينية كبيرة."""
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = value.translate(PUNCT)
    value = DIACRITICS.sub("", value)
    value = "".join(LETTER_FOLD.get(ch, ch) for ch in value)
    value = PUNCT_STRIP.sub(" ", value)
    value = SPACES.sub(" ", value).strip()
    return value.casefold()


def key_for(source, engine, formality="", content=""):
    raw = "\x1f".join([normalize(source), str(engine or "").lower(),
                       str(formality or ""), str(content or "")])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


# ---------- الذاكرة المستوردة: لغتها وحالتها في عمود المحرك ----------
# عمود المحرك نص حر وجزء من المفتاح، فبنستخدمه namespace: المستورد بيتخزن
# imp:pending:ar-en (مستورد، مستني مراجعة، عربي-إنجليزي)، وبعد الموافقة بيتحوّل
# لـimp:ok:ar-en. يعني ما فيش عمود جديد ولا هجرة، والمستورد عمره ما يقع تحت
# المفتاح الفاضي اللي الترجمة بترجع له - وده اللي كان بيخلي ملف fr-de يجاوب
# على مشروع ar-en بجملة ألمانية.
IMPORT_PENDING = "imp:pending:"
IMPORT_OK = "imp:ok:"
IMPORT_UNKNOWN = "?"


def _lang_part(value):
    text = str(value or "").strip().lower()
    text = text.split("-")[0].split("_")[0]
    if text in ("", "und", "unknown", "auto"):
        return IMPORT_UNKNOWN
    return text


def lang_pair(source_lang, target_lang):
    """الزوج زي ما بيتخزن: ar-en، أو ?-? لو الملف ما قالش لغته.

    ملاحظة للأقاليم: بناخد الجزء الأول بس، فـpt-BR وpt بيتخزنوا pt-XX - يعني
    ذاكرة برازيلية بتخدم مشروع برتغالي. مقبول دلوقتي لأن اللغات في التطبيق
    مش مقسومة بأقاليم؛ لو اتضافت يوم ما، لازم الزوج يحمل الإقليم كامل
    (pt-br-en) وإلا الترجمتين هيتخلطوا.
    """
    return "%s-%s" % (_lang_part(source_lang), _lang_part(target_lang))


def import_engine(state, source_lang, target_lang):
    """اسم المحرك لصف مستورد في حالة pending أو ok."""
    prefix = IMPORT_OK if str(state or "").lower() in ("ok", "approved") else IMPORT_PENDING
    return prefix + lang_pair(source_lang, target_lang)


def is_import_engine(engine):
    text = str(engine or "")
    return text.startswith(IMPORT_PENDING) or text.startswith(IMPORT_OK)


def engine_pair(engine):
    """الزوج اللي جوه اسم محرك مستورد، أو '' لو المحرك مش مستورد."""
    text = str(engine or "")
    for prefix in (IMPORT_OK, IMPORT_PENDING):
        if text.startswith(prefix):
            return text[len(prefix):]
    return ""


SCHEMA = """
CREATE TABLE IF NOT EXISTS tm (
    key TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    engine TEXT NOT NULL,
    formality TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    updated TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS tm_source ON tm(source);
"""


class Memory(object):
    """ذاكرة واحدة لكل التطبيق، بتتشارك بين خيط الواجهة وخيط الشغل.

    الاتصال بيتفتح أول مرة من الخيط اللي بيلمس الذاكرة الأول (غالبًا خيط الواجهة
    وقت عرض عدد السطور)، والترجمة بعدها بتقرا وتكتب من خيط تاني. sqlite3 بيرفض
    ده افتراضيًا (check_same_thread=True) ويرمي ProgrammingError، فالفتح هنا
    متعدد الخيوط والقفل بيمنع تداخل العمليات على نفس الاتصال.
    """

    def __init__(self, path):
        self.path = path
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
        with self._lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def get(self, source, engine, formality="", content=""):
        with self._lock:
            row = self.conn.execute("SELECT target FROM tm WHERE key = ?",
                                    (key_for(source, engine, formality, content),)).fetchone()
        return row[0] if row else None

    def put(self, source, target, engine, formality="", content=""):
        if not str(source or "").strip() or not str(target or "").strip():
            return False
        with self._lock:
            self.conn.execute(
                "INSERT INTO tm (key, source, target, engine, formality, content) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET target=excluded.target, updated=CURRENT_TIMESTAMP",
                # المفتاح من النص المطبّع، لكن العمود بيحفظ النص زي ما المستخدم
                # كتبه: التصدير لملف TMX بيمشي على العمود ده، والتطبيع بيضيّع
                # حالة الحروف والتشكيل.
                (key_for(source, engine, formality, content),
                 " ".join(str(source).split()), str(target),
                 str(engine or "").lower(), str(formality or ""), str(content or "")))
            self.conn.commit()
        return True

    def put_many(self, rows, engine=""):
        """كتابة دفعة في معاملة واحدة: إما كلها تتكتب أو ولا صف يتكتب.

        rows: [(أصل، ترجمة)] أو [(أصل، ترجمة، صيغة، نوع محتوى)].
        بيرجّع عدد الصفوف اللي اتكتبت. لو أي صف وقع، الباقي بيترجع زي ما كان
        والاستثناء بيطلع زي ما هو - عشان الاستيراد ما يسيبش الذاكرة نص نص.
        """
        written = 0
        with self._lock:
            try:
                for row in rows or ():
                    if isinstance(row, dict):
                        # كل صف بمحركه: الاستيراد بيحط زوج لغته في اسم المحرك
                        source = row.get("source", "")
                        target = row.get("target", "")
                        row_engine = row.get("engine", engine)
                        formality = row.get("formality", "")
                        content = row.get("content", "")
                    else:
                        source = row[0] if len(row) > 0 else ""
                        target = row[1] if len(row) > 1 else ""
                        row_engine = engine
                        formality = row[2] if len(row) > 2 else ""
                        content = row[3] if len(row) > 3 else ""
                    if not str(source or "").strip() or not str(target or "").strip():
                        continue
                    self.conn.execute(
                        "INSERT INTO tm (key, source, target, engine, formality, content) "
                        "VALUES (?,?,?,?,?,?) "
                        "ON CONFLICT(key) DO UPDATE SET target=excluded.target, "
                        "updated=CURRENT_TIMESTAMP",
                        (key_for(source, row_engine, formality, content),
                         " ".join(str(source).split()), str(target),
                         str(row_engine or "").lower(), str(formality or ""),
                         str(content or "")))
                    written += 1
            except BaseException:
                # كل الصفوف اللي اتكتبت في المعاملة دي بترجع مكانها
                self.conn.rollback()
                raise
            self.conn.commit()
        return written

    def imported(self, state="pending"):
        """الصفوف المستوردة في حالة معيّنة، ومعاها زوج اللغة اللي الملف قاله."""
        prefix = IMPORT_OK if str(state or "").lower() in ("ok", "approved") else IMPORT_PENDING
        with self._lock:
            rows = self.conn.execute(
                "SELECT key, source, target, engine FROM tm WHERE engine LIKE ? "
                "ORDER BY source", (prefix + "%",)).fetchall()
        return [{"key": row[0], "source": row[1], "target": row[2],
                 "engine": row[3], "pair": engine_pair(row[3])} for row in rows]

    def imported_count(self, state="pending"):
        prefix = IMPORT_OK if str(state or "").lower() in ("ok", "approved") else IMPORT_PENDING
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM tm WHERE engine LIKE ?",
                (prefix + "%",)).fetchone()
        return int(row[0]) if row else 0

    def approve_imports(self, keys=None, source_lang=None, target_lang=None):
        """موافقة على صفوف مستوردة: من pending لـok في معاملة واحدة.

        keys فاضية = كل المستني. لو اتحدد زوج لغات بيتغيّر معاهم، عشان ملف
        مش معروف لغته المستخدم يحددها وقت المراجعة.
        """
        wanted = None if keys is None else set(str(key) for key in keys)
        moved = 0
        with self._lock:
            try:
                rows = self.conn.execute(
                    "SELECT key, source, target, engine, formality, content "
                    "FROM tm WHERE engine LIKE ?", (IMPORT_PENDING + "%",)).fetchall()
                for key, source, target, engine, formality, content in rows:
                    if wanted is not None and key not in wanted:
                        continue
                    pair = (lang_pair(source_lang, target_lang)
                            if (source_lang or target_lang) else engine_pair(engine))
                    new_engine = IMPORT_OK + pair
                    self.conn.execute("DELETE FROM tm WHERE key = ?", (key,))
                    self.conn.execute(
                        "INSERT INTO tm (key, source, target, engine, formality, content) "
                        "VALUES (?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                        "target=excluded.target, updated=CURRENT_TIMESTAMP",
                        (key_for(source, new_engine, formality, content), source,
                         target, new_engine, formality, content))
                    moved += 1
            except BaseException:
                self.conn.rollback()
                raise
            self.conn.commit()
        return moved

    def discard_imports(self, keys=None):
        """حذف صفوف مستوردة (المختارين أو كل المستني) في معاملة واحدة."""
        wanted = None if keys is None else set(str(key) for key in keys)
        removed = 0
        with self._lock:
            try:
                rows = self.conn.execute(
                    "SELECT key FROM tm WHERE engine LIKE ?",
                    (IMPORT_PENDING + "%",)).fetchall()
                for (key,) in rows:
                    if wanted is not None and key not in wanted:
                        continue
                    self.conn.execute("DELETE FROM tm WHERE key = ?", (key,))
                    removed += 1
            except BaseException:
                self.conn.rollback()
                raise
            self.conn.commit()
        return removed

    def retag(self, old_engine, new_engine):
        """بيغيّر محرك كل الصفوف اللي على محرك معيّن (هجرة المستورد القديم)."""
        moved = 0
        with self._lock:
            try:
                rows = self.conn.execute(
                    "SELECT key, source, target, formality, content FROM tm WHERE engine = ?",
                    (str(old_engine or ""),)).fetchall()
                for key, source, target, formality, content in rows:
                    self.conn.execute("DELETE FROM tm WHERE key = ?", (key,))
                    self.conn.execute(
                        "INSERT INTO tm (key, source, target, engine, formality, content) "
                        "VALUES (?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                        "target=excluded.target, updated=CURRENT_TIMESTAMP",
                        (key_for(source, new_engine, formality, content), source,
                         target, str(new_engine or ""), formality, content))
                    moved += 1
            except BaseException:
                self.conn.rollback()
                raise
            self.conn.commit()
        return moved

    def stats(self):
        with self._lock:
            total = self.conn.execute("SELECT COUNT(*) FROM tm").fetchone()[0]
        return {"entries": int(total)}

    def close(self):
        try:
            with self._lock:
                self.conn.close()
        except Exception:
            pass


def open_memory(path):
    """بيفتح الـTM، وبيرجّع None لو حصل خطأ (الميزة تتعطّل من غير ما الترجمة تقف)."""
    try:
        return Memory(path)
    except Exception:
        return None


def merge_rows(rows, pending, engine_result, hits):
    """بيرجّع قايمة بنفس ترتيب وطول rows: اللي جه من الذاكرة واللي اترجم دلوقتي.

    pending: فهارس السطور اللي اتبعتت للمحرك (بالترتيب).
    engine_result: نتيجة المحرك لنفس الفهارس.
    """
    by_index = dict(zip(pending, engine_result))
    merged = []
    for index, row in enumerate(rows):
        if index in hits:
            merged.append([row[0], row[1], hits[index]])
        elif index in by_index:
            merged.append(list(by_index[index]))
    return merged
