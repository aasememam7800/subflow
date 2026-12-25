# -*- coding: utf-8 -*-
"""فحص التسليم: هل الملف المحروق جاهز يطلع للمستخدم فعلًا؟

الفرق بين الملف ده وtranslation_qa.py: هناك بنفحص الترجمة نصًا قبل ما تتكتب،
وهنا بنفحص **الملف اللي بيتسلّم**: النسخة المحروقة على الفيديو، والسطر اللي
اتحرق فعلًا (بعد علامات الاتجاه اللي الحرق بيضيفها)، مش ملف المستخدم الخام.

ليه؟ لأن ملفًا عربيًا ممكن يكون «موجود» و«صحيح الحروف» وبرضه مش صالح للعرض:
سطر بيعدّي أسرع من قدرة القراءة، أو سطرين على بعض، أو حرف مش موجود في الخط
فبيطلع مربع. الأداة لازم تقول «ينفع» أو «ما ينفعش» قبل ما الملف يخرج منها،
وتقول السطر رقم كام عشان المستخدم يروح له على طول.

النتيجة مش نص: قاموس فيه حكم واحد (verdict) وقايمة فحوص، كل فحص فيه حالته
وعدده وأرقام السطور اللي فشلت. الواجهة هي اللي بتترجمها لكلام.

الوحدة مستقلة: مكتبة قياسية + subtitles + translation_qa بس، بلا Qt وبلا
ffmpeg مطلوب (لو ffmpeg مش موجود، الفحوص اللي محتاجة رسم بترجع «متحقّقش»
بدل ما تدّعي نجاح).

**الحدود اللي مش بتتحقق من غير رسم، ومش بنزوّرها:** الشكل الصحيح للوصلات
(initial/medial/final) بيتعمله libass بنفسه وقت الحرق. اللي نقدر نثبته من غير
رسم هو إن النص مش متشكّل قبل كده (حروف العرض U+FB50–U+FDFF وU+FE70–U+FEFE)،
لأن ده اللي بيتحوّل لشكل غلط وقت الحرق. أما انعكاس الترتيب من غير حروف عرض
فمش بيبان من النص، وبنقول كده صريح بدل ما ندّعي إننا فحصناه.
"""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unicodedata

import subtitles
import translation_qa

# ---------- ملف القراءة الافتراضي للعربي ----------
#
# عدد السطور وعرض السطر وسرعة القراءة مش أرقام مكتوبة هنا: بتتيجي من
# subtitles.CaptionLayout، وهو المكان الوحيد اللي بيفرضها على الملف. الفحص
# اللي بياخد رقمه من مكان تاني بيبقى أقسى أو أوسع من التنسيق، والملف اللي
# التطبيق نفسه كتبه بيرجع مرفوض.
_ARABIC_LAYOUT = subtitles.layout_for("arabic")

DEFAULT_PROFILE = {
    "lang": "ar",
    "cps_max": _ARABIC_LAYOUT.cps,
    "cpl_max": _ARABIC_LAYOUT.max_chars,
    "lines_max": _ARABIC_LAYOUT.max_lines,
    # 0.9 ثانية = subtitles.MIN_SECONDS["arabic"]. دليل نيتفليكس بيقول
    # 5/6 ثانية (0.833) كحد أدنى؛ التطبيق أوسع شوية فبنمشي عليه.
    "min_duration": subtitles.MIN_SECONDS["arabic"],
    # 7 ثواني = حد نيتفليكس الأقصى، وهو نفس السقف اللي subtitles.balance
    # بيدمج تحته (span <= 7.0).
    "max_duration": 7.0,
    # 2 فريم عند 25 فريم/ثانية = 0.08 ثانية، شرط نيتفليكس للفاصل بين كارتين.
    # تحذير مش فشل: التطبيق نفسه (subtitles.fix_timings) بيسيب 0.01 ثانية
    # بين الكروت المتتابعة، والحوار المتصل مش عيب في الملف.
    "min_gap": 0.08,
    # فريم واحد عند 25 فريم/ثانية: الحرق بيكتب التوقيت بالسنتيمتر، فـ±0.01
    # تقريب مش تداخل.
    "overlap_tolerance": 0.04,
    # تقريب مدة الحاوية لما نقارن آخر سطر بمدة الفيديو المحروق.
    "tail_tolerance": 0.25,
    # نفس عتبات translation_qa.check_line للحكم القاطع «منسوخ» عشان البوابتين
    # ما يتناقضوش على نفس السطر.
    "copy_ratio": 0.85,
    "copy_words": 4,
    # سقف لعدد الحروف اللي بنرسمها في فحص الخطوط (كل حرف = رسمة ffmpeg واحدة).
    "probe_max_chars": 400,
}

# شرح المصادر في مكان واحد، عشان أي حد يعدّل رقم يعرف هو بيعدّل إيه.
PROVENANCE = {
    "cps_max": "subtitles.CaptionLayout for the language family; Netflix Arabic TTSG 20 CPS adult / 17 CPS children",
    "cpl_max": "subtitles.CaptionLayout for the language family; Netflix Arabic TTSG 42 characters per line",
    "lines_max": "subtitles.CaptionLayout: the family's max_lines, or the vertical preset's own band; Netflix Arabic TTSG 2 lines",
    "min_duration": "subtitles.MIN_SECONDS['arabic'] (0.9); Netflix Arabic TTSG minimum 5/6 s",
    "max_duration": "Netflix Arabic TTSG maximum 7 s; the cap subtitles.balance merges under",
    "min_gap": "Netflix Arabic TTSG 2 frames between subtitles (0.08 s at 25 fps), advisory here",
    "overlap_tolerance": "one frame at 25 fps; ASS times are centiseconds",
    "tail_tolerance": "container/encoder duration rounding",
    "copy_ratio": "translation_qa.check_line hard 'untranslated_copy' threshold",
    "copy_words": "translation_qa.check_line minimum meaning words for the hard verdict",
}

HARD = "hard"
ADVISORY = "advisory"

PASS = "pass"
FAIL = "fail"
UNVERIFIED = "unverified"
SKIPPED = "skipped"

VERDICT_PASS = "pass"
VERDICT_FAIL = "fail"
VERDICT_UNVERIFIED = "unverified"

# أقصى عدد أرقام سطور بنرجعها مع كل فحص (العدد الكامل في count).
_MAX_CUES = 200

# حروف العرض العربية: نص اتشكّل قبل كده بـarabic-reshaper أو شبهه. libass
# بيشكّل بنفسه، فالنص المتشكّل بيتشكّل تاني ويطلع حروف منفصلة أو مقلوبة.
_PRESENTATION = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFE))

# علامات تحكم اتجاه صريحة: لازم تتقفل، ووجودها من غير قفل عطل حقيقي.
_BIDI_STRONG = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_BOM = "\ufeff"
# علامات صفرية العرض: مش كارثة زي اللي فوق، بس بتلخبط المترجم والمراجع.
_ZERO_WIDTH = set("\u200b\u200c\u200d\u200e\u200f\u061c")


# مفاتيح بيعرضها langs.delivery_profile للواجهة (اللغة والعائلة)، مش حدود فحص.
_INFO_KEYS = {"family", "content"}


def profile_for(overrides=None):
    """ملف الفحص: الافتراضي + أي تعديل، مع رفض أي مفتاح مش معروف.

    الرفض مقصود: مفتاح مكتوب غلط معناه إن الفحص بيشتغل على رقم غير اللي
    المستخدم فاكره، وده أسوأ من الفشل الصريح.
    """
    data = dict(DEFAULT_PROFILE)
    for key, value in (overrides or {}).items():
        if key in _INFO_KEYS:
            data[key] = value
            continue
        if key not in DEFAULT_PROFILE:
            raise KeyError("unknown delivery profile key: %s" % key)
        data[key] = value
    return data


# ---------- قراءة السطور ----------

def _lines(text):
    """سطور الكارت بعد توحيد المسافات (السطر الصريح = \\n زي باقي المشروع).

    كل سطر بيعدّي على `subtitles.readable_text`، فالوسوم وعلامات الاتجاه
    مابتدخلش في الطول - نفس العدّاد اللي المشروع بيستخدمه في مكان واحد.
    """
    body = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [subtitles.readable_text(part) for part in body.split("\n")]


def _plain(text):
    """نص الكارت كله في سطر واحد، بنفس حساب subtitles.text_length."""
    return subtitles.readable_text(text)


def _raw_lines(text):
    """السطور زي ما هي في الملف، بعلامات الاتجاه والوسوم.

    الفحوص اللي بتدور على علامة اتجاه (check_bidi) لازم تشوف العلامة، مش
    النص المقروء: عدّاد الطول بيشيلها، والفحص ده بيشتغل عليها.
    """
    body = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [" ".join(part.split()) for part in body.split("\n")]


def _cps(text, duration):
    if not duration or duration <= 0:
        return None
    return len(_plain(text)) / float(duration)


def _cpl(text):
    return max([len(line) for line in _lines(text)] or [0])


def burn_rows(rows, top=False):
    """السطور اللي بتتحرق فعلًا: نفس اللي video_clean.write_burnable_srt بيعمله.

    مش بنلمس ملف المستخدم: النسخة دي للفحص بس. علامة الاتجاه (RLM) بتتضاف
    للسطر العربي اللي بينتهي برقم أو قوس، بنفس الدالة اللي الحرق بيستخدمها
    (subtitles.mark_rtl)، والعلامة اللي بتحدد المكان فوق بتتضاف بنفس شكل الحرق.
    """
    return subtitles.burn_ready_rows(rows, top=top)


def _read_rows(path):
    if not path:
        return []
    return subtitles.read_subs(path)


# ---------- الفحوص ----------

def _result(check_id, severity, status, count=0, cues=(), value=None, limit=None,
            note=""):
    return {"id": check_id, "severity": severity, "status": status,
            "count": int(count), "cues": list(cues)[:_MAX_CUES],
            "value": value, "limit": limit, "note": note}


def _cue_numbers(indices):
    """أرقام السطور كما بيشوفها المستخدم في المحرر: من 1."""
    return [index + 1 for index in indices]


def check_speed(rows, profile):
    """سرعة القراءة: حرف/ثانية لكل سطر."""
    bad, worst = [], 0.0
    for index, (start, end, text) in enumerate(rows):
        value = _cps(text, float(end) - float(start))
        if value is None:
            continue
        worst = max(worst, value)
        if value > float(profile["cps_max"]) + 1e-6:
            bad.append(index)
    return _result("speed", HARD, FAIL if bad else PASS, len(bad),
                   _cue_numbers(bad), round(worst, 1), profile["cps_max"])


def check_chars_per_line(rows, profile):
    """أطول سطر جوه الكارت (مش مجموع الكارت)."""
    bad, worst = [], 0
    for index, (_start, _end, text) in enumerate(rows):
        value = _cpl(text)
        worst = max(worst, value)
        if value > int(profile["cpl_max"]):
            bad.append(index)
    return _result("chars_per_line", HARD, FAIL if bad else PASS, len(bad),
                   _cue_numbers(bad), worst, profile["cpl_max"])


def check_caption_rails(rows, rails):
    """Hard vertical gate: every emitted line needs ink inside both rails."""
    if rails is None:
        return _result("caption_rails", HARD, UNVERIFIED, note="missing_rail_measurement")
    left, right, measured = rails
    outside, unknown = [], []
    for index, (_start, _end, text) in enumerate(rows):
        for line in text.splitlines():
            if not line.strip():
                continue  # check_empty remains the hard check for empty cues.
            bounds = measured.get(line)
            if bounds is None:
                unknown.append(index)
            elif not left <= bounds[0] < bounds[1] <= right:
                outside.append(index)
    if outside:
        cues = sorted(set(outside))
        return _result("caption_rails", HARD, FAIL, len(cues), _cue_numbers(cues))
    if unknown:
        cues = sorted(set(unknown))
        return _result("caption_rails", HARD, UNVERIFIED, len(cues), _cue_numbers(cues),
                       note="missing_rail_measurement")
    return _result("caption_rails", HARD, PASS)


def check_lines(rows, profile):
    """عدد السطور في الكارت: سطرين أقصى في الملف العربي."""
    bad, worst = [], 0
    for index, (_start, _end, text) in enumerate(rows):
        value = len([line for line in _lines(text) if line])
        worst = max(worst, value)
        if value > int(profile["lines_max"]):
            bad.append(index)
    return _result("lines", HARD, FAIL if bad else PASS, len(bad),
                   _cue_numbers(bad), worst, profile["lines_max"])


def _duration_check(rows, profile, check_id, limit, over):
    bad, worst = [], None
    for index, (start, end, _text) in enumerate(rows):
        value = float(end) - float(start)
        worst = value if worst is None else (max(worst, value) if over else min(worst, value))
        hit = value > float(limit) + 1e-6 if over else value < float(limit) - 1e-6
        if hit:
            bad.append(index)
    return _result(check_id, HARD, FAIL if bad else PASS, len(bad),
                   _cue_numbers(bad),
                   None if worst is None else round(worst, 2), limit)


def check_min_duration(rows, profile):
    return _duration_check(rows, profile, "min_duration", profile["min_duration"], False)


def check_max_duration(rows, profile):
    return _duration_check(rows, profile, "max_duration", profile["max_duration"], True)


def check_overlap(rows, profile):
    """كارتين على الشاشة في نفس اللحظة (أو نهاية قبل بداية)."""
    bad, count = [], 0
    order = sorted(range(len(rows)), key=lambda index: float(rows[index][0]))
    previous = None
    for index in order:
        start, end = float(rows[index][0]), float(rows[index][1])
        if end <= start:
            bad.append(index)
            count += 1
            continue
        if previous is not None:
            gap = start - float(rows[previous][1])
            # سماحية الفريم بتتقارن بـ1e-9: طرح توقيتين عشريين بيدّي فروق
            # زي -0.040000000000000036، وده مش تداخل حقيقي.
            if gap < -float(profile["overlap_tolerance"]) - 1e-9:
                bad.append(index)
                count += 1
        previous = index
    return _result("overlap", HARD, FAIL if bad else PASS, count,
                   _cue_numbers(sorted(bad)), None, profile["overlap_tolerance"])


# فواصل التطبيق نفسه: subtitles.fix_timings بيسيب 0.01 ثانية بين الكروت
# المتتابعة، وsubtitles.balance بيسيب 0.05 لما بيوسّع كارت قصير لحد الكارت
# اللي بعده. الاتنين أقصر من حد القراءة، والمستخدم مش قادر يصلّح حاجة
# الأداة عملتها بقصد — فالحالة دي بتتقال كمعلومة، مش كطلب تعديل.
_TIDIED_GAP = 0.05


def check_gap(rows, profile):
    """فاصل أقصر من اللي بيتقرا.

    الحكم تحذير مش فشل: الحوار المتصل بيسيب فواصل قصيرة بشكل مشروع. ولما كل
    الفواصل اللي اتلقطت تكون من ترتيب التطبيق نفسه، الفحص بيرجّع note="tidied"
    عشان الواجهة تقول «مفيش حاجة تتصلّح» بدل ما تطلب من المستخدم يصلّح شغل
    الأداة.
    """
    bad, shortest = [], None
    order = sorted(range(len(rows)), key=lambda index: float(rows[index][0]))
    for position in range(1, len(order)):
        index = order[position]
        gap = float(rows[index][0]) - float(rows[order[position - 1]][1])
        if 0 <= gap < float(profile["min_gap"]) - 1e-6:
            bad.append(index)
            shortest = gap if shortest is None else min(shortest, gap)
    note = "tidied" if bad and shortest is not None and shortest <= _TIDIED_GAP + 1e-9 else ""
    return _result("gap", ADVISORY, FAIL if bad else PASS, len(bad),
                   _cue_numbers(bad), None, profile["min_gap"], note=note)


def check_empty(rows, profile):
    """سطر فاضي أو مسافات بس: بيتحرق كأنه لا شيء."""
    bad = [index for index, row in enumerate(rows) if not _plain(row[2])]
    return _result("empty", HARD, FAIL if bad else PASS, len(bad), _cue_numbers(bad))


def check_untranslated(rows, source_rows, profile, expected):
    """سطر الترجمة زي سطر الأصل بالظبط وقت ما كان متوقع ترجمة."""
    if not expected:
        return _result("untranslated", HARD, SKIPPED, note="no source file")
    if not source_rows:
        return _result("untranslated", HARD, UNVERIFIED, note="source_unreadable")
    if len(source_rows) != len(rows):
        return _result("untranslated", HARD, UNVERIFIED, note="cue_counts_differ")
    bad, soft = [], []
    for index, (row, source) in enumerate(zip(rows, source_rows)):
        ratio, chrf, words = translation_qa.copy_metrics(source[2], row[2])
        copied = ratio >= float(profile["copy_ratio"]) or chrf >= 80
        if not copied:
            continue
        if words >= int(profile["copy_words"]):
            bad.append(index)
        else:
            soft.append(index)
    if bad:
        return _result("untranslated", HARD, FAIL, len(bad), _cue_numbers(bad),
                       None, profile["copy_ratio"])
    if soft:
        # أسماء وأرقام وردود قصيرة: مش عيب قاطع، بس بتتقال.
        return _result("untranslated", ADVISORY, FAIL, len(soft), _cue_numbers(soft),
                       None, profile["copy_ratio"])
    return _result("untranslated", HARD, PASS, 0, (), None, profile["copy_ratio"])


def _is_presentation(char):
    point = ord(char)
    return any(low <= point <= high for low, high in _PRESENTATION)


def check_shaping(rows, profile):
    """حروف عرض في النص: النص اتشكّل قبل الحرق، فبيتشكّل تاني غلط."""
    bad, total = [], 0
    for index, row in enumerate(rows):
        hits = [char for char in str(row[2] or "") if _is_presentation(char)]
        if hits:
            bad.append(index)
            total += len(hits)
    return _result("shaping", HARD, FAIL if bad else PASS, len(bad),
                   _cue_numbers(bad), total)


def check_bidi(rows, profile):
    """علامات اتجاه ومسافات صفرية: علامة غير مقفولة عطل، والباقي تحذير.

    RLM في آخر السطر مش عطل: الحرق نفسه هو اللي بيضيفها (subtitles.mark_rtl)
    عشان libass ما يقلبش ترتيب قوس في آخر سطر عربي.
    """
    hard_bad, soft_bad, hard_count, soft_count = [], [], 0, 0
    for index, row in enumerate(rows):
        hard = soft = 0
        for line in _raw_lines(row[2]):
            stripped = line.rstrip()
            for position, char in enumerate(line):
                if char in _BIDI_STRONG or char == _BOM:
                    hard += 1
                elif unicodedata.category(char) == "Cc":
                    hard += 1
                elif char in _ZERO_WIDTH:
                    if char == "\u200f" and position == len(line) - 1:
                        continue      # علامة الحرق نفسها
                    soft += 1
        if hard:
            hard_bad.append(index)
            hard_count += hard
        elif soft:
            soft_bad.append(index)
            soft_count += soft
    if hard_bad:
        return _result("bidi", HARD, FAIL, len(hard_bad), _cue_numbers(hard_bad),
                       hard_count)
    if soft_bad:
        return _result("bidi", ADVISORY, FAIL, len(soft_bad), _cue_numbers(soft_bad),
                       soft_count)
    return _result("bidi", HARD, PASS)


def check_glyphs(rows, profile, probe):
    """حروف مش موجودة في الخط: بتطلع مربعات على الشاشة.

    الرسم بنفس طريق الحرق (ffmpeg + libass + نفس force_style)، والبصمة بتتقارن
    بحرف غير معرّف في يونيكود (U+0378): لو الرسمتين واحد، الخط مش لاقي الحرف.
    """
    if probe is None:
        return _result("glyphs", HARD, UNVERIFIED, note="no_renderer")
    chars = sorted({char for row in rows for char in str(row[2] or "")
                    if not char.isspace()})
    if len(chars) > int(profile["probe_max_chars"]):
        return _result("glyphs", HARD, UNVERIFIED, note="too_many_chars")
    try:
        signatures = probe.signatures(chars)
    except Exception:
        return _result("glyphs", HARD, UNVERIFIED, note="render_failed")
    if not signatures:
        return _result("glyphs", HARD, UNVERIFIED, note="render_failed")
    sentinel = signatures.get(getattr(probe, "SENTINEL", "\u0378"))
    known = signatures.get(getattr(probe, "KNOWN", "A"))
    if sentinel is None or known is None or sentinel == known:
        # مسار الرسم نفسه مش سليم: مش هنقول «عدّى» على أساسه.
        return _result("glyphs", HARD, UNVERIFIED, note="renderer_unusable")
    missing = set(char for char in chars if signatures.get(char) == sentinel)
    if not missing:
        return _result("glyphs", HARD, PASS, 0, (), len(chars))
    bad = []
    for index, row in enumerate(rows):
        if any(char in missing for char in str(row[2] or "")):
            bad.append(index)
    return _result("glyphs", HARD, FAIL, len(bad), _cue_numbers(bad),
                   len(missing), len(chars))


# صيغ العيّنات اللي الملف المسلَّم بيتفتح بها على أي مشغل. أي حاجة تانية (10-بت،
# 4:2:2، 4:4:4) بتتفتح على VLC وبس، وبتطلع صوت من غير صورة على QuickTime
# ومعرض صور الموبايل والمتصفح.
PLAYABLE_PIX_FMTS = ("yuv420p", "yuvj420p")

# أول ميجا من الملف كفاية للحكم على مكان الفهرس: مع faststart الـmoov بييجي
# بعد ftyp على طول، ومن غير faststart الـmdat بيملا الأول والـmoov بيقع في الآخر.
_INDEX_WINDOW = 1024 * 1024


def index_at_front(path):
    """الـmoov قبل الـmdat؟ None لما الملف مش مقروء أو مش MP4."""
    try:
        with open(str(path), "rb") as handle:
            head = handle.read(_INDEX_WINDOW)
    except Exception:
        return None
    index = head.find(b"moov")
    media = head.find(b"mdat")
    if index < 0:
        return False if media >= 0 else None
    return media < 0 or index < media


def burned_verdict(info, last_end, profile):
    """حكم الملف المحروق من نتيجة ffprobe. دالة نقية عشان تتختبر لوحدها.

    المفتاح الغايب معناه «الفحص ما سألش»، مش «عدّى»: probe_burned بيحط pix_fmt
    وfaststart في كل نتيجة، فالغياب هنا معناه نتيجة مبنية بالإيد في اختبار.
    """
    if info is None:
        return _result("burned", HARD, UNVERIFIED, note="no_ffprobe")
    if info.get("error"):
        return _result("burned", HARD, FAIL, 1, (), None, note=info["error"])
    if not info.get("has_video"):
        return _result("burned", HARD, FAIL, 1, (), None, note="no_video_stream")
    if info.get("has_subtitle_stream"):
        # الترجمة لسه مسار منفصل: مش محروقة، وبتختفي على أي مشغل مش بيعرضها.
        return _result("burned", HARD, FAIL, 1, (), None, note="soft_subtitles")
    pix_fmt = info.get("pix_fmt")
    if pix_fmt and str(pix_fmt) not in PLAYABLE_PIX_FMTS:
        return _result("burned", HARD, FAIL, 1, (), str(pix_fmt),
                       ",".join(PLAYABLE_PIX_FMTS), note="unplayable_pix_fmt")
    if info.get("faststart") is False:
        # الـmoov في آخر الملف: المشغل لازم ينزّل الملف كله قبل أول كادر.
        return _result("burned", HARD, FAIL, 1, (), None, note="index_at_the_end")
    duration = info.get("duration") or 0.0
    if last_end and not duration:
        # مدة مش مقروءة: مقارنة الذيل ما اتعملتش، وده «متحقّقش» مش «عدّى».
        return _result("burned", HARD, UNVERIFIED, 1, (), 0.0,
                       round(float(last_end), 2), note="duration_unknown")
    if last_end and duration and last_end > float(duration) + float(profile["tail_tolerance"]):
        return _result("burned", HARD, FAIL, 1, (), round(float(duration), 2),
                       round(float(last_end), 2), note="tail_cut")
    return _result("burned", HARD, PASS, 0, (), round(float(duration or 0.0), 2))


def verdict(checks):
    """الحكم النهائي: فشل قاطع بيغلب، وبعده «متحقّقش» مش «عدّى»."""
    if any(check["severity"] == HARD and check["status"] == FAIL for check in checks):
        return VERDICT_FAIL
    if any(check["severity"] == HARD and check["status"] == UNVERIFIED for check in checks):
        return VERDICT_UNVERIFIED
    if not checks:
        # مفيش فحص واحد اتعمل: ده «متحقّقش»، مش «عدّى». الحكم بالسلامة هنا
        # هو اللي بيخلي ملف ما اتفحصش يطلع جاهز للتسليم.
        return VERDICT_UNVERIFIED
    return VERDICT_PASS


# ---------- أدوات الحرق (ffmpeg/ffprobe) ----------

def find_tool(name):
    """نفس ترتيب video_clean.tool_path: جوّه الحزمة الأول وبعدها PATH."""
    exe = name + (".exe" if os.name == "nt" else "")
    base = os.path.dirname(os.path.abspath(__file__))
    for folder in (os.path.join(base, "tools"), base):
        candidate = os.path.join(folder, exe)
        if os.path.exists(candidate):
            return candidate
    return shutil.which(name)


def probe_burned(path, ffprobe=""):
    """بيقرا مسارات الملف المحروق ومدته. None لو ffprobe مش موجود."""
    tool = ffprobe or find_tool("ffprobe")
    if not tool:
        return None
    if not path or not os.path.isfile(path) or os.path.getsize(path) == 0:
        return {"error": "missing_file"}
    try:
        result = subprocess.run(
            [tool, "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return {"error": "ffprobe_failed"}
    if result.returncode != 0:
        return {"error": "ffprobe_failed"}
    try:
        data = json.loads(result.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        return {"error": "ffprobe_failed"}
    streams = data.get("streams") or []
    kinds = [stream.get("codec_type") for stream in streams]
    pix_fmt = ""
    for stream in streams:
        if stream.get("codec_type") == "video":
            pix_fmt = str(stream.get("pix_fmt") or "")
            break
    duration = 0.0
    try:
        duration = float((data.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    if not duration:
        for stream in streams:
            try:
                duration = max(duration, float(stream.get("duration") or 0.0))
            except (TypeError, ValueError):
                continue
    return {"has_video": "video" in kinds,
            "has_subtitle_stream": "subtitle" in kinds,
            "duration": duration,
            "pix_fmt": pix_fmt,
            "faststart": index_at_front(path)}


class FfmpegProbe:
    """بيرسم الحروف بنفس طريق الحرق وبيرجّع بصمة بكسل لكل حرف.

    الحروف كلها بتترسم في نداء ffmpeg واحد: كل حرف في كارت لوحده، وكارت لكل
    فريم، والفريمات بتتقرا خام (gray) وتتقسم على عددها. النداء الواحد مش
    تحسين شكلي: ملف عربي عادي فيه 40-60 حرف مختلف، ونداء لكل حرف معناه
    دقايق على ملف كبير — والفحص اللي بيبطّأ الحرق بيتقفل، والفحص المقفول مش
    بوابة.

    البصمة بتتقارن بحرف غير معرّف في يونيكود (U+0378): أي خط بيرسمه مربع،
    فالحرف اللي بصمته زي بصمته هو حرف الخط مش لاقيه.
    """

    SENTINEL = "\u0378"      # غير معرّف في يونيكود: أي خط بيرسمه مربع
    KNOWN = "A"              # حرف مرجعي: لو بصمته زي بصمة المجهول، مسار الرسم نفسه بايظ
    SIZE = "320x80"
    FPS = 20                 # 0.05 ثانية للفريم: كارت لكل فريم
    BATCH = 300              # حروف في النداء الواحد (أقصى 400 في الملف كله)

    def __init__(self, ffmpeg="", style="", workdir=""):
        self.ffmpeg = ffmpeg or find_tool("ffmpeg")
        self.style = style or "FontName=Arial,FontSize=22"
        self.workdir = workdir or tempfile.mkdtemp(prefix="subflow-qa-")
        self._cache = {}

    def signatures(self, chars):
        """{حرف: بصمة} لكل الحروف المطلوبة، أو None لو الرسم فشل."""
        wanted = [self.SENTINEL, self.KNOWN]
        for char in chars:
            if char not in wanted:
                wanted.append(char)
        found = {}
        for start in range(0, len(wanted), self.BATCH):
            chunk = wanted[start:start + self.BATCH]
            got = self._render_batch(chunk)
            if got is None:
                return None
            found.update(got)
        return found

    def signature(self, text):
        """بصمة نص واحد (استخدام مباشر/تشخيص)، مش جزء من مسار الفحص."""
        if text in self._cache:
            return self._cache[text]
        got = self._render_batch([str(text or " ")])
        value = None if got is None else got.get(str(text or " "))
        self._cache[text] = value
        return value

    def notdef(self):
        got = self.signatures([])
        return None if got is None else got.get(self.SENTINEL)

    def _render_batch(self, chars):
        if not self.ffmpeg or not chars:
            return None
        frame = 1.0 / float(self.FPS)
        # الكارت k متمركز على لحظة الفريم k (k*0.05) وبيمتد 0.3 فريم لكل
        # ناحية: الفريم بيقع جوه كارته وبعيد عن اللي قبله واللي بعده.
        rows = []
        for index, char in enumerate(chars):
            middle = index * frame
            rows.append([max(0.0, middle - 0.3 * frame), middle + 0.3 * frame, char])
        srt = os.path.join(self.workdir, "probe.srt")
        subtitles.write_srt(srt, rows, newline="\n")
        span = len(chars) * frame + 0.2
        command = [
            self.ffmpeg, "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=%s:r=%d:d=%.3f" % (self.SIZE, self.FPS, span),
            "-vf", "subtitles=probe.srt:force_style='%s'" % self.style,
            "-frames:v", str(len(chars)), "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ]
        try:
            result = subprocess.run(command, cwd=self.workdir,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    timeout=180,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            return None
        if result.returncode != 0:
            return None
        width, height = [int(part) for part in self.SIZE.split("x")]
        size = width * height
        data = result.stdout
        if len(data) != size * len(chars):
            # عدد فريمات مش زي المتوقع: مش هنطابق حرف بحرف بالغلط.
            return None
        return dict((char, hashlib.sha256(data[index * size:(index + 1) * size]).hexdigest())
                    for index, char in enumerate(chars))


# ---------- الفحص كله ----------

def from_layout(profile, layout):
    """نفس ملف الفحص، بس التلاتة اللي التخطيط بيفرضها بتاخد رقمه منه.

    الفحص والتقرير بيقروا من الكائن اللي التصدير اتحرق بيه، فمستحيل التقرير
    يقول ٢ والتخطيط يسمح بـ٣ لنفس الملف. عرض السطر بيتساب لملف الفحص لو
    التخطيط بيقيس بالبكسل (max_chars=0)، لأن الفحص ساعتها بيقيس الحبر مش الحروف.
    """
    data = dict(profile)
    data["lines_max"] = int(layout.max_lines)
    data["cps_max"] = float(layout.cps)
    if not layout.measured_width:
        data["cpl_max"] = int(layout.max_chars)
    return data


def check_delivery(burned, subtitle="", profile=None, source="",
                   translation_expected=None, top=False, style="", burned_srt="",
                   probe=None, ffmpeg="", ffprobe="", rendered_rows=None, rendered_rails=None,
                   layout=None):
    """الفحص الكامل: بيرجع تقريرًا قابلًا للتسلسل JSON.

    burned: ملف الفيديو المحروق اللي بيتسلّم.
    subtitle: الترجمة اللي اتحرق منها.
    source: ترجمة اللغة الأصلية (لفحص السطور اللي ما اترجمتش).
    burned_srt: النسخة اللي اتحرقت فعلًا لو المستدعي لسه معاه (أدق من إعادة
    التوليد، وبيكشف لو الحرق اشتغل من غير علامات الاتجاه).
    layout: التخطيط اللي الملف اتحرق بيه (subtitles.CaptionLayout). لما يتبعت،
    عدد السطور وعرض السطر وسرعة القراءة بتيجي منه هو، والتقرير بيعرض نفس
    الأرقام اللي الفحص بيقيس بيها.
    """
    settings = profile_for(profile)
    if layout is not None:
        settings = from_layout(settings, layout)
    if rendered_rows is not None:
        burned_rows = rendered_rows  # Vertical ASS cues, after rewrapping and RTL marks.
    else:
        rows = _read_rows(burned_srt or subtitle)
        burned_rows = _read_rows(burned_srt) if burned_srt else burn_rows(rows, top=top)
    source_rows = _read_rows(source)
    expected = bool(source) if translation_expected is None else bool(translation_expected)

    if probe is None and find_tool("ffmpeg"):
        probe = FfmpegProbe(ffmpeg=ffmpeg, style=style)

    checks = [
        check_speed(burned_rows, settings),
        (check_caption_rails(burned_rows, rendered_rails) if rendered_rows is not None
         else check_chars_per_line(burned_rows, settings)),
        check_lines(burned_rows, settings),
        check_min_duration(burned_rows, settings),
        check_max_duration(burned_rows, settings),
        check_gap(burned_rows, settings),
        check_overlap(burned_rows, settings),
        check_empty(burned_rows, settings),
        check_untranslated(burned_rows, source_rows, settings, expected),
        check_shaping(burned_rows, settings),
        check_bidi(burned_rows, settings),
        check_glyphs(burned_rows, settings, probe),
    ]
    last_end = max([float(row[1]) for row in burned_rows] or [0.0])
    checks.append(burned_verdict(probe_burned(burned, ffprobe), last_end, settings))

    return {
        "verdict": verdict(checks),
        "checks": checks,
        "profile": settings,
        "cues": len(burned_rows),
        "burned": str(burned or ""),
        "subtitle": str(subtitle or ""),
        "summary": {
            "failed": sum(1 for check in checks
                          if check["severity"] == HARD and check["status"] == FAIL),
            "unverified": sum(1 for check in checks
                              if check["severity"] == HARD and check["status"] == UNVERIFIED),
            "advisory": sum(1 for check in checks
                            if check["severity"] == ADVISORY and check["status"] == FAIL),
            "passed": sum(1 for check in checks if check["status"] == PASS),
            "skipped": sum(1 for check in checks if check["status"] == SKIPPED),
        },
    }


def ready(report):
    """هل التقرير يسمح بعرض الملف كجاهز؟ (المستخدم مش محتاج يعرف التفاصيل)."""
    return (report or {}).get("verdict") == VERDICT_PASS
