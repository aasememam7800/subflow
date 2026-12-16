# -*- coding: utf-8 -*-
"""
ترجمة الترجمة محليًا بموديلات Argos الرسمية، من غير إنترنت بعد التنزيل.

بنستخدم ctranslate2 + sentencepiece مباشرة (نفس اللي المكتبة بتستخدمه)،
عشان منسحبش stanza وtorch (تقريبًا 2 جيجا) وميحصلش تعارض مع faster-whisper.

مفيش زوج مباشر بين العربي والكوري/الياباني، فالطريق بيمشي على الإنجليزي:
عربي → إنجليزي → كوري.
"""

import io
import diag  # noqa: E402
import os
import re
import time

try:
    import translation_qa
except Exception:
    translation_qa = None

try:
    from i18n import t
except Exception:      # بيشتغل من غير واجهة (اختبارات أو سكربتات)
    def t(text):
        return text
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

LANG_NAMES = {"ar": "Arabic", "en": "English", "ko": "Korean", "ja": "Japanese"}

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


def missing(models_dir, src, dst):
    return [pair for pair in route(src, dst) if not is_installed(models_dir, pair)]


def download(pair, target_path, progress=None, cancel=None):
    """بينزّل حزمة Argos ويفكها. بيرجع المسار."""
    version = PACKAGES.get(pair)
    if not version:
        raise RuntimeError(t("No package for this pair: ") + pair)
    url = "%s%s/translate-%s-%s.argosmodel" % (BASE_URL, "v1", pair, version)
    url = BASE_URL + "translate-%s-%s.argosmodel" % (pair, version)
    request = urllib.request.Request(url, headers={"User-Agent": "SubFlow"})
    buffer = io.BytesIO()
    with urllib.request.urlopen(request, timeout=60) as response:
        length = int(response.headers.get("Content-Length") or 0)
        read = 0
        while True:
            if cancel is not None and cancel.is_set():
                raise RuntimeError(t("Download cancelled"))
            chunk = response.read(65536)
            if not chunk:
                break
            buffer.write(chunk)
            read += len(chunk)
            if progress and length:
                progress(read, length)
    with zipfile.ZipFile(buffer) as archive:
        archive.extractall(target_path)
    return target_path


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


def translate_rows(models_dir, src, dst, rows, engine=None,
                   progress=None, cancel=None, log=None, instruction="",
                   glossary=None, qa_out=None, use_context=None, neighbours=None):
    """بيترجم صفوف الترجمة (start, end, text) وبيرجع صفوف جديدة.

    العقد اللي كل محرك بيمشي عليه (ومتحقق منه في tests/test_engines.py):
    - يرجّع نفس عدد السطور اللي اتبعتت، وإلا الدفعة بتتقسّم وتتعاد، ولو سطر
      واحد لوحده رجع عدد غلط، ده خطأ — مفيش «تصليح صامت» للعدد.
    - لو المحرك وقع، السلسلة بتكمّل على اللي بعده بدل ما الملف يتخرب.
    - السطر اللي رجع فاضي بيرجع بنصه الأصلي (تصرّف مقصود ومعلن).
    """
    if str(engine or "").strip().lower() in ("", "auto"):
        translated, _used_engine, _failures = translate_rows_with_fallback(
            models_dir, src, dst, rows, engine="auto", progress=progress,
            cancel=cancel, log=log, instruction=instruction,
            glossary=glossary, qa_out=qa_out)
        return translated
    texts = [str(row[2]) for row in rows]
    engine = str(engine).lower()
    if engine not in ENGINE_SPECS:
        raise EngineError("translation engine %r is not available in this build" % engine)
    if engine == "google" and not unofficial_allowed():
        raise EngineError("translation engine %r is not available in this build" % engine)
    # التعليمة (لهجة مثلًا) بتوصل بس للمحركات اللي بتاخد سياق؛ المحرك اللي
    # بيترجم كلمة بكلمة مش هينفع يطلب منه لهجة، فبنقول ده في الخطة بدل ما
    # نبعتله حاجة وهو بيتجاهلها.
    hint = str(instruction or "") if capabilities(engine).get("context") else ""
    if capabilities(engine).get("glossary"):
        terms = glossary_instruction(glossary)
        if terms:
            hint = (hint + " " + terms).strip()
    context = {"models_dir": models_dir, "src": src, "dst": dst,
               "progress": progress, "cancel": cancel, "log": log,
               "instruction": hint}
    # السياق للمحركات اللي بتقبله بس: أرجوس بياخد النص لوحده دايمًا.
    wanted = DEFAULT_CONTEXT if use_context is None else bool(use_context)
    if wanted and capabilities(engine).get("context"):
        context["neighbours"] = neighbours if neighbours is not None else neighbours_for(rows)
    call = ENGINE_CALLS[engine]
    translated = _guarded(engine, lambda chunk: call(chunk, context), texts,
                          batch=capabilities(engine)["batch"], log=log)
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
    if translation_qa is not None:
        try:
            report = translation_qa.check_rows(rows, result, src=src, dst=dst,
                                               glossary=glossary)
            if qa_out is not None:
                qa_out.update(report)
            summary = report.get("summary", {})
            if summary.get("needs_review") and log:
                log("Translation QA: %d/%d lines need review (%d blocking, %d warnings)." % (
                    summary.get("needs_review", 0), summary.get("total", 0),
                    summary.get("errors", 0), summary.get("warnings", 0)))
        except Exception:
            if log:
                log("Translation QA failed; result kept as-is.")
    return result


# ---------- سياق السطور المجاورة ----------
# المحرك اللي بياخد سياق (موديل محلي) بيشوف السطر اللي قبله واللي بعده،
# معلَّمين بوضوح إنهم للسياق بس. أرجوس ما بياخدوش خالص: مفيش سياق في عقده،
# ولو بعتناه له هيترجمه مع السطر.
DEFAULT_CONTEXT = True
CONTEXT_MARK = "context only, do not translate"


def neighbours_for(rows):
    """(السطر اللي قبله، السطر اللي بعده) لكل صف، من ترتيب الملف نفسه."""
    texts = [str(row[2] or "").strip() for row in rows]
    found = []
    for position in range(len(texts)):
        previous = texts[position - 1] if position > 0 else ""
        following = texts[position + 1] if position + 1 < len(texts) else ""
        found.append((previous, following))
    return found


def context_prompt(previous, following):
    """بلوك السياق اللي بيتحط قبل تعليمة الموديل. فاضي لو مفيش جيران."""
    parts = []
    if str(previous or "").strip():
        parts.append("Previous line (%s):\n%s" % (CONTEXT_MARK, str(previous).strip()))
    if str(following or "").strip():
        parts.append("Next line (%s):\n%s" % (CONTEXT_MARK, str(following).strip()))
    if not parts:
        return ""
    return "\n".join(parts) + "\n\n"


def context_answer_ok(source, answer, previous, following):
    """الإجابة مقبولة؟ لأ لو رجّعت سطر الجيران، أو علامة السياق، أو ضعف الطول."""
    value = " ".join(str(answer or "").split())
    if not value:
        return False
    if CONTEXT_MARK in value.lower():
        return False
    neighbours = [" ".join(str(item or "").split()) for item in (previous, following)]
    neighbours = [item for item in neighbours if item]
    for other in neighbours:
        if value == other:
            return False
    if len(neighbours) == 2 and all(item in value for item in neighbours):
        return False
    if len(value) > 3 * len(" ".join(str(source or "").split())) + 40:
        return False
    return True


def _chain_for(instruction=""):
    """السلسلة التلقائية. لو فيه تعليمة (لهجة)، المحركات اللي بتاخد سياق الأول.

    الترتيب الأصلي (AUTO_ORDER) بيفضل زي ما هو: إحنا بس بنقدّم اللي يقدر
    ينفّذ التعليمة، وما بنشيلش حد من السلسلة.
    """
    if not str(instruction or "").strip():
        return AUTO_ORDER
    return tuple(sorted(AUTO_ORDER,
                        key=lambda name: 0 if capabilities(name).get("context") else 1))


# ---------- سلسلة البدائل ----------

# ترتيب «تلقائي»: ترتيب الجودة المقيسة (rank) — Hy-MT3 ثم Index ثم أرجوس.
# مش ترتيب الكود ولا ترتيب الافتراضي المحفوظ: أول محرك بيتجرب هو الأعلى اللي
# عدّى العتبة وموجود على الجهاز، وأرجوس آخر السلسلة لأنه الوحيد اللي بيشتغل من
# غير أي تنزيل. مفيش محرك مدفوع ولا محرك ساقط في السلسلة: لو كلهم فشلوا بنقول
# السبب بدل ما نحوّل لمزوّد مش موثوق من غير علم المستخدم.
# بيتبني تحت بعد السجل (DEFAULT_ENGINE وREADY_ENGINES)
AUTO_ORDER = ()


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
    return True, ""


# البوابة: السطر اللي رجع نص المصدر مش ترجمة، والمحرك ما ينفعش يعدّي بيه.
# التعريف نفسه في translation_qa.untranslated_reason عشان الفحص واحد في
# المكانين: السلسلة بتحجب بيه، والمراجعة بتعدّه في أرقامها.
def glossary_instruction(glossary):
    """تعليمة المصطلحات للمحركات اللي بتاخد سياق: كل مصطلح وترجمته المعتمدة.

    بتتحط مع تعليمة اللهجة، وبتتحقق بعد الترجمة في translation_qa: المصطلح
    اللي رجع غلط بيتعلّم، ما بيتقبلش صامتًا.
    """
    pairs = [(str(term).strip(), str(wanted).strip())
             for term, wanted in (glossary or {}).items()]
    pairs = sorted(pair for pair in pairs if pair[0] and pair[1])
    if not pairs:
        return ""
    return ("Use exactly these translations for these terms: "
            + "; ".join("%s -> %s" % pair for pair in pairs) + ".")


def unacceptable_indices(rows, translated, src, dst, glossary=None):
    """السطور اللي ما ينفعش تتقبل: غير مترجمة، أو فيها مصطلح جه غلط."""
    if translation_qa is None:
        return []
    found = []
    for position, (row, text) in enumerate(zip(rows, translated)):
        reason = translation_qa.untranslated_reason(row[2], text, src, dst)
        if reason in translation_qa.UNTRANSLATED_CODES:
            found.append(position)
            continue
        if glossary:
            issues = translation_qa.check_line(row[2], text, src, dst, glossary=glossary)
            if any(issue["code"] == "glossary" for issue in issues):
                found.append(position)
    return found


def untranslated_indices(rows, translated, src, dst):
    """فهارس السطور اللي خرجت غير مترجمة (نسخة المصدر أو أقصر منه أو فاضية)."""
    if translation_qa is None:
        return []
    found = []
    for position, (row, text) in enumerate(zip(rows, translated)):
        reason = translation_qa.untranslated_reason(row[2], text, src, dst)
        if reason in translation_qa.UNTRANSLATED_CODES:
            found.append(position)
    return found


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
    engine = str(engine or "").lower()
    spec = ENGINE_SPECS.get(engine)
    if spec is None:
        return False
    if spec["kind"] == "offline":
        try:
            return all(is_installed(models_dir, pair) for pair in route(src, dst))
        except Exception:
            return False
    if spec["kind"] == "local_model":
        return bool(local_model_ready(models_dir, engine) and local_server_ready())
    if engine == "google":
        return bool(unofficial_allowed())
    if spec["kind"] == "free_online":
        return True
    if spec["kind"] == "cloud_key":
        return bool(API_KEYS.get(spec["needs_key"]))
    return False


def translate_rows_with_fallback(models_dir, src, dst, rows, engine="auto",
                                 progress=None, cancel=None, log=None,
                                 instruction="", glossary=None, qa_out=None,
                                 use_context=None):
    """زي translate_rows، بس «auto» بيجرّب المحركات بالترتيب.

    بيرجّع (الصفوف, اسم المحرك اللي نجح, [(محرك, سبب الفشل), ...]).
    الإلغاء مش فشل: لو المستخدم لغى بنوقف على طول ومش بنجرّب محرك تاني.
    """
    engine = str(engine or "auto").lower()
    if engine not in ("auto", ""):
        result = translate_rows(models_dir, src, dst, rows, engine=engine,
                                progress=progress, cancel=cancel, log=log,
                                instruction=instruction, glossary=glossary,
                                qa_out=qa_out, use_context=use_context)
        return result, engine, []

    # السياق بيتبني مرة واحدة من الملف كله، وأي دفعة جزئية بتاخد جيرانها
    # الحقيقيين مش جيرانها جوّه الدفعة.
    all_neighbours = None
    if use_context is not False:
        all_neighbours = neighbours_for(rows)
    failures = []
    result = None
    used = ""
    pending = list(range(len(rows)))
    for candidate in _chain_for(instruction):
        if candidate not in ENGINES:
            continue
        if not pending:
            break
        if cancel is not None and cancel.is_set():
            raise RuntimeError(t("Translation cancelled"))
        if not engine_ready(candidate, models_dir, src, dst):
            failures.append((candidate, t("not available")))
            continue
        todo = [list(rows[index]) for index in pending]
        try:
            part = translate_rows(models_dir, src, dst, todo, engine=candidate,
                                  progress=progress, cancel=cancel, log=log,
                                  instruction=instruction, glossary=glossary,
                                  qa_out=qa_out, use_context=use_context,
                                  neighbours=([all_neighbours[index] for index in pending]
                                              if all_neighbours is not None else None))
        except Exception as error:
            if cancel is not None and cancel.is_set():
                raise
            failures.append((candidate, str(error)[:200]))
            if log:
                log("Translation engine %s failed: %s" % (candidate, error))
            continue
        ok, reason = validate_output(todo, [row[2] for row in part], src, dst)
        if not ok:
            failures.append((candidate, reason))
            if log:
                log("Translation engine %s answered but the result is unusable: %s" % (candidate, reason))
            continue
        if result is None:
            result = [list(row) for row in rows]
        for position, index in enumerate(pending):
            result[index] = list(part[position])
        used = candidate
        still = unacceptable_indices(todo, [row[2] for row in part], src, dst,
                                     glossary=glossary)
        if not still:
            pending = []
            continue
        # السطر اللي رجع نص المصدر مش ترجمة: بنعيده على المحرك اللي بعده،
        # وما بنعدّهوش ناجح لمجرد إنه رجع نص.
        pending = [pending[position] for position in still]
        failures.append((candidate, "%d line(s) did not pass the gate "
                                  "(untranslated or a wrong glossary term)" % len(pending)))
        if log:
            log("Translation engine %s left %d line(s) that did not pass the gate - "
                "trying the next engine" % (candidate, len(pending)))

    if result is None:
        raise EngineError(t("No translation engine worked: ") +
                          "; ".join("%s: %s" % pair for pair in failures))
    if pending and log:
        log("%d line(s) are still untranslated after every engine; they stay "
            "marked for review instead of being exported as a translation"
            % len(pending))
    # التقرير النهائي على الملف كله: السطور المعلَّمة بتتعدّ في أرقام المراجعة
    if translation_qa is not None:
        try:
            report = translation_qa.check_rows(rows, result, src=src, dst=dst,
                                               glossary=glossary)
            if qa_out is not None:
                qa_out.update(report)
        except Exception:
            if log:
                log("Translation QA failed; result kept as-is.")
    if failures and log:
        log("Translated with %s after: %s" %
            (used, ", ".join("%s (%s)" % pair for pair in failures)))
    return result, used, failures

    raise EngineError(t("No translation engine worked: ") +
                      "; ".join("%s: %s" % pair for pair in failures))


# ---------- محركات الترجمة ----------

# المحركات غير الرسمية (جوجل بنفس طريقة Subtitle Edit) بتعتمد على نقطة وصول مش
# مضمونة وممكن تخالف شروط الخدمة، ونص الترجمة كله بيتبعت لجوجل. القرار في
# DECISIONS.md: Argos (أوفلاين) هو الافتراضي، وجودل غير الرسمي بيتفعّل بس باختيار
# صريح من المستخدم في صفحة الترجمة، والاختيار ده بيتحفظ في الإعدادات.
# للمطوّر: SUBFLOW_ALLOW_UNOFFICIAL=1 بيفعّله من غير الإعدادات.
UNOFFICIAL_ENV = "SUBFLOW_ALLOW_UNOFFICIAL"
# الافتراضي المحفوظ: أرجوس، لأنه الوحيد اللي بيشتغل على أي جهاز من غير تنزيل
# (حزم اللغات بتتثبت مع البرنامج). الترتيب اللي بيتنفّذ فعلًا هو AUTO_ORDER:
# Hy-MT3 أولًا لو موديله موجود، وبعده Index، وأرجوس آخر السلسلة كضمان.
# القياس اللي اختار الترتيب ده في DECISIONS.md (FLORES-200 devtest، en->ar).
DEFAULT_ENGINE = "argos"

# ---------- سجل المحركات ----------
# مصدر واحد للحقيقة: كل محرك ليه سطر هنا، وكل حاجة تانية بتتبني منه — الأسماء
# اللي بتظهر في الواجهة، القدرات، قايمة المحركات، والتغطية اللي بنقولها للمستخدم.
#
# kind:
#   offline     موديل محلي بيشتغل جوّه البرنامج (Argos)
#   local_model موديل GGUF على سيرفر llama.cpp محلي (Hy-MT3 / Index-Translate)
#   free_online خدمة مجانية من غير مفتاح
#   unofficial  نقطة وصول غير رسمية، بتتفعّل باختيار صريح
#   cloud_key   محتاجة مفتاح أو عنوان من المستخدم

# الموديلات المحلية بتتنزّل أول استخدام، مش بتتشحن في المثبّت. البصمة والحجم
# متأكدين من المصدر الرسمي وقت كتابة السطور دي؛ أي تغيير في الملف بيوقف
# التنزيل بدل ما نشغّل ملف تاني.
MODEL_PINS = {
    "hymt": {
        "file": "Hy-MT3-1.8B-Q4_K_M.gguf",
        "url": ("https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/"
                "Hy-MT3-1.8B-Q4_K_M.gguf"),
        "sha256": "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942",
        "bytes": 1348432160,
        "licence": "Apache-2.0",
        "source": "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF",
        "languages": frozenset("""af am ar as az ba be bg bn bo ca ceb ckb cs cy da de
            el en eo es et eu fa fi fr ga gd gl gu he hi hr ht hu hy id is it ja jv ka
            kk km kn ko ku ky lb lo lt lv mg mk ml mn mr ms mt my nb ne nl nn or pa pl
            ps pt ro ru sa sd si sk sl so sq sr su sv sw ta te tg th tk tl tr tt ug uk
            ur uz vi war yi yue zh""".split()),
        "prompt": ("Translate the following text into %s. Note that you should only "
                   "output the translated result without any additional explanation:"
                   "\n\n%s"),
    },
    "index": {
        "file": "Index-Translate-2B.Q4_K_M.gguf",
        "url": ("https://huggingface.co/IndexTeam/Index-Translate-2B-GGUF/resolve/main/"
                "Index-Translate-2B.Q4_K_M.gguf"),
        "sha256": "044b313d29342bd3b2c77cbb64023ca0d209bd9b3247763f9d162767ef2d746a",
        "bytes": 1312164352,
        "licence": "Apache-2.0",
        "source": "https://huggingface.co/IndexTeam/Index-Translate-2B-GGUF",
        # كارت الموديل بيقول 150 لغة من غير قايمة مفصّلة، فمش بنقول إننا عارفينها
        "languages": None,
        "prompt": ("请将以下文本翻译为%s，直接输出翻译结果，不要进行任何解释。\n\n%s"),
    },
}

# مشغّل الموديل المحلي (llama.cpp). بيتنزّل بنفس الطريقة، مش بيتشحن.
RUNTIME_PIN = {
    "file": "llama-b12723-bin-win-cpu-x64.zip",
    "url": ("https://github.com/ggml-org/llama.cpp/releases/download/b12723/"
            "llama-b12723-bin-win-cpu-x64.zip"),
    "sha256": "414e0f4e85b80a1b58d26904a2174016c9fdcf5d21b22130088e797673d9062f",
    "bytes": 25227581,
    "licence": "MIT",
    "source": "https://github.com/ggml-org/llama.cpp/releases/tag/b12723",
}

ENGINE_SPECS = {
    # bar_passed: عدّى عتبة الجودة والاعتمادية (benchmark 70 سطر en->ar + استقرار).
    # المجاني مش معناه ضعيف: اللي مش بيعدّي مش بيظهر في القايمة الجاهزة خالص.
    "argos": {"label": "Argos (offline)", "kind": "offline",
              "batch": 16, "context": False, "glossary": False, "formality": False,
              "bar_passed": True, "bar_reason": "", "rank": 3},
    "hymt": {"label": "Hy-MT3", "kind": "local_model",
             "batch": 8, "context": True, "glossary": True, "formality": True,
             "bar_passed": True, "bar_reason": "", "rank": 1},
    "index": {"label": "Index-Translate", "kind": "local_model",
              "batch": 8, "context": True, "glossary": True, "formality": True,
              "bar_passed": True, "bar_reason": "", "rank": 2},
    "mymemory": {"label": "MyMemory (online)", "kind": "free_online",
                 "batch": 1, "context": False, "glossary": False, "formality": False,
                 "bar_passed": False,
                 "bar_reason": "free quota answers HTTP 429 for the rest of the day "
                               "after light use (measured 2026-12-16)"},
    "google": {"label": "Google (online)", "kind": "unofficial",
               "batch": 40, "context": False, "glossary": False, "formality": False,
               "bar_passed": False,
               "bar_reason": "unofficial endpoint: breaks the provider's terms and can be "
                             "blocked without notice, so it is not dependable"},
    # مدفوعة: بتشتغل بمفتاح المستخدم بس، ومش شرط لتشغيل البرنامج
    "deepl": {"label": "DeepL (API key)", "kind": "cloud_key", "needs_key": "deepl",
              "paid": True, "batch": 50, "context": True, "glossary": True,
              "formality": True, "bar_passed": True, "bar_reason": ""},
    "google_cloud": {"label": "Google Cloud (API key)", "kind": "cloud_key",
                     "needs_key": "google_cloud", "paid": True, "batch": 100,
                     "context": True, "glossary": False, "formality": False,
                     "bar_passed": True, "bar_reason": ""},
    "libretranslate": {"label": "LibreTranslate", "kind": "cloud_key",
                       "needs_key": "libretranslate_url", "batch": 20,
                       "context": False, "glossary": False, "formality": False,
                       "bar_passed": True, "bar_reason": ""},
}

# قاعدة المنتج: المجاني هو الافتراضي، والمدفوع اختيار صريح بمفتاح المستخدم.
# أي محرك paid لازم يكون cloud_key بمفتاح، ومش مسموح يبقى الافتراضي ولا يدخل
# المسار التلقائي ولا قايمة المحركات الجاهزة من غير إعداد.
PAID_ENGINES = tuple(name for name, spec in ENGINE_SPECS.items() if spec.get("paid"))
FREE_ENGINES = tuple(name for name, spec in ENGINE_SPECS.items() if not spec.get("paid"))

ENGINE_LABEL = {name: spec["label"] for name, spec in ENGINE_SPECS.items()}
CAPABILITIES = {name: {"context": spec["context"], "glossary": spec["glossary"],
                       "formality": spec["formality"], "batch": spec["batch"]}
                for name, spec in ENGINE_SPECS.items()}
LOCAL_MODEL_ENGINES = tuple(name for name, spec in ENGINE_SPECS.items()
                            if spec["kind"] == "local_model")
KEY_ENGINES = tuple(name for name, spec in ENGINE_SPECS.items()
                    if spec["kind"] == "cloud_key")
# المحركات اللي بتشتغل من غير أي إعداد من المستخدم
NO_CONFIG_ENGINES = tuple(name for name, spec in ENGINE_SPECS.items()
                          if spec["kind"] in ("offline", "local_model", "free_online"))
# القايمة الجاهزة: اللي عدّى عتبة الجودة والاعتمادية بس. اللي بيسقط بيتشال
# خالص، مش بيظهر رمادي — عشان ما نعرضش خيار ضعيف لمجرد إنه مجاني.
READY_ENGINES = tuple(sorted(
    (name for name, spec in ENGINE_SPECS.items()
     if name in NO_CONFIG_ENGINES and spec.get("bar_passed")),
    key=lambda name: (ENGINE_SPECS[name].get("rank") or 99, name)))
# الاسم القديم، نفس المعنى: كل محرك متاح من غير مفاتيح (جوجل غير الرسمي مش منهم)
OFFICIAL_ENGINES = READY_ENGINES
# السلسلة التلقائية: الافتراضي الأول، وبعده باقي اللي عدّى العتبة
# بالترتيب المقيس، والافتراضي المحفوظ جزء من السلسلة ولو جه آخرها
AUTO_ORDER = tuple(dict.fromkeys(tuple(READY_ENGINES) + (DEFAULT_ENGINE,)))

_unofficial_allowed = os.environ.get(UNOFFICIAL_ENV, "0").strip().lower() in (
    "1", "true", "yes", "on")
ENGINES = list(READY_ENGINES)


def unofficial_allowed():
    """هل محرك جوجل غير الرسمي متفعّل باختيار صريح؟"""
    return _unofficial_allowed


def set_unofficial_allowed(allowed):
    """يفعّل أو يقفل جوجل غير الرسمي، ويحدّث ENGINES في مكانها.

    ENGINES بتتعدّل في مكانها (slice assignment) عشان أي قايمة اتبنت منها
    بالفعل تفضل شايفة التغيير.
    """
    global _unofficial_allowed
    _unofficial_allowed = bool(allowed)
    names = list(OFFICIAL_ENGINES)
    if _unofficial_allowed:
        names.append("google")
    ENGINES[:] = names
    return _unofficial_allowed


set_unofficial_allowed(_unofficial_allowed)
# محركات رسمية بمفتاح API بيدخله المستخدم (بتظهر في واجهة 4.x)
CLOUD_ENGINES = ["deepl", "google_cloud"]


def is_paid(engine):
    """هل المحرك ده خدمة مدفوعة بمفتاح المستخدم؟"""
    return str(engine or "").lower() in PAID_ENGINES


def engine_label(engine, paid_marker=""):
    """اسم المحرك للعرض. المدفوع بياخد علامة «اختياري ومدفوع» في الواجهة."""
    name = str(engine or "").lower()
    label = ENGINE_LABEL.get(name, str(engine or ""))
    if paid_marker and is_paid(name):
        return "%s (%s)" % (label, paid_marker)
    return label


def free_by_default_problems():
    """قاعدة المجاني: بترجع قايمة مشاكل، فاضية يعني القاعدة متحققة."""
    problems = []
    if DEFAULT_ENGINE not in FREE_ENGINES:
        problems.append("the default engine %r is not free" % DEFAULT_ENGINE)
    default_spec = ENGINE_SPECS.get(DEFAULT_ENGINE) or {}
    if default_spec.get("kind") not in ("offline", "local_model"):
        problems.append("the default engine %r is not offline" % DEFAULT_ENGINE)
    if not default_spec.get("bar_passed"):
        problems.append("the default engine %r did not pass the quality bar" % DEFAULT_ENGINE)
    for name in ENGINE_SPECS:
        spec = ENGINE_SPECS[name]
        if not spec.get("bar_passed") and name in ENGINES:
            problems.append("engine %r failed the bar but is still in the ready list" % name)
        if not spec.get("bar_passed") and name in AUTO_ORDER:
            problems.append("engine %r failed the bar but is in the automatic chain" % name)
    for name in AUTO_ORDER:
        if name in PAID_ENGINES:
            problems.append("the automatic chain contains the paid engine %r" % name)
    for name in ENGINES:
        if name in PAID_ENGINES:
            problems.append("the ready engine list contains the paid engine %r" % name)
    for name in PAID_ENGINES:
        spec = ENGINE_SPECS[name]
        if spec.get("kind") != "cloud_key" or not spec.get("needs_key"):
            problems.append("the paid engine %r is not a keyed cloud engine" % name)
        if name in NO_CONFIG_ENGINES:
            problems.append("the paid engine %r appears without configuration" % name)
    return problems


def capabilities(engine):
    """قدرات المحرك، وافتراضي متحفظ لأي محرك جديد مش مسجّل."""
    return dict(CAPABILITIES.get(str(engine or "").lower(),
                                 {"context": False, "glossary": False,
                                  "formality": False, "batch": 1}))


# مفتاح الإعدادات اللي كل محرك بمفتاح بيقرا منه
SETTING_KEYS = {"deepl": "deepl_key", "google_cloud": "google_cloud_key",
                "libretranslate": "libretranslate_url"}
API_KEYS = {}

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

def configure(keys=None):
    """بيحدّث مفاتيح الـAPI من الإعدادات: {"deepl": "...", "google_cloud": "..."}."""
    API_KEYS.clear()
    for name, value in (keys or {}).items():
        value = str(value or "").strip()
        if value:
            API_KEYS[name] = value


LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "[::1]")


def _is_local_address(url):
    """عنوان على نفس الجهاز أو على الشبكة المحلية؟ (ده اللي بيسمح بـhttp)"""
    try:
        import urllib.parse
        host = (urllib.parse.urlparse(url).hostname or "").strip("[]")
    except Exception:
        return False
    if host in LOCAL_HOSTS or host.startswith("127."):
        return True
    if host.startswith("10.") or host.startswith("192.168."):
        return True
    if host.startswith("172."):
        try:
            return 16 <= int(host.split(".")[1]) <= 31
        except Exception:
            return False
    return False


def _post_json(url, payload, headers, name, timeout=30, allow_http=False):
    """POST بـJSON على https بس. 401/403 و456 (حصة DeepL) بتتحول لـEngineError ومش بنعيد المحاولة."""
    import json
    import urllib.error
    import urllib.request
    if not url.startswith("https://") and not (allow_http and _is_local_address(url)):
        raise EngineError("%s: refusing a non-https address" % name)
    request_headers = {"Content-Type": "application/json", "User-Agent": "SubFlow"}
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


# ---------- موديلات محلية على سيرفر llama.cpp ----------

LOCAL_SERVER_DEFAULT = "http://127.0.0.1:8000"

# أسماء اللغات اللي بتتحط في الطلب. الموديلات دي بتفهم الاسم الإنجليزي.
LANG_NAMES_FOR_PROMPT = {
    "ar": "Arabic", "en": "English", "ko": "Korean", "ja": "Japanese",
    "tr": "Turkish", "fr": "French", "es": "Spanish", "ru": "Russian",
    "de": "German", "it": "Italian", "pt": "Portuguese", "zh": "Chinese",
    "hi": "Hindi", "fa": "Persian", "ur": "Urdu", "id": "Indonesian",
    "nl": "Dutch", "pl": "Polish", "uk": "Ukrainian", "vi": "Vietnamese",
    "th": "Thai", "he": "Hebrew", "ms": "Malay", "sv": "Swedish",
    "da": "Danish", "fi": "Finnish", "no": "Norwegian", "cs": "Czech",
    "el": "Greek", "hu": "Hungarian", "ro": "Romanian", "bg": "Bulgarian",
    "tl": "Filipino", "bn": "Bengali", "ta": "Tamil", "sw": "Swahili",
}


def local_server_url(name=None):
    """عنوان سيرفر llama.cpp للمحرك ده (أو العنوان اللي المستخدم حدده بنفسه)."""
    explicit = str(API_KEYS.get("llama_server") or "")
    if explicit:
        return explicit.rstrip("/")
    try:
        import localmodel
        port = localmodel.DEFAULT_PORTS.get(str(name or "").lower(), 8765)
    except Exception:
        port = 8765
    return "http://127.0.0.1:%d" % int(API_KEYS.get("llama_port") or port)


def local_server_ready(name=None, timeout=2.0):
    """هل سيرفر llama.cpp شغال ومحمّل موديل؟"""
    import urllib.request
    try:
        request = urllib.request.Request(local_server_url(name) + "/health",
                                         headers={"User-Agent": "SubFlow"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 200 <= int(getattr(response, "status", 200)) < 300
    except Exception:
        return False


def _ensure_local_server(name, models_dir=""):
    """بيشغّل سيرفر llama.cpp للموديل ده لو مش شغال. بيرجع (تمام؟, سبب مقروء).

    من غير أي إعداد يدوي: الموديل والمشغّل بيتنزّلوا من الواجهة، والسيرفر
    بيتفتح هنا لوحده وبيقفل مع البرنامج (localmodel.stop_all).
    """
    if str(API_KEYS.get("llama_server") or ""):
        return False, ("the local server you configured is not answering at %s"
                       % local_server_url())
    try:
        import localmodel
    except Exception as error:
        return False, "the local engine is not available in this build (%s)" % str(error)[:120]
    app_data = str(API_KEYS.get("app_data") or "")
    if not app_data:
        return False, "the local engine has no data folder to work from"
    model_path = ""
    if models_dir:
        try:
            model_path = local_model_path(models_dir, name)
        except Exception:
            model_path = ""
    try:
        return localmodel.ensure_server(app_data, name, model_path,
                                        port=int(API_KEYS.get("llama_port") or
                                                 localmodel.DEFAULT_PORTS.get(name, 8765)))
    except Exception as error:
        return False, "the local server could not start: %s" % str(error)[:160]


def local_model_path(models_dir, name):
    """مسار ملف الموديل المحلي."""
    pin = MODEL_PINS.get(str(name or "").lower())
    if not pin:
        raise EngineError("unknown local model: %s" % name)
    return os.path.join(models_dir, "llm", pin["file"])


def local_model_ready(models_dir, name):
    """هل ملف الموديل موجود بالحجم الصح؟ (البصمة الكاملة بتتحقق وقت التنزيل)"""
    name = str(name or "").lower()
    pin = MODEL_PINS.get(name)
    if not pin:
        return False
    try:
        return os.path.getsize(local_model_path(models_dir, name)) == int(pin["bytes"])
    except Exception:
        return False


def local_model_mb(name):
    """حجم التنزيل بالميجا، للعرض قبل ما المستخدم ينزّل."""
    pin = MODEL_PINS.get(str(name or "").lower()) or {}
    return int(round(int(pin.get("bytes") or 0) / (1024.0 * 1024.0)))


def _local_path(url):
    """مسار ملف محلي من رابط file:// - بالصيغة الويندوزية كمان.

    ويندوز بيطلع مسارات زي file://C:/Users/... (شرطتين وبعديهم حرف القرص)،
    ولينكس file:///tmp/x. الاتنين لازم يوصلوا لنفس الملف، وإلا التنزيل بيفشل
    على ويندوز بس.
    """
    text = str(url or "")
    if not text.lower().startswith("file:"):
        return ""
    rest = text[5:]
    if rest.startswith("//"):
        rest = rest[2:]
    rest = rest.replace("\\", "/")
    if re.match(r"^[A-Za-z]:", rest):
        return rest
    if re.match(r"^/[A-Za-z]:", rest):
        return rest[1:]
    if not rest.startswith("/"):
        rest = "/" + rest
    return rest


class _LocalFile:
    """ملف محلي بشكل يشبه استجابة HTTP: نفس read() ونفس headers."""

    def __init__(self, path):
        self._handle = open(path, "rb")
        self.headers = {"Content-Length": str(os.path.getsize(path))}

    def read(self, size=-1):
        return self._handle.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self._handle.close()
        return False


def _open_source(url, timeout=60):
    """مصدر التنزيل: ملف محلي (file://) بيتفتح كملف، وأي حاجة تانية بالشبكة."""
    local = _local_path(url)
    if local:
        return _LocalFile(local)
    request = urllib.request.Request(url, headers={"User-Agent": "SubFlow"})
    return urllib.request.urlopen(request, timeout=timeout)


def _retry(action, attempts=5, pause=0.1):
    """إعادة المحاولة على ويندوز: الملف ممكن يكون مفتوح من فاحص فيروسات لحظة."""
    last = None
    for attempt in range(attempts):
        try:
            return action()
        except OSError as error:      # PermissionError من ضمنها
            last = error
            if attempt + 1 >= attempts:
                break
            time.sleep(pause * (attempt + 1))
    raise last


def _remove_file(path):
    """حذف ملف مؤقت من غير ما يوقّع التنزيل لو ويندوز لسه ماسكه."""
    try:
        _retry(lambda: os.remove(path))
    except OSError:
        pass


def _replace_file(source, target):
    """نقل الملف مكانه النهائي، مع إعادة محاولة لو ويندوز كان لسه ماسك الهدف."""
    _retry(lambda: os.replace(source, target))


def download_model(models_dir, name, progress=None, cancel=None):
    """بينزّل موديل محلي ويتأكد من البصمة قبل ما يستخدمه. بيرجع المسار."""
    import hashlib
    name = str(name or "").lower()
    pin = MODEL_PINS.get(name)
    if not pin:
        raise EngineError("unknown local model: %s" % name)
    target = local_model_path(models_dir, name)
    if local_model_ready(models_dir, name):
        return target
    folder = os.path.dirname(target)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    temp = target + ".part"
    digest = hashlib.sha256()
    with _open_source(pin["url"]) as response:
        total = int(response.headers.get("Content-Length") or pin["bytes"])
        read = 0
        with open(temp, "wb") as handle:
            while True:
                if cancel is not None and cancel.is_set():
                    raise EngineError(t("Download cancelled"))
                chunk = response.read(65536)
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
                read += len(chunk)
                if progress:
                    progress(read, total)
    if digest.hexdigest() != pin["sha256"] or os.path.getsize(temp) != int(pin["bytes"]):
        _remove_file(temp)
        raise EngineError("the model file does not match the pinned checksum")
    _replace_file(temp, target)
    return target


# برومبت التقصير: نفس السطر بلغة واحدة، أقصر، وبسقف حروف واضح
REWRITE_PROMPT = ("Rewrite this subtitle line in the same language, shorter and simpler, "
                  "using at most %d characters. Keep the meaning. Answer with the line only.")


def rewrite_rows(engine, items, instruction="", models_dir="", progress=None, cancel=None,
                 log=None):
    """بيرجّع {index: نص أقصر} من محرك بياخد سياق. items: [(index, text, budget)].

    المحرك اللي مالوش سياق (argos) ما ينفعش يتقاله «قصّر»: هو بيترجم مش بيعيد
    صياغة، فبترمي EngineError بجملة مفهومة بدل ما ترجّع نص مش مفهوم.
    """
    name = str(engine or "").lower()
    if name not in ENGINE_SPECS:
        raise EngineError("translation engine %r is not available in this build" % name)
    if not capabilities(name).get("context"):
        raise EngineError("%s cannot shorten lines: it translates but does not rewrite"
                          % ENGINE_LABEL.get(name, name))
    if name not in MODEL_PINS:
        raise EngineError("%s cannot shorten lines in this build" % name)
    return _local_model_rewrite(name, items, instruction, models_dir, progress, cancel, log)


def _local_model_rewrite(name, items, instruction, models_dir, progress=None, cancel=None,
                         log=None):
    """نفس مسار الموديل المحلي، ببرومبت تقصير بدل برومبت ترجمة."""
    if not local_server_ready(name):
        started, reason = _ensure_local_server(name, models_dir)
        if not started:
            raise EngineError("%s: %s" % (ENGINE_LABEL[name], reason))
    base = local_server_url(name)
    answers = {}
    total = max(1, len(items))
    for position, (index, text, budget) in enumerate(items):
        if cancel is not None and cancel.is_set():
            raise EngineError("cancelled")
        prompt = REWRITE_PROMPT % int(budget)
        if instruction:
            prompt = prompt + " " + instruction
        payload = {"messages": [{"role": "user", "content": prompt + "\n" + str(text)}],
                   "temperature": 0, "stream": False,
                   "max_tokens": max(32, 4 * len(str(text)) + 32)}
        data = _post_json(base + "/v1/chat/completions", payload, {},
                          ENGINE_LABEL[name], timeout=180, allow_http=True)
        choices = data.get("choices") or []
        if choices:
            content = str((choices[0].get("message") or {}).get("content") or "").strip()
            if content:
                answers[index] = content
        if progress:
            progress(0, 1, position + 1, total)
    return answers




def _local_model_translate(name, texts, src, dst, progress=None, cancel=None,
                           log=None, models_dir="", instruction="", neighbours=None):
    """ترجمة سطر سطر على سيرفر llama.cpp محلي (واجهة OpenAI-compatible).

    سطر سطر مقصود: كل سطر بيترجم لوحده فمفيش سطر يضيع أو يتزحلق، وسيرفر
    llama.cpp بيعيد استخدام الـprompt المشترك فالتكلفة مش أكبر بكتير.
    """
    pin = MODEL_PINS[name]
    target = LANG_NAMES_FOR_PROMPT.get(str(dst or "").lower(), str(dst or ""))
    if not local_server_ready(name):
        # مش شغال؟ بنشغّله بنفسنا بدل ما نقول للمستخدم «شغّل سيرفر».
        started, reason = _ensure_local_server(name, models_dir)
        if not started:
            raise EngineError("%s: %s" % (ENGINE_LABEL[name], reason))
    base = local_server_url(name)
    output = []
    total = max(1, len(texts))
    for position, text in enumerate(texts):
        if cancel is not None and cancel.is_set():
            raise EngineError("cancelled")
        prompt = pin["prompt"] % (target, text)
        pair = neighbours[position] if neighbours and position < len(neighbours) else ("", "")
        block = context_prompt(pair[0], pair[1])
        if block:
            # السياق قبل التعليمة، معلَّم إنه مش للترجمة
            prompt = block + prompt
        if instruction:
            # سطر واحد زيادة في الـprompt: تعليمة اللهجة أو النبرة
            prompt = prompt + " " + instruction
        payload = {"messages": [{"role": "user", "content": prompt}],
                   "temperature": 0, "stream": False,
                   "max_tokens": max(64, 4 * len(str(text)) + 32)}
        data = _post_json(base + "/v1/chat/completions", payload, {},
                          ENGINE_LABEL[name], timeout=180, allow_http=True)
        choices = data.get("choices") or []
        content = ""
        if choices:
            content = str((choices[0].get("message") or {}).get("content") or "").strip()
        if content and block and not context_answer_ok(text, content, pair[0], pair[1]):
            # رجّع سطر الجيران أو كرر السياق: بنرفضه، والسطر بيروح للمحرك اللي بعده
            if log:
                log("%s answered with the neighbouring line; the line is left for the "
                    "next engine" % ENGINE_LABEL[name])
            content = ""
        output.append(content)
        if progress:
            progress(0, 1, position + 1, total)
    return output


# ---------- LibreTranslate ----------

def libretranslate_translate(texts, src, dst, progress=None, cancel=None, log=None):
    """LibreTranslate: عنوان سيرفر (محلي أو بعيد) ومفتاح اختياري."""
    base = str(API_KEYS.get("libretranslate_url") or "").strip().rstrip("/")
    if not base:
        raise EngineError("LibreTranslate: the server address is missing")
    key = str(API_KEYS.get("libretranslate_key") or "").strip()

    def call(chunk):
        payload = {"q": list(chunk), "source": src if src and src != "auto" else "auto",
                   "target": dst, "format": "text"}
        if key:
            payload["api_key"] = key
        data = _post_json(base + "/translate", payload, {}, "LibreTranslate",
                          timeout=90, allow_http=True)
        items = data.get("translatedText")
        if isinstance(items, str):
            items = [items]
        if not isinstance(items, list):
            raise EngineError("LibreTranslate: unexpected reply")
        return [str(item) for item in items]

    return _guarded("LibreTranslate", call, texts,
                    batch=capabilities("libretranslate")["batch"], log=log)


# ---------- عقد الاستقرار ----------

def _guarded(name, call, texts, batch=1, log=None):
    """بينادي محرك ويضمن إن اللي رجع بنفس عدد السطور اللي اتبعتت.

    لو المحرك رجّع عدد مختلف، الدفعة بتتقسّم نصين وتتعاد (مرة ورا مرة لحد
    سطر واحد). لو سطر واحد لوحده رجع عدد غلط، ده خطأ بنقوله — مش بنكمّل ولا
    بنقصّ ولا بنحط سطور فاضية عشان العدد يظبط.
    """
    texts = list(texts)
    if not texts:
        return []

    def run(chunk):
        result = call(list(chunk))
        if result is not None and len(result) == len(chunk):
            return ["" if item is None else str(item) for item in result]
        got = 0 if result is None else len(result)
        if len(chunk) == 1:
            raise EngineError("%s returned %d lines for 1" % (name, got))
        if log:
            log("%s returned %d lines for %d - splitting the batch and retrying"
                % (name, got, len(chunk)))
        middle = len(chunk) // 2
        return run(chunk[:middle]) + run(chunk[middle:])

    size = max(1, int(batch or 1))
    output = []
    for index in range(0, len(texts), size):
        output.extend(run(texts[index:index + size]))
    if len(output) != len(texts):
        raise EngineError("%s returned %d lines for %d" % (name, len(output), len(texts)))
    return output


# ---------- التغطية ----------

def coverage(engine, src, dst):
    """هل المحرك ده بيغطي الزوج المطلوب؟ بيرجع (الحالة, ملاحظة).

    ok       عارفين إنه بيغطي
    pivot    بيغطي بس عن طريق لغة وسيطة
    no       عارفين إنه مش بيغطي — الواجهة لازم تحذّر قبل ما المستخدم يبدأ
    provider المزوّد هو اللي بيقرر، إحنا مش بنقول حاجة من عندنا
    """
    engine = str(engine or "").lower()
    src = str(src or "").lower()
    dst = str(dst or "").lower()
    spec = ENGINE_SPECS.get(engine)
    if spec is None:
        return "no", ""
    if not src or not dst or src == dst:
        return "ok", ""
    if spec["kind"] == "offline":
        pairs = route(src, dst)
        if len(pairs) == 1:
            return "ok", ""
        if len(pairs) == 2:
            return "pivot", "via English"
        return "no", ""
    if spec["kind"] == "local_model":
        languages = (MODEL_PINS.get(engine) or {}).get("languages")
        if languages is None:
            return "provider", ""
        if src in languages and dst in languages:
            return "ok", ""
        return "no", ""
    return "provider", ""


def engine_choices(src, dst, settings=None):
    """قايمة المحركات المتاحة دلوقتي مع تغطيتها للزوج المختار، للواجهة."""
    settings = settings or {}
    names = list(ENGINES)
    for name, setting in SETTING_KEYS.items():
        if str(settings.get(setting) or "").strip():
            names.append(name)
    rows = []
    for name in names:
        if name not in ENGINE_SPECS:
            continue
        status, note = coverage(name, src, dst)
        rows.append({"name": name, "label": ENGINE_LABEL[name],
                     "status": status, "note": note, "paid": is_paid(name)})
    return rows


# ---------- ربط كل محرك بدالته ----------

def _call_argos(texts, ctx):
    return translate_texts(ctx["models_dir"], ctx["src"], ctx["dst"], texts,
                           progress=ctx["progress"], cancel=ctx["cancel"])


def _call_mymemory(texts, ctx):
    return mymemory_translate(texts, ctx["src"], ctx["dst"], progress=ctx["progress"],
                              cancel=ctx["cancel"], log=ctx["log"])


def _call_google(texts, ctx):
    return google_translate(texts, ctx["src"], ctx["dst"], progress=ctx["progress"],
                            cancel=ctx["cancel"], log=ctx["log"])


def _call_deepl(texts, ctx):
    return deepl_translate(texts, ctx["src"], ctx["dst"], progress=ctx["progress"],
                           cancel=ctx["cancel"], log=ctx["log"])


def _call_google_cloud(texts, ctx):
    return google_cloud_translate(texts, ctx["src"], ctx["dst"], progress=ctx["progress"],
                                  cancel=ctx["cancel"], log=ctx["log"])


def _call_libretranslate(texts, ctx):
    return libretranslate_translate(texts, ctx["src"], ctx["dst"],
                                    progress=ctx["progress"], cancel=ctx["cancel"],
                                    log=ctx["log"])


def _call_hymt(texts, ctx):
    return _local_model_translate("hymt", texts, ctx["src"], ctx["dst"],
                                  progress=ctx["progress"], cancel=ctx["cancel"],
                                  log=ctx["log"], models_dir=ctx["models_dir"],
                                  instruction=ctx.get("instruction", ""),
                                  neighbours=ctx.get("neighbours"))


def _call_index(texts, ctx):
    return _local_model_translate("index", texts, ctx["src"], ctx["dst"],
                                  progress=ctx["progress"], cancel=ctx["cancel"],
                                  log=ctx["log"], models_dir=ctx["models_dir"],
                                  instruction=ctx.get("instruction", ""),
                                  neighbours=ctx.get("neighbours"))


ENGINE_CALLS = {"argos": _call_argos, "mymemory": _call_mymemory,
                "google": _call_google, "deepl": _call_deepl,
                "google_cloud": _call_google_cloud,
                "libretranslate": _call_libretranslate,
                "hymt": _call_hymt, "index": _call_index}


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
