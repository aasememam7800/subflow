# -*- coding: utf-8 -*-
"""طبقة اللغة: المصدر × الهدف × نوع المحتوى، واللهجة كاختيار فرعي.

المشكلة اللي الملف ده بيقفلها: اللغة كانت متفرقة على أكتر من مكان — قايمة
المصدر في video_clean، وقايمة الهدف في translate.ENGINE_SPECS/PACKAGES، وشكل
السطر في subtitles.LIMITS — فمفيش مكان واحد يجاوب على سؤال زي «عايز ترجمة
مصرية لشرح تقني: إيه شكل السطر، وإيه الحزم المطلوبة، والمحرك ده يقدر يعملها؟».

قرارين مقصودين هنا:

١) الاتجاه (RTL) خاصية النص نفسه، مش خاصية كود اللغة. العربي بيتعرف من حروفه
   (subtitles.family_from_text / is_arabic_char)، فسطر عربي جوّه ترجمة إنجليزية
   بيتعامل كعربي. عشان كده الدوال هنا بتاخد النص كمان، مش الكود بس.

٢) اللهجة اختيار فرعي، ومش كل محرك يقدر ينتجها. المحرك اللي مالوش سياق
   (argos) بيترجم للعربية الفصحى بس، فالطبقة دي بتقول ده صريح في الخطة بدل ما
   تسيب المستخدم يفتكر إنه طلب مصري واتنفّذ.
"""
from dataclasses import replace as _replace

import subtitles as _subtitles
import translate as _translate

NEUTRAL = "neutral"

CONTENT_TYPES = (
    ("subtitle", "Subtitle dialogue"),
    ("narration", "Narration or documentary"),
    ("lecture", "Lecture or technical talk"),
)
CONTENT_CODES = tuple(code for code, _label in CONTENT_TYPES)
DEFAULT_CONTENT = "subtitle"

# نوع المحتوى بيغيّر شكل السطر: الحوار بيتقري بسرعة، والشرح بياخد سطر أطول
# وبسرعة قراءة أقل شوية. الأرقام هنا زيادة على أساس العائلة، مش بديلة عنه.
CONTENT_SHAPE = {
    "subtitle": {"cps_factor": 1.0, "chars_delta": 0},
    "narration": {"cps_factor": 0.90, "chars_delta": 8},
    "lecture": {"cps_factor": 0.95, "chars_delta": 6},
}

# اللهجات: أول واحدة في كل لغة هي الافتراضي. الكود الفرعي مش كود لغة للترجمة،
# فبيترجع للغة الأساسية وقت حساب الحزم (base_language).
DIALECTS = {
    "ar": (("msa", "Modern Standard Arabic"),
           ("arz", "Egyptian Arabic"),
           ("afb", "Gulf Arabic"),
           ("apc", "Levantine Arabic"),
           ("ary", "Moroccan Arabic")),
    "en": ((NEUTRAL, "Neutral English"),
           ("gb", "British English"),
           ("us", "American English")),
}

# أكواد لهجات بتشبه أكواد لغات: بنعرفها عشان ترجع للغة الصح
DIALECT_BASE = {"msa": "ar", "arz": "ar", "afb": "ar", "apc": "ar", "ary": "ar",
                "gb": "en", "us": "en"}

KNOWN_LANGUAGES = tuple(sorted(_subtitles.FAMILY_OF_LANG))


def base_language(code):
    """كود اللغة الأساسي: arz→ar، pt-BR→pt، والمجهول زي ما هو."""
    value = str(code or "").strip().lower().replace("_", "-")
    if not value:
        return ""
    if value in DIALECT_BASE:
        return DIALECT_BASE[value]
    return value.split("-")[0]


def content_types():
    return list(CONTENT_TYPES)


def dialects_for(lang):
    """اختيارات اللهجة للغة دي. اللغة اللي مالهاش لهجات بترجع اختيار محايد واحد."""
    code = base_language(lang)
    return list(DIALECTS.get(code, ((NEUTRAL, "Neutral"),)))


def default_dialect(lang):
    return dialects_for(lang)[0][0]


def resolve_dialect(lang, dialect):
    """(الكود, الاسم) — والمجهول بيرجع للافتراضي بدل ما يفشل."""
    wanted = str(dialect or "").strip().lower()
    choices = dialects_for(lang)
    for code, label in choices:
        if code == wanted:
            return code, label
    return choices[0]


def is_rtl(family):
    """اتجاه العائلة النصية: العربي بيتكتب من اليمين، وغيره من الشمال."""
    return str(family or "") == "arabic"


def text_direction(text):
    """اتجاه نص معيّن من حروفه هو، مش من كود اللغة اللي طلبه."""
    return "rtl" if is_rtl(_subtitles.family_from_text(text)) else "ltr"


def shaped(layout, content=DEFAULT_CONTENT):
    """نفس التخطيط، متظبط على نوع المحتوى: الشرح سطر أطول وسرعة أهدى."""
    shape = CONTENT_SHAPE.get(str(content or ""), CONTENT_SHAPE[DEFAULT_CONTENT])
    return _replace(layout,
                    max_chars=int(layout.max_chars) + int(shape["chars_delta"]),
                    cps=round(float(layout.cps) * float(shape["cps_factor"]), 2))


def caption_layout(lang="ar", content=DEFAULT_CONTENT):
    """حدود الكارت للغة ولنوع المحتوى، ككائن CaptionLayout واحد.

    ده اللي الفحص والتقرير بيتحاسبوا بيه؛ مفيش رقم بيتحسب هنا من دمه.
    """
    code = base_language(lang) or str(lang or "")
    family = code if code in _subtitles.LIMITS else _subtitles.family_for(code)
    return shaped(_subtitles.layout_for(family), content)


def limits(family, content=DEFAULT_CONTENT):
    """حدود السطر للعائلة، متظبطة على نوع المحتوى."""
    info = _subtitles.limits_for(family)
    info.update(shaped(_subtitles.layout_for(family), content).limits())
    info["content"] = str(content or DEFAULT_CONTENT)
    return info


def delivery_profile(lang="ar", content=DEFAULT_CONTENT, overrides=None):
    """ملف فحص التسليم: حدود القراءة اللي الملف المحروق بيتقاس عليها.

    الحدود الأساسية (سرعة القراءة، حرف/ثانية، السطور، أقصر كارت) بتيجي من
    نفس مصدر تنسيق السطور هنا — subtitles.LIMITS عبر limits() — عشان الفحص
    والتنسيق ما يتناقضوش: لو الفحص أقسى من التنسيق، الملف اللي التطبيق نفسه
    كتبه هيفشل الفحص. الحدود اللي مالهاش مقابل في التنسيق (أقصى مدة، أقصر
    فاصل، سماحية التداخل) بتيجي من delivery_qa.DEFAULT_PROFILE ومصدرها
    مكتوب هناك في PROVENANCE.

    نوع المحتوى بيعدّل الأرقام بنفس شكل limits(): الشرح بياخد سطر أطول وسرعة
    قراءة أهدى.
    """
    import delivery_qa as _delivery

    code = base_language(lang) or str(lang or "")
    family = code if code in _subtitles.LIMITS else _subtitles.family_for(code)
    layout = shaped(_subtitles.layout_for(family), content)
    profile = _delivery.profile_for(overrides)
    profile.update({"lang": code, "family": family,
                    "content": str(content or DEFAULT_CONTENT),
                    "cps_max": layout.cps, "cpl_max": int(layout.max_chars),
                    "lines_max": int(layout.max_lines),
                    "min_duration": _subtitles.MIN_SECONDS.get(family, 0.8)})
    return profile


def dialect_capable_engines():
    """المحركات اللي بتاخد تعليمات لهجة (سياق). الباقي بيطلع فصحى."""
    return tuple(name for name in _translate.READY_ENGINES
                 if _translate.CAPABILITIES.get(name, {}).get("context"))


def plan(source, target, content=DEFAULT_CONTENT, dialect="", engine=""):
    """خطة الترجمة كاملة في dict واحد، وكل حقل فيه جاهز للعرض أو للتنفيذ."""
    src = base_language(source)
    dst = base_language(target)
    content_code = str(content or "").strip().lower()
    if content_code not in CONTENT_CODES:
        content_code = DEFAULT_CONTENT
    dialect_code, dialect_label = resolve_dialect(dst, dialect)
    engine_name = str(engine or _translate.DEFAULT_ENGINE)
    family = _subtitles.family_for(dst) if dst else "latin"
    # أرجوس هو المحرك الوحيد اللي بيشتغل بحزم لغات؛ الباقي بيسأل الخدمة نفسها
    uses_packages = engine_name == "argos"
    pairs = (_translate.route(src, dst)
             if (uses_packages and src and dst and src != "auto" and src != dst) else [])
    note = ""
    if uses_packages and src and dst and src != "auto" and src != dst and not pairs:
        note = ("%s has no offline model for %s to %s; choose another engine."
                % (_translate.engine_label(engine_name), src, dst))
    supported = True
    if dialect_code != default_dialect(dst):
        supported = engine_name in dialect_capable_engines()
        if not supported:
            note = ("%s cannot target %s; the text will come out in %s."
                    % (_translate.engine_label(engine_name), dialect_label,
                       dialects_for(dst)[0][1]))
    return {
        "source": src,
        "target": dst,
        "content": content_code,
        "content_label": dict(CONTENT_TYPES).get(content_code, ""),
        "dialect": dialect_code,
        "dialect_label": dialect_label,
        "family": family,
        "rtl": is_rtl(family),
        "limits": limits(family, content_code),
        "pairs": list(pairs),
        "pivot": bool(len(pairs) == 2),
        "needs_source": (not src) or src == "auto",
        "engine": engine_name,
        "dialect_supported": supported,
        "note": note,
    }


def reflow(rows, plan, fix_timings=True):
    """بيعيد ترتيب السطور بحدود نوع المحتوى اللي في الخطة.

    نفس subtitles.reflow، بس الحد الأقصى للسطر جاي من الخطة (عائلة + نوع
    محتوى)، عشان نوع المحتوى يبقى له أثر حقيقي مش مجرد اختيار في الواجهة.
    """
    plan = dict(plan or {})
    family = plan.get("family") or "latin"
    max_chars = (plan.get("limits") or {}).get("max_chars")
    source = _subtitles.fix_timings(rows) if fix_timings else rows
    return _subtitles.reflow(source, family, max_chars=max_chars)


def tidy_plan(rows, family=None, max_chars=None):
    """«رتّب السطور» قبل التطبيق: النتيجة، وإيه اللي هيتغيّر بالظبط.

    الترتيب مش ترتيب بس: fix_timings بيرتّب ويقصّر المتداخل، وreflow بيقسّم
    الطويل، وbalance بيلم القصير المتقطع (سطرين يبقوا سطر بتوقيت واحد).
    التغيير ده مش مسموح يحصل في السر، فالدالة دي بتحسب النتيجة وبترجّع معاها
    ملخص: كام سطر قبل/بعد، وكام سطر اتلم أو اتقسم، وكام توقيت هيتغيّر، وهل
    الترتيب نفسه هيتغيّر. الواجهة بتعلن الملخص وتستأذن قبل التطبيق.
    """
    from collections import Counter

    source = [[float(row[0]), float(row[1]), str(row[2])] for row in rows]
    family = family or _subtitles.family_from_text(
        " ".join(str(row[2]) for row in source[:40]))
    ordered = _subtitles.fix_timings(source)
    result = _subtitles.reflow(ordered, family, max_chars=max_chars)

    def times(items):
        return Counter((round(float(row[0]), 3), round(float(row[1]), 3))
                       for row in items)

    # التوقيتات اللي مش موجودة في الأصل: اتغيّرت (اتقصّرت، اتوسّعت، أو اتلمت)
    retimed = sum((times(result) - times(source)).values())
    reordered = [str(row[2]) for row in ordered] != [str(row[2]) for row in source]
    merged = max(0, len(source) - len(result))
    split = max(0, len(result) - len(source))
    return {
        "rows": result,
        "before": len(source),
        "after": len(result),
        "merged": merged,
        "split": split,
        "retimed": retimed,
        "sorted": reordered,
        "changed": bool(merged or split or retimed or reordered),
    }


def dialect_instruction(plan):
    """تعليمة جاهزة للمحركات اللي بتاخد سياق، أو "" لو اللهجة هي الافتراضية.

    التعليمة دي بتتضاف للـprompt في المحركات المحلية (hymt/index). المحركات
    اللي مش بتاخد سياق مش بتشوفها أصلاً، وده اللي الخطة بتقوله في note.
    """
    plan = dict(plan or {})
    target = plan.get("target") or ""
    dialect = str(plan.get("dialect") or NEUTRAL)
    if dialect == default_dialect(target):
        return ""
    label = plan.get("dialect_label") or dialect
    text = "Write the translation in %s." % label
    if base_language(target) == "ar" and dialect != "msa":
        text += " Do not use Modern Standard Arabic."
    return text


PRESET_PAIR_KEYS = ("translate_from", "translate_to")


def preset_pair(settings):
    """الاتجاه المحفوظ الوحيد: القالب. بيرجّع (المصدر، الهدف).

    القالب هو اللي التشغيل بيقراه فعلاً: start_batch بيحوّله لـ
    settings["language"] وsettings["auto_translate_to"]، واسم الملف الناتج
    بيتحسب منه. عشان كده هو المرجع، وأي نسخة تانية من الاتجاه بتتفرّق عنه.
    """
    data = settings or {}
    saved = data.get("client_preset")
    if isinstance(saved, dict) and saved:
        return (str(saved.get("src") or "ar"), str(saved.get("dst") or "en"))
    return (str(data.get("preset_src") or "ar"), str(data.get("preset_dst") or "en"))


def translate_pair(settings, codes, source_fallback=None):
    """زوج صفحة الترجمة: من القالب، وملموس (مفيش auto في قايمة الترجمة).

    الصفحة بترجم ملف مكتوب بالفعل، فمصدره لازم يكون لغة معروفة. القالب ممكن
    يقول auto (الدفعة بتفرّغ اللي تسمعه)، وفي الحالة دي بناخد أول لغة في قايمة
    الصفحة غير الهدف. الاختيار بيبان في القايمة ومفيش حاجة بتتحفظ: كل مرة
    بيتحسب من القالب تاني، فمفيش زوج تاني يخالفه.
    """
    codes = [str(code) for code in (codes or [])]
    src, dst = preset_pair(settings)
    if codes:
        if dst not in codes:
            dst = "ar" if "ar" in codes else codes[0]
        if src not in codes or src == dst:
            src = source_fallback if source_fallback in codes else next(
                (code for code in codes if code != dst), src)
    return src, dst


def forget_stale_pair(settings):
    """يشيل نسخة الاتجاه القديمة من الإعدادات، وبيرجّع اللي اتشال.

    translate_from/translate_to كانوا نسخة تانية من زوج اللغات: صفحة الترجمة
    بتكتبهم، ومفيش حاجة بتربطهم بالقالب، فالاتنين يقدروا يخالفوا بعض في نفس
    ملف الإعدادات (القالب auto→ar والاتنين ar→en). الاتجاه بقى مكان واحد،
    والمفاتيح دي بتتشال عشان الملف اللي على الأجهزة ما يفضلش فيه اتجاه مخالف.
    """
    removed = []
    if not isinstance(settings, dict):
        return removed
    for key in PRESET_PAIR_KEYS:
        if key in settings:
            removed.append(key)
            del settings[key]
    return removed


def normalize_settings(settings):
    """مفاتيح الطبقة الجديدة: موجودة، وصحيحة، والإعدادات القديمة تفضل شغالة."""
    data = dict(settings or {})
    target = base_language(data.get("auto_translate_to") or "")
    content = str(data.get("content_type") or "").strip().lower()
    data["content_type"] = content if content in CONTENT_CODES else DEFAULT_CONTENT
    if target in KNOWN_LANGUAGES:
        data["dialect"] = resolve_dialect(target, data.get("dialect"))[0]
    else:
        # لسه مفيش لغة هدف مختارة: بنسيب الاختيار المحايد بدل لهجة مش معروفة
        data["dialect"] = NEUTRAL
    return data

