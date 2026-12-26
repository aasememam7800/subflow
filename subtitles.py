# -*- coding: utf-8 -*-
"""
قواعد الترجمة على الشاشة: تقسيم السطور، سرعة القراءة، الخط المناسب لكل لغة،
وقراءة/كتابة ملفات srt و ass.

كل لغة ليها عائلة، وكل عائلة ليها حدودها:
- عربي/إنجليزي: بنقسم عند المسافات، 42 حرف في السطر، سطرين في الكارت.
- ياباني: بيتقسم في أي مكان (مفيش مسافات)، 20 حرف، وسرعة قراءة أبطأ.
- كوري: زي الياباني بس الحد 18 حرف.
"""

import codecs
import hashlib
import math
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
import unicodedata
import diag  # noqa: E402
import os

from atomic_write import atomic_write

try:
    from i18n import t
except Exception:      # بيشتغل من غير واجهة (اختبارات أو سكربتات)
    def t(text):
        return text
import re

SUBTITLE_FORMATS = (".srt", ".ass", ".vtt", ".ssa")
# سمك حدود النص الافتراضي: مكان واحد للرقم. بانل الحرق والمعاينات والتصدير
# والحرق بيسألوا عليه من هنا. قبل كده البانل كان بيقول 3 والباقي 2، فالشاشة
# كانت بتوعد بحاجة والملف اللي بيتحرق بيعمل حاجة تانية.
DEFAULT_OUTLINE = 2
# حجم خط الحرق الافتراضي. رقم واحد: البانل بيعرضه والحرق بيستخدمه،
# والقيمتين اللي كانوا 22 و28 كانوا معناهم إن المعاينة مش بتوصف الملف.
DEFAULT_FONT_SIZE = 28


def outline_width(value, default=DEFAULT_OUTLINE):
    """سُمك الحافة المخزّن، كرقم. الفاضي والغايب واحد: الافتراضي.

    الإعداد ممكن يتخزن "" (اختيار فاضي في الواجهة، أو إعداد قديم)، وكانت
    تلات بوابات بتقراه بتلات إجابات: بانل الحرق كان بيعرض 0، كاتب ASS وSSA
    كان بيرجّعه 2 بقاعدة مكتوبة في كل واحد منهم، وengine.auto_style كان
    بيرمي ValueError. رقم واحد وأساس واحد: "" مش قيمة، هو غياب، والغايب
    افتراضي (DEFAULT_OUTLINE) في كل مكان.

    قيمة مش رقم بترجع للافتراضي كمان: إعداد بايظ ما يوقفش حرق عشان سُمك
    حافة، والحافة 2 مش عيب يستاهل يفشّل الملف.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return int(default)
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return int(default)

FAMILY_OF_LANG = {
    "ar": "arabic",
    "en": "latin", "fr": "latin", "de": "latin", "tr": "latin",
    "ko": "korean",
    "ja": "japanese",
}

# سقف مدة الكارت في المسار الافتراضي: reflow بيقسّم أي كارت أطول من كده عند
# حد كلمة، ومش بيقطع جوه كلمة، ومش بينتج جزء أقصر من MIN_SPLIT_SECONDS.
PUNCT_CHARS = set(u".,!?\u061f\u060c:;\u061b\"'«»…-–—()[]{}<>*_/\\|`~+=#@$%^&")
MAX_CUE_SECONDS = 7.0
MIN_SPLIT_SECONDS = 0.6

@dataclass(frozen=True)
class CaptionLayout:
    """حدود الكارت في مكان واحد: عدد السطور، عرض السطر، وسرعة القراءة.

    السبب في وجود الكلاس: الرقم الواحد كان مكتوب في أكتر من ملف (التنسيق
    والفحص والتقرير)، فملف بيعدّي مكان ويفشل في مكان تاني لنفس السبب. كل
    اللي بيفرض حدًّا على المستخدم بيقرا من الكائن ده: كاتب الملف، والفحص،
    والتقرير اللي المستخدم بيقراه.

    max_chars = 0 معناها إن عرض السطر بيتقاس بالبكسل (خطوط السوشيال الرأسية
    بتقيس الحبر الفعلي بين الرَّيلين)، مش بعدد حروف. الباقي هندسة الفريم،
    وبيتستخدم في التصدير الرأسي بس.
    """

    max_lines: int
    cps: float
    max_chars: int = 0
    left: int = 0
    right: int = 0
    band_top: int = 0
    band_bottom: int = 0
    top_aligned: bool = False
    size: int = 0
    outline: int = 0
    line_length: int = 0
    frame_height: int = 1920

    @property
    def measured_width(self):
        """عرض السطر بيتقاس بالحبر المرسوم، مش بعدد الحروف."""
        return int(self.max_chars) <= 0

    @property
    def ass_margins(self):
        vertical = self.band_top if self.top_aligned else self.frame_height - self.band_bottom
        return self.left, self.right, vertical

    def limits(self):
        """التلاتة اللي التقرير والفحص بيعرضوا رقمها."""
        return {"max_chars": int(self.max_chars), "max_lines": int(self.max_lines),
                "cps": float(self.cps)}

    @classmethod
    def for_band(cls, band_top, band_bottom, size, outline, **fields):
        """عدد السطور اللي بتدخل الشريط، من ارتفاعه بالبكسل.

        بنقدّر ارتفاع السطر بزيادة محسوبة (خط بديل، تشكيل، وإطار) بدل ما
        نفترض إن السطر = em واحد.
        """
        advance = math.ceil(size * 1.18)
        lines = (band_bottom - band_top - 2 * outline) // advance
        return cls(max_lines=lines, size=size, outline=outline,
                   band_top=band_top, band_bottom=band_bottom, **fields)


# التلاتة اللي كل حاجة بتقرا منها: عدد السطور، عرض السطر، وسرعة القراءة.
# مفيش رقم منهم مكتوب في أي ملف تاني — الباقي بياخده من الكائن ده.
_FAMILY_LAYOUTS = {
    "arabic": CaptionLayout(max_chars=42, max_lines=2, cps=20.0),
    "latin": CaptionLayout(max_chars=42, max_lines=2, cps=20.0),
    "japanese": CaptionLayout(max_chars=20, max_lines=2, cps=9.0),
    "korean": CaptionLayout(max_chars=18, max_lines=2, cps=12.0),
}

# أقصر مدة كارت مسموحة لكل عائلة: حد توقيت، مش من التلاتة اللي فوق.
MIN_SECONDS = {"arabic": 0.9, "latin": 0.8, "japanese": 1.0, "korean": 1.0}

# أقصى صمت بين كارتين يسمح بلمّهم في كارت واحد. اللمّ بيمدّ الأول لحد نهاية
# التاني، فلو بينهم صمت أطول من كده نص التاني بيظهر على الشاشة قبل وقته
# بالصمت كله. نص ثانية هو اللي بيتقري كلام متصل؛ أطول من كده جملتين.
MERGE_GAP_SECONDS = 0.5

# شكل القاموس القديم، مشتق من الـlayouts عشان أي مستدعي قديم يفضل شغال
# من غير ما يبقى عنده رقم تاني.
LIMITS = {family: dict(layout.limits(), min_seconds=MIN_SECONDS[family])
          for family, layout in _FAMILY_LAYOUTS.items()}

FONT_OF_FAMILY = {
    "arabic": "Arial",
    "latin": "Arial",
    "japanese": "Yu Gothic",
    "korean": "Malgun Gothic",
}

FALLBACK_FONT = {"arabic": "Segoe UI", "latin": "Segoe UI",
                 "japanese": "Noto Sans CJK JP", "korean": "Noto Sans CJK KR"}

# علامات ممنوع السطر يبدأ بيها (بعدها بيبقى شكل السطر غلط)
NO_START = "、。，．,.!?！？:;؛،」』）)]】…"
NO_END = "「『（([【"


def family_from_text(text):
    """يخمّن عائلة اللغة من النص نفسه."""
    text = str(text or "")[:20000]
    korean = sum(1 for char in text if "\uac00" <= char <= "\ud7a3")
    japanese = sum(1 for char in text if "\u3040" <= char <= "\u30ff")
    arabic = sum(1 for char in text if "\u0600" <= char <= "\u06ff")
    if korean > arabic and korean >= japanese:
        return "korean"
    if japanese > arabic and japanese > korean:
        return "japanese"
    return "arabic" if arabic else "latin"


def family_for(lang):
    return FAMILY_OF_LANG.get(str(lang or "").lower(), "latin")


def layout_for(family):
    """حدود الكارت لعائلة اللغة، ككائن CaptionLayout واحد."""
    return _FAMILY_LAYOUTS.get(family, _FAMILY_LAYOUTS["latin"])


def limits_for(family):
    return dict(LIMITS.get(family, LIMITS["latin"]))


def font_for(family, override=""):
    if override:
        return override
    return FONT_OF_FAMILY.get(family, "Arial")


def is_cjk(family):
    return family in ("japanese", "korean")


def clean_text(text):
    """تنضيف بسيط: مسافات زيادة، وشرطات في الأول والآخر."""
    line = " ".join(str(text or "").split())
    line = line.strip(" -–—\t")
    return line


def clean_lines(text):
    """تنضيف كل سطر لوحده مع الاحتفاظ بفواصل الأسطر الصريحة."""
    parts = [clean_text(part) for part in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    parts = [part for part in parts if part]
    return "\n".join(parts)


def split_lines(text, family, max_chars=None):
    """يقسّم نص كارت واحد لسطور من غير ما يعدي الحد."""
    limit = int(max_chars or limits_for(family)["max_chars"])
    text = clean_text(text)
    if not text:
        return []
    if is_cjk(family):
        return _split_cjk(text, limit)
    return _split_words(text, limit)


def _split_words(text, limit):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        candidate = (current + " " + word).strip()
        # العدّاد هو اللي القارئ بيقراه، مش طول السلسلة: الوسم `{\an8}` بياخد
        # ستة حروف من الحد، فالسطر بيتقسم بدري والنص لسه واسع.
        if len(readable_text(candidate)) <= limit or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _readable_so_far(text):
    """طول اللي بيتقري في سطر لسه بيتجمّع حرف حرف.

    `readable_text` بيشيل البلوك الكامل `{\\...}`، وبلوك لسه مفتوح (زي `{\\a` في
    نص السطر) بيتحسب حروف عادية. في اللف الصيني السطر بيتبني حرف حرف، فالوسم
    بيعدّي على الحالة الناقصة دي وبياخد من الحد حروف مش موجودة في الصورة.
    """
    opened = text.rfind("{")
    if opened >= 0 and text.find("}", opened) < 0:
        text = text[:opened]
    return len(readable_text(text))


def _split_cjk(text, limit):
    lines = []
    current = ""
    for char in text:
        if not current:
            if char in NO_START and lines:
                lines[-1] += char
                continue
            current = char
            continue
        if _readable_so_far(current) >= limit:
            if char in NO_START:
                current += char
                lines.append(current)
                current = ""
                continue
            if current[-1] in NO_END:
                moved = current[-1]
                lines.append(current[:-1])
                current = moved + char
                continue
            lines.append(current)
            current = char
            continue
        current += char
    if current:
        lines.append(current)
    return lines


def join_lines(lines):
    return "\n".join(lines)


# الوسوم اللي مش نص: كتل ASS بين { } اللي بتبدأ بأمر (\pos, \an, \i ...)،
# ووسوم HTML زي <i> و<font ...>، وعلامات الاتجاه اللي بتتكتب عشان العرض.
# `{\...}` بس، مش أي `{...}`: الأقواس الحرفية اللي الحرق بيهرّبها (`\{name\}`)
# نص بيقراه القارئ وبتتحسب.
_ASS_TAG = re.compile(r"\{\\[^{}]*\}")
_HTML_TAG = re.compile(r"<[^<>]*>")
_BIDI_MARK = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def readable_text(text):
    """النص اللي القارئ بيقراه: بلا وسوم ASS ولا HTML ولا علامات اتجاه.

    العدّاد كان بيعدّ `{\an8}` و`<i>` وRLM كإنهم حروف، فسطر مليان وسوم كان
    بيطلع طويل وسطر قصير كان بيطلع أطول من الحقيقة - وكل حكم CPS مبني على
    الرقم ده كان غلط معاه.
    """
    value = _ASS_TAG.sub("", str(text or ""))
    value = _HTML_TAG.sub("", value)
    value = _BIDI_MARK.sub("", value)
    return " ".join(value.split())


def text_length(text):
    return len(readable_text(text))


def readable_positions(text):
    """أماكن الحروف اللي بتتقري في السلسلة الخام.

    القطع بيدوّر على ترقيم أو مسافة قبل الحد. لو الدوران ده على السلسلة الخام
    بيلاقي فاصلة جوه `{\\pos(10,20)}` ويقصّ عندها - فالفحص لازم يشوف الأماكن
    اللي القارئ شايفها بس.
    """
    text = str(text or "")
    positions = []
    index = 0
    length = len(text)
    while index < length:
        match = _ASS_TAG.match(text, index) or _HTML_TAG.match(text, index)
        if match is not None:
            index = match.end()
            continue
        if not _BIDI_MARK.match(text[index]):
            positions.append(index)
        index += 1
    return positions


def raw_index_for_readable(text, count):
    """أول مكان في السلسلة الخام اللي بيخلي اللي بيتقري `count` حرف.

    القطع بيحصل على مكان في السلسلة الخام، والعدّ بيحصل على اللي بيتقري. من غير
    الدالة دي القطع بيعدّ الحروف وبيقصّ الخام، فبيقطع جوه بلوك ASS
    (`{\\pos(10,20)\\an8}` بيطلع نصّه في سطر ونصّه في التاني).
    """
    text = str(text or "")
    try:
        count = int(count)
    except (TypeError, ValueError):
        return len(text)
    if count <= 0:
        return 0
    index = 0
    seen = 0
    length = len(text)
    while index < length:
        match = _ASS_TAG.match(text, index) or _HTML_TAG.match(text, index)
        if match is not None:
            index = match.end()
            continue
        if _BIDI_MARK.match(text[index]):
            index += 1
            continue
        index += 1
        seen += 1
        if seen >= count:
            return index
    return length


def reading_speed(text, seconds):
    """حروف في الثانية: نفس الرقم اللي qc وdelivery_qa بيحكموا بيه.

    الشاشة كانت بتقيس `len(text)`، فالوسوم بتتحسب حروف والرقم اللي الشخص
    بيشوفه بيخالف الرقم اللي الفحص بيحكم بيه على نفس السطر - والاتنين على
    نفس الشاشة.
    """
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        return 0.0
    if seconds <= 0:
        return 0.0
    return text_length(text) / seconds


def vertical_line_length(text, family):
    """Arabic counts base letters/digits; real ink width is checked separately."""
    if family == "arabic":
        return sum(char.isalnum() for char in text)
    return len(text.replace(RLM, ""))


def wrap_forced(text, family, limit=None, max_lines=None):
    """يلف النص على سطور، ومش بيرمي أي كلمة، ومش بيعدّي عدد السطور المسموح.

    قبل كده كان بيسيب (max_lines-1) سطر ويقسّم الباقي كله سطور زيادة، فكارت
    واحد كان ممكن يطلع 3-4 سطور وياخد تلت الصورة، والفحص نفسه كان بيقول
    «السطر طويل». دلوقتي لو النص مش داخل في العدد المسموح، بنعيد تقسيمه على
    عدد سطور أقل بحدود أوسع، فالكارت بيفضل سطرين والنص كله موجود.
    """
    info = limits_for(family)
    limit = int(limit or info["max_chars"])
    max_lines = max(1, int(max_lines or info["max_lines"]))
    text = clean_text(text)
    if not text:
        return ""
    lines = split_lines(text, family, limit)
    if len(lines) <= max_lines:
        return join_lines(lines)
    wider = max(limit, int(math.ceil(text_length(text) / float(max_lines))))
    lines = split_lines(text, family, wider)
    if len(lines) <= max_lines:
        return join_lines(lines)
    head = lines[:max_lines - 1]
    tail = " ".join(lines[max_lines - 1:]) if not is_cjk(family) else "".join(lines[max_lines - 1:])
    head.append(tail)
    return join_lines(head)



NON_FINAL_AR = set("""من في على إلى عن مع بين بعد قبل حيث حتى أو ثم لكن بل قد ما لا لم لن
أن إن كان كانت كما هذا هذه ذلك تلك هو هي هم نحن أنت أنا التي الذي الذين عند لدى نحو
خلال دون سوف ليس ليست كل بعض أي إذا كي لكي بسبب رغم غير مثل ضد""".split())
NON_FINAL_EN = set("""the a an of to in on at for with by from as and or but if than that
this these those is are was were be been being not no nor so such into onto about""".split())
CUT_PUNCT = ("،", ",", ".", "؟", "!", ":", "؛", ";", "?", "…")


def _non_final(family):
    if family == "arabic":
        return NON_FINAL_AR
    if family == "latin":
        return NON_FINAL_EN
    return set()


def _halve_text(text, family):
    """نصّين عند حد كلمة، وبيفضّل نهاية جملة على كلمة معلّقة.

    بيرجّع None لو مفيش مكان للتقسيم. الترتيب: أقرب نقطة ترقيم للنص، وإلا أقرب
    حد كلمة مش معلّق، وإلا أقرب حد كلمة.
    """
    text = clean_text(text)
    if not text:
        return None
    if is_cjk(family):
        if len(text) < 2:
            return None
        cut = len(text) // 2
        while cut > 1 and (text[cut] in NO_START or text[cut - 1] in NO_END):
            cut -= 1
        if cut <= 0 or cut >= len(text):
            return None
        return text[:cut], text[cut:]
    words = text.split()
    if len(words) < 2:
        return None
    total = sum(len(word) for word in words) + len(words) - 1
    target = total / 2.0
    blocked = _non_final(family)
    punct_cut = punct_diff = None
    free_cut = free_diff = None
    acc = 0
    for index in range(1, len(words)):
        acc += len(words[index - 1]) + 1
        diff = abs(acc - target)
        left_word = words[index - 1]
        if left_word.endswith(CUT_PUNCT) and 0.3 * total <= acc <= 0.7 * total:
            if punct_diff is None or diff < punct_diff:
                punct_cut, punct_diff = index, diff
        if left_word not in blocked:
            right_word = words[index] if index < len(words) else ""
            breaks_phrase = family == "arabic" and right_word.startswith("ال")
            if not breaks_phrase and (free_diff is None or diff < free_diff):
                free_cut, free_diff = index, diff
    best_cut = punct_cut if punct_cut is not None else free_cut
    if best_cut is None:
        best_diff = None
        acc = 0
        for index in range(1, len(words)):
            acc += len(words[index - 1]) + 1
            diff = abs(acc - target)
            if best_diff is None or diff < best_diff:
                best_cut, best_diff = index, diff
    if best_cut is None or best_cut <= 0 or best_cut >= len(words):
        return None
    return " ".join(words[:best_cut]), " ".join(words[best_cut:])


def word_spans_for(rows, word_clock):
    """(بداية، نهاية) كل كلمة في كل صف، من ساعة كلمات التفريغ، بالترتيب.

    word_clock: [(start, end, text), ...] لكل كلمة فرّغها الموديل، بالترتيب.
    الصف اللي عدد كلماته مش مطابق لعدده في الساعة بياخد []، والتقسيم بيرجع
    للسلوك القديم بدل ما ياخد توقيت غلط - التطابق الغلط أسوأ من عدمه.

    النهاية بتتقرا هنا وبتفضل مع الكلمة. قبل كده القارئ ده كان بيرميها
    (word_starts_for) ويسيب البدايات بس، فالمكان الوحيد اللي كان بيعرف إن
    مدى الكارت مش مدى كلامه كان بيضيّع الدليل قبل ما حد يستخدمه: كارت
    139.55 ثانية بكلمة واحدة وصل من تشغيل حقيقي، ومحدش عرف يقوله إن الكلمة
    نفسها مبتاخدش المدى ده.
    """
    tokens = []
    for word in word_clock or []:
        text = _bare_token(word[2] if len(word) > 2 else "")
        if text:
            start = float(word[0])
            end = float(word[1]) if len(word) > 1 and word[1] is not None else start
            tokens.append((text, start, end))
    out = []
    probe = 0
    for row in rows:
        wanted = [t for t in (_bare_token(word) for word in str(row[2]).split()) if t]
        spans = []
        local = 0
        cursor = probe
        while local < len(wanted) and cursor < len(tokens):
            if tokens[cursor][0] == wanted[local]:
                spans.append((tokens[cursor][1], tokens[cursor][2]))
                local += 1
                cursor += 1
            else:
                cursor += 1
        if local == len(wanted) and wanted:
            probe = cursor
            out.append(spans)
        else:
            out.append([])
    return out


def word_starts_for(rows, word_clock):
    """بدايات كلمات كل صف - من نفس القارئ اللي بيحتفظ بالنهايات."""
    return [[start for start, _end in spans] for spans in word_spans_for(rows, word_clock)]


def _bare_token(word):
    """كلمة للمقارنة: بلا ترقيم ولا حركات ولا تطويل."""
    text = "".join(char for char in str(word or "") if char not in PUNCT_CHARS)
    text = "".join(char for char in text if not (u"\u064b" <= char <= u"\u0652"))
    return text.replace(u"\u0640", "").strip().lower()


def _cut_by_word_clock(text, word_starts, target):
    """فهرس حد الكلمة الأقرب للوقت المستهدف، أو None لو التوقيت مش متاح.

    التقسيم بالكلام: الحد بين اتنين سطرين لازم يقع على كلمة بتتقال، ومكانها في
    الوقت هو اللي بيحدده، مش عدد حروف النص. بيرجّع None لو عدد التوقيتات مش
    مطابق لعدد كلمات النص، لأن التطابق الغلط أسوأ من عدم الاستخدام.
    """
    words = str(text or "").split()
    if len(words) < 2 or not word_starts or len(word_starts) != len(words):
        return None
    best = None
    best_diff = None
    for index in range(1, len(words)):
        diff = abs(float(word_starts[index]) - float(target))
        if best_diff is None or diff < best_diff:
            best, best_diff = index, diff
    return best


def _end_its_word_supports(start, end, text, floor, cap, word_spans):
    """نهاية الكارت اللي ما ينفعش يتقسّم: عند آخر كلمة، وإلا عند السقف.

    بيرجّع (النهاية المستخدمة، سبب الرفض أو None). السبب None معناه إن الكلمة
    نفسها بتقول إن الكارت بيخلص هنا، فمفيش حاجة مرفوضة تتكتب.

    المدى الطويل اللي جوّاه كلمة واحدة جاي من محاذاة الموديل جوّه قطعة VAD
    فضلت مفتوحة، مش من كلام: الكلمة مبتاخدش 139 ثانية. السقف مش نهاية مخترعة
    - ده حكم مقبول من قبل (#352) - والكلمة اللي بتقول نهايتها بنفسها هي الدليل
    الوحيد المسموح بيه لنهاية أطول من السقف.
    """
    last = None
    if word_spans:
        last = float(word_spans[-1][1])
    if last is None:
        return float(start) + cap, "no word clock for this cue"
    if last < float(start) - 1e-6:
        return float(start) + cap, ("the last word ends at %.2f s, before the cue "
                                    "starts at %.2f s" % (last, float(start)))
    if last > float(start) + cap + 1e-6:
        return float(start) + cap, ("the last word's own span runs to %.2f s, which no "
                                    "word can occupy" % (last,))
    return max(last, float(start) + floor), None


def _fit_duration(start, end, text, family, cap, floor, word_starts=None,
                  word_spans=None, notes=None):
    """يقسّم كارت واحد لحد ما كل جزء يبقى <= cap، عند حدود الكلمات.

    التقسيم بيقسم النص، فلما النص ما ينفعش يتقسم أكتر (كلمة واحدة) والمدى
    لسه أطول من السقف، الكلمة بتفضل كاملة والكارت بينتهي عند السقف، والباقي
    من المدى بيفضل فاضي. قبل كده كان الكارت بياخد المدى كله، فالترجمة اللي
    فيها كلمة على مدى دقيقتين كانت بتطلع كارت دقيقتين: الكلمة مش بتتقطع
    (ده ما اتغيّرش)، بس الكارت بقى بيقف عند السقف زي أي كارت تاني.
    """
    span = float(end) - float(start)
    if span <= cap + 1e-6:
        return [[float(start), float(end), text]]
    if span < 2 * floor:
        return [[float(start), float(start) + cap, text]]
    clock_cut = _cut_by_word_clock(text, word_starts, float(start) + span / 2.0)
    if clock_cut is not None:
        words = str(text).split()
        left = " ".join(words[:clock_cut])
        right = " ".join(words[clock_cut:])
        mid = float(word_starts[clock_cut])
        mid = min(max(mid, float(start) + floor), float(end) - floor)
        if mid <= float(start) + 1e-6 or mid >= float(end) - 1e-6:
            return [[float(start), float(end), text]]
        return (_fit_duration(start, mid, left, family, cap, floor,
                              word_starts[:clock_cut],
                              (word_spans or [])[:clock_cut], notes)
                + _fit_duration(mid, end, right, family, cap, floor,
                                word_starts[clock_cut:],
                                (word_spans or [])[clock_cut:], notes))
    halves = _halve_text(text, family)
    if not halves:
        # كلمة واحدة أطول من السقف: الكلمة كاملة، والكارت بينتهي عند الكلمة لو
        # الكلمة بتقول نهايتها، وإلا عند السقف مع سبب مكتوب
        used, reason = _end_its_word_supports(start, end, text, floor, cap, word_spans)
        if reason and notes is not None:
            notes.append({"start": round(float(start), 3),
                          "claimed_end": round(float(end), 3),
                          "used_end": round(float(used), 3),
                          "reason": reason})
        return [[float(start), float(used), text]]
    left, right = halves
    # الوقت بيتوزّع بعدد الكلمات مش بعدد الحروف: الحرف مش وحدة صوت، والكلمة
    # الطويلة في الكتابة بتتقال في وقت قصير. القياس على 100 ثانية كلام حقيقي
    # طلّع حد فاصل متأخر 482 مللي، وكانت القطعة اللي واخدة نصيب أكبر من وقتها.
    weight = max(1, text_length(left)) + max(1, text_length(right))
    mid = float(start) + span * (max(1, text_length(left)) / float(weight))
    mid = min(max(mid, float(start) + floor), float(end) - floor)
    if mid <= float(start) + 1e-6 or mid >= float(end) - 1e-6:
        return [[float(start), float(end), text]]
    return (_fit_duration(start, mid, left, family, cap, floor, word_starts)
            + _fit_duration(mid, end, right, family, cap, floor, word_starts))


def _enforce_duration(rows, family, max_seconds=None, sources=None, words=None,
                      word_spans=None, notes=None):
    cap = float(MAX_CUE_SECONDS if max_seconds is None else max_seconds)
    floor = max(0.4, float(limits_for(family)["min_seconds"]))
    out = []
    out_sources = []
    for position, (start, end, text) in enumerate(rows):
        source = sources[position] if sources is not None and position < len(sources) else position
        starts = words[position] if words and position < len(words) else None
        spans = word_spans[position] if word_spans and position < len(word_spans) else None
        for piece_start, piece_end, piece_text in _fit_duration(
                float(start), float(end), str(text), family, cap, floor, starts,
                spans, notes):
            out.append([round(piece_start, 3), round(piece_end, 3),
                        wrap_forced(piece_text, family)])
            out_sources.append(source)
    return out, out_sources


def long_cues(rows, max_seconds=None):
    """الكروت اللي لسه أطول من السقف بعد التقسيم (كلمة واحدة طويلة مثلًا)."""
    cap = float(MAX_CUE_SECONDS if max_seconds is None else max_seconds)
    return [{"start": float(start), "end": float(end),
             "seconds": round(float(end) - float(start), 3), "text": text}
            for start, end, text in rows if float(end) - float(start) > cap + 1e-6]


def _snap_to_word(starts, estimate, low, high):
    """أقرب بداية كلمة للتقدير، جوه حدود الصف.

    بيتنادى بس لما توقيت الكلمات يكون متاح للتشغيل ده. الغرض إن الحد ما يقعش
    في نص كلمة: السطر الجديد يبدأ مع أول كلمة بتتقال، مش بعدها.
    """
    inside = [float(value) for value in starts
              if low + 0.05 < float(value) < high - 0.05]
    if not inside:
        return estimate
    nearest = min(inside, key=lambda value: abs(value - estimate))
    return nearest


def reflow(rows, family, max_chars=None, extend=True, max_seconds=None, words=None,
           word_spans=None, notes=None):
    """بيقسّم الكروت الطويلة لكروت أكتر، بس لو فيه وقت كفاية للقراءة."""
    return _reflow(rows, family, max_chars, extend, max_seconds, words=words,
                   word_spans=word_spans, notes=notes)[0]


def reflow_with_source(rows, family, max_chars=None, extend=True, max_seconds=None,
                       hard_breaks=None, words=None, word_spans=None, notes=None):
    """زي reflow، وبيرجّع كمان فهرس الصف الأصلي لكل كارت ناتج.

    محتاجينها عشان تقرير الثقة يتكتب على نفس كروت الـSRT النهائي: كل كارت
    جديد بياخد إشارات الصف اللي اتقسم منه. وhard_breaks صفوف ما تتلمش مع
    اللي جنبها، فالسطر المحجوب يفضل كارت لوحده ومكانه معروف.
    """
    return _reflow(rows, family, max_chars, extend, max_seconds, hard_breaks, words,
                   word_spans=word_spans, notes=notes)


def _reflow(rows, family, max_chars=None, extend=True, max_seconds=None,
            hard_breaks=None, words=None, word_spans=None, notes=None):
    info = limits_for(family)
    limit = int(max_chars or info["max_chars"])
    per_card = limit * info["max_lines"]
    result = []
    sources = []
    for position, (start, end, text) in enumerate(rows):
        text = clean_text(text)
        if not text:
            continue
        if text_length(text) <= per_card:
            result.append([float(start), float(end), wrap_forced(text, family, limit)])
            sources.append(position)
            continue
        pieces = _chunk_text(text, family, per_card)
        needed = sum(max(1, text_length(piece)) for piece in pieces) / info["cps"]
        available = max(0.1, float(end) - float(start))
        if len(pieces) < 2 or available < needed * 0.95:
            result.append([float(start), float(end), wrap_forced(text, family, limit)])
            sources.append(position)
            continue
        total = sum(max(1, text_length(piece)) for piece in pieces) or 1
        cursor = float(start)
        span = available
        row_words = (words[position] if words and position < len(words) else None)
        for piece_index, piece in enumerate(pieces):
            share = max(1, text_length(piece)) / float(total)
            if piece_index == len(pieces) - 1:
                piece_end = float(end)
            else:
                piece_end = cursor + span * share
                # التقسيم بالنسب تقدير: بيحسب الوقت من عدد الكلمات، والكلمة
                # مش بتاخد وقت ثابت. لما توقيت الكلمات متاح بنقفل الفرق ده
                # ونحط الحد على أقرب كلمة، لأن اللي بيتشاف هو السطر بيوصل
                # مع الصوت ولا بعده.
                if row_words:
                    piece_end = _snap_to_word(row_words, piece_end, cursor, float(end))
            if piece_end <= cursor + 0.2:
                piece_end = cursor + 0.2
            result.append([round(cursor, 3), round(min(piece_end, float(end)), 3),
                           wrap_forced(piece, family, limit)])
            sources.append(position)
            cursor = piece_end
    if extend:
        result, sources = balance(result, family, sources, hard_breaks=hard_breaks)
    return _enforce_duration(result, family, max_seconds, sources, words,
                             word_spans=word_spans, notes=notes)


def balance(rows, family, sources=None, hard_breaks=None):
    """يوسّع الكروت القصيرة في حدود المساحة الفاضية، ويلم الكروت المتقطعة.

    sources اختياري: فهرس الصف الأصلي لكل كارت، بيتلم مع الكروت المدمجة.
    hard_breaks اختياري: صفوف ما تتلمش مع اللي جنبها في أي اتجاه.
    """
    info = limits_for(family)
    per_card = info["max_chars"] * info["max_lines"]
    rows = [list(row) for row in rows]
    kept_sources = list(sources) if sources is not None else None
    for index in range(len(rows)):
        start, end, text = rows[index]
        needed = max(info["min_seconds"], text_length(text) / info["cps"])
        limit = rows[index + 1][0] - 0.05 if index + 1 < len(rows) else end
        if end - start < needed and limit > end:
            rows[index][1] = round(min(start + needed, limit), 3)
    merged = []
    merged_sources = []
    for position, row in enumerate(rows):
        if merged:
            previous = merged[-1]
            # السطر المحجوب حد فاصل: لمّه بيدوّب نص المصدر جوه كارت مترجم،
            # وبعد كده مفيش فهرس ولا توقيت يقول إن السطر ده كان محجوب.
            source = (kept_sources[position] if kept_sources is not None
                      and position < len(kept_sources) else position)
            previous_source = merged_sources[-1] if merged_sources else None
            if hard_breaks and (source in hard_breaks or previous_source in hard_breaks):
                merged.append(list(row))
                if kept_sources is not None:
                    merged_sources.append(source)
                continue
            combined = clean_text(previous[2] + " " + row[2])
            short = (row[1] - row[0]) < info["min_seconds"]
            fits = text_length(combined) <= per_card
            # الكارت المدمج لازم يتقرا في الوقت المدمج. قبل كده الشرط كان
            # «النص يدخل في الكارت» بس، فمع توقيت لكل كلمة (سطور أقصر من
            # min_seconds بقت عادية) كان ممكن تمن جمل ورا بعض تبقى كارت واحد
            # فيه تمن سطور في نفس اللحظة.
            span = row[1] - previous[0]
            readable = span >= text_length(combined) / float(info["cps"] or 1)
            # الصمت بين الكارتين حد: اللمّ بيمدّ الأول لحد نهاية التاني، فبينما
            # الصمت جوّه الكارت، نص التاني بيتقري من بداية الأول - يعني قبل
            # ما يتقال بالصمت كله.
            gap = float(row[0]) - float(previous[1])
            if short and fits and readable and span <= 7.0 and gap <= MERGE_GAP_SECONDS:
                previous[1] = row[1]
                previous[2] = wrap_forced(combined, family)
                continue
        merged.append(list(row))
        if kept_sources is not None:
            merged_sources.append(kept_sources[position] if position < len(kept_sources) else position)
    if kept_sources is not None:
        return merged, merged_sources
    return merged


def _chunk_text(text, family, per_card):
    """يقسّم النص الطويل لكروت بحجم مناسب، عند نهاية جملة لو ممكن."""
    if is_cjk(family):
        chunks = []
        current = ""
        for char in text:
            current += char
            if len(current) >= per_card and char in "。．！？、,.!?":
                chunks.append(current)
                current = ""
        if current.strip():
            chunks.append(current)
        if len(chunks) == 1 and text_length(text) > per_card:
            return [text[i:i + per_card] for i in range(0, len(text), per_card)]
        return chunks
    sentences = re.split(r"(?<=[.!?؟])\s+", text)
    chunks = []
    current = ""
    for sentence in sentences:
        candidate = (current + " " + sentence).strip()
        if text_length(candidate) <= per_card or not current:
            current = candidate
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    out = []
    for chunk in chunks:
        if text_length(chunk) <= per_card:
            out.append(chunk)
            continue
        words = chunk.split()
        line = ""
        for word in words:
            candidate = (line + " " + word).strip()
            if text_length(candidate) <= per_card or not line:
                line = candidate
            else:
                out.append(line)
                line = word
        if line:
            out.append(line)
    return out


def fix_timings(rows):
    """يرتب التوقيتات: مفيش تعارض، ومفيش كارت أقصر من اللازم.

    التداخل البسيط (whisper مع VAD بيطلّعه) كان بيتحل بإن الكارت الجديد يبدأ
    بعد نهاية اللي قبله، فالكلام اللي في الثانية 2 كان بيظهر في الثانية 5،
    وكل تداخل بيزحزح اللي بعده. دلوقتي بنقصّر الكارت اللي قبله شوية وبنسيب
    التوقيت الحقيقي للجديد، فمفيش تراكم.
    """
    fixed = []
    for start, end, text in sorted(rows, key=lambda row: float(row[0])):
        start = max(0.0, float(start))
        end = max(start + 0.2, float(end))
        if fixed and start < fixed[-1][1]:
            previous = fixed[-1]
            shortened = max(previous[0] + 0.2, start - 0.01)
            previous[1] = round(min(previous[1], shortened), 3)
            if start < previous[1]:
                start = previous[1]
                end = max(start + 0.2, end)
        fixed.append([round(start, 3), round(end, 3), text])
    return fixed


# ---------- اتجاه النص وقت الحرق ----------

RLM = "\u200f"


def is_arabic_char(char):
    """حرف من نطاق عربي؟ (حروف وعلامات، مش أرقام لاتينية)"""
    point = ord(char)
    return (0x0600 <= point <= 0x06FF or 0x0750 <= point <= 0x077F
            or 0x08A0 <= point <= 0x08FF or 0xFB50 <= point <= 0xFDFF
            or 0xFE70 <= point <= 0xFEFF)


def needs_rtl_mark(text):
    """السطر عربي وبينتهي بحاجة محايدة (رقم أو قوس أو حرف لاتيني)؟

    libass بيلخبط ترتيب الأقواس في الحالة دي: «نسخة 4.0.1 (2026)» بتطلع
    والقوس في آخر السطر بدل ما يقفل على الرقم. علامة RLM في آخر السطر
    بتثبّت الاتجاه (اتأكد بالحرق الفعلي، شوف tests/test_bidi.py).
    """
    value = str(text or "").strip()
    if not value:
        return False
    if not any(is_arabic_char(char) for char in value):
        return False
    for char in reversed(value):
        if char.isspace() or unicodedata.combining(char):
            continue
        return not is_arabic_char(char)
    return False


TOP_TAG = "{\\an8}"


def ass_literal(text):
    r"""النص زي ما هو مكتوب، مش كأوامر ASS.

    libass بيقرا {...} كبلوك أوامر (مكان، لون، حجم)، فكلمة بين قوسين كانت
    بتختفي من الحرق كله: النص {hello} world بيترسم "world" وبس. وبيقرا \\N
    كقطع سطر و\\h كمسافة صلبة، فباك سلاش في الترجمة بيبقى قطع سطر أو يختفي.

    الهروب اللي بيشتغل، بالقياس على libass نفسه: {\} بيترسم قوس عادي، وباك
    سلاش متبوع بمسافة صفرية بيمنع الأمر من إنه يشتغل والباك سلاش نفسه بيترسم.
    """
    return (str(text or "").replace("\\", "\\\u200b")
                            .replace("{", "\\{").replace("}", "\\}"))


_EMPHASIS_TAG = re.compile(r"</?([ibu])>", re.IGNORECASE)
_EMPHASIS = ("b", "i", "u")


def _matched_tags(value):
    """الوسوم اللي ليها قفلة: {بداية: (نهاية, الوسم, مقفول؟)}.

    الوسم اللي اتفتح وما اتقفلش، أو اللي بيقفل حاجة مش مفتوحة، مش وسم: مالوش
    معنى واحد. `<i>open` لو اتفسّر «مايل لحد آخر السطر» يبقى إحنا اخترعنا
    قفلة المستخدم ما كتبهاش، ولو اتكتب في VTT كده الملف بيبقى غير صالح
    واللاعب ممكن يميل باقي الكارت أو باقي الملف. فالقرار: الوسم غير المتطابق
    بيفضل نص زي ما هو، وده نفس قاعدة الوسم اللي ما بنعرفوش.
    """
    matched = {}
    open_tags = []
    for match in _EMPHASIS_TAG.finditer(value):
        tag = match.group(1).lower()
        if match.group(0).startswith("</"):
            for position in range(len(open_tags) - 1, -1, -1):
                if open_tags[position][0] == tag:
                    opened = open_tags.pop(position)
                    matched[opened[1]] = (opened[2], tag, False)
                    matched[match.start()] = (match.end(), tag, True)
                    break
        else:
            open_tags.append((tag, match.start(), match.end()))
    return matched


def markup_runs(text):
    """المقاطع اللي السطر بيتكوّن منها: (نص, bold, italic, underline).

    الوسوم اللي بنعرفها تلاتة - <i> و<b> و<u> - ودي اللي الحرق بيرسمها. أي وسم
    تاني بيفضل نص، والوسم غير المتطابق بيفضل نص كمان: اللي مش مفهوم ما ينفعش
    يتفسّر.

    السطر اللي كله وسوم (`<i></i>`) مالوش كلام يتنسّق، فبيرجع زي ما هو: كارت
    فاضي في كل صيغة بيبان زي ملف اتظبط، والنص الخام بيوري المستخدم اللي كتبه.
    """
    value = str(text or "")
    matched = _matched_tags(value)
    runs = []
    state = dict.fromkeys(_EMPHASIS, False)
    segment_start = 0
    position = 0
    while position < len(value):
        if position in matched:
            end, tag, closing = matched[position]
            if position > segment_start:
                runs.append((value[segment_start:position],
                             state["b"], state["i"], state["u"]))
            state[tag] = not closing
            position = end
            segment_start = end
            continue
        position += 1
    if segment_start < len(value):
        runs.append((value[segment_start:], state["b"], state["i"], state["u"]))
    if not "".join(run[0] for run in runs).strip():
        return [(value, False, False, False)]
    return runs


def markup_lines(text):
    """نفس قراءة markup_runs، بس مقسومة سطور: الوسم المفتوح بيكمل على اللي بعده.

    القراءة على الكارت كله، والكتابة على السطر: VTT وDOCX بيمشوا سطر سطر،
    وASS بيكمّل الحالة على `\\N`. فوسم بيفتح في سطر ويقفل في اللي بعده كان
    بيطلع نص في السطر التاني، أو ميل بيكمّل على السطر اللي بعده. القسمة هنا
    بتخلي الوحدة واحدة: الكارت بيتقري مرة، وكل سطر بياخد المقاطع اللي بتخصه،
    والحالة اللي كانت مفتوحة بتوصل معاه.
    """
    # التطبيع هنا مش في القارئ: الكاتب ما يصحّش يعتمد على إن حد قبله نظّف.
    # read_subs بتنظّم النهايات، لكن الكاتب ممكن يتنادى على صفوف جاية من مكان
    # تاني - و CR خام في ASS بيتطبع حرف.
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [[]]
    for segment, bold, italic, underline in markup_runs(value):
        for index, part in enumerate(str(segment).split("\n")):
            if index:
                lines.append([])
            if part:
                lines[-1].append((part, bold, italic, underline))
    # الحكم على «سطر كله وسوم» بيخص السطر، مش الكارت: بعد القسمة، السطر اللي
    # مافيهوش كلام واللي اتكتب فيه حاجة بيفضل نصه زي ما هو. من غير كده سطر
    # `<i></i>` بيطلع سطر فاضي، والسطر الفاضي في WebVTT بيقفل الكارت - يعني
    # الكارت بيتسلّم من غير جسمه، مش بجسم غلط.
    raw_lines = value.split("\n")
    for index, runs in enumerate(lines):
        if index >= len(raw_lines):
            continue
        if not "".join(run[0] for run in runs).strip() and raw_lines[index].strip():
            lines[index] = [(raw_lines[index], False, False, False)]
    return lines


def plain_markup(text):
    """السطر من غير وسوم التأكيد: للصيغة اللي ما بتعرفش تشكّل. """
    return "".join(run[0] for run in markup_runs(text))


def burn_ready_rows(rows, top=False):
    """سطور نسخة الحرق: النص محايد، ثم علامة الاتجاه، ثم علامة المكان فوق.

    الترتيب مش تفصيلة: TOP_TAG نفسه {"\\an8"} أوامر ASS، فلو النص اتطهر
    بعد ما العلامة اتضافت، العلامة نفسها هتتقفل والقوس هيترسم على الشاشة.
    """
    literal = [[row[0], row[1], ass_literal(row[2])] for row in rows or []]
    marked = mark_rtl(literal)
    if top:
        marked = [[row[0], row[1], TOP_TAG + str(row[2])] for row in marked]
    return marked


def mark_rtl(rows):
    """نسخة الحرق بس: بيضيف RLM في آخر السطور اللي محتاجة، مرة واحدة.

    ملف المستخدم ما بيتلمسش: دي نسخة مؤقتة بتتكتب جنب ffmpeg وبتتمسح بعده.
    """
    marked = []
    for row in rows or []:
        text = str(row[2] or "")
        if text and not text.endswith(RLM) and needs_rtl_mark(text):
            text = text + RLM
        marked.append([row[0], row[1], text])
    return marked


# ---------- تنضيف قبل الترجمة ----------

_BRACKET_ONLY = None


def is_sound_description(text):
    """سطر كله وصف صوتي بين أقواس: [موسيقى] أو (تصفيق) أو ♪ ... ♪."""
    global _BRACKET_ONLY
    import re
    if _BRACKET_ONLY is None:
        _BRACKET_ONLY = re.compile(r"^\s*([\[\(\{][^\]\}\)]*[\]\)\}]|♪.*♪)\s*$")
    return bool(_BRACKET_ONLY.match(str(text or "")))


def fix_brackets(text):
    """بيقفل قوس مفتوح في آخر السطر أو بادي بقوس مقفول — نتيجة تقطيع التايم كودات."""
    value = str(text or "").strip()
    for opener, closer in (("[", "]"), ("(", ")"), ("{", "}")):
        if value.count(opener) > value.count(closer) and not value.endswith(closer):
            value = value + closer
        if value.count(closer) > value.count(opener) and value.startswith(closer):
            value = opener + value
    return value


def clean_rows(rows):
    """بينضّف سطور الترجمة قبل الترجمة، وبيرجّع (السطور, خريطة الفهارس, إحصائية).

    خريطة الفهارس هي اللي بتمنع أخطر عطل: أي سطر بيتشال لازم يفضل معروف
    مكانه الأصلي، وإلا التوقيت بيتزحزح والترجمة ترجع على كروت غلط.
    """
    cleaned = []
    mapping = []
    seen_descriptions = set()
    dropped_repeat = 0
    dropped_empty = 0
    fixed = 0
    for index, row in enumerate(rows):
        start, end, text = row[0], row[1], str(row[2] or "")
        value = " ".join(text.split())
        if not value:
            dropped_empty += 1
            continue
        repaired = fix_brackets(value)
        if repaired != value:
            fixed += 1
            value = repaired
        if is_sound_description(value):
            key = value.lower()
            if key in seen_descriptions:
                dropped_repeat += 1
                continue
            seen_descriptions.add(key)
        cleaned.append([start, end, value])
        mapping.append(index)
    stats = {"kept": len(cleaned), "dropped_repeat": dropped_repeat,
             "dropped_empty": dropped_empty, "fixed_brackets": fixed}
    return cleaned, mapping, stats


def issues(rows, family):
    """قايمة مشاكل: سطر طويل، سرعة قراءة عالية، كارت قصير جدًا، تعارض توقيتات."""
    info = limits_for(family)
    found = []
    previous_end = -1.0
    for index, (start, end, text) in enumerate(rows):
        if is_blank([start, end, text]):
            # الكارت الفاضي مالوش نص يتقري: مش طويل ومش سريع. وتوقيته هو
            # القاعدة نفسها (بيقطع اللي قبله)، فما بيتحسبش تداخل كمان.
            previous_end = max(previous_end, float(end))
            continue
        length = text_length(text)
        duration = max(0.01, float(end) - float(start))
        if length > info["max_chars"] * info["max_lines"]:
            found.append({"index": index, "kind": "too_long", "value": length,
                          "limit": info["max_chars"] * info["max_lines"]})
        if length / duration > info["cps"]:
            found.append({"index": index, "kind": "too_fast",
                          "value": round(length / duration, 1), "limit": info["cps"]})
        if duration < info["min_seconds"]:
            found.append({"index": index, "kind": "too_short",
                          "value": round(duration, 2), "limit": info["min_seconds"]})
        if float(end) <= float(start):
            # مدة سالبة أو صفر: كانت بتختفي جوه max(0.01) وتبان كأنها «قصيرة» بس
            found.append({"index": index, "kind": "backwards", "value": round(float(end) - float(start), 2), "limit": 0})
        if float(start) < previous_end - 0.001:
            found.append({"index": index, "kind": "overlap", "value": 0, "limit": 0})
        previous_end = float(end)
    return found


# ---------- فلتر الهلوسة بعد التفريغ ----------

_LOOP_SPLIT = None


def looks_like_loop(text, max_repeat=4):
    """نفس الكلمة مكرّرة ورا بعضها (وشوشة Whisper على الموسيقى)؟"""
    global _LOOP_SPLIT
    if _LOOP_SPLIT is None:
        _LOOP_SPLIT = re.compile(r"\s+")
    words = [word.strip("".join(NO_START) + "".join(NO_END)) for word in _LOOP_SPLIT.split(str(text or ""))]
    words = [word for word in words if word]
    if not words:
        return False
    run = 1
    for index in range(1, len(words)):
        if words[index] == words[index - 1]:
            run += 1
            if run >= max_repeat:
                return True
        else:
            run = 1
    return False


def drop_repetitions(rows, max_identical=2):
    """بيشيل السطور اللي Whisper بيولّدها على الصمت أو الموسيقى.

    نوعين: سطر بيكرّر نفس الكلمة (looks_like_loop)، وسطر متطابق متكرر أكتر من
    max_identical مرة ورا بعضه. بيرجّع (السطور, عدد اللي اتشال).
    """
    kept = []
    dropped = 0
    last_text = None
    repeats = 0
    for row in rows or []:
        text = " ".join(str(row[2] or "").split())
        if not text:
            dropped += 1
            continue
        if looks_like_loop(text):
            dropped += 1
            continue
        if text == last_text:
            repeats += 1
            if repeats >= max_identical:
                dropped += 1
                continue
        else:
            repeats = 0
        last_text = text
        kept.append([row[0], row[1], row[2]])
    return kept, dropped


# ---------- قراءة وكتابة الملفات ----------

SUBTITLE_LEGACY_ENCODINGS = ("cp1256", "cp1252", "iso-8859-1", "cp1251", "cp1255",
                             "shift_jis", "cp932", "gb18030", "big5", "cp949", "euc_kr")
_MAX_SUBTITLE_BYTES = 16 * 1024 * 1024
_ENCODING_CHOICES = OrderedDict()
_ENCODING_LOCK = Lock()
_TIMING_LINE = re.compile(r"^\s*(?:\d+:)?\d{1,2}:\d{2}[,.]\d{1,3}\s*-->\s*"
                          r"(?:\d+:)?\d{1,2}:\d{2}[,.]\d{1,3}", re.MULTILINE)
_DIALOGUE = re.compile(r"^Dialogue:\s*[^,]*,\d+:\d{2}:\d{2}[,.]\d{1,3},"
                       r"\d+:\d{2}:\d{2}[,.]\d{1,3},", re.MULTILINE | re.I)
_BAD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class SubtitleDecodeError(RuntimeError):
    """The file cannot be decoded as subtitle text without losing information."""


class SubtitleEncodingNeeded(SubtitleDecodeError):
    def __init__(self, path, previews, source_digest):
        self.source_digest = source_digest
        self.previews = previews
        self.candidates = tuple(previews)
        super().__init__(t("Choose a subtitle encoding before opening the file")
                         + ": " + os.path.basename(str(path))
                         + " (" + ", ".join(self.candidates) + ")")


def _subtitle_bytes(path):
    with open(path, "rb") as handle:
        data = handle.read(_MAX_SUBTITLE_BYTES + 1)
    if len(data) > _MAX_SUBTITLE_BYTES:
        raise SubtitleDecodeError(t("Subtitle files larger than 16 MiB cannot be opened"))
    return data


def _is_subtitle_text(text, ext):
    if _BAD_CONTROL.search(text) or "\ufffd" in text:
        return False
    if ext in (".ass", ".ssa"):
        return bool(_DIALOGUE.search(text))
    return bool(_TIMING_LINE.search(text))


def _decoding_error(path):
    return SubtitleDecodeError(t("Could not read the subtitle encoding: ")
                               + os.path.basename(str(path)))


def _explicit_subtitle_decode(path, raw, encoding):
    try:
        text = raw.decode(encoding, errors="strict")
    except (LookupError, UnicodeError) as error:
        raise _decoding_error(path) from error
    if _BAD_CONTROL.search(text):
        raise _decoding_error(path)
    return text


def remember_subtitle_encoding(path, encoding, expected_digest=None):
    """Remember a user's explicit choice only for these exact bytes, for this run."""
    raw = _subtitle_bytes(path)
    digest = hashlib.sha256(raw).digest()
    if expected_digest is not None and digest != expected_digest:
        raise SubtitleDecodeError(t("The subtitle file changed while choosing its encoding"))
    text = _explicit_subtitle_decode(path, raw, encoding)
    if not _is_subtitle_text(text, os.path.splitext(str(path))[1].lower()):
        raise _decoding_error(path)
    key = (os.path.abspath(path), digest)
    with _ENCODING_LOCK:
        _ENCODING_CHOICES[key] = encoding
        _ENCODING_CHOICES.move_to_end(key)
        while len(_ENCODING_CHOICES) > 32:
            _ENCODING_CHOICES.popitem(last=False)


def read_text(path, encoding=None):
    raw = _subtitle_bytes(path)
    ext = os.path.splitext(str(path))[1].lower()
    if encoding:
        return _explicit_subtitle_decode(path, raw, encoding)
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return _explicit_subtitle_decode(path, raw, "utf-32")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return _explicit_subtitle_decode(path, raw, "utf-16")
    if raw.startswith(codecs.BOM_UTF8):
        return _explicit_subtitle_decode(path, raw, "utf-8-sig")
    if b"\x00" in raw:
        # Require real subtitle timestamps after decoding: NUL bytes alone
        # are not evidence that a binary file is unmarked UTF-16.
        candidates = []
        for candidate in ("utf-16-le", "utf-16-be"):
            try:
                text = raw.decode(candidate, errors="strict")
            except UnicodeError:
                continue
            if _is_subtitle_text(text, ext):
                candidates.append(text)
        if len(candidates) == 1:
            return candidates[0]
        raise _decoding_error(path)
    try:
        return _explicit_subtitle_decode(path, raw, "utf-8")
    except SubtitleDecodeError:
        pass
    source_digest = hashlib.sha256(raw).digest()
    with _ENCODING_LOCK:
        selected = _ENCODING_CHOICES.get((os.path.abspath(path), source_digest))
    if selected:
        return _explicit_subtitle_decode(path, raw, selected)

    previews = {}
    seen = set()
    for candidate in SUBTITLE_LEGACY_ENCODINGS:
        try:
            text = raw.decode(candidate, errors="strict")
        except UnicodeError:
            continue
        if not _is_subtitle_text(text, ext):
            continue
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        if digest in seen:
            continue  # Different labels for identical text are not ambiguity.
        seen.add(digest)
        preview = []
        for line in text.splitlines():
            line = line.strip()
            if line and not line.isdecimal() and not _TIMING_LINE.match(line):
                if not line.isascii() or line.lstrip().lower().startswith("dialogue:"):
                    preview.append(line[:160])
            if len(preview) == 4:
                break
        previews[candidate] = tuple(preview)
    if len(previews) == 1:
        return _explicit_subtitle_decode(path, raw, next(iter(previews)))
    if previews:
        raise SubtitleEncodingNeeded(path, previews, source_digest)
    raise _decoding_error(path)


def is_blank(row):
    """A cue with no text: it holds its timing and draws nothing.

    The blank cue is an idiom, not damage. A cue with no text is how a subtitle
    ends the line before it early - the screen is meant to be clear from this
    cue's start until the next one - so the readers keep it instead of dropping
    it, and a save puts it back in the file it came from.

    This is the one place that decides a row is blank. Every consumer asks here
    rather than testing the text for whitespace itself, because a whitespace
    test copied into each consumer is the same rule written in a dozen places,
    and the next consumer forgets it. What a consumer does with a blank row is
    still its own decision, made deliberately, one place at a time.

    What a blank row does NOT do in this application: clear the screen when the
    subtitle is burned in. ffmpeg's own SRT reader drops the cue before libass
    sees it, and libass draws overlapping events together, so the only way the
    idiom reaches the picture is the cue before it ending where this one starts.
    That is the burn's job, not the reader's.
    """
    return not str(row[2] if len(row) > 2 else "").strip()


# حروف WebVTT المشفّرة اللي بتتفك على القراءة. `&amp;` هي الحالة اللي بتوجع:
# من غير فك، "Tom &amp; Jerry" بيتقرا كنص، ويتكتب "&amp;amp;"، ويتضاعف كل دورة.
# `&lt;` و`&gt;` مقصود إنهم ما بيتفكّوش: بعد الفك بيبقوا `<`، والحرق بيعامل `<i>`
# كوسم - يعني فكّهم بيخلق وسم من نص المستخدم. اللي بيفضل ظاهر `&lt;` أهون من
# وسم بيتنفّذ.
_VTT_ENTITIES = (("&amp;", "&"), ("&#38;", "&"), ("&#x26;", "&"))


def decode_vtt_entities(text):
    """نص الكارت بعد فك الحروف اللي WebVTT بيلزم تشفيرها، مرة واحدة."""
    value = str(text or "")
    for encoded, plain in _VTT_ENTITIES:
        value = value.replace(encoded, plain)
    return value


def _decoded(rows, ext):
    """فك الحروف على كروت VTT، في المسارين: pysubs2 والاحتياطي."""
    if ext != ".vtt":
        return rows
    return [[row[0], row[1], decode_vtt_entities(row[2])] for row in rows]


def read_subs(path, encoding=None):
    """Read decoded subtitle cues; ambiguous legacy files require a chosen encoding."""
    ext = os.path.splitext(str(path))[1].lower()
    text = read_text(path, encoding=encoding)
    try:
        import pysubs2
        # `keep_html_tags` بيسيب `<i>` زي ما هو. من غيره pysubs2 بيحوّله لوسم
        # ASS (`{\i1}`) جوه نص الكارت، والصفوف عندنا نص عادي - فالوسم بيتخزن
        # كنص، و`ass_literal` بيهرّب الأقواس، والمايل بيتحول لأقواس على الشاشة،
        # والحفظ بيكتب `{\i1}` في ملف المستخدم.
        subs = pysubs2.SSAFile.from_string(text, keep_html_tags=True)
        rows = []
        for line in subs:
            # \N is an explicit line break; preserve it in the parsed cue.
            body = clean_lines(str(line.text).replace("\\N", "\n"))
            # الكارت الفاضي بيتحفظ: ده كارت بيخلّي الشاشة فاضية من وقته، ومش
            # عطل في الملف. شوف is_blank.
            rows.append([float(line.start) / 1000.0, float(line.end) / 1000.0, body])
        return _decoded(rows, ext)
    except Exception:
        diag.swallowed()
    if ext in (".srt", ".vtt", ""):
        return _decoded(parse_srt_text(text), ext)
    raise RuntimeError(t("Could not read this file: ") + os.path.basename(str(path)))


def parse_srt_text(text):
    """بيقرا srt سطر سطر. كل سطر فيه --> بيفتح كارت جديد.

    قبل كده كان بيقسّم على السطر الفاضي بس، فملف من غير سطر فاضي بين الكروت
    (زي اللي بيتحفظ من بعض المحررات) كان بيدمج كروت مع بعض ويكتب وقت الكارت
    التاني جوه النص.
    """
    rows = []
    start = end = None
    buf = []

    def flush():
        if start is None or end is None:
            return
        body = clean_text(" ".join(line for line in buf if line.strip()))
        # نفس القاعدة في القارئ التاني: كارت بوقت وبلا نص بيتحفظ زي ما هو
        rows.append([start, end, body])

    for raw in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if "-->" in line:
            left, right = line.split("-->", 1)
            found_start = parse_time(left)
            found_end = parse_time(right)
            if found_start is not None and found_end is not None:
                # رقم الكارت اللي بييجي قبل الوقت مش جزء من نص الكارت اللي قبله
                while buf and buf[-1].strip().isdigit() and len(rows) + 2 >= int(buf[-1].strip()):
                    buf.pop()
                flush()
                start, end, buf = found_start, found_end, []
                continue
        if start is None:
            continue
        buf.append(line)
    while buf and buf[-1].strip().isdigit() and len(rows) + 2 >= int(buf[-1].strip()):
        buf.pop()
    flush()
    return rows


def parse_time(value):
    text = str(value).strip().replace(".", ",")
    parts = text.split(":")
    try:
        if len(parts) == 3:
            hours, minutes, rest = parts
        elif len(parts) == 2:
            hours, minutes, rest = "0", parts[0], parts[1]
        else:
            return None
        if "," in rest:
            seconds, millis = rest.split(",")
        else:
            seconds, millis = rest, "0"
        millis = (millis + "000")[:3]
        return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000.0
    except Exception:
        return None


def srt_time(seconds):
    if seconds < 0:
        seconds = 0
    total = int(round(seconds * 1000))
    hours, total = divmod(total, 3600000)
    minutes, total = divmod(total, 60000)
    secs, millis = divmod(total, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def write_srt(path, rows, newline="\r\n"):
    blocks = []
    for index, row in enumerate(rows, 1):
        text = str(row[2]).replace("\r\n", "\n").replace("\r", "\n")
        blocks.append(str(index))
        blocks.append("%s --> %s" % (srt_time(row[0]), srt_time(row[1])))
        blocks.extend(text.split("\n"))
        blocks.append("")
    with atomic_write(path, encoding="utf-8", newline="") as handle:
        handle.write(newline.join(blocks))


def write_ass(path, rows, font="Arial", size=None, color="#FFFFFF",
              outline=2, position="Bottom", *, play_res=(384, 288),
              margins=(30, 30, 30), literal=False, wrap_style=0):
    """يكتب ملف ass بسيط بنفس شكل الحرق، عشان المعاينة تبقى مطابقة."""
    if size is None:
        size = DEFAULT_FONT_SIZE
    value = str(color).lstrip("#")
    if len(value) != 6:
        value = "FFFFFF"
    ass_colour = "&H00%s%s%s" % (value[4:6], value[2:4], value[0:2])
    align = 8 if str(position).lower() in ("top",) else 2
    style = ("Style: Default,%s,%d,%s,&H00FFFFFF,&H00000000,&H00000000,"
             "0,0,0,0,100,100,0,0,1,%d,0,%d,%d,%d,%d,1"
             % ((font or "Arial", int(size), ass_colour, outline_width(outline), align) + margins))
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "WrapStyle: %d" % wrap_style,  # 0: smart wrap. 2: explicit breaks only.
        "ScaledBorderAndShadow: yes",
        "PlayResX: %d" % play_res[0],
        "PlayResY: %d" % play_res[1],
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        style,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for start, end, text in rows:
        body = str(text).replace("\r\n", "\n")
        if literal:
            body = ass_literal(body)
        body = body.replace("\n", "\\N")
        lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (
            ass_time(start), ass_time(end), body))
    with atomic_write(path, encoding="utf-8-sig", newline="\r\n") as handle:
        handle.write("\n".join(lines))


def ass_time(seconds):
    total = int(round(max(0.0, float(seconds)) * 100))
    hours, total = divmod(total, 360000)
    minutes, total = divmod(total, 6000)
    secs, centis = divmod(total, 100)
    return "%d:%02d:%02d.%02d" % (hours, minutes, secs, centis)


if __name__ == "__main__":
    demo = [(0.0, 4.0, "sample line one that is long enough to be split by the rules"),
            (4.0, 8.0, "second sample line")]
    for family in ("arabic", "latin", "japanese", "korean"):
        print("==", family, limits_for(family))
        for start, end, text in reflow(demo, family):
            print("  %6.2f-%6.2f %s" % (start, end, text.replace("\n", " / ")))


# ---------- عمليات السطور (تنفيذ واحد يشترك فيه المحرر والشاشة الواحدة) ----------

def add_row(rows, index, gap=1.0):
    """سطر جديد بعد index، بدايته نهاية السطر اللي قبله ومدة ثانية واحدة."""
    rows = [list(row) for row in rows]
    if not rows:
        return [[0.0, round(float(gap), 3), ""]]
    position = max(0, min(int(index), len(rows) - 1))
    start = float(rows[position][1])
    rows.insert(position + 1, [round(start, 3), round(start + float(gap), 3), ""])
    return rows


def delete_rows(rows, indexes):
    """يشيل السطور المطلوبة. بيرجّع (السطور الجديدة، العدد اللي اتشال)."""
    rows = [list(row) for row in rows]
    wanted = sorted({int(index) for index in indexes if 0 <= int(index) < len(rows)})
    for index in reversed(wanted):
        rows.pop(index)
    return rows, len(wanted)


def merge_with_next(rows, index):
    """يدمج السطر مع اللي بعده: النص بيتلزق والوقت بياخد آخر نهاية."""
    rows = [list(row) for row in rows]
    position = int(index)
    if not (0 <= position < len(rows) - 1):
        return rows, False
    current, following = rows[position], rows[position + 1]
    text = (str(current[2]).strip() + " " + str(following[2]).strip()).strip()
    rows[position] = [current[0], max(float(current[1]), float(following[1])), text]
    rows.pop(position + 1)
    return rows, True


def split_row(rows, index):
    """يقسم السطر نصين عند نص الكلمات. بيرجّع (السطور، نجح؟)."""
    rows = [list(row) for row in rows]
    position = int(index)
    if not (0 <= position < len(rows)):
        return rows, False
    start, end, text = rows[position]
    words = str(text).split()
    if len(words) < 2:
        return rows, False
    cut = len(words) // 2
    middle = round((float(start) + float(end)) / 2.0, 3)
    rows[position] = [start, middle, " ".join(words[:cut])]
    rows.insert(position + 1, [middle, end, " ".join(words[cut:])])
    return rows, True


def set_boundary(rows, index, which, seconds):
    """يحط بداية أو نهاية السطر من علامة (in/out) من غير ما يقلب الترتيب."""
    rows = [list(row) for row in rows]
    position = int(index)
    if not (0 <= position < len(rows)) or which not in ("start", "end"):
        return rows, False
    start, end = float(rows[position][0]), float(rows[position][1])
    value = max(0.0, float(seconds))
    if which == "start":
        rows[position][0] = round(min(value, max(0.0, end - 0.05)), 3)
    else:
        rows[position][1] = round(max(value, start + 0.05), 3)
    return rows, True


def find_row(rows, needle, start=0, match_case=False):
    """أول سطر فيه النص من start ورايح (بيلف على الأول). -1 لو مفيش."""
    needle = str(needle or "")
    if not needle or not rows:
        return -1
    haystack = needle if match_case else needle.lower()
    total = len(rows)
    for step in range(total):
        position = (int(start) + step) % total
        text = str(rows[position][2])
        if not match_case:
            text = text.lower()
        if haystack in text:
            return position
    return -1


def replace_in_rows(rows, before, after, match_case=False):
    """استبدال نص في كل السطور. بيرجّع (السطور، عدد السطور اللي اتغيرت)."""
    rows = [list(row) for row in rows]
    if not before:
        return rows, 0
    changed = 0
    for row in rows:
        text = str(row[2])
        probe = text if match_case else text.lower()
        target = before if match_case else before.lower()
        if target in probe:
            row[2] = _replace_ci(text, before, after) if not match_case else text.replace(before, after)
            changed += 1
    return rows, changed


def _replace_ci(text, before, after):
    """استبدال من غير حساسية لحالة الحروف مع الحفاظ على باقي النص."""
    out, index = [], 0
    lowered, target = text.lower(), before.lower()
    while True:
        found = lowered.find(target, index)
        if found < 0:
            out.append(text[index:])
            return "".join(out)
        out.append(text[index:found])
        out.append(after)
        index = found + len(target)


def shift_rows(rows, delta):
    """إزاحة كل التوقيتات بمقدار واحد.

    الإزاحة أمر واحد على كل السطور: لو سطر واحد هيبدأ قبل الصفر بنرفض الكل
    وما بنغيّرش حاجة، لأن تطبيقها على الباقي بيكسر التزامن. بيرجّع
    (السطور، عدد السطور اللي اتمنعت، أكبر إزاحة سالبة تنفع بالمللي).
    """
    rows = [list(row) for row in rows]
    delta = float(delta)
    if not rows or not delta:
        return rows, 0, 0
    earliest = min(float(row[0]) for row in rows)
    if earliest + delta < 0:
        blocked = sum(1 for row in rows if float(row[0]) + delta < 0)
        return rows, blocked, int(round(-earliest * 1000))
    for row in rows:
        start = float(row[0]) + delta
        row[0] = round(start, 3)
        row[1] = round(max(start + 0.2, float(row[1]) + delta), 3)
    return rows, 0, int(round(-earliest * 1000))

# In-place editing is narrower than reading or exporting: a cue-only editor
# must not discard project-specific notes, cue geometry, or per-cue styles.
_VTT_EDITABLE_TIME = re.compile(
    r"^(?:\d{2,}:)?\d{2}:\d{2}\.\d{3}\s+-->\s+(?:\d{2,}:)?\d{2}:\d{2}\.\d{3}$")
_SSA_FIELDS = ("marked", "start", "end", "style", "name", "marginl", "marginr", "marginv", "effect", "text")


def _save_refused():
    return RuntimeError(t("This subtitle file has format data the editor cannot preserve. Use Save As to keep the original."))


def write_edited_vtt(destination, original, rows):
    if os.path.exists(original):
        with open(original, encoding="utf-8-sig") as handle:
            blocks = re.split(r"\n[ \t]*\n", handle.read().strip("\n"))
        if not blocks or blocks[0].strip() != "WEBVTT":
            raise _save_refused()
        for number, block in enumerate(blocks[1:], 1):
            lines = block.splitlines()
            if lines and lines[0].strip() == str(number):
                lines.pop(0)
            if (len(lines) < 2 or not _VTT_EDITABLE_TIME.fullmatch(lines[0].strip()) or
                    any(re.search(r"<[^>]+>", line) for line in lines[1:])):
                raise _save_refused()
    for start, end, text in rows:
        if is_blank([start, end, text]):
            # كارت فاضي كارت سليم في VTT: مفيش سطور نص، والوقت هو اللي بيتحفظ.
            # قبل الحارس ده كان بيتعامل كأن نصه فيه سطر فاضي، فالحفظ يترفض.
            continue
        if any(not line.strip() or "-->" in line for line in text.split("\n")):
            raise _save_refused()
    import exports
    return exports.write_vtt(destination, rows)


def write_edited_ssa(destination, original, rows):
    if not os.path.exists(original):
        import exports
        return exports.write_ssa(destination, rows)
    with open(original, encoding="utf-8-sig") as handle:
        lines = handle.read().splitlines()
    events = [index for index, line in enumerate(lines) if line.strip().lower() == "[events]"]
    if len(events) != 1 or not any("scripttype: v4.00" == line.strip().lower() for line in lines):
        raise _save_refused()
    header = events[0] + 1
    while header < len(lines) and not lines[header].strip():
        header += 1
    if header >= len(lines):
        raise _save_refused()
    key, _, fields = lines[header].partition(":")
    if key.strip().lower() != "format" or tuple(f.strip().lower() for f in fields.split(",")) != _SSA_FIELDS:
        raise _save_refused()
    template = None
    for line in lines[header + 1:]:
        if not line.strip():
            continue
        key, _, value = line.partition(":")
        fields = value.lstrip().split(",", 9)
        if key.strip().lower() != "dialogue" or len(fields) != 10:
            raise _save_refused()
        # The editor has timestamps and text, not cue-specific style fields.
        prefix = fields[:1] + fields[3:9]
        if template is None:
            template = prefix
        if template != prefix or re.search(r"\{\\[^}]*\}", fields[9]):
            raise _save_refused()
    if template is None:
        raise _save_refused()
    result = lines[:header + 1]
    for start, end, text in rows:
        body = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\N")
        fields = template[:1] + [ass_time(start), ass_time(end)] + template[1:] + [body]
        result.append("Dialogue: " + ",".join(fields))
    with atomic_write(destination, encoding="utf-8-sig", newline="\r\n") as handle:
        handle.write("\n".join(result) + "\n")
