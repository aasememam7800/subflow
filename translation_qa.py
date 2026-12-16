# -*- coding: utf-8 -*-
"""بوابة QA حتمية بعد الترجمة.

قواعد قابلة للاختبار فقط، بلا نموذج وبلا إعادة كتابة صامتة: الناتج
تعليم للمراجعة، والفشل القاطع (severity="error") يحجر السطر عن ذاكرة
الترجمة. التحذيرات (warning) لا تحجر ولا تمنع التصدير.

الوحدة مستقلة (مكتبة قياسية فقط) عشان تتختبر لوحدها وتشتغل من أي
واجهة. المدخل صفوف (start, end, text) زي باقي المشروع.
"""

import difflib
import re
import unicodedata
from collections import Counter

# حدود نسبة طول الهدف/المصدر بالحروف، لكل لغة هدف. نقاط بداية محافظة
# للتعليم لا للحذف، وتتظبط من مجموعة القياس الذهبية لاحقًا.
LENGTH_RATIO = {
    "ar": (0.35, 2.8), "fa": (0.35, 2.8), "ur": (0.35, 2.8),
    "he": (0.35, 2.8),
    "ja": (0.25, 2.2), "ko": (0.25, 2.2), "zh": (0.2, 2.0),
    "en": (0.4, 2.8), "fr": (0.4, 3.0), "de": (0.4, 3.2),
    "es": (0.4, 3.0), "pt": (0.4, 3.0), "tr": (0.4, 3.0),
}
DEFAULT_RATIO = (0.3, 3.2)

# حدود عرض عربية (تحذير فقط): 42 حرفًا، سطران، 20 CPS للبالغين.
DISPLAY = {"ar": {"max_chars": 42, "max_lines": 2, "cps": 20.0}}

_ARABIC_DIGITS = {ord(a): str(i) for i, a in enumerate("٠١٢٣٤٥٦٧٨٩")}
_ARABIC_DIGITS.update({ord(a): str(i) for i, a in enumerate("۰۱۲۳۴۵۶۷۸۹")})
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_TAG = re.compile(r"\{[^}]*\}|</?[a-zA-Z][^>]*>")
_PLACEHOLDER = re.compile(r"⟦\d+⟧|\{[a-zA-Z_][\w]*\}|%[sdif%]|\\[Nnh]")
_UNITS = ("%", "٪", "$", "€", "£", "¥", "km", "kg", "cm", "mm", "°c",
          "°f", "gb", "mb", "kb", "hz", "mph", "km/h")

# نظام الكتابة المتوقع لكل لغة هدف: (اسم، مدى يونيكود)
_SCRIPTS = {
    "arabic": (0x0600, 0x06FF), "hebrew": (0x0590, 0x05FF),
    "hangul": (0xAC00, 0xD7A3), "kana": (0x3040, 0x30FF),
    "han": (0x4E00, 0x9FFF), "latin": (0x0041, 0x024F),
    "cyrillic": (0x0400, 0x04FF), "greek": (0x0370, 0x03FF),
}
_LANG_SCRIPT = {
    "ar": ("arabic",), "fa": ("arabic",), "ur": ("arabic",),
    "he": ("hebrew",), "ko": ("hangul",), "ja": ("kana", "han"),
    "zh": ("han",), "ru": ("cyrillic",), "uk": ("cyrillic",),
    "el": ("greek",),
}
_LATIN_LANGS = {"en", "fr", "de", "es", "pt", "tr", "it", "nl", "id",
                "vi", "pl", "sv", "da", "no", "fi", "cs", "ro", "hu"}


def _issue(code, severity, detail=""):
    return {"code": code, "severity": severity, "detail": detail}


def _plain(text):
    """النص من غير تاجات ASS/HTML، بمسافات موحدة."""
    value = _TAG.sub(" ", str(text or ""))
    return " ".join(value.split())


def _numbers(text):
    """أرقام مطبعة: أرقام عربية لأوروبية، وفاصلة عشرية لنقطة.

    فواصل آلاف (1,000 / 1.000.000) بتتشال قبل المقارنة عشان اختلاف
    التنسيق بين اللغات ما يبقاش فشلًا كاذبًا.
    """
    value = str(text or "").translate(_ARABIC_DIGITS)
    value = re.sub(r"(?<=\d)[,٬](?=\d{3}\b)", "", value)
    out = []
    for token in _NUMBER.findall(value):
        token = token.replace(",", ".")
        try:
            number = float(token)
        except ValueError:
            continue
        out.append(str(int(number)) if number == int(number) else
                   ("%.6f" % number).rstrip("0").rstrip("."))
    return Counter(out)


def _units(text):
    value = str(text or "").casefold()
    return Counter(unit for unit in _UNITS if unit in value)


def _script_counts(text):
    counts = Counter()
    for char in str(text or ""):
        if not char.isalpha():
            continue
        code = ord(char)
        for name, (low, high) in _SCRIPTS.items():
            if low <= code <= high:
                counts[name] += 1
                break
        else:
            counts["other"] += 1
    return counts


def _expected_scripts(dst):
    code = str(dst or "").lower().split("-")[0]
    if code in _LANG_SCRIPT:
        return _LANG_SCRIPT[code]
    if code in _LATIN_LANGS:
        return ("latin",)
    return ()


def _repetition(text):
    """حلقة تكرار: نفس الكلمة أو الثنائية تتكرر بشكل مرضي."""
    words = _plain(text).casefold().split()
    if len(words) < 6:
        return False
    for size in (1, 2, 3):
        grams = [" ".join(words[i:i + size])
                 for i in range(len(words) - size + 1)]
        most = Counter(grams).most_common(1)[0][1]
        if most >= 4 and most / float(len(grams)) >= 0.4:
            return True
    return False


# كودات البوابة: السطر رجع غير مترجم. كلها severity="error" لأن المحرك
# اللي بيرجّع نص المصدر زي ما هو مش بيعمل شغله، والسطر ده ما ينفعش يتصدّر
# كأنه ترجمة.
UNTRANSLATED_CODES = ("untranslated_copy", "untranslated_near",
                      "untranslated_contains", "too_short")
# حد أدنى لطول المصدر قبل ما نحكم إن الهدف "قصير أوي": "Yes, sir." → "نعم"
# تقصير مشروع، وجملة من 20 حرف رجعت 4 حروف مش ترجمة.
SHORT_SOURCE_FLOOR = 12
NEAR_COPY_RATIO = 0.90
CONTAINS_MIN = 8


def _similarity(left, right):
    """تشابه حرفي 0..1 بين نصين مفلطحين (difflib، مكتبة قياسية)."""
    if not left or not right:
        return 0.0
    return difflib.SequenceMatcher(None, left, right).ratio()


def _fold(text):
    return unicodedata.normalize("NFKC", str(text or "")).casefold()


def _language_script(code):
    """نظام الكتابة المتوقع للغة: من الجدول اللي فوق، أو latin للغات اللاتينية."""
    code = str(code or "").lower().split("-")[0]
    if code in _LANG_SCRIPT:
        return _LANG_SCRIPT[code][0]
    if code in _LATIN_LANGS:
        return "latin"
    return ""


def untranslated_reason(source, target, src="", dst=""):
    """بترجّع كود المشكلة لو الهدف مش ترجمة للمصدر، أو "" لو سليم.

    القاعدة المقيسة على FLORES-200 en→ar: أرجوس بيرجّع نص إنجليزي زي ما هو
    في جزء من السطور. الفحص هنا حتمي وبلا نموذج:
    - اتجاهين مختلفي الكتابة: نسخة حرفية، أو تشابه حرفي > 0.90، أو النص
      المصدر موجود جوّه الهدف.
    - أي اتجاه: هدف فاضي، أو هدف أقصر من نص المصدر في الحروف.
    - نفس الكتابة: التطابق مش مشكلة بطبيعته (أسماء العلم والسطور القصيرة
      بتفضل زي ما هي)، فبنفحص الفاضي والقصر بس.
    """
    src_text, dst_text = _plain(source), _plain(target)
    if not src_text:
        return ""
    if not dst_text:
        return "empty"
    folded_src, folded_dst = _fold(src_text), _fold(dst_text)
    src_code = str(src or "").lower().split("-")[0]
    dst_code = str(dst or "").lower().split("-")[0]
    # اتجاهين مختلفي الكتابة: بنحكم من اللغتين نفسهم مش من النص اللي رجع.
    # لو حكمنا من النص، سطر إنجليزي رجع زي ما هو في اتجاه en->ar يبان
    # "نفس الكتابة" وما يتفلاجش — وده بالظبط اللي إحنا بندوّر عليه.
    src_script, dst_script = _language_script(src_code), _language_script(dst_code)
    cross = bool(src_code and dst_code and src_code != dst_code
                 and src_script and dst_script and src_script != dst_script)
    if cross and any(char.isalpha() for char in src_text):
        if folded_src == folded_dst:
            return "untranslated_copy"
        if _similarity(folded_src, folded_dst) > NEAR_COPY_RATIO:
            return "untranslated_near"
        if len(folded_src) >= CONTAINS_MIN and folded_src in folded_dst:
            return "untranslated_contains"
    if len(folded_src) >= SHORT_SOURCE_FLOOR and len(folded_dst) < 0.5 * len(folded_src):
        return "too_short"
    return ""


def check_line(source, target, src="", dst="", glossary=None,
               duration=None, ratio_bounds=None):
    """فحص سطر واحد. بيرجع قائمة issues، فاضية لو سليم."""
    issues = []
    src_text, dst_text = _plain(source), _plain(target)
    src_code = str(src or "").lower().split("-")[0]
    dst_code = str(dst or "").lower().split("-")[0]

    if src_text and not dst_text:
        issues.append(_issue("empty", "error"))
        return issues
    if not src_text:
        return issues

    reason = untranslated_reason(source, target, src, dst)
    if reason and reason != "empty":
        issues.append(_issue(reason, "error"))

    src_numbers, dst_numbers = _numbers(src_text), _numbers(dst_text)
    if src_numbers != dst_numbers:
        missing = sorted((src_numbers - dst_numbers).elements())
        extra = sorted((dst_numbers - src_numbers).elements())
        issues.append(_issue("numbers", "error",
                             "missing=%s extra=%s" % (missing, extra)))
    src_units, dst_units = _units(src_text), _units(dst_text)
    if src_units - dst_units:
        issues.append(_issue("units", "warning",
                             "missing=%s" % sorted((src_units - dst_units).elements())))

    for term, wanted in (glossary or {}).items():
        if term and wanted and term.casefold() in src_text.casefold() \
                and wanted.casefold() not in dst_text.casefold():
            issues.append(_issue("glossary", "error",
                                 "%s -> %s" % (term, wanted)))

    src_place = Counter(_PLACEHOLDER.findall(str(source or "")))
    dst_place = Counter(_PLACEHOLDER.findall(str(target or "")))
    if src_place != dst_place:
        issues.append(_issue("placeholders", "error",
                             "missing=%s extra=%s" % (
                                 sorted((src_place - dst_place).elements()),
                                 sorted((dst_place - src_place).elements()))))
    src_tags = Counter(tag.casefold() for tag in _TAG.findall(str(source or "")))
    dst_tags = Counter(tag.casefold() for tag in _TAG.findall(str(target or "")))
    # تاج ASS في الأول بيترجع برمجيًا في translate._keep_format، فغيابه
    # هنا تحذير لا حجر؛ تاجات HTML المفقودة كذلك ما دام النص موجود.
    if src_tags - dst_tags:
        issues.append(_issue("tags", "warning",
                             "missing=%s" % sorted((src_tags - dst_tags).elements())))

    if len(src_text) >= 10 and dst_text:
        low, high = ratio_bounds or LENGTH_RATIO.get(dst_code, DEFAULT_RATIO)
        ratio = len(dst_text) / float(len(src_text))
        if ratio < low or ratio > high:
            issues.append(_issue("length_ratio", "warning",
                                 "%.2f outside %.2f-%.2f" % (ratio, low, high)))

    if _repetition(dst_text):
        issues.append(_issue("repetition_loop", "error"))

    expected = _expected_scripts(dst_code)
    if expected and dst_text:
        counts = _script_counts(dst_text)
        total = sum(counts.values())
        wanted = sum(counts[name] for name in expected)
        if total >= 4 and wanted == 0:
            issues.append(_issue("wrong_script", "error",
                                 "expected %s" % "/".join(expected)))
        elif total >= 8 and wanted / float(total) < 0.5:
            issues.append(_issue("script_mix", "warning",
                                 "%d/%d in expected script" % (wanted, total)))

    display = DISPLAY.get(dst_code)
    if display and dst_text:
        raw_lines = [line for line in str(target or "").split("\n") if line.strip()]
        lines = raw_lines or [dst_text]
        if len(lines) > display["max_lines"]:
            issues.append(_issue("display_lines", "warning",
                                 "%d lines" % len(lines)))
        longest = max(len(_plain(line)) for line in lines)
        # سطر واحد طويل هيتلف لسطرين عند العرض؛ التحذير لما يعدي سطرين
        # كاملين أو سطر صريح أطول من الحد.
        if longest > display["max_chars"] * display["max_lines"] or \
                (len(lines) > 1 and longest > display["max_chars"]):
            issues.append(_issue("display_chars", "warning",
                                 "%d chars" % longest))
        if duration and float(duration) > 0:
            cps = len(dst_text) / float(duration)
            if cps > display["cps"]:
                issues.append(_issue("display_cps", "warning",
                                     "%.1f cps" % cps))
    return issues


def check_rows(source_rows, target_rows, src="", dst="", glossary=None):
    """فحص دفعة صفوف. بيرجع تقريرًا قابلًا للتسلسل JSON.

    كل سطر: index وissues وneeds_review وquarantine (حجر عن ذاكرة
    الترجمة عند فشل قاطع). النصوص نفسها مش بتتعدل أبدًا هنا.
    """
    lines = []
    errors = warnings = quarantined = 0
    for index, (source_row, target_row) in enumerate(
            zip(source_rows or [], target_rows or [])):
        duration = None
        try:
            duration = float(target_row[1]) - float(target_row[0])
        except (TypeError, ValueError, IndexError):
            duration = None
        issues = check_line(source_row[2], target_row[2], src=src, dst=dst,
                            glossary=glossary, duration=duration)
        blocking = any(item["severity"] == "error" for item in issues)
        errors += sum(1 for item in issues if item["severity"] == "error")
        warnings += sum(1 for item in issues if item["severity"] == "warning")
        quarantined += 1 if blocking else 0
        lines.append({"index": index, "issues": issues,
                      "needs_review": bool(issues),
                      "quarantine": blocking})
    return {"lines": lines,
            "summary": {"total": len(lines), "errors": errors,
                        "warnings": warnings, "quarantined": quarantined,
                        "needs_review": sum(1 for line in lines
                                            if line["needs_review"])}}


def tm_safe(report, index):
    """هل سطر ينفع يدخل ذاكرة الترجمة؟ المحجور لأ، والتحذير يعدي."""
    try:
        return not report["lines"][index]["quarantine"]
    except (KeyError, IndexError, TypeError):
        return False
