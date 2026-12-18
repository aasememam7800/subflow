# -*- coding: utf-8 -*-
"""بوابة QA حتمية بعد الترجمة.

قواعد قابلة للاختبار فقط، بلا نموذج وبلا إعادة كتابة صامتة: الناتج
تعليم للمراجعة، والفشل القاطع (severity="error") يحجر السطر عن ذاكرة
الترجمة. التحذيرات (warning) لا تحجر ولا تمنع التصدير.

الوحدة مستقلة (مكتبة قياسية فقط) عشان تتختبر لوحدها وتشتغل من أي
واجهة. المدخل صفوف (start, end, text) زي باقي المشروع.
"""

import re
import unicodedata
from collections import Counter

import subtitles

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

# حدود عرض عربية (تحذير فقط). عدد الحروف والسطور بييجي من CaptionLayout،
# نفس المصدر اللي التنسيق والفحص بيقراوا منه، فمفيش رقم تاني ليهم هنا.
#
# سرعة القراءة **مختلفة عن بوابة التسليم**: 20.0 هنا (دليل نيتفليكس للكبار)
# مقابل delivery_qa.DEFAULT_PROFILE["cps_max"] = 18.0 (subtitles.CaptionLayout
# للعربي). الرقمين مقصودين في مكانهم حاليًا، والاختيار بينهم قرار منتج مش
# قرار كود، فالاتنين مسجلين زي ما هما لحد ما يتقرر: 18 أقسى من 20، فسطر
# بيعدي التحذير ده ممكن يترفض في فحص التسليم.
_ARABIC_DISPLAY = subtitles.layout_for("arabic")
DISPLAY = {"ar": {"max_chars": _ARABIC_DISPLAY.max_chars,
                  "max_lines": _ARABIC_DISPLAY.max_lines,
                  "cps": 20.0}}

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
# لغات مش بتفصل كلمات بمسافات. عدّ الكلمات فيها بيطلع «كلمة واحدة» على جملة
# كاملة، فبوابة الحذف كانت بتقيس إزاي الكاتب بيستخدم المسافات مش إزاي الترجمة
# كاملة: جملة يابانية سليمة من جملة إنجليزية قصيرة بتطلع «كلمات=1.00 مقابل 4»
# و«حروف=0.40»، فالسطر يتعلّم محجوب والملف كله يترمي. القياس هنا بالحروف،
# والعتبة أقل لأن اليابانية والصينية أكثف من الإنجليزية في عدد الحروف.
SPACELESS_LANGUAGES = {"ja", "zh", "ko", "th", "lo", "my", "km"}
# 0.20 is an empirical omission signal, not a language or translation-quality
# threshold. A proportion alone cannot distinguish truncation from compression.
SPACELESS_CHAR_LIMIT = 0.20
CATASTROPHIC_TARGET_LETTERS = 4
VIEWER_BLOCKING_CODES = frozenset(("untranslated_copy", "too_short", "empty", "wrong_script"))
_SPACELESS_CHARS = re.compile(
    "[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0eff]")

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


def _is_spaceless(text):
    """نص مش بيفصل كلمات بمسافات (ياباني، صيني، تايلاندي...)."""
    text = str(text or "").strip()
    if not text or " " in text:
        return False
    return bool(_SPACELESS_CHARS.search(text))


def _expected_scripts(dst):
    code = str(dst or "").lower().split("-")[0]
    if code in _LANG_SCRIPT:
        return _LANG_SCRIPT[code]
    if code in _LATIN_LANGS:
        return ("latin",)
    return ()


def _comparison_words(text):
    """كلمات معنى للمقارنة: تطبيع وحذف تشكيل وترقيم وأرقام/تواريخ.

    الأرقام والتواريخ والرموز لا تثبت نسخًا لغويًا، فتستبعد؛ أسماء
    العلم وحدها في سطر قصير تتعامل معها عتبة أقل من 4 كلمات.
    """
    value = unicodedata.normalize("NFKC", _plain(text)).casefold()
    value = "".join(ch for ch in value
                    if unicodedata.category(ch) != "Mn" and ch != "\u0640")
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    words = []
    for word in value.split():
        word = word.strip("_")
        if not word or any(ch.isdigit() for ch in word):
            continue
        if any(ch.isalpha() for ch in word):
            words.append(word)
    return words


def _chrf(source_words, target_words):
    """chrF تقريبي (حروف 1-6، beta=2) على كلمات المقارنة المطبعة."""
    src = " ".join(source_words)
    dst = " ".join(target_words)
    if not src or not dst:
        return 0.0
    if src == dst:
        return 100.0
    precisions, recalls = [], []
    for size in range(1, 7):
        def grams(text):
            return Counter(text[i:i + size]
                           for i in range(len(text) - size + 1))
        src_grams, dst_grams = grams(src), grams(dst)
        if not src_grams or not dst_grams:
            continue
        overlap = sum((src_grams & dst_grams).values())
        precisions.append(overlap / float(sum(dst_grams.values())))
        recalls.append(overlap / float(sum(src_grams.values())))
    if not precisions:
        return 0.0
    precision = sum(precisions) / len(precisions)
    recall = sum(recalls) / len(recalls)
    if not precision or not recall:
        return 0.0
    beta2 = 4.0
    return 100.0 * (1 + beta2) * precision * recall / (beta2 * precision + recall)


def copy_metrics(source, target):
    """(نسبة كلمات منسوخة، chrF مع المصدر، عدد كلمات معنى المصدر)."""
    src_words = _comparison_words(source)
    dst_words = _comparison_words(target)
    if not src_words:
        return 0.0, 0.0, 0
    overlap = sum((Counter(src_words) & Counter(dst_words)).values())
    return overlap / float(len(src_words)), _chrf(src_words, dst_words), len(src_words)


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


# أقل من كده السطر ممكن يكون صح زي ما هو: «OK.» و«2019» و«Dr. Smith»
MIN_WORDS = 3
MIN_LETTERS = 15
# النصف التاني بيفحص أي سطر من الطول ده، حتى لو اتعدّل شوية وفضل بلغة الأصل
SCRIPT_CHECK_MIN_CHARS = 12


def _letters(text):
    return sum(1 for char in str(text or "") if char.isalpha())


def _has_letters(text):
    return any(char.isalpha() for char in str(text or ""))


def _exempt_from_counting(text):
    """سطور مش ممكن تكون «ترجمة ناقصة»: كلمة واحدة، رابط، بريد، أو أرقام."""
    body = str(text or "").strip()
    if not body:
        return True
    if not _has_letters(body):
        return True
    if "://" in body or body.lower().startswith("www.") or "@" in body:
        return True
    # كلمة واحدة: اسم علم أو كود أو اختصار - التطابق فيها طبيعي
    return len(body.split()) < 2


def is_untranslated_cue(source, target, src="", dst=""):
    """السطر ده رجع من غير ترجمة؟

    نصين للعيب، وكل واحد لوحده ما بيكفيش:

    1. نفس الأصل بعد التطبيع (نفس تطبيع tm، عشان الذاكرة والعدّ ما يختلفوش)،
       مع إعفاءات: الأسماء والأرقام والروابط والمقاطع القصيرة.
    2. سطر طويل (12 حرف وأكتر) لسه مش بحروف اللغة المتوقعة للهدف. ده اللي
       بيمسك السطر اللي رجع «معدّل شوية» ولسه بلغة الأصل.
    """
    source_text = str(source or "")
    target_text = str(target or "")
    if not source_text.strip() or not target_text.strip():
        return False
    src_code = str(src or "").lower().split("-")[0]
    dst_code = str(dst or "").lower().split("-")[0]
    if src_code and dst_code and src_code == dst_code:
        return False
    if _exempt_from_counting(source_text):
        return False
    try:
        import tm as _tm
        same = bool(_tm.normalize(source_text)) and _tm.normalize(source_text) == _tm.normalize(target_text)
    except Exception:
        same = source_text.strip() == target_text.strip()
    if same:
        if len(source_text.split()) >= MIN_WORDS or _letters(source_text) >= MIN_LETTERS:
            return True
    if len(target_text.strip()) >= SCRIPT_CHECK_MIN_CHARS and dst_code:
        expected = _expected_scripts(dst_code)
        if expected:
            counts = _script_counts(target_text)
            total = sum(counts.values())
            wanted = sum(counts[name] for name in expected)
            if total >= 4 and (wanted == 0 or wanted / float(total) < 0.5):
                return True
    return False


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

    if src_code and dst_code and src_code != dst_code:
        copy_ratio, copy_chrf, meaning_words = copy_metrics(src_text, dst_text)
        if meaning_words < 4:
            # أسماء/أكواد/ردود قصيرة قد تبقى مشروعة: مراجعة لا رفض.
            if copy_ratio >= 0.85 or copy_chrf >= 80:
                issues.append(_issue(
                    "untranslated_copy_review", "warning",
                    "copy=%.2f chrf=%.1f words=%d" % (
                        copy_ratio, copy_chrf, meaning_words)))
        elif copy_ratio >= 0.85 or copy_chrf >= 80:
            issues.append(_issue(
                "untranslated_copy", "error",
                "copy=%.2f chrf=%.1f words=%d" % (
                    copy_ratio, copy_chrf, meaning_words)))
        elif copy_ratio >= 0.60 or 60 <= copy_chrf < 80:
            issues.append(_issue(
                "untranslated_copy_review", "warning",
                "copy=%.2f chrf=%.1f words=%d" % (
                    copy_ratio, copy_chrf, meaning_words)))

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

    # بوابة حذف: طول وكلمات معًا، بعتبة اتجاه، حتى لا تعاقب ترجمة
    # مكثفة مشروعة. مصدر طويل (>30 كلمة) مراجعة لا رفض مؤكد.
    if dst_text and src_text and any(c.isalpha() for c in src_text):
        char_ratio = len(dst_text) / float(len(src_text))
        src_word_count = len(src_text.split())
        word_ratio = len(dst_text.split()) / float(max(1, src_word_count))
        spaceless = dst_code in SPACELESS_LANGUAGES or (not dst_code and _is_spaceless(dst_text))
        detail = "chars=%.2f words=%.2f src_words=%d" % (
            char_ratio, word_ratio, src_word_count)
        if spaceless:
            letters = sum(char.isalpha() for char in dst_text)
            if char_ratio < SPACELESS_CHAR_LIMIT and letters <= CATASTROPHIC_TARGET_LETTERS:
                # A compact, meaningful cue can still be shorter than the
                # empirical ratio. Only a batch-level collapse hard-blocks it.
                code = "deletion_review" if src_word_count > 30 else "compact_omission_review"
                issues.append(_issue(code, "warning", detail))
        else:
            if (src_code, dst_code) == ("en", "ar"):
                char_limit = 0.45
            elif (src_code, dst_code) == ("ar", "en"):
                char_limit = 0.50
            else:
                char_limit = 0.45
            if char_ratio < char_limit and word_ratio < 0.50:
                if src_word_count > 30:
                    issues.append(_issue("deletion_review", "warning", detail))
                else:
                    issues.append(_issue("too_short", "error", detail))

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
        lexical = _PLACEHOLDER.sub("", dst_text)
        counts = _script_counts(lexical)
        total = sum(counts.values())
        wanted = sum(counts[name] for name in expected)
        # Unknown code ranges are not evidence of an incompatible script.
        # A lone Latin token in another script is often a name or a product.
        latin_name = (counts["latin"] == total and "latin" not in expected
                      and len(lexical.split()) == 1)
        if total >= 4 and wanted == 0 and not counts["other"] and not latin_name:
            issues.append(_issue("wrong_script", "error", "expected %s" % "/".join(expected)))
        elif total >= 8 and wanted / float(total) < 0.5 and not latin_name:
            issues.append(_issue("script_mix", "warning", "%d/%d in expected script" % (wanted, total)))
        if dst_code == "ja" and counts["han"] and not counts["kana"]:
            # Han alone is compatible with Japanese *and* Chinese, not proof of either.
            issues.append(_issue("shared_han_review", "warning", "Japanese or Chinese cannot be determined from Han alone"))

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
    compact_groups = {}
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
        viewer_blocked = any(item["code"] in VIEWER_BLOCKING_CODES for item in issues)
        codes = {item["code"] for item in issues}
        if "compact_omission_review" in codes:
            source_words = _comparison_words(source_row[2])
            target_key = "".join(_comparison_words(target_row[2]))
            # Do not turn ordinary repeated acknowledgments into lost clauses.
            obvious_reply = (str(src).split("-")[0].lower() == "en" and source_words and
                             source_words[0] in {"yes", "yeah", "no", "nah", "okay", "ok", "sure"})
            if target_key and len(source_words) >= 6 and not obvious_reply:
                compact_groups.setdefault(target_key, []).append((index, set(source_words)))
        target_counts = _script_counts(_PLACEHOLDER.sub("", _plain(target_row[2])))
        lines.append({"index": index, "issues": issues,
                      "needs_review": bool(issues),
                      "quarantine": blocking,
                      "viewer_blocked": viewer_blocked,
                      "wrong_script": "wrong_script" in codes,
                      "shared_han_review": "shared_han_review" in codes,
                      "target_kana": bool(target_counts["kana"]),
                      "target_has_letters": bool(sum(target_counts.values())),
                      "copy_blocked": "untranslated_copy" in codes,
                      "deletion_blocked": "too_short" in codes})
    # A tiny reply becoming the dominant output across substantially different
    # full clauses is a collapse signal. Distinct short answers can be valid.
    for group in compact_groups.values():
        if len(group) < 2 or len(group) * 2 <= len(lines):
            continue
        original = group[0][1]
        if not any(len(original & words) * 2 < len(original | words)
                   for _index, words in group[1:]):
            continue
        for index, _words in group:
            line = lines[index]
            line["issues"].append(_issue("too_short", "error", "same tiny answer replaced distinct source cues"))
            line["quarantine"] = line["viewer_blocked"] = line["deletion_blocked"] = True
    errors = sum(issue["severity"] == "error" for line in lines for issue in line["issues"])
    warnings = sum(issue["severity"] == "warning" for line in lines for issue in line["issues"])
    quarantined = sum(line["quarantine"] for line in lines)
    return {"lines": lines,
            "summary": {"total": len(lines), "errors": errors,
                        "warnings": warnings, "quarantined": quarantined,
                        "needs_review": sum(1 for line in lines
                                            if line["needs_review"]),
                        "viewer_blocked": sum(1 for line in lines
                                              if line["viewer_blocked"]),
                        "copy_blocked": sum(1 for line in lines
                                            if line["copy_blocked"]),
                        "deletion_blocked": sum(
                            1 for line in lines if line["deletion_blocked"])}}


def viewer_blocked_lines(report):
    """مؤشرات سطور ممنوعة من العرض كترجمة سليمة."""
    try:
        return [line["index"] for line in report["lines"]
                if line.get("viewer_blocked")]
    except (KeyError, TypeError):
        return []


def tm_safe(report, index):
    """هل سطر ينفع يدخل ذاكرة الترجمة؟ المحجور لأ، والتحذير يعدي."""
    try:
        return not report["lines"][index]["quarantine"]
    except (KeyError, IndexError, TypeError):
        return False


def assess_project(report):
    """حكم مشروع: رفض محرك كله عند نمط فشل لا سطر عابر.

    رفض لو نسخ >3% أو حذف >10% أو 3 سطور فاشلة متتالية أو أول 20
    سطرًا فيهم أكثر من سطرين منسوخين.
    """
    lines = (report or {}).get("lines") or []
    total = max(1, len(lines))
    copied = [line["index"] for line in lines if line.get("copy_blocked")]
    deleted = [line["index"] for line in lines if line.get("deletion_blocked")]
    blocked = [line["index"] for line in lines if line.get("viewer_blocked")]
    reasons = []
    # Two blocked cues can be evidence of a pattern even when they are
    # the whole file. A single blocked cue alone is not a deletion pattern.
    rate_is_a_pattern = len(blocked) >= 2
    scripted = [line for line in lines if line.get("target_has_letters")]
    wrong_script = [line["index"] for line in scripted if line.get("wrong_script")]
    if wrong_script and len(wrong_script) == len(scripted):
        reasons.append("wrong_script %d/%d cues" % (len(wrong_script), len(scripted)))
    shared_han = any(line.get("shared_han_review") for line in scripted)
    requires_script_review = shared_han and not any(line.get("target_kana") for line in scripted)
    if rate_is_a_pattern and len(copied) / float(total) > 0.03:
        reasons.append("copy_rate %.1f%%" % (100.0 * len(copied) / total))
    if rate_is_a_pattern and len(deleted) / float(total) > 0.10:
        reasons.append("deletion_rate %.1f%%" % (100.0 * len(deleted) / total))
    run = longest = 0
    blocked_set = set(blocked)
    for index in range(len(lines)):
        run = run + 1 if index in blocked_set else 0
        longest = max(longest, run)
    if longest >= 3:
        reasons.append("3 consecutive failed lines")
    first20_copied = sum(1 for index in copied if index < 20)
    if first20_copied > 2:
        reasons.append("first20 copied %d" % first20_copied)
    return {"reject_engine": bool(reasons), "reasons": reasons,
            "requires_script_review": requires_script_review,
            "copy_rate": len(copied) / float(total),
            "deletion_rate": len(deleted) / float(total),
            "copied": copied, "deleted": deleted, "blocked": blocked,
            "longest_failed_run": longest}
