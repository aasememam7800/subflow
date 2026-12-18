# -*- coding: utf-8 -*-
"""قواعد الاتجاه (bidi) اللي كل شاشة جديدة بتمشي عليها.

تلات قواعد وبس، وكل حاجة في الواجهة بتستعملهم بدل ما تكتب العلامات بإيدها:

1. كل رقم مع وحدته، وكل تايم كود، مقطع LTR معزول (U+2066 … U+2069)، بأرقام
   بعرض واحد (tabular). من غير العزل ده "0:12:40" جنب عربي بيتقلب لـ"40:12:0".
2. اسم الملف بيتعزل كمقطع منطقي واحد: الترتيب المنطقي محفوظ، والامتداد بيفضل
   ملزوق بالاسم. المستخدم اختار الترتيب المنطقي ده بنفسه، فمش بنعمل أي عكس.
3. المسارات بتتبني كمقاطع LTR كل واحد معزول، والمسار كله بيتبني من الشمال
   لليمين جوه السطر العربي.

الخطوط: `tabular()` بتخلي الأرقام بعرض واحد (tnum)، ولو الخط مافيهوش الخاصية
دي بنرجع لخط ثابت العرض للتايم كود — الرقم ما بيرقصش وانت بتعدّي على السطور.
"""
import os
import unicodedata

LRI = "\u2066"          # LEFT-TO-RIGHT ISOLATE
PDI = "\u2069"          # POP DIRECTIONAL ISOLATE
RLM = "\u200f"

# التايم كود مش بخط ثابت العرض: الفاصلة في الخط الثابت بتاخد خانة كاملة
# وتبان كأنها مسافة. بنستخدم خط عادي بأرقام جدولية (tnum)، فالأرقام بتفضل
# متراصة تحت بعض والفواصل تبقى طبيعية.
NUMBER_FAMILIES = ["Noto Sans", "DejaVu Sans", "Segoe UI", "Tahoma", "Arial"]


def is_rtl(text):
    """اتجاه النص نفسه، مش اتجاه الواجهة.

    أول حرف قوي هو اللي بيحدد: عربي/عبري → RTL، لاتيني → LTR. نص مافيهوش حرف
    قوي (أرقام أو رموز) بيرجّع None، وصاحب النداء بياخد اتجاه الواجهة وقتها.
    """
    for char in str(text or ""):
        direction = unicodedata.bidirectional(char)
        if direction in ("R", "AL"):
            return True
        if direction == "L":
            return False
    return None


def text_direction(text, fallback_rtl=False):
    """اتجاه النص مع بديل: نص محايد بياخد اتجاه الواجهة."""
    own = is_rtl(text)
    return bool(fallback_rtl) if own is None else own


def isolate(text):
    """مقطع LTR معزول. النص الفاضي بيرجع زي ما هو (من غير زوج علامات فاضي)."""
    text = "" if text is None else str(text)
    if not text:
        return ""
    return LRI + text + PDI


def filename(name):
    """اسم ملف معزول كمقطع منطقي واحد — الامتداد بيفضل ملزوق بالاسم."""
    return isolate(os.path.basename(str(name or "")))


def duration(seconds):
    """الشكل الواحد للمدة في البرنامج كله: H:MM:SS.

    حتى المدة الأقل من ساعة بتظهر بالساعات (0:12:40) عشان الرقم يفضل بنفس
    العرض في الطابور والموجة وقبل البدء — التايم كود بتاع السطور لوحده هو اللي
    بياخد HH:MM:SS,mmm لأنه القيمة اللي بتتعدّل.
    """
    total = _round_seconds(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return isolate("%d:%02d:%02d" % (hours, minutes, secs))


def clock(seconds):
    """زي `duration` بالظبط. موجودة بالاسم ده عشان الكود يقرا صح في مكانه."""
    return duration(seconds)


def srt_stamp(seconds):
    """تايم كود SRT: HH:MM:SS,mmm — ده القيمة اللي بتتعدّل، فبتظهر زي ما هي في الملف."""
    total_ms = int(round(max(0.0, float(seconds or 0)) * 1000))
    hours, rest = divmod(total_ms, 3600 * 1000)
    minutes, rest = divmod(rest, 60 * 1000)
    secs, millis = divmod(rest, 1000)
    return isolate("%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis))


def number(value, unit=""):
    """رقم مع وحدته في مقطع واحد معزول: "1.4 GB"، "9 سطر"."""
    text = str(value)
    if unit:
        text = "%s %s" % (text, unit)
    return isolate(text)


def count(value, word):
    """عدد + كلمة (الكلمة جزء من المقطع، فترتيبها ما بيتلخبطش)."""
    return isolate("%s %s" % (value, word))


def percent(value):
    return isolate("%d%%" % int(round(float(value or 0))))


def path_segments(path):
    """المسار مقسوم لمقاطعات: الحرف/الجذر، وكل مجلد، والملف. كل واحد معزول."""
    text = str(path or "")
    if not text:
        return ""
    parts = [part for part in text.replace("/", "\\").split("\\") if part != ""]
    if text[:1] in ("\\", "/"):
        parts.insert(0, "\\")
    if not parts:
        return ""
    return "\\".join(isolate(part) for part in parts)


def _round_seconds(seconds):
    try:
        value = float(seconds or 0)
    except (TypeError, ValueError):
        value = 0.0
    return int(round(max(0.0, value)))


def parse_stamp(text):
    """تايم كود SRT → ثواني. بيرجّع None لو النص مش تايم كود مفهوم."""
    raw = "".join(ch for ch in str(text or "") if ch in "0123456789:,. ")
    raw = raw.replace(",", ".").strip()
    if not raw:
        return None
    pieces = raw.split(":")
    try:
        numbers = [float(piece) for piece in pieces]
    except ValueError:
        return None
    while len(numbers) < 3:
        numbers.insert(0, 0.0)
    hours, minutes, secs = numbers[-3], numbers[-2], numbers[-1]
    return hours * 3600 + minutes * 60 + secs


def tabular(font):
    """أرقام بعرض واحد. لو الخط مافيهوش الخاصية، بنسيب الخط زي ما هو."""
    try:
        font.setFeature(_tag("tnum"), 1)
        return font
    except Exception:
        return font


def _tag(name):
    from PySide6 import QtGui
    return QtGui.QFont.Tag(name)


def mono_font(size=12, weight=None):
    """خط التايم كود: أرقام جدولية (tnum) عشان الأعمدة تفضل متراصة."""
    from PySide6 import QtGui
    font = QtGui.QFont()
    font.setFamilies(NUMBER_FAMILIES)
    font.setPixelSize(int(size))
    if weight is not None:
        font.setWeight(weight)
    return tabular(font)


def ui_font(size=13, weight=None, families=None):
    """خط نص عادي بحجم البكسل (مش النقطة) عشان يطابق التصميم بالظبط."""
    from PySide6 import QtGui
    font = QtGui.QFont()
    if families:
        font.setFamilies(list(families))
    font.setPixelSize(max(11, int(size)))
    if weight is not None:
        font.setWeight(weight)
    return tabular(font)
