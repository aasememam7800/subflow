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


# خط الحروف: بيتحدد من الحروف اللي في النص نفسه، مش من اسم اللغة.
_SCRIPTS = (
    ("arabic", re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]")),
    ("hebrew", re.compile(r"[\u0590-\u05ff]")),
    ("cyrillic", re.compile(r"[\u0400-\u04ff]")),
    ("greek", re.compile(r"[\u0370-\u03ff]")),
    ("cjk", re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")),
    ("latin", re.compile(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]")),
)
# اللغة الهدف ← خطها. اللي مش في الجدول لاتيني: أغلب لغات البرنامج كده،
# والجدول بيتوسّع لما تيجي لغة بخط تاني.
TARGET_SCRIPTS = {
    "ar": "arabic", "fa": "arabic", "ur": "arabic", "ps": "arabic", "ku": "arabic",
    "he": "hebrew", "yi": "hebrew",
    "ru": "cyrillic", "uk": "cyrillic", "bg": "cyrillic", "sr": "cyrillic",
    "mk": "cyrillic", "be": "cyrillic",
    "el": "greek",
    "zh": "cjk", "ja": "cjk", "ko": "cjk",
}


# حالة مش خط: تعادل بين خطين. القيمة مقصودة إنها مش اسم خط ومش كود لغة،
# عشان أي كود بياخد ناتج script_of ما يعدّيهاش للترجمة كأنها لغة.
TIE_BETWEEN_SCRIPTS = "<tie between two scripts>"


def script_of(text):
    """خط أغلب حروف النص، أو "" لما مفيش حروف مصنّفة، أو TIE_BETWEEN_SCRIPTS للتعادل.

    الأغلبية مش أول تطابق: نص إنجليزي فيه كلمة عربية كان بيترجع «عربي» لأن
    العربي أول الجدول، فالترجمة اللاتينية اللي فيه كانت بتتحسب عربي وتترفض
    لهدف لاتيني. الحكم بعدد الحروف، مش بترتيب الجدول.

    نص من أرقام وعلامات بس مالوش خط، ومالوش رأي: صف فيه رقم لازم يعدّي،
    لأن رفضه أخطر من العيب اللي الحماية دي بتصلحه.
    """
    # الحروف بس: الأرقام العربية الهندية (٠-٩) جوه نطاق الخط العربي، لكنها
    # أرقام مش حروف، وصف فيها رقم مالوش رأي.
    letters = "".join(ch for ch in str(text or "") if ch.isalpha())
    if not letters:
        return ""
    counts = [(len(pattern.findall(letters)), name) for name, pattern in _SCRIPTS]
    best = max(count for count, _name in counts)
    winners = [name for count, name in counts if count == best]
    if not best:
        return ""
    if len(winners) > 1:
        # تعادل: النص مالوش خط واحد، والقرار اللي بياخده ترتيب الجدول مش النص.
        # مفيش جواب أمين هنا، فبنقول كده بدل ما نخمّن
        return TIE_BETWEEN_SCRIPTS
    return winners[0]


def target_script(lang):
    """خط اللغة الهدف من كودها، ولاتيني للّي مش في الجدول."""
    return TARGET_SCRIPTS.get(str(lang or "").lower(), "latin")


def script_fits(text, target_lang):
    """الصف ينفع للغة الهدف؟

    ثلاث حالات: خط معروف بيقارن بخط اللغة؛ نص مالوش حروف خالص (أرقام وعلامات)
    بيفوت، لأن رفضه أخطر من العيب اللي الحماية دي بتصلحه؛ وتعادي بين خطين
    ما بيتعدّاش - السطر بيتترجم من جديد. الترجمة الزيادة أرخص من نشر لغة غلط.
    """
    found = script_of(text)
    if found == TIE_BETWEEN_SCRIPTS:
        return False
    if found:
        return found == target_script(target_lang)
    # مفيش خط معروف: نص من أرقام وعلامات، أو خط مش في الجدول (الهندية مثلًا).
    # ما بيتعدّاش عليه حكم، فبيفوت زي الأول
    return True


def key_for(source, engine, formality="", content="", source_lang="", target_lang=""):
    """المفتاح: النص المطبّع + المحرك + الصيغة + نوع المحتوى + زوج اللغة.

    زوج اللغة كان ناقص، فترجمة عربية محفوظة كانت بترجع لطلب كوري: نفس الجملة
    ونفس المحرك ونفس الصيغة = نفس المفتاح، واللغة اللي اتطلب بيها مش في الحساب.
    """
    parts = [normalize(source), str(engine or "").lower(),
             str(formality or ""), str(content or "")]
    src, dst = str(source_lang or "").lower(), str(target_lang or "").lower()
    if src or dst:
        parts.extend([src, dst])
    # من غير زوج، المفتاح لازم يطلع نفس بايتات مفتاح 4.0.0: أربعة أجزاء بفاصل
    # واحد. زيادة فاصلين فاضيين بتخلي كل صف في ذاكرة موجودة مش موجود.
    raw = "\x1f".join(parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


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

    def get(self, source, engine, formality="", content="", source_lang="", target_lang=""):
        """الترجمة المحفوظة، وبعدين صف 4.0.0 اللي من غير زوج.

        القراءة بزوج بتجرّب مفتاح الزوج الأول. لو ملقاتش، بتجرّب المفتاح القديم
        من غير زوج، لأن كل صف كتبته 4.0.0 (وكل صف جاي من TMX) مكتوب بيه.
        من غير المحاولة التانية الذاكرة القديمة بتفضل موجودة ومش بتُقرأ.
        """
        keys = [key_for(source, engine, formality, content, source_lang, target_lang)]
        if source_lang or target_lang:
            keys.append(key_for(source, engine, formality, content))
        with self._lock:
            for position, key in enumerate(keys):
                row = self.conn.execute("SELECT target FROM tm WHERE key = ?",
                                        (key,)).fetchone()
                if not row:
                    continue
                # الصف اللي من غير زوج هو احتياطي: بياخد دوره بس لو خط حروفه
                # ينفع للغة الهدف. صف فرنساوي في خانة ألماني بيتخطى، والصف
                # اللي فيه أرقام بس مالوش خط فبيعدّي.
                if position and not script_fits(row[0], target_lang):
                    continue
                return row[0]
        return None

    def put(self, source, target, engine, formality="", content="",
            source_lang="", target_lang=""):
        if not str(source or "").strip() or not str(target or "").strip():
            return False
        with self._lock:
            self.conn.execute(
                "INSERT INTO tm (key, source, target, engine, formality, content) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET target=excluded.target, updated=CURRENT_TIMESTAMP",
                # المفتاح من النص المطبّع، لكن العمود بيحفظ النص زي ما المستخدم
                # كتبه: التصدير لملف TMX بيمشي على العمود ده، والتطبيع بيضيّع
                # حالة الحروف والتشكيل.
                (key_for(source, engine, formality, content, source_lang, target_lang),
                 " ".join(str(source).split()), str(target),
                 str(engine or "").lower(), str(formality or ""), str(content or "")))
            self.conn.commit()
        return True

    def put_many(self, rows, engine="", source_lang="", target_lang=""):
        """كتابة دفعة في معاملة واحدة: إما كلها تتكتب أو ولا صف يتكتب.

        rows: [(أصل، ترجمة)] أو [(أصل، ترجمة، صيغة، نوع محتوى)].
        بيرجّع عدد الصفوف اللي اتكتبت. لو أي صف وقع، الباقي بيترجع زي ما كان
        والاستثناء بيطلع زي ما هو - عشان الاستيراد ما يسيبش الذاكرة نص نص.
        """
        written = 0
        with self._lock:
            try:
                for row in rows or ():
                    source = row[0] if len(row) > 0 else ""
                    target = row[1] if len(row) > 1 else ""
                    formality = row[2] if len(row) > 2 else ""
                    content = row[3] if len(row) > 3 else ""
                    if not str(source or "").strip() or not str(target or "").strip():
                        continue
                    self.conn.execute(
                        "INSERT INTO tm (key, source, target, engine, formality, content) "
                        "VALUES (?,?,?,?,?,?) "
                        "ON CONFLICT(key) DO UPDATE SET target=excluded.target, "
                        "updated=CURRENT_TIMESTAMP",
                        (key_for(source, engine, formality, content,
                                 source_lang, target_lang),
                         " ".join(str(source).split()), str(target),
                         str(engine or "").lower(), str(formality or ""),
                         str(content or "")))
                    written += 1
            except BaseException:
                # كل الصفوف اللي اتكتبت في المعاملة دي بترجع مكانها
                self.conn.rollback()
                raise
            self.conn.commit()
        return written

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
