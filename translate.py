# -*- coding: utf-8 -*-
"""
ترجمة الترجمة محليًا بموديلات Argos الرسمية، من غير إنترنت بعد التنزيل.

بنستخدم ctranslate2 + sentencepiece مباشرة (نفس اللي المكتبة بتستخدمه)،
عشان منسحبش stanza وtorch (تقريبًا 2 جيجا) وميحصلش تعارض مع faster-whisper.

مفيش زوج مباشر بين العربي والكوري/الياباني، فالطريق بيمشي على الإنجليزي:
عربي → إنجليزي → كوري.
"""

import brand
import hashlib
import json
import diag  # noqa: E402
import os

try:
    import translation_qa
except Exception:      # بوابة QA اختيارية: غيابها ما يوقفش الترجمة
    translation_qa = None

try:
    import engine_resilience
except Exception:      # مرونة المحركات اختيارية: غيابها يرجع للسلوك القديم
    engine_resilience = None

try:
    import glossary_tm
except Exception:
    glossary_tm = None

try:
    import hymt3
except Exception:      # Hy-MT3 اختياري: غيابه يخلي Argos هو الأوفلاين
    hymt3 = None

try:
    from i18n import t
except Exception:      # بيشتغل من غير واجهة (اختبارات أو سكربتات)
    def t(text):
        return text
LAST_QA = {}


def last_qa():
    """آخر فحص نسخ/حذف: {} لو اشتغل، أو {"failed": السبب} لو ما اشتغلش."""
    return dict(LAST_QA)

import urllib.request
import zipfile

INDEX_URL = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"
BASE_URL = "https://argos-net.com/v1/"

# الحزم المتاحة اللي بنستخدمها (اسم الحزمة -> إصدارها)
PACKAGES = {
    "ar_en": "1_0",
    "en_ar": "1_0",
    "en_ko": "1_1",
    "ko_en": "1_1",
    "en_ja": "1_1",
    "ja_en": "1_1",
}

# أحجام تقريبية بالميجا، للعرض قبل التنزيل
SIZES_MB = {"ar_en": 78, "en_ar": 84, "en_ko": 115, "ko_en": 115,
            "en_ja": 115, "ja_en": 115}

# هوية كل حزمة: الحجم بالبايت والبصمة اللي اتحسبت من الملف اللي على argos-net
# في ٢٤ ديسمبر ٢٠٢٦. البصمة اتأكدت بتنزيلين متتاليين بنفس النتيجة، والستة
# بيفكوا وبيعدّوا zipfile.testzip وفيهم model/model.bin وsentencepiece.model.
# التنزيل بيتأكد من الاتنين قبل الفك، وحزمة مش في الجدول ما بتتركبش خالص:
# الطول لوحده مش هوية، وأي بلوب صالح كزيب كان بيتفك ويتحسب «متركب».
ARGOS_PINS = {
    "ar_en": {
        "bytes": 81869670,
        "sha256": "bc98cd4e27ca1cebfae9b7086b2ebc635e4dbed45e7cb5f0891cb7d22feacfad",
    },
    "en_ar": {
        "bytes": 88502631,
        "sha256": "e2a6e84337f7ebbb55f9dc61dcba3a861c0d786ae5a46fa198fd8d6473f5c775",
    },
    "en_ko": {
        "bytes": 120789009,
        "sha256": "e03d8e65e6d44525ec5808c3409fcf8728c76c2c76925372b6d3dc3278de17fc",
    },
    "ko_en": {
        "bytes": 118852077,
        "sha256": "6da8f3db6ca40f42b1875570a1c06856f6e17c7ef62845d85de217ba548c1471",
    },
    "en_ja": {
        "bytes": 120470284,
        "sha256": "16300cc4eaa85320520cabcf433b63d01be40ef6966251de72043a083408f716",
    },
    "ja_en": {
        "bytes": 117155716,
        "sha256": "623e3477959a815eb0a5ef53e09079ae8f1f9d3bbcd230473baf28c03fb83335",
    },
}

# اسم اللغة الكامل لكل لغة بيقدمها التطبيق (FAMILY_OF_LANG في subtitles.py).
# المحركات اللي بتتخاطب باسم لغة (Hy-MT3) لازم تاخد الاسم ده مش الكود: كارت
# الموديل بيقول صريح «both source_lang and target_lang should use the full
# language names». الجدول ده هو المصدر الوحيد، وtest_hymt3_language بيتأكد
# إنه مغطي كل لغة معروضة.
LANG_NAMES = {
    "ar": "Arabic",
    "en": "English",
    "fr": "French",
    "de": "German",
    "tr": "Turkish",
    "ko": "Korean",
    "ja": "Japanese",
}


class UnknownLanguage(ValueError):
    """كود لغة مالوش اسم كامل في الجدول.

    مفيش رجوع صامت للكود: المحرك اللي بياخد الاسم كان بيرد بلغة غلط لما
    وصله الكود الخام، فالفشل هنا لازم يبان وقت الترجمة مش يعدي بهدوء.
    """

    def __init__(self, code):
        ValueError.__init__(self, "no full language name for %r" % (code,))
        self.code = code


def language_name(code):
    """اسم اللغة الكامل للمحركات اللي بتتخاطب بالاسم.

    الكود المش معروف بيرمي UnknownLanguage. النداء اللي عايز يعدّي بكود
    خام لازم يقول كده بنفسه، مش يستخبى في افتراضي هنا.
    """
    value = str(code or "").strip().lower()
    if value not in LANG_NAMES:
        raise UnknownLanguage(code)
    return LANG_NAMES[value]

_TRANSLATORS = {}


def route(src, dst):
    """أسماء الحزم المطلوبة للترجمة من لغة للغة."""
    src = str(src or "").lower()
    dst = str(dst or "").lower()
    if not src or not dst or src == dst:
        return []
    direct = "%s_%s" % (src, dst)
    if direct in PACKAGES:
        return [direct]
    if src != "en" and dst != "en":
        first = "%s_en" % src
        second = "en_%s" % dst
        if first in PACKAGES and second in PACKAGES:
            return [first, second]
    return []


def pivot_needed(src, dst):
    return len(route(src, dst)) == 2


def total_size_mb(pairs):
    return sum(SIZES_MB.get(pair, 0) for pair in pairs)


def model_path(models_dir, pair):
    return os.path.join(models_dir, "translate-" + pair)


def is_installed(models_dir, pair):
    base = model_path(models_dir, pair)
    return (os.path.exists(os.path.join(base, "model", "model.bin"))
            and os.path.exists(os.path.join(base, "sentencepiece.model")))


def has_route(src, dst):
    """هل فيه حزمة أصلًا للزوج ده؟ قايمة فاضية من missing مش معناها جاهز."""
    return bool(route(src, dst))


def missing(models_dir, src, dst):
    return [pair for pair in route(src, dst) if not is_installed(models_dir, pair)]


def _sidecar(part):
    return part + ".json"


def _read_sidecar(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except Exception:
        # ماركر مقروءش أو نصه ناقص: يتعامل كأنه مش موجود. علامة تالفة ما
        # توقفش تنزيل، الغرض إن الأعطال تتعالج مش إنها تبقى سبب عطل جديد.
        return {}
    return value if isinstance(value, dict) else {}


def _write_sidecar(path, value):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(value, handle)
    except OSError:
        pass


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _digest(path):
    """SHA-256 للملف اللي على القرص، بقطع ميجا عشان الذاكرة تفضل ثابتة."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _extract_package(part, target_path):
    """فك الحزمة بعد ما اتأكدنا إنها هي، ومسح الجزء وعلامته."""
    with zipfile.ZipFile(part) as archive:
        archive.extractall(target_path)
    _remove(part)
    _remove(_sidecar(part))
    return target_path


def _strong_etag(meta):
    """الـetag اللي ينفع يبني عليه استكمال، أو "" لو مفيش.

    If-Range بيشترط validator قوي: الـetag الضعيف (W/"...") مش بيصلح، والغياب
    معناه إن مفيش حاجة تربط البايتات اللي على القرص بالنسخة اللي على السيرفر،
    وساعتها الاستكمال بيلزق نصين من نسختين.
    """
    value = str(meta.get("etag") or "").strip()
    if value.startswith('"') and value.endswith('"') and len(value) > 2:
        return value
    return ""


def _content_range_start(header):
    """"bytes 100-999/1000" -> 100. أي حاجة مش بالشكل ده -> None."""
    text = str(header or "").strip()
    if not text.lower().startswith("bytes "):
        return None
    span = text[6:].split("/")[0].strip()
    if "-" not in span:
        return None
    first = span.split("-")[0].strip()
    return int(first) if first.isdigit() else None


def download_state(pair, target_path):
    """اللي اتنزّل لحد دلوقتي: {"bytes": n, "total": n or 0, "resumable": bool}."""
    version = PACKAGES.get(pair)
    url = BASE_URL + "translate-%s-%s.argosmodel" % (pair, version) if version else ""
    part = os.path.abspath(target_path) + ".part"
    meta = _read_sidecar(_sidecar(part))
    size = os.path.getsize(part) if os.path.exists(part) else 0
    # الحجم الكلي من الجدول لو الحزمة فيه: الرقم ده هو اللي التنزيل بيتوقف
    # عنده، فالنافذة تعرض نفس الرقم اللي بيتحقق منه بدل رقم من السيرفر.
    pin = ARGOS_PINS.get(pair) or {}
    total = int(pin.get("bytes") or meta.get("total") or 0)
    # الاستكمال محتاج URL مطابق و validator قوي: من غير etag مفيش حاجة تثبت
    # إن البايتات اللي على القرص من نفس النسخة اللي على السيرفر.
    ok = bool(size) and meta.get("url") == url and bool(_strong_etag(meta))
    return {"bytes": size if ok else 0, "total": total if ok else 0, "resumable": ok}


def install_state(models_dir, pair):
    """اللي نزل من الحزمة اللي لسه ما اتركبتش، لنافذة التنزيل."""
    return download_state(pair, model_path(models_dir, pair) + ".tmp")


def download(pair, target_path, progress=None, cancel=None):
    """بينزّل حزمة Argos ويفكها. بيرجع المسار.

    التنزيل بيتكتب على القرص جزء جزء، والجزء الناقص بيفضل في مكانه مع
    علامة فيها الـurl والحجم الكلي والـetag. الوقفة أو القفل مش بيرموا
    الشغل: المرة الجاية بيكمّل من نفس البايت بـRange، ولو السيرفر رفض
    الاستكمال (مش 206) بيرجع من الأول بدل ما يلزق نصين.

    هوية المحتوى: الاستكمال بيتبعت مع If-Range بالـetag اللي اتكتب في العلامة،
    فالسيرفر بيرد 206 بس لو النسخة اللي على عنوانه هي نفس النسخة اللي البايتات
    دي منها؛ لو الحزمة اتغيّرت على نفس العنوان بيرد 200 بالملف كله، والكود
    بيرجع من الأول. وعلامة من غير etag قوي (أو من غيره خالص) ما بتستكملش:
    مفيش حاجة تربط البايتات بالنسخة، فالبداية من الأول أأمن من لزق نصين.
    ونطاق الرد بيتشاف كمان: 206 بيبدأ من بايت غير اللي طلبناه بيترمي ويبدأ
    من الأول.

    اللي مفيش ليه دليل: مفيش hash منشور للحزمة، فالتأكد النهائي هو طول الجسم
    اللي اعلنه السيرفر + الـCRC بتاع الزيب نفسه وقت الفك.

    الحجم والبصمة من ARGOS_PINS، وهما الحكم: الجسم ما بيتكتبش أكتر من الحجم
    المثبت (حتى لو السيرفر أعلن رقم أكبر أو كتب رقم أصغر وكمّل)، والحزمة ما
    بتتفكش قبل ما SHA-256 يطابق، والحزمة اللي مش في الجدول ما بتتركبش خالص.
    """
    version = PACKAGES.get(pair)
    if not version:
        raise RuntimeError(t("No package for this pair: ") + pair)
    # الرسايل التلاتة اللي تحت مش بتترجم: video_clean.download_reason
    # بيتعرف على الفشل بنصها الإنجليزي، ولو اتترجمت بيرجع «سبب مش معروف».
    pin = ARGOS_PINS.get(pair)
    if not pin:
        raise RuntimeError("No pinned size and fingerprint for: " + pair)
    cap = int(pin["bytes"])
    expected = str(pin["sha256"]).strip().lower()
    url = BASE_URL + "translate-%s-%s.argosmodel" % (pair, version)
    part = os.path.abspath(target_path) + ".part"
    sidecar = _sidecar(part)
    # حزمة كاملة على القرص: البصمة بتحكم، ومفيش طلب شبكة أصلًا.
    # قبل كده كان طلب الناقص بـRange بياخد 416، والكاملة الغلط كان ليها نفس
    # المصير: كل محاولة بتقرا نفس البايتات وتفشل للأبد.
    if os.path.exists(part) and os.path.getsize(part) == cap:
        if _digest(part) == expected:
            return _extract_package(part, target_path)
        _remove(part)
        _remove(sidecar)
    meta = _read_sidecar(sidecar)
    offset = 0
    validator = ""
    if meta.get("url") == url and os.path.exists(part):
        validator = _strong_etag(meta)
        if validator:
            offset = os.path.getsize(part)
            if offset > cap:
                # أكبر من الحزمة المثبتة: دي مش نسخة منها
                offset = 0
    if not offset:
        _remove(part)
        _remove(sidecar)
        validator = ""

    def open_at(start, tag=""):
        headers = {"User-Agent": brand.PRODUCT_NAME}
        if start:
            headers["Range"] = "bytes=%d-" % start
            if tag:
                # النسخة اللي البايتات دي منها. السيرفر بيرد 206 لو هي لسه هي،
                # و200 بالملف كله لو اتغيّرت - وساعتها بنبدأ من الأول.
                headers["If-Range"] = tag
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)

    def restart():
        """من الأول على نظافة: الجسم اللي جاي مش مكمّل للي على القرص."""
        _remove(part)
        return open_at(0)

    response = open_at(offset, validator)
    if offset and getattr(response, "status", None) != 206:
        # السيرفر رفض الاستكمال: نبدأ من الأول، مش نضيف على نص موجود
        response.close()
        response = restart()
        offset = 0
    elif offset:
        start = _content_range_start(response.headers.get("Content-Range"))
        if start is not None and start != offset:
            # 206 بيبدأ من بايت غير اللي طلبناه: نضيفه على القديم يعني نلزق
            # نصين في مكان غلط. الجسم ده بيترمي والتنزيل بيبدأ من الأول.
            response.close()
            response = restart()
            offset = 0
    with response:
        length = int(response.headers.get("Content-Length") or 0)
        if length and offset + length > cap:
            # الجسم المعلن أكبر من الحزمة المثبتة: مش بنكتبه ونستنى القرص يتملى
            raise RuntimeError("The download is larger than the pinned package: " + pair)
        total = cap
        _write_sidecar(sidecar, {"url": url, "total": total,
                                 "etag": response.headers.get("ETag") or ""})
        read = offset
        with open(part, "ab") as handle:
            while True:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError(t("Download cancelled"))
                chunk = response.read(65536)
                if not chunk:
                    break
                if read + len(chunk) > cap:
                    # السيرفر كتب رقم أصغر وكمّل: بنوقف عند الحجم المثبت
                    raise RuntimeError(
                        "The download is larger than the pinned package: " + pair)
                handle.write(chunk)
                read += len(chunk)
                if progress:
                    progress(read, total)
    if read != cap:
        raise RuntimeError(t("The download stopped before it finished: ") + pair)
    if _digest(part) != expected:
        # البايتات دي مش الحزمة اللي في الجدول: مفيش فايدة نسيبها للاستكمال،
        # فبتتشال عشان المحاولة الجاية تبدأ من الأول بدل ما تفشل على نفس البايتات.
        _remove(part)
        _remove(sidecar)
        raise RuntimeError("The package does not match the pinned fingerprint: " + pair)
    return _extract_package(part, target_path)


def install(models_dir, pair, progress=None, cancel=None):
    """بينزّل الحزمة ويفكها في مجلد الموديلات."""
    os.makedirs(models_dir, exist_ok=True)
    target = model_path(models_dir, pair)
    if is_installed(models_dir, pair):
        return target
    temp = target + ".tmp"
    if os.path.isdir(temp):
        import shutil
        shutil.rmtree(temp, ignore_errors=True)
    os.makedirs(temp, exist_ok=True)
    download(pair, temp, progress=progress, cancel=cancel)
    if os.path.isdir(target):
        import shutil
        shutil.rmtree(target, ignore_errors=True)
    os.replace(temp, target)
    _flatten(target)
    if not is_installed(models_dir, pair):
        raise RuntimeError(t("The package downloaded but the files are incomplete: ") + pair)
    return target


def _flatten(target):
    """الحزمة جواها فولدر بنفس الاسم، بنطلّع محتواه لفوق."""
    if os.path.exists(os.path.join(target, "model")):
        return target
    try:
        entries = [name for name in os.listdir(target)
                   if os.path.isdir(os.path.join(target, name))]
    except Exception:
        return target
    for name in entries:
        inner = os.path.join(target, name)
        if os.path.exists(os.path.join(inner, "model")):
            import shutil
            for item in os.listdir(inner):
                shutil.move(os.path.join(inner, item), os.path.join(target, item))
            shutil.rmtree(inner, ignore_errors=True)
            return target
    return target


def _load(models_dir, pair):
    if pair in _TRANSLATORS:
        return _TRANSLATORS[pair]
    import ctranslate2
    import sentencepiece
    base = model_path(models_dir, pair)
    if not is_installed(models_dir, pair):
        raise RuntimeError(t("The model is not installed: ") + pair)
    translator = ctranslate2.Translator(os.path.join(base, "model"),
                                        device="cpu", compute_type="int8")
    tokenizer = sentencepiece.SentencePieceProcessor(
        model_file=os.path.join(base, "sentencepiece.model"))
    _TRANSLATORS[pair] = (translator, tokenizer)
    return _TRANSLATORS[pair]


def clear_cache():
    _TRANSLATORS.clear()


def _translate_batch(models_dir, pair, texts, beam_size=4):
    translator, tokenizer = _load(models_dir, pair)
    tokens = [tokenizer.encode(text, out_type=str) for text in texts]
    results = translator.translate_batch(tokens, beam_size=beam_size,
                                         max_batch_size=max(8, len(tokens)))
    return [tokenizer.decode(result.hypotheses[0]) for result in results]


def translate_texts(models_dir, src, dst, texts, progress=None, cancel=None):
    """بيترجم قايمة نصوص، وبيمشي على الإنجليزي في النص لو مفيش زوج مباشر."""
    pairs = route(src, dst)
    if not pairs:
        raise RuntimeError(t("No translation package for this direction"))
    for pair in pairs:
        if not is_installed(models_dir, pair):
            raise RuntimeError(t("The model is not installed: ") + pair)
    output = list(texts)
    # الكارت الفاضي بيفضل فاضي: مالوش نص يترجم، ومحرك ممكن يرجّعله كلام
    # من عنده - وساعتها السطر اللي الملف قال إن الشاشة تفضى عنده كان هيرسم
    # نص. بنرجّعه زي ما جه، هو نفسه، مش ترجمة.
    blank = {index for index, text in enumerate(output)
             if not str(text or "").strip()}
    for position, pair in enumerate(pairs):
        step = []
        total = len(output)
        for index in range(0, total, 16):
            if cancel is not None and cancel.is_set():
                raise RuntimeError(t("Translation cancelled"))
            chunk = output[index:index + 16]
            step.extend(_translate_batch(models_dir, pair, chunk))
            if progress:
                done = min(total, index + 16)
                progress(position, len(pairs), done, total)
        output = step
    for index in blank:
        if index < len(output):
            output[index] = texts[index]
    return output


def _keep_format(original, translated):
    """لو الأصل فيه تاج في الأول أو <i>، واتشال في الترجمة، نرجّعه."""
    original = str(original)
    translated = str(translated)
    prefix = ""
    if original.startswith("{"):
        end = original.find("}")
        if end > 0:
            prefix = original[:end + 1]
    if prefix and not translated.startswith(prefix):
        translated = prefix + " " + translated.strip()
    for tag in ("<i>", "<b>", "<u>"):
        closing = tag[0] + "/" + tag[1:]
        if tag in original and tag not in translated:
            translated = tag + translated.strip() + closing
    return translated


def translate_rows(models_dir, src, dst, rows, engine="auto",
                   progress=None, cancel=None, log=None, glossary=None,
                   qa_out=None, sources=None, report=None):
    """بيترجم صفوف الترجمة (start, end, text) وبيرجع صفوف جديدة.

    نفس عدد السطور ونفس الترتيب. أي سطر رجع فاضي بيرجع بنصه الأصلي.

    sources اختياري: لغة كل سطر لما الملف فيه أكتر من لغة. ساعتها كل سطر
    بيتترجم من لغته، والسطر اللي لغته هي لغة الهدف ما بيتترجمش أصلًا.
    report قاموس بيتكتب فيه عدد السطور اللي اتخطت، عشان الواجهة تقولهم
    للمستخدم بدل ما يتخطوا في صمت.
    """
    if sources:
        mixed = {str(source or "").strip() for source in sources if str(source or "").strip()}
        if len(mixed) > 1:
            return translate_rows_per_language(
                models_dir, dst, rows, sources, engine=engine, fallback=src,
                progress=progress, cancel=cancel, log=log, glossary=glossary,
                qa_out=qa_out, report=report)
    texts = [str(row[2]) for row in rows]
    engine = str(engine or "auto").lower()
    if is_online_engine(engine) and not ONLINE_ALLOWED:
        # قاعدة المنتج: مفيش تحويل صامت لأونلاين أو مدفوع. المحرك الأونلاين
        # مش بيشتغل غير لما المستخدم يفعّله بنفسه، وإلا بنفشل بصوت عالي.
        raise EngineError(t("Online engines are off: nothing was sent to any service. "
                            "Turn them on in Settings first."))
    if engine == "auto":
        # الافتراضي: Hy-MT3 أول ما النموذج والخادم جاهزين، وArgos fallback فقط
        # (قياس FLORES-200 في bench/mt/results/table.md: chrF2 52.09 لHy-MT3
        # مقابل 41.86 لArgos في en->ar، و61.53 مقابل 55.54 في ar->en).
        result, _engine_id, _failures = translate_rows_with_fallback(
            models_dir, src, dst, rows, engine="auto",
            progress=progress, cancel=cancel, log=log)
        return result
    if engine in ("hy-mt3", "hymt3"):
        if hymt3 is None:
            raise EngineError("Hy-MT3 module unavailable")
        translated = hymt3.manager_for(models_dir).translate_texts(
            texts, src, dst, progress=progress, cancel=cancel)
    elif engine == "argos":
        translated = translate_texts(models_dir, src, dst, texts,
                                     progress=progress, cancel=cancel)
    elif engine == "mymemory":
        translated = mymemory_translate(texts, src, dst, progress=progress,
                                        cancel=cancel, log=log)
    elif engine == "deepl":
        translated = deepl_translate(texts, src, dst, progress=progress, cancel=cancel, log=log)
    elif engine == "google_cloud":
        translated = google_cloud_translate(texts, src, dst, progress=progress,
                                            cancel=cancel, log=log)
    elif engine == "google" and ALLOW_UNOFFICIAL_ENGINES:
        translated = google_translate(texts, src, dst, progress=progress,
                                      cancel=cancel, log=log)
    else:
        raise EngineError("translation engine %r is not available in this build" % engine)
    if len(translated) != len(rows):
        raise EngineError("engine returned %d lines for %d" % (len(translated), len(rows)))
    result = []
    for position, (row, text) in enumerate(zip(rows, translated)):
        value = " ".join(str(text or "").split())
        if not value:
            if log:
                log("Line %d came back empty, kept the original." % (position + 1))
            value = " ".join(str(row[2]).split())
        else:
            value = _keep_format(row[2], value)
        result.append([row[0], row[1], value])
    # قاموس معتمد بشريًا (قائمة entries): معالجة لاحقة حتمية، وغير
    # الممسوس يبقى كما هو. dict قديم يمر لبوابة QA كما هو.
    qa_glossary = glossary if isinstance(glossary, dict) else None
    if glossary_tm is not None and isinstance(glossary, (list, tuple)):
        qa_glossary = {e["source"]: e["target"] for e in glossary
                       if e.get("kind") in ("mandatory", "dnt")}
        for row, result_row in zip(rows, result):
            result_row[2], _issues = glossary_tm.apply_glossary(
                row[2], result_row[2], list(glossary))
    # بوابة QA حتمية: تعليم للمراجعة وحجر عن ذاكرة الترجمة عند فشل
    # قاطع، بلا أي إعادة كتابة صامتة للنصوص.
    if translation_qa is not None:
        try:
            report = translation_qa.check_rows(rows, result, src=src,
                                               dst=dst, glossary=qa_glossary)
            if qa_out is not None:
                qa_out.update(report)
            summary = report["summary"]
            if summary["needs_review"] and log:
                log("Translation QA: %d/%d lines need review "
                    "(%d blocking, %d warnings)." % (
                        summary["needs_review"], summary["total"],
                        summary["errors"], summary["warnings"]))
        except Exception:
            if log:
                log("Translation QA failed; result kept as-is.")
    return result


# ---------- سلسلة البدائل ----------

# ترتيب «تلقائي» الأوفلاين: Hy-MT3 أول ما النموذج موجود والخادم جاهز، ثم
# Index، وArgos fallback. الأونلاين لا يدخل إلا بسماح صريح في السياسة.
#
# الترتيب ده بقى نتيجة قياس، مش تفضيل. كان مكتوب هنا رقمين ليهم علاقة
# بـFLORES-200 في en->ar، ومفيش أي تشغيل في الشجرة كان بيرجع ليهم، فاتشالوا.
# اللي اتحط مكانهم قياس على نفس النص ونفس الـscorer
# (FLORES-200 devtest، sacrebleu 2.6.0، thread واحد، CPU بس)، والنتيجة كاملة
# في bench/mt/results/table.md وmetrics.json:
#
#   ar->en: BLEU 34.96 / chrF2 61.53 لHy-MT3 مقابل BLEU 29.35 / chrF2 55.54
#   en->ar: BLEU 23.77 / chrF2 52.09 لHy-MT3 مقابل BLEU 17.19 / chrF2 41.86
#   (اتنينهم على 1012 سطر)
#
# Hy-MT3 أعلى في الأربع أزواج اللي التطبيق بيقدمها؛ en->ja وen->ko موجودين في
# الجدول بـchrF2 بس. واللي القياس ده ما بيقولهوش: FLORES نص موسوعي مش حوار
# سبتايتل، وأرقام en->ja/en->ko بتاعة Argos مش متعاد قياسها على نفس الجهاز،
# وكل زوج اتقاس مرة واحدة بظبط مش زي الافتراضي بتاع التطبيق. اللي ما اتسلّمش
# مع التشغيل (الأمر بالظبط، وsignature الـsacrebleu) مكتوب في
# bench/mt/results/hymt3-run.json، عشان اللي يعيد القياس يعرف هو بيعيد إيه.
AUTO_ORDER = ("hy-mt3", "index", "argos")
LOCAL_MODEL_ENGINES = ("hy-mt3", "hymt3", "argos")


# رسايل بتوصل كنص ترجمة بحالة 200: حصة خلصت، حد طول، زوج لغات غلط.
# من غير الفحص ده، السلسلة بتعتبر الرد «نجاح» وتكتب تحذير إنجليزي مكان الترجمة.
REFUSAL_MARKERS = (
    "MYMEMORY WARNING",
    "YOU USED ALL AVAILABLE FREE TRANSLATIONS",
    "QUERY LENGTH LIMIT",
    "INVALID LANGUAGE PAIR",
    "PLEASE SELECT TWO DISTINCT LANGUAGES",
    "AUTOMATIC TRANSLATION IS NOT SUPPORTED",
)


def looks_like_refusal(text):
    upper = str(text or "").upper()
    return any(marker in upper for marker in REFUSAL_MARKERS)


def validate_output(rows, translated, src, dst, min_same_ratio=0.6):
    """بيفحص نتيجة محرك قبل ما نعتبرها نجاح.

    بيرجّع (تمام؟, السبب). الفحص: مفيش رسالة رفض، ومفيش سطور فاضية،
    ومش معظم السطور طالعة زي المصدر بالحرف (علامة إن المحرك مابيرجمش فعلاً).
    """
    if len(translated) != len(rows):
        return False, "engine returned %d lines for %d" % (len(translated), len(rows))
    refusals = 0
    same = 0
    empty = 0
    for row, text in zip(rows, translated):
        value = str(text or "").strip()
        source = str(row[2] or "").strip()
        if not value:
            empty += 1
            continue
        if looks_like_refusal(value):
            refusals += 1
            continue
        if src and dst and src != dst and value == source:
            same += 1
    total = max(1, len(rows))
    if refusals:
        return False, "engine returned a limit or error message"
    if empty > total / 2:
        return False, "most lines came back empty"
    if same / total >= min_same_ratio:
        return False, "most lines came back unchanged"
    # بوابتا نسخ وحذف على مستوى مشروع: نمط فشل يرفض المحرك كله،
    # وسطر عابر يصلح بمحرك تالٍ في translate_rows_with_fallback.
    if translation_qa is not None and src and dst and src != dst:
        LAST_QA.clear()
        try:
            report = translation_qa.check_rows(
                rows, [[row[0], row[1], text] for row, text in zip(rows, translated)],
                src=src, dst=dst)
            verdict = translation_qa.assess_project(report)
        except Exception as error:
            # البوابة ما اشتغلتش: الترجمة بتعدي، بس ده مش «عدّت الفحص»
            LAST_QA["failed"] = str(error)[:200]
            verdict = {"reject_engine": False, "reasons": []}
        if verdict["reject_engine"]:
            reason = "; ".join(verdict["reasons"])
            if reason.startswith("wrong_script"):
                return False, t("Target script does not match the translation language") + ": " + reason
            return False, "copy/deletion gate: " + reason
        if verdict.get("requires_script_review"):
            return False, t("Han-only output under a Japanese target needs review: Japanese and Chinese share Han")
    return True, ""


# ---------- قاموس الأسماء ----------

# رموز غير لغوية: المترجم مش بيعرف يترجمها، وبترجع زي ما هي في أغلب المحركات.
PLACEHOLDER_OPEN, PLACEHOLDER_CLOSE = "\u27e6", "\u27e7"
PLACEHOLDER_RE = None


def parse_glossary(text):
    """بيقرا قاموس من نص: كل سطر «المصدر=الهدف». بيرجّع dict مرتب بالطول تنازليًا."""
    pairs = {}
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        source, _, target = line.partition("=")
        source, target = source.strip(), target.strip()
        if source and target:
            pairs[source] = target
    return dict(sorted(pairs.items(), key=lambda item: -len(item[0])))


def protect_names(text, glossary):
    """بيحوّل أسماء القاموس لرموز قبل الترجمة. بيرجّع (النص, الخريطة)."""
    if not glossary:
        return str(text or ""), {}
    value = str(text or "")
    mapping = {}
    for position, source in enumerate(glossary, start=1):
        if source in value:
            token = PLACEHOLDER_OPEN + str(position) + PLACEHOLDER_CLOSE
            value = value.replace(source, token)
            mapping[token] = glossary[source]
    return value, mapping


def restore_names(text, mapping):
    """بيرجّع الأسماء بعد الترجمة. بيرجّع (النص, عدد الرموز اللي ضاعت)."""
    if not mapping:
        return str(text or ""), 0
    value = str(text or "")
    missing = 0
    for token, target in mapping.items():
        if token in value:
            value = value.replace(token, target)
        else:
            missing += 1
    return value, missing


def parse_corrections(text):
    """تصحيحات بعد الترجمة: «الغلط=الصح»، سطر لكل واحد.

    دي مش قاموس أسماء: دي تصحيحات بيلاحظها المستخدم في الناتج (اسم اتكتب غلط،
    لقب اتترجم حرفيًا) وبتتطبق على النص النهائي لأي محرك.
    """
    pairs = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        wrong, _, right = line.partition("=")
        wrong, right = wrong.strip(), right.strip()
        if wrong and right and wrong != right:
            pairs.append((wrong, right))
    # الأطول الأول: «ني يان الكبرى» لازم تتصلح قبل «ني يان»
    return sorted(pairs, key=lambda item: -len(item[0]))


def apply_corrections(text, pairs):
    """بيطبّق التصحيحات. بيرجّع (النص, عدد التصحيحات اللي اشتغلت)."""
    value = str(text or "")
    applied = 0
    for wrong, right in pairs or ():
        if wrong not in value:
            continue
        if wrong.isascii() and wrong.replace(" ", "").isalnum():
            import re
            pattern = re.compile(r"(?<![\w])" + re.escape(wrong) + r"(?![\w])", re.IGNORECASE)
            value, count = pattern.subn(right, value)
        else:
            count = value.count(wrong)
            value = value.replace(wrong, right)
        applied += count
    return value, applied


def engine_ready(engine, models_dir, src, dst):
    """هل المحرك ده يقدر يشتغل دلوقتي من غير ما نبدأ ترجمة فعلية؟"""
    if engine == "argos":
        try:
            # all() على طريق فاضي بترجع True، فكانت بتقول «جاهز» لزوج مالوش
            # حزمة أصلًا - نفس غلطة القايمة الفاضية اللي كانت في الصفحة
            pairs = route(src, dst)
            return bool(pairs) and all(is_installed(models_dir, pair) for pair in pairs)
        except Exception:
            return False
    if engine in ("hy-mt3", "hymt3"):
        # جاهز فقط بعد تحقق نموذج (حجم+SHA-256) ووجود llama-server؛
        # بدء الخدمة عند أول ترجمة وفشله مصنّف فيسقط لـArgos.
        try:
            return hymt3 is not None and hymt3.manager_for(models_dir).ready()
        except Exception:
            return False
    if engine == "google":
        return bool(ALLOW_UNOFFICIAL_ENGINES)
    if engine == "mymemory":
        return True
    return False


# واصفات المحركات لسياسة المرونة: أونلاين/مدفوع صريح، والفلترة قبل الترتيب.
# Hy-MT3 مربوط فعليًا (hymt3.py) وجاهزيته مشروطة بتحقق النموذج والخادم؛
# Index لسه False. الترتيب Hy-MT3 ← Index ← Argos، وArgos فوري لحد الجاهزية.
def _engine_descriptors(models_dir, src, dst):
    if engine_resilience is None:
        return []
    D = engine_resilience.EngineDescriptor
    return [
        D("hy-mt3", ready=engine_ready("hy-mt3", models_dir, src, dst)),
        D("index", ready=False),
        D("argos", ready=engine_ready("argos", models_dir, src, dst)),
        D("deepl", online=True, paid=True, ready=bool(API_KEYS.get("deepl"))),
        D("google_cloud", online=True, paid=True,
          ready=bool(API_KEYS.get("google_cloud"))),
        D("google", online=True, ready=engine_ready("google", models_dir, src, dst)),
        D("mymemory", online=True, ready=True),
    ]


_RESILIENCE = None


def _resilience_session():
    global _RESILIENCE
    if _RESILIENCE is None and engine_resilience is not None:
        _RESILIENCE = engine_resilience.EngineResilience(max_retries=1)
    return _RESILIENCE


def _repair_blocked_lines(models_dir, src, dst, rows, result, used_engine,
                          descriptors, policy, progress=None, cancel=None,
                          log=None):
    """إصلاح سطور محجوبة فقط بمحركات تالية مسموحة، قبل رفض كلي."""
    if translation_qa is None or not src or not dst or src == dst:
        return result, []
    report = translation_qa.check_rows(rows, result, src=src, dst=dst)
    blocked = translation_qa.viewer_blocked_lines(report)
    if not blocked:
        return result, []
    session = _resilience_session()
    candidates = session.allowed(descriptors, policy) if session else []
    order = [d.engine_id for d in candidates]
    later = order[order.index(used_engine) + 1:] if used_engine in order else order
    repaired = [list(row) for row in result]
    remaining = list(blocked)
    for engine_id in later:
        if not remaining:
            break
        subset = [rows[i] for i in remaining]
        try:
            fixed = translate_rows(models_dir, src, dst, subset,
                                   engine=engine_id, progress=progress,
                                   cancel=cancel, log=log)
        except Exception as error:
            if log:
                log("Line repair with %s failed: %s" % (engine_id, error))
            continue
        still = []
        for index, fixed_row in zip(remaining, fixed):
            issues = translation_qa.check_line(
                rows[index][2], fixed_row[2], src=src, dst=dst)
            if any(item["code"] in translation_qa.VIEWER_BLOCKING_CODES for item in issues):
                still.append(index)
            else:
                repaired[index][2] = fixed_row[2]
                if log:
                    log("Line %d repaired with %s" % (index + 1, engine_id))
        remaining = still
    return repaired, remaining


def translate_rows_per_language(models_dir, dst, rows, sources, engine="auto",
                               fallback="", progress=None, cancel=None, log=None,
                               glossary=None, qa_out=None, report=None):
    """ترجمة سطر سطر من لغته: تجميع اللي بنفس اللغة، ونداء واحد لكل لغة.

    السطر اللي لغته هي لغة الهدف بيتساب زي ما هو: ترجمة سطر عربي لعربي بتطلع
    سطر مشوه، ومحدش طلبها. عدده بيتكتب في report وبيتسجل في اللوج.
    """
    rows = list(rows or [])
    sources = list(sources or [])
    result = [None] * len(rows)
    groups = {}
    skipped = 0
    for index, row in enumerate(rows):
        source = str((sources[index] if index < len(sources) else "") or "").strip()
        if not source:
            source = str(fallback or "").strip()
        if source and dst and source == dst:
            result[index] = row
            skipped += 1
            continue
        groups.setdefault(source, []).append(index)
    for source, indexes in groups.items():
        subset = [rows[index] for index in indexes]
        translated = translate_rows(models_dir, source, dst, subset, engine=engine,
                                    progress=progress, cancel=cancel, log=log,
                                    glossary=glossary, qa_out=qa_out)
        for place, index in enumerate(indexes):
            result[index] = translated[place]
    if report is not None:
        report["skipped"] = skipped
        report["languages"] = sorted(language for language in groups if language)
        report["mixed"] = True
    if log is not None:
        log("Translation: %d line(s) from %d language(s)%s"
            % (len(rows) - skipped, len(groups),
               (", %d already in %s and left as they are" % (skipped, dst))
               if skipped else ""))
    return result


def translate_rows_with_fallback(models_dir, src, dst, rows, engine="auto",
                                 progress=None, cancel=None, log=None,
                                 allow_online=False, allow_paid=False,
                                 quotas=None, resilience_out=None,
                                 sources=None, report=None):
    """زي translate_rows، بس «auto» بيجرّب المحركات المسموحة بالترتيب.

    بيرجّع (الصفوف, اسم المحرك اللي نجح, [(محرك, سبب الفشل), ...]).
    لا انتقال صامت لأونلاين أو مدفوع: لازم allow_online/allow_paid صريح.
    الإلغاء مش فشل: لو المستخدم لغى بنوقف على طول.
    """
    engine = str(engine or "auto").lower()
    if sources:
        mixed = {str(source or "").strip() for source in sources if str(source or "").strip()}
        if len(mixed) > 1:
            translated = translate_rows_per_language(
                models_dir, dst, rows, sources, engine=engine, fallback=src,
                progress=progress, cancel=cancel, log=log, report=report)
            return translated, engine or "auto", []
    if engine not in ("auto", ""):
        result = translate_rows(models_dir, src, dst, rows, engine=engine,
                                progress=progress, cancel=cancel, log=log)
        return result, engine, []

    if engine_resilience is None:
        raise EngineError(t("No translation engine worked: ") + t("not available"))

    session = _resilience_session()
    if quotas:
        session.quotas.update(quotas)
    policy = engine_resilience.Policy(allow_online=allow_online,
                                      allow_paid=allow_paid)

    def call(descriptor):
        if cancel is not None and cancel.is_set():
            raise RuntimeError(t("Translation cancelled"))
        return translate_rows(models_dir, src, dst, rows,
                              engine=descriptor.engine_id,
                              progress=progress, cancel=cancel, log=log)

    def validate(result):
        return validate_output(rows, [row[2] for row in result], src, dst)

    before = len(session.attempts)
    try:
        result, engine_id, _ = session.run(
            _engine_descriptors(models_dir, src, dst), call,
            texts=[str(row[2]) for row in rows], policy=policy,
            validate=validate)
    except Exception as error:
        if cancel is not None and cancel.is_set():
            raise
        attempts = session.attempts[before:]
        if resilience_out is not None:
            resilience_out["attempts"] = attempts
            resilience_out["warnings"] = list(session.warnings)
        failures = [(a.engine_id, a.reason) for a in attempts if not a.ok]
        detail = "; ".join("%s: %s" % pair for pair in failures) or str(error)
        raise EngineError(t("No translation engine worked: ") + detail)
    # سطر محجوب عابر: إصلاح بمحرك تالٍ قبل أي رفض كلي؛ إن تعذر
    # الإصلاح لا يمر للمشاهد كترجمة سليمة.
    result, remaining = _repair_blocked_lines(
        models_dir, src, dst, rows, result, engine_id,
        _engine_descriptors(models_dir, src, dst), policy,
        progress=progress, cancel=cancel, log=log)
    if remaining:
        # سطر محجوب عابر مش سبب لرمي الملف كله: المستخدم ممكن يخسر 570 سطر
        # سليمين عشان سطر واحد. بنبلّغ عنهم وبنكمّل، واللي بينادي بيعلّم
        # السطر ويعدّه بدل ما يرمي الشغل.
        if resilience_out is not None:
            resilience_out["blocked"] = list(remaining)
        if log:
            log("Line repair left %d line(s) blocked: %s" %
                (len(remaining), ",".join(str(i + 1) for i in remaining[:5])))
    attempts = session.attempts[before:]
    failures = [(a.engine_id, a.reason) for a in attempts if not a.ok]
    if resilience_out is not None:
        resilience_out["attempts"] = attempts
        resilience_out["engine_id"] = engine_id
        resilience_out["warnings"] = list(session.warnings)
    if failures and log:
        log("Translated with %s after: %s" %
            (engine_id, ", ".join("%s (%s)" % pair for pair in failures)))
    return result, engine_id, failures


# ---------- محركات الترجمة ----------

# المحركات غير الرسمية (جوجل بنفس طريقة Subtitle Edit) بتعتمد على نقطة وصول مش
# مضمونة وممكن تخالف شروط الخدمة. قرار المالك: تفضل خيار متاح في مرحلة التطوير دي،
# وتتشال قبل البيع. للإيقاف فورًا: set SUBFLOW_ALLOW_UNOFFICIAL=0
ALLOW_UNOFFICIAL_ENGINES = os.environ.get("SUBFLOW_ALLOW_UNOFFICIAL", "1") != "0"
# محركات محلية: نص الترجمة بيفضل على الجهاز.
OFFLINE_ENGINES = ["hy-mt3", "argos"]
# محركات أونلاين مجانية: نص الترجمة بيسيب الجهاز. مش بتظهر في القايمة ومش
# بتشتغل غير لما المستخدم يفعّلها بنفسه (online_engines في الإعدادات).
ONLINE_ENGINES = ["mymemory"] + (["google"] if ALLOW_UNOFFICIAL_ENGINES else [])
# محركات رسمية بمفتاح API بيدخله المستخدم: أونلاين برضه، وبتظهر بعد المفتاح
# ومع التفعيل الصريح.
CLOUD_ENGINES = ["deepl", "google_cloud"]
# الافتراضي auto: Hy-MT3 عند الجاهزية وArgos fallback فقط، بلا أونلاين صامت.
DEFAULT_ENGINE = "auto"
# القايمة الأساسية: تلقائي + المحلي. الأونلاين بيتضاف في engine_choices()
# بعد التفعيل الصريح بس، فمفيش أي طريق يوصله من غير اختيار المستخدم.
ENGINES = ["auto"] + OFFLINE_ENGINES
# مقفول افتراضيًا: مفيش محرك أونلاين بيشتغل من غير طلب صريح.
ONLINE_ALLOWED = False
# إيه اللي كل محرك بيعرفه فعلاً. البنود اللي مش هنا مش بتتفعّل في الواجهة،
# بدل ما تظهر وتفشل بصمت (Argos وGoogle غير الرسمي وMyMemory مالهمش سياق ولا قاموس).
CAPABILITIES = {
    "hy-mt3": {"context": False, "glossary": False, "formality": False, "batch": 1},
    "argos": {"context": False, "glossary": False, "formality": False, "batch": 16},
    "google": {"context": False, "glossary": False, "formality": False, "batch": 40},
    "mymemory": {"context": False, "glossary": False, "formality": False, "batch": 1},
    "deepl": {"context": True, "glossary": True, "formality": True, "batch": 50},
    "google_cloud": {"context": True, "glossary": False, "formality": False, "batch": 100},
}


def capabilities(engine):
    """قدرات المحرك، وافتراضي متحفظ لأي محرك جديد مش مسجّل."""
    return dict(CAPABILITIES.get(str(engine or "").lower(),
                                 {"context": False, "glossary": False,
                                  "formality": False, "batch": 1}))


ENGINE_LABEL = {"auto": "Auto (Hy-MT3, Argos fallback)",
                "hy-mt3": "Hy-MT3 (offline)",
                "google": "Google (online)",
                "argos": "Argos (offline)",
                "mymemory": "MyMemory (online)",
                "deepl": "DeepL (API key)",
                "google_cloud": "Google Cloud (API key)"}
API_KEYS = {}
# منين المفتاح جه لكل محرك: stored / file / missing / vault_failed
KEY_STATE = {}          # محرك -> "vault_failed" لما قراءة المفتاح المخزّن تفشل


def set_key_state(states):
    """حالة قراءة المفاتيح المخزّنة: "vault_failed" لكل محرك قبو مخزنه ما اتقراش."""
    KEY_STATE.clear()
    KEY_STATE.update(dict(states or {}))


def is_online_engine(name):
    """المحرك ده بيبعت نص الترجمة لخدمة على النت؟"""
    return str(name or "").strip().lower() in (set(ONLINE_ENGINES) | set(CLOUD_ENGINES))


def is_offline_engine(name):
    """المحرك ده بيشتغل على الجهاز؟

    الاسم اللي مش في القايمة مش محلي: `is_online_engine` بترجّع False لأي اسم
    ما تعرفهوش، فالسؤال ده بيفرّق بين «مش أونلاين» و«مش معروف».
    """
    return str(name or "").strip().lower() in set(OFFLINE_ENGINES)


def set_online_allowed(allowed):
    """تفعيل/إيقاف المحركات الأونلاين. الافتراضي مقفول، والتفعيل قرار المستخدم."""
    global ONLINE_ALLOWED
    ONLINE_ALLOWED = bool(allowed)
    return ONLINE_ALLOWED


def online_allowed():
    return bool(ONLINE_ALLOWED)


CLOUD_KEY_FIELDS = {"deepl": "deepl_key", "google_cloud": "google_cloud_key"}


def engine_needs_key(name):
    """المحرك ده بيشتغل بمفتاح API؟ (المفتاح بيتحفظ في Credential Manager)"""
    return str(name or "").strip().lower() in CLOUD_KEY_FIELDS


def engine_blocker(name, settings=None, src="", dst="", models_dir=None):
    """سبب إن المحرك ده مش قادر يشتغل دلوقتي، أو "" لو مفيش مانع.

    بيرجّع كود ثابت مش نص، عشان الواجهة تقول السبب بلغتها والاختبارات تتحقق
    من القاعدة نفسها: "no_route" مفيش مسار محلي للزوج ده، و"online_off" لما
    المستخدم مقفّل الأونلاين، و"key_missing" لما المحرك بيشتغل بمفتاح ومفيش
    مفتاح متسجل، و"key_vault_failed" لما فيه مفتاح بس مش قادرين نقراه — وده
    مش "key_missing". المحرك نفسه بيفشل بصوت عالي في الحالات دي؛ الدالة دي
    بتخلّي السبب يبان جنب الاختيار قبل ما المستخدم يشغّل.
    """
    name = str(name or "").strip().lower()
    if name == "argos" and src and dst and src != dst and not route(src, dst):
        return "no_route"
    # الموديل المحلي الناقص: البطاقة كانت بتقول «مفيش مانع» للمحركات المحلية
    # وهي مش قادرة تشتغل، فالمستخدم يعرف بعد ما يدوس ترجمة. السؤال هنا بقى
    # نفس السؤال اللي التشغيل بيسأله، وبنفس الكود اللي الواجهة بتترجمه لنص.
    if models_dir is not None and name in LOCAL_MODEL_ENGINES:
        if not engine_ready(name, models_dir, src, dst):
            return "models_missing"
    if name == "auto" and models_dir is not None and src and dst:
        # السلسلة المحلية: لو ولا محرك محلي جاهز للزوج ده، «تلقائي» مش هيلاقي
        # حاجة يشتغل بيها، والسبب هو نفس الموديل الناقص.
        if not any(engine_ready(local, models_dir, src, dst)
                   for local in ("hy-mt3", "argos")):
            return "models_missing"
    if not is_online_engine(name):
        return ""
    settings = settings or {}
    if not (bool(settings.get("online_engines")) or ONLINE_ALLOWED):
        return "online_off"
    field = CLOUD_KEY_FIELDS.get(name)
    if field:
        state = KEY_STATE.get(name, "")
        if state == "vault_failed":
            # القبو مش مقروء: مش معنى إن مفيش مفتاح، ومعنى إننا ما قدرناش نتأكد.
            # ما بنرجعش لقيمة الملف هنا، لأنها ممكن تكون أقدم من المفتاح المخزّن.
            return "key_vault_failed"
        if not (str(API_KEYS.get(name) or "").strip()
                or str(settings.get(field) or "").strip()):
            return "key_missing"
    return ""


def missing_models(models_dir, src="", dst=""):
    """الحزم الناقصة للزوج ده: [(الزوج, الحجم بالميجا)]، و[] لو مفيش ناقص.

    البطاقة بتكتب الاسم والحجم قبل التنزيل، فالمستخدم يعرف هو مستني إيه.
    """
    if models_dir is None or not src or not dst or src == dst:
        return []
    pairs = missing(models_dir, src, dst)
    return [(pair, SIZES_MB.get(pair, 0)) for pair in pairs]


def engine_note(name, settings=None, src="", dst="", models_dir=None):
    """مفتاح النص اللي بيتكتب جنب المحرك المختار، أو "" لمحرك محلي جاهز.

    models_dir بيتمرّر للـblocker: من غيره النص اللي بيتعرض جنب المحرك ما
    بيعرفش إن الموديل المحلي ناقص، والتسمية (الزوج والحجم) بتفضل في مسار
    التشغيل لوحده.
    """
    name = str(name or "").strip().lower()
    blocker = engine_blocker(name, settings, src, dst, models_dir=models_dir)
    if blocker:
        return blocker
    if not is_online_engine(name):
        return ""
    return "keyed" if engine_needs_key(name) else "online"


def run_problem(models_dir, name, settings=None, src="", dst=""):
    """ليه التشغيل بالمحرك ده مش هينفع دلوقتي (كود)، أو "" لو ينفع.

    أوسع من engine_blocker في حاجتين: محرك النسخة دي مش فيه، وموديل Argos
    الناقص للزوج المطلوب. الاتنين معناهم إن المحرك المختار مش قادر يشتغل،
    والتشغيل بيوقف عندهم بدل ما يستبدل الاختيار بمحرك تاني أو يتخطى الترجمة
    ويسيب الملف «تم من غير ترجمة». البطاقة بتسأل نفس السؤال قبل البدء،
    فالنص اللي جنب المحرك واللي بيحصل في التشغيل ما يختلفوش.
    """
    name = str(name or "").strip().lower()
    if not name:
        return ""
    if name not in engine_ids():
        return "engine_missing"
    if name == "auto":
        # السلسلة المحلية بتختار بنفسها من اللي متاح، ومش بتستبدل اختيار حد
        return ""
    blocker = engine_blocker(name, settings, src, dst)
    if blocker:
        return blocker
    if name in ("argos", "hy-mt3", "hymt3") and not engine_ready(name, models_dir, src, dst):
        # موديل Argos للزوج ده، أو نموذج Hy-MT3/خادمه: الاتنين «الموديل مش جاهز»
        return "models_missing"
    return ""


def engine_ids():
    """أسماء المحركات اللي النسخة دي فيها، بنفس ترتيب القايمة."""
    names = ["auto"] + list(OFFLINE_ENGINES) + list(ONLINE_ENGINES) + list(CLOUD_ENGINES)
    return [name for name in dict.fromkeys(names) if name in ENGINE_LABEL]


def engine_choices(settings=None):
    """كل محركات النسخة دي: (الاسم, الكود) من غير أي تكرار.

    المحلي والأونلاين في قايمة واحدة دايماً. اللي بيتغيّر مع الإعدادات هو إن
    المحرك يشتغل ولا لأ، مش وجوده: الإخفاء كان بيوهم المستخدم إن النسخة مفيهاش
    أونلاين، وبيخفي DeepL عن اللي مفتاحه محفوظ في Credential Manager (الإعداد
    بيفضل فاضي في الحالة دي). السبب بيظهر جنب الاختيار من engine_blocker.
    """
    return [(ENGINE_LABEL[name], name) for name in engine_ids()]


USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
GOOGLE_BATCH = "https://clients5.google.com/translate_a/t"
GOOGLE_SINGLE = "https://translate.googleapis.com/translate_a/single"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
BATCH_SIZE = 40
BATCH_DELAY = 0.4
LINE_DELAY = 0.25
RETRY_DELAYS = (1.5, 3.0, 6.0)
# لو جوجل رافضة الطلبات (شبكة مقفولة، حظر مؤقت)، السطر الواحد بياخد لحد
# 10 ثواني انتظار + 30 ثانية مهلة، وملف 500 سطر كان ممكن يقعد ساعات وهو
# بيعيد المحاولة. بعد العدد ده من السطور الفاشلة ورا بعض بنوقف ونقول السبب.
MAX_FAILED_LINES = 5


class EngineError(RuntimeError):
    pass


class EngineNotAvailable(EngineError):
    """المحرك اللي المستخدم اختاره مش قادر يشتغل: التشغيل بيوقف ومش بيستبدله."""
    pass


def _fetch(url, params, timeout=30):
    import urllib.parse
    import urllib.request
    full = url + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def _sleep(seconds, cancel):
    import time
    end = time.time() + seconds
    while time.time() < end:
        if cancel is not None and cancel.is_set():
            raise EngineError("cancelled")
        time.sleep(0.05)


def _google_batch(texts, src, dst):
    """دفعة سطور في طلب واحد. بيرجع قايمة بنفس الطول أو يرمي استثناء."""
    import json
    params = [("client", "dict-chrome-ex"), ("sl", src), ("tl", dst)]
    for text in texts:
        params.append(("q", text))
    data = json.loads(_fetch(GOOGLE_BATCH, params))
    if isinstance(data, str):
        data = [data]
    if isinstance(data, dict):
        raise EngineError("unexpected google reply")
    result = []
    for item in data:
        if isinstance(item, str):
            result.append(item)
        elif isinstance(item, list) and item and isinstance(item[0], str):
            result.append(item[0])
        else:
            result.append("")
    if len(result) != len(texts):
        raise EngineError("google returned %d of %d lines" % (len(result), len(texts)))
    return result


def _google_single(text, src, dst):
    import json
    params = [("client", "gtx"), ("sl", src), ("tl", dst), ("dt", "t"), ("q", text)]
    data = json.loads(_fetch(GOOGLE_SINGLE, params))
    parts = data[0] if data and isinstance(data[0], list) else []
    return "".join(part[0] for part in parts if part and part[0])


def google_translate(texts, src, dst, progress=None, cancel=None, log=None):
    """ترجمة جوجل المجانية بنفس طريقة Subtitle Edit، بدفعات وretry."""
    output = []
    total = len(texts)
    index = 0
    while index < total:
        if cancel is not None and cancel.is_set():
            raise EngineError("cancelled")
        chunk = texts[index:index + BATCH_SIZE]
        translated = None
        for attempt, delay in enumerate((0.0,) + RETRY_DELAYS):
            if delay:
                if log:
                    log("Google retry %d in %.0fs" % (attempt, delay))
                _sleep(delay, cancel)
            try:
                translated = _google_batch(chunk, src, dst)
                break
            except Exception as error:
                if log:
                    log("Google batch failed (%s)" % error)
                translated = None
        if translated is None:
            translated = []
            failed = 0
            for line in chunk:
                value = ""
                for attempt, delay in enumerate((0.0,) + RETRY_DELAYS):
                    if delay:
                        _sleep(delay, cancel)
                    try:
                        value = _google_single(line, src, dst)
                        break
                    except Exception as error:
                        if log:
                            log("Google single line failed (%s)" % error)
                        value = ""
                if value.strip():
                    failed = 0
                else:
                    failed += 1
                    if failed >= MAX_FAILED_LINES:
                        # مش بنكمل: الشغل كله هيطلع فاضي والانتظار هيطول بلا فايدة
                        if log:
                            log("Google failed %d lines in a row - stopping" % failed)
                        raise EngineError("google refused the requests")
                translated.append(value)
                _sleep(LINE_DELAY, cancel)
        output.extend(translated)
        index += len(chunk)
        if progress:
            progress(0, 1, min(index, total), total)
        _sleep(BATCH_DELAY, cancel)
    if texts and not any(str(item).strip() for item in output):
        raise EngineError("google refused the requests")
    return output


def mymemory_translate(texts, src, dst, progress=None, cancel=None, log=None):
    """MyMemory كاحتياطي: سطر سطر، وحد أقصى 500 حرف في الطلب."""
    import json
    import urllib.parse
    output = []
    total = len(texts)
    for position, text in enumerate(texts):
        if cancel is not None and cancel.is_set():
            raise EngineError("cancelled")
        if not str(text).strip():
            output.append("")
            continue
        value = ""
        for attempt, delay in enumerate((0.0,) + RETRY_DELAYS):
            if delay:
                _sleep(delay, cancel)
            try:
                params = [("q", str(text)[:500]), ("langpair", "%s|%s" % (src, dst))]
                data = json.loads(_fetch(MYMEMORY_URL, params))
                status = data.get("responseStatus")
                if str(status) != "200":
                    raise EngineError("mymemory status %s" % status)
                value = (data.get("responseData") or {}).get("translatedText") or ""
                if data.get("quotaFinished"):
                    raise EngineError("mymemory quota finished")
                break
            except Exception as error:
                if log:
                    log("MyMemory failed (%s)" % error)
                value = ""
        output.append(urllib.parse.unquote(value) if "%" in value else value)
        if progress:
            progress(0, 1, position + 1, total)
        _sleep(LINE_DELAY, cancel)
    if texts and not any(str(item).strip() for item in output):
        raise EngineError("mymemory refused the requests")
    return output


# ---------- محركات رسمية (مفتاح API من المستخدم) ----------

def configure(keys=None, key_state=None):
    """بيحدّث مفاتيح الـAPI من الإعدادات: {"deepl": "...", "google_cloud": "..."}.

    `key_state` بيقول المفتاح جه منين: "stored" في القبو، "file" في الإعدادات،
    "missing" مفيش، أو "vault_failed" القبو نفسه مش مقروء. التفرقة دي مهمة لأن
    «القبو فشل» و«مفيش مفتاح» حقيقتين مختلفتين، والواجهة لازم تقول واحدة منهم.
    """
    API_KEYS.clear()
    for name, value in (keys or {}).items():
        value = str(value or "").strip()
        if value:
            API_KEYS[name] = value
    # الحالة بتتمسح بس لما حد يبعتها: `configure(keys)` معناه «المفاتيح دي
    # هي المتاحة»، مش «القبو بقى مقروء». مسحها هنا كان بيحوّل «مش قادرين
    # نقرا المفتاح» لـ«مفيش مفتاح» عند أول تحميل مفاتيح.
    if key_state is not None:
        KEY_STATE.clear()
        for name, value in key_state.items():
            if value:
                KEY_STATE[name] = str(value)
    elif keys is None:
        # نداء من غير أي وسيط = إعادة ضبط كاملة، وده اللي الاختبارات بتستخدمه
        KEY_STATE.clear()


def _post_json(url, payload, headers, name, timeout=30):
    """POST بـJSON على https بس. 401/403 و456 (حصة DeepL) بتتحول لـEngineError ومش بنعيد المحاولة."""
    import json
    import urllib.error
    import urllib.request
    if not url.startswith("https://"):
        raise EngineError("%s: refusing a non-https address" % name)
    request_headers = {"Content-Type": "application/json", "User-Agent": brand.PRODUCT_NAME}
    request_headers.update(headers or {})
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers=request_headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise EngineError("%s: the API key was rejected" % name)
        if error.code in (456, 402):
            raise EngineError("%s: quota exceeded" % name)
        raise


def _cloud_translate(name, texts, call, batch_size, progress, cancel, log):
    output = []
    total = len(texts)
    index = 0
    while index < total:
        if cancel is not None and cancel.is_set():
            raise EngineError("cancelled")
        chunk = texts[index:index + batch_size]
        result = None
        last_error = None
        for attempt, delay in enumerate((0.0,) + RETRY_DELAYS):
            if delay:
                if log:
                    log("%s retry %d in %.0fs" % (name, attempt, delay))
                _sleep(delay, cancel)
            try:
                result = call(chunk)
                break
            except EngineError:
                raise
            except Exception as error:
                last_error = error
                if log:
                    log("%s batch failed (%s)" % (name, error))
        if result is None or len(result) != len(chunk):
            raise EngineError("%s failed: %s" % (name, last_error or "unexpected response"))
        output.extend(result)
        index += len(chunk)
        if progress:
            progress(0, 1, min(index, total), total)
    return output


def _deepl_code(code, target):
    code = (code or "").lower()
    special = {"en": "EN-US", "pt": "PT-BR"} if target else {}
    return special.get(code, code.upper())


def deepl_translate(texts, src, dst, progress=None, cancel=None, log=None):
    key = API_KEYS.get("deepl", "")
    if not key:
        raise EngineError("DeepL: the API key is missing")
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    url = "https://%s/v2/translate" % host

    def call(chunk):
        payload = {"text": chunk, "target_lang": _deepl_code(dst, True)}
        if src and src != "auto":
            payload["source_lang"] = _deepl_code(src, False)
        data = _post_json(url, payload, {"Authorization": "DeepL-Auth-Key " + key}, "DeepL")
        return [str(item.get("text", "")) for item in data.get("translations", [])]

    return _cloud_translate("DeepL", texts, call, 50, progress, cancel, log)


def google_cloud_translate(texts, src, dst, progress=None, cancel=None, log=None):
    key = API_KEYS.get("google_cloud", "")
    if not key:
        raise EngineError("Google Cloud: the API key is missing")
    url = "https://translation.googleapis.com/language/translate/v2"

    def call(chunk):
        payload = {"q": chunk, "target": dst, "format": "text"}
        if src and src != "auto":
            payload["source"] = src
        data = _post_json(url, payload, {"X-goog-api-key": key}, "Google Cloud")
        return [str(item.get("translatedText", ""))
                for item in data.get("data", {}).get("translations", [])]

    return _cloud_translate("Google Cloud", texts, call, 100, progress, cancel, log)


def available():
    """هل أدوات الترجمة موجودة على الجهاز؟"""
    try:
        import ctranslate2  # noqa: F401
        import sentencepiece  # noqa: F401
        return True, ""
    except Exception as error:
        return False, str(error)


if __name__ == "__main__":
    import sys
    models = sys.argv[1] if len(sys.argv) > 1 else "models"
    print("route ar->ja:", route("ar", "ja"), "pivot:", pivot_needed("ar", "ja"))
    print("route en->ar:", route("en", "ar"))
    print("installed:", {pair: is_installed(models, pair) for pair in PACKAGES})
