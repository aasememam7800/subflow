# -*- coding: utf-8 -*-
"""الحد الفاصل بين الواجهة الجديدة (PySide6) والمحرك.

الواجهة الجديدة ما تستوردش video_clean مباشرة، بتستورد الملف ده بس. كده لو اتغيّر
شكل المحرك الداخلي (أو اتنقل لملف تاني) بنعدّل هنا بس وما نلمسش الواجهة.
المحرك نفسه (process_one وغيره) مش بيتغيّر: بنناديه زي ما تاب التفريغ في Tk بيناديه.
"""
import os
import threading
import traceback

import sys as _sys
import threading

import exports as _exports
import i18n as _i18n
import video_clean as _vc
import subtitles as _subtitles
import qc as _qc
import tm as _tm
import translate as _translate
import project as _project
import langs as _langs
import tighten as _tighten

APP_VERSION = _vc.APP_VERSION
Cancelled = _vc.Cancelled
QUALITIES = list(_vc.QUALITIES)
DEVICES = list(_vc.DEVICES)
LANGUAGES = list(_vc.LANGUAGES)
INPUT_EXTS = tuple(_vc.INPUT_EXTS)


def new_job():
    """نفس شكل job اللي المحرك مستنيه: {"cancel": Event, "proc": None}."""
    return {"cancel": threading.Event(), "proc": None}


def process_one(video, settings, job, on_status, on_progress):
    return _vc.process_one(video, settings, job, on_status, on_progress)


def friendly_error(error):
    return _vc.friendly_error(error)


def render(value):
    """رسالة المحرك المؤجلة (مفتاح + معاملات) → نص باللغة الحالية."""
    return _vc.render(value)


def log(text):
    _vc.log(text)


def log_exception(note):
    _vc.log(note + "\n" + traceback.format_exc())


def start_log():
    _vc.start_log()
    try:
        _vc.diag.set_sink(_vc.log)
    except Exception:
        pass


def run_log_path():
    return _vc.RUN_LOG or ""


def logs_dir():
    return _vc.LOGS_DIR


def output_dir():
    return _vc.OUT_DIR


def load_settings():
    settings = _vc.load_settings()
    try:
        settings.setdefault("font_scale", 100)
        settings.setdefault("glossary_text", "")
        settings.setdefault("corrections_text", "")
        # تمريرة جودة القراءة: مقفولة افتراضيًا، والسلوك القديم هو اللي بيحصل
        settings.setdefault("reading_pass", False)
        settings.setdefault("model_by_language", False)
        settings.setdefault("skip_silence", False)
        # محرك جوجل غير الرسمي محتاج اختيار صريح، والافتراضي مقفول
        settings.setdefault("allow_unofficial_engines", False)
        # المفاتيح بتتجاب من الـCredential Manager في الذاكرة بس، والملف بيفضل نضيف
        for field, value in load_keys(settings).items():
            if value:
                settings[field] = value
    except Exception:
        log_exception("load_settings: could not add font_scale/keys")
    return settings


def save_settings(settings):
    """بيحفظ الإعدادات على القرص، من غير أي مفتاح محفوظ في الـCredential Manager.

    من غير الحجب ده، القيم المحقونة في الذاكرة كانت هتتكتب plaintext في الملف
    وتلغي فايدة keyring من غير ما حد ياخد باله.
    """
    data = dict(settings)
    store = _keyring()
    if store is not None:
        for field in KEY_FIELDS:
            value = str(data.get(field) or "")
            if not value:
                continue
            try:
                stored = store.get_password(KEYRING_SERVICE, field) or ""
            except Exception:
                stored = ""
            if stored == value:
                data[field] = ""
    return _vc.save_settings(data)


def claim_session():
    """نفس قفل النسخة الواحدة بتاع تطبيق Tk، فمفيش نسختين (Tk وQt) يشتغلوا مع بعض.

    لو نسخة تانية شغالة بترفع نافذتها وبنرجّع False. ولو مش أصحاب الجلسة
    مش بنكتب الإعدادات (نفس سلوك Tk بالظبط).
    """
    owner = bool(_vc.acquire_single_instance())
    _vc._OWNS_SETTINGS[0] = owner
    return owner


def other_window_pid():
    """رقم العملية للنسخة اللي ماسكة الجلسة، أو 0 لو مفيش."""
    try:
        return int(_vc._live_subflow_pid() or 0)
    except Exception:
        return 0


def raise_other_window():
    """بيحاول يجيب نافذة النسخة التانية قدام المستخدم. بيرجّع True لو نجح.

    على غير ويندوز بيرجّع False من غير ما يرمي أي استثناء.
    """
    try:
        pid = other_window_pid()
        if not pid:
            return False
        hwnd = _vc._find_window_for_pid(pid)
        return bool(hwnd) and bool(_vc._raise_window(hwnd))
    except Exception:
        log_exception("raise_other_window failed")
        return False


def session_lost():
    """النسخة دي كانت صاحبة الجلسة وبقت مش صاحبتها: لازم تقفل نفسها."""
    try:
        return bool(_vc.session_lost())
    except Exception:
        return False


def open_folder(path):
    _vc.open_folder_path(path)


def reveal(path):
    """بيفتح فولدر الملف (أو الفولدر نفسه)."""
    target = path if os.path.isdir(path) else os.path.dirname(path)
    _vc.open_folder_path(target or path)


def run_cli_mode(argv):
    """جوّه الـexe: --pip و--demucs و--ffsubsync بتشتغل جوّه نفس الملف التنفيذي (مش بتفتح واجهة)."""
    return _vc.run_cli_mode(argv)


# ---------- الترجمة ----------
def translate_languages():
    return list(_vc.TRANSLATE_LANGS)


def translate_offline_available(src, dst):
    """هل Argos عنده مسار للزوج ده؟ مسارات الأوفلاين محدودة بعدد الحزم."""
    try:
        return bool(_translate.route(src, dst))
    except Exception:
        log_exception("translate_offline_available failed")
        return False


def translate_engines(settings=None):
    """المحركات المتاحة دلوقتي: المجانية الأول، وبعدها المدفوعة لو المستخدم حط مفتاح.

    القاعدة: المجاني هو الافتراضي، والمدفوع اختياري — مش شرط لتشغيل البرنامج.
    """
    names = list(_translate.ENGINES)
    keys = settings or {}
    if str(keys.get("deepl_key") or "").strip():
        names.append("deepl")
    if str(keys.get("google_cloud_key") or "").strip():
        names.append("google_cloud")
    rows = [(_translate.ENGINE_LABEL[name], name) for name in names]
    if len(rows) > 1:
        rows.insert(0, ("تلقائي (الأفضل المتاح)", "auto"))
    return rows


def translate_engine_choices(src, dst, settings=None):
    """كل محرك متاح مع تغطيته للزوج المختار: [{name, label, status, note}]."""
    try:
        return _translate.engine_choices(src, dst, settings or {})
    except Exception:
        log_exception("translate_engine_choices failed")
        return []


def translate_coverage(name, src, dst):
    """(الحالة, ملاحظة) لتغطية محرك للزوج المختار.

    ok / pivot / no / provider — الواجهة بتستخدمها عشان تحذّر قبل البدء بدل
    ما الترجمة تفشل بعد ما المستخدم يستنى.
    """
    try:
        return _translate.coverage(name, src, dst)
    except Exception:
        log_exception("translate_coverage failed")
        return "no", ""


def local_model_engines():
    """المحركات اللي بتشغّل موديل محلي على سيرفر llama.cpp."""
    return list(_translate.LOCAL_MODEL_ENGINES)


def local_model_mb(name):
    return _translate.local_model_mb(name)


def local_model_ready(name):
    return _translate.local_model_ready(_vc.MODELS_DIR, name)


def download_local_model(name, progress=None, cancel=None):
    """بينزّل موديل محلي ومشغّله، ويتأكد من بصمة الاتنين. بيرجع مسار الموديل.

    خطوة واحدة من الواجهة: مفيش أي حاجة المستخدم يعملها بإيده بعدها.
    """
    path = _translate.download_model(_vc.MODELS_DIR, name, progress=progress, cancel=cancel)
    try:
        import localmodel
        localmodel.install_runtime(_vc.APP_DATA, cancel=cancel)
    except Exception:
        log_exception("installing the local runtime failed")
        raise
    return path


def local_server_ready(name=""):
    """هل سيرفر llama.cpp المحلي شغال للمحرك ده؟"""
    return _translate.local_server_ready(name or None)


def local_engine_stop():
    """بيقفل سيرفرات المحرك المحلي (وقت الخروج أو بعد انهيار)."""
    try:
        import localmodel
        localmodel.stop_all()
    except Exception:
        log_exception("stopping the local engine failed")


def translate_engine_paid(name):
    """هل المحرك ده خدمة مدفوعة اختيارية؟ (الواجهة بتحط عليها علامة)"""
    return _translate.is_paid(name)


def engine_capabilities(name):
    """قدرات المحرك: سياق/قاموس/صيغة مخاطبة/حجم دفعة."""
    return _translate.capabilities(name)


def default_engine():
    return _translate.DEFAULT_ENGINE


def unofficial_allowed():
    """هل محرك جوجل غير الرسمي متفعّل باختيار صريح؟"""
    return _translate.unofficial_allowed()


def set_unofficial_allowed(allowed):
    """يفعّل أو يقفل جوجل غير الرسمي (الاختيار بيتحفظ في الإعدادات)."""
    return _translate.set_unofficial_allowed(allowed)


KEYRING_SERVICE = "SubFlow"
KEY_FIELDS = ("deepl_key", "google_cloud_key")


def _keyring():
    """keyring لو متاح، وإلا None. مفيش استثناء بيطلع للمستخدم."""
    try:
        import keyring
        keyring.get_keyring()
        return keyring
    except Exception:
        return None


def load_keys(settings):
    """مفاتيح الـAPI: من Windows Credential Manager الأول، وبعدها من ملف الإعدادات.

    الترتيب ده بيخلّي النسخ القديمة اللي فيها مفاتيح في الملف شغالة، وفي نفس الوقت
    أي مفتاح جديد مابيتكتبش في الملف.
    """
    store = _keyring()
    values = {}
    for field in KEY_FIELDS:
        file_value = str(settings.get(field) or "")
        stored = ""
        if store is not None:
            try:
                stored = store.get_password(KEYRING_SERVICE, field) or ""
            except Exception:
                stored = ""
        if file_value:
            # قيمة في الملف معناها آخر حفظ مقدرش يوصل للـkeyring، فهي الأحدث
            values[field] = file_value
            if store is not None and stored != file_value:
                try:
                    store.set_password(KEYRING_SERVICE, field, file_value)
                    log("Moved %s from the settings file into Credential Manager" % field)
                except Exception:
                    log_exception("could not move %s into Credential Manager" % field)
            continue
        values[field] = stored
    return values


def save_key(field, value):
    """بيحفظ مفتاح في الـCredential Manager. بيرجّع False لو keyring مش متاح."""
    store = _keyring()
    if store is None:
        return False
    try:
        if value:
            store.set_password(KEYRING_SERVICE, field, value)
        else:
            try:
                store.delete_password(KEYRING_SERVICE, field)
            except Exception:
                pass
        return True
    except Exception:
        log_exception("save_key failed")
        return False


def keys_in_keyring():
    return _keyring() is not None


def configure_keys(settings):
    keys = load_keys(settings)
    # عنوان LibreTranslate وعنوان سيرفر llama.cpp مش أسرار، فبيتحفظوا في الإعدادات
    _translate.configure({"deepl": keys.get("deepl_key"),
                          "google_cloud": keys.get("google_cloud_key"),
                          "libretranslate_url": settings.get("libretranslate_url"),
                          "libretranslate_key": keys.get("libretranslate_key"),
                          "llama_server": settings.get("llama_server_url"),
                          # المحرك المحلي: مجلد البيانات والموديلات والسيرفر
                          "app_data": _vc.APP_DATA,
                          "models_dir": _vc.MODELS_DIR})


def translate_missing(src, dst):
    """حزم Argos الناقصة للزوج ده (قايمة فاضية = جاهز)."""
    return list(_translate.missing(_vc.MODELS_DIR, src, dst))


def translate_model_mb(pairs):
    return _translate.total_size_mb(pairs)


def install_model(pair, progress, cancel):
    _translate.install(_vc.MODELS_DIR, pair, progress=progress, cancel=cancel)


def clean_rows(rows):
    """تنضيف سطور الترجمة (تكرار الوصف الصوتي، سطور فاضية، أقواس مقطوعة)."""
    return _subtitles.clean_rows(rows)


def parse_glossary(text):
    return _translate.parse_glossary(text)


def parse_corrections(text):
    return _translate.parse_corrections(text)


_TM_HANDLE = []


def memory_path():
    """مسار ملف ذاكرة الترجمة (نفس المكان اللي tm_memory بيفتحه)."""
    return os.path.join(_vc.APP_DATA, "tm.sqlite")


def tm_memory():
    """Translation Memory على القرص. لو فتحها فشل، الميزة تتعطّل والترجمة تكمل."""
    if not _TM_HANDLE:
        try:
            _TM_HANDLE.append(_tm.open_memory(memory_path()))
        except Exception:
            log_exception("translation memory could not open")
            _TM_HANDLE.append(None)
    return _TM_HANDLE[0]


def tm_stats():
    memory = tm_memory()
    return memory.stats() if memory is not None else {"entries": 0}


def quality_pass(rows, family, settings=None, target=""):
    """تمريرة جودة القراءة (مقفولة افتراضيًا).

    بترجّع (السطور, مسار تقرير CSV أو ""). لو المفتاح مقفول بترجّع السطور زي ما هي،
    فأي عطل فيها ما يقدرش يوقف خط الإنتاج.
    """
    settings = settings or {}
    if not settings.get("reading_pass"):
        return rows, ""
    try:
        fixed, report = _qc.fix(rows, family)
    except Exception:
        log_exception("Reading pass failed, keeping the lines as they are")
        return rows, ""
    if not report:
        return rows, ""
    summary = _qc.stats(report)
    path = ""
    try:
        base = os.path.splitext(target)[0] if target else os.path.join(_vc.OUT_DIR, "reading-pass")
        path = _qc.write_report(base + "_quality.csv", report)
    except Exception:
        log_exception("Reading pass: could not write the report")
    _vc.log("Reading pass: %d card(s), %d changed (%d split, %d fixed, %d dropped), %d fast"
            % (summary["cards"], summary["changed"], summary["split"],
               summary["fixed"], summary["dropped"], summary.get("fast", 0)))
    return fixed, path


def translate_file(path, src, dst, engine, progress, cancel, on_engine=None, glossary=None,
                   corrections=None, quality=False, content="", instruction="",
                   tighten=False):
    """نفس خطوات تاب الترجمة في Tk: قراءة، ترجمة، إعادة تقطيع، كتابة. بيرجّع (المسار، عدد السطور).

    لو المحرك "auto" بيجرّب المحركات بالترتيب، وبيبلّغ اللي نجح عن طريق on_engine.
    """
    rows = _subtitles.read_subs(path)
    if not rows:
        raise RuntimeError(_i18n.t("No subtitle lines in this file."))
    rows, _mapping, stats = _subtitles.clean_rows(rows)
    if stats["dropped_repeat"] or stats["dropped_empty"] or stats["fixed_brackets"]:
        _vc.log("Cleaned before translating: kept %d, dropped %d repeated description(s), "
                "%d empty, fixed %d bracket(s)" % (stats["kept"], stats["dropped_repeat"],
                                                   stats["dropped_empty"], stats["fixed_brackets"]))
    if not rows:
        raise RuntimeError(_i18n.t("No subtitle lines in this file."))
    # الأسماء بتحول لرموز قبل الترجمة، وبترجع بعدها — وبنتحقق إن كل رمز رجع
    protected = {}
    if glossary:
        guarded = []
        for start, end, text in rows:
            value, mapping = _translate.protect_names(text, glossary)
            if mapping:
                protected[len(guarded)] = mapping
            guarded.append([start, end, value])
        rows = guarded
    auto = str(engine or "").lower() in ("auto", "")
    memory = tm_memory()
    hits = {}
    if memory is not None and not auto:
        # المحرك الصريح بس هو اللي بنقرا منه الذاكرة: الخلط بين محركين في ملف واحد
        # بيطلّع ترجمة بأساليب مختلفة في نفس الملف.
        pending = []
        for index, row in enumerate(rows):
            known = memory.get(row[2], engine)
            if known:
                hits[index] = known
            else:
                pending.append(index)
        if hits:
            _vc.log("Translation memory: %d of %d line(s) came from earlier runs" % (len(hits), len(rows)))
        rows_for_engine = [rows[index] for index in pending]
    else:
        pending = list(range(len(rows)))
        rows_for_engine = rows

    if not rows_for_engine:
        result = []
        used = engine
    elif auto:
        result, used, failures = _translate.translate_rows_with_fallback(
            _vc.MODELS_DIR, src, dst, rows_for_engine, engine="auto",
            progress=progress, cancel=cancel, log=_vc.log,
            instruction=instruction, glossary=glossary)
        _vc.log("Translation used %s%s" % (
            used, ("; skipped: " + ", ".join("%s (%s)" % pair for pair in failures)) if failures else ""))
        if on_engine:
            try:
                on_engine(used)
            except Exception:
                log_exception("on_engine failed")
    else:
        result = _translate.translate_rows(_vc.MODELS_DIR, src, dst, rows_for_engine, engine=engine,
                                           progress=progress, cancel=cancel, log=_vc.log,
                                           instruction=instruction, glossary=glossary)
        used = engine

    engine_result = result
    if hits:
        result = _tm.merge_rows(rows, pending, engine_result, hits)

    if memory is not None and engine_result:
        try:
            stored = 0
            for index, translated in zip(pending, engine_result):
                if index < len(rows) and memory.put(rows[index][2], translated[2], used):
                    stored += 1
            if stored:
                _vc.log("Translation memory: stored %d new line(s)" % stored)
        except Exception:
            log_exception("translation memory store failed")

    if protected:
        missing = 0
        for index, mapping in protected.items():
            if index < len(result):
                value, lost = _translate.restore_names(result[index][2], mapping)
                result[index][2] = value
                missing += lost
        if missing:
            _vc.log("Glossary: %d placeholder(s) did not come back from the engine" % missing)
    if corrections:
        applied = 0
        for row in result:
            row[2], count = _translate.apply_corrections(row[2], corrections)
            applied += count
        if applied:
            _vc.log("Corrections: %d replacement(s) after translating" % applied)
    family = _subtitles.family_for(dst)
    plan = _langs.plan(src, dst, content or _langs.DEFAULT_CONTENT)
    shorten_report = None
    if tighten:
        # اختياري ومقفول افتراضيًا: بيقصّر السطور اللي فوق حد القراءة بس، ولو
        # المحرك ما يقدرش يعيد الصياغة بنكمّل بالترجمة زي ما هي
        try:
            result, shorten_report = shorten_rows(result, plan, used, instruction=instruction)
            _vc.log("Shortened %d of %d dense line(s)" % (shorten_report["shortened"],
                                                          shorten_report["targets"]))
        except Exception as error:
            _vc.log("Shortening was skipped: %s" % error)
    # نوع المحتوى بيحدد شكل السطر (طوله وسرعة قراءته) من طبقة اللغة
    result = _langs.reflow(result, plan)
    name = os.path.splitext(os.path.basename(path))[0]
    target = _vc.unique_path(os.path.join(_vc.OUT_DIR, "%s_%s.srt" % (name, dst)))
    os.makedirs(_vc.OUT_DIR, exist_ok=True)
    if quality:
        result, _report = quality_pass(result, family, {"reading_pass": True}, target)
    _subtitles.write_srt(target, result)
    return target, len(result)


def friendly_engine_error(engine, error):
    return _vc.friendly_engine_error(engine, error)


def download_reason(error):
    return _vc.download_reason(error)


# ---------- الحرق ----------
def burn_colors():
    return list(_vc.COLORS)


def burn_positions():
    return list(_vc.POSITIONS)


def burn_fonts():
    return list(_vc.FONT_CHOICES)


def burn_style(font_size, color_label, position, outline, font=""):
    hex_color = dict(_vc.COLORS).get(color_label, "#FFFFFF")
    return _vc.burn_style(font_size, hex_color, position, outline, font or "Arial")


def burn(video, srt, job, on_status, style, top=False):
    """top=True بتحط الترجمة فوق: المحرك بيعملها بعلامة {\an8} جوه كل سطر."""
    return _vc.burn_subs(video, srt, job, on_status, style, top=bool(top))

def has_video_stream(video):
    """فيه مسار فيديو فعلي؟ (نفس سؤال المحرك، عشان الخطوة التلقائية تعرف تتخطى الحرق لملف صوت)."""
    try:
        return bool(_vc.has_video_stream(video))
    except Exception:
        log_exception("has_video_stream failed")
        return False


def detected_language():
    """آخر لغة اتكشفت في التفريغ (المحرك بيحطها لما يفرّغ ملف)."""
    return str(getattr(_vc, "LAST_DETECTED", "") or "")


def current_family(settings, srt_path=""):
    """عائلة اللغة: من لغة التفريغ، ولو تلقائي من اللي اتكشفت، وإلا من نص الملف."""
    language = str((settings or {}).get("language") or "auto")
    if language == "auto":
        language = detected_language()
    if language:
        return _vc.family_from_language(language)
    if srt_path:
        return _vc.family_from_srt(srt_path)
    return "arabic"


def auto_style(settings, srt_path=""):
    """ستايل الحرق من إعدادات تبويب الحرق، بخط مناسب للغة النص اللي بيتحرق."""
    settings = settings or {}
    if srt_path and os.path.exists(srt_path):
        family = _vc.family_from_srt(srt_path)
    else:
        family = current_family(settings)
    font = settings.get("font_name") or _subtitles.font_for(family)
    return _vc.burn_style(settings.get("font_size", 22),
                          dict(_vc.COLORS).get(settings.get("font_color", "White"), "#FFFFFF"),
                          settings.get("position", "Bottom"),
                          settings.get("outline", 2), font=font)


AUTO_NOTE_TIDY = "tidy"
AUTO_NOTE_TRANSLATE = "translate"
AUTO_NOTE_MODEL = "model"
AUTO_NOTE_NO_VIDEO = "no_video"
AUTO_NOTE_BURN = "burn"


def auto_after(video, srt, settings, on_status, job=None, progress=None):
    """الخطوات اللي بعد التفريغ لما «الخطوات الجاية» شغالة: ترتيب السطور، ترجمة، حرق.

    نفس ترتيب تاب التفريغ في Tk: الترتيب بيحصل دايمًا، والترجمة والحرق بس لو
    auto_flow شغال. بيرجّع قاموس فيه الملفات اللي اتطلعت وملاحظات اللي اتخطى:
    {"srt", "lines", "translated", "burned", "notes": [...]}.
    """
    settings = settings or {}
    job = job or new_job()
    cancel = job.get("cancel") or threading.Event()
    on_status = on_status or (lambda text: None)
    progress = progress or (lambda *args: None)
    out = {"srt": srt, "lines": 0, "translated": "", "burned": "", "notes": []}

    family = current_family(settings, srt)
    try:
        rows = _subtitles.read_subs(srt)
        fixed = _subtitles.reflow(_subtitles.fix_timings(rows), family)
        # بعد التفريغ: تمريرة جودة القراءة (مقفولة افتراضيًا)
        fixed, _report = quality_pass(fixed, family, settings, srt)
        _subtitles.write_srt(srt, fixed)
        out["lines"] = len(fixed)
        _vc.log("Automatic tidy: %d lines" % len(fixed))
    except _vc.Cancelled:
        raise
    except Exception:
        log_exception("Automatic tidy failed")
        out["notes"].append(AUTO_NOTE_TIDY)

    if not settings.get("auto_flow"):
        return out

    target = str(settings.get("auto_translate_to") or "off")
    source = detected_language() or str(settings.get("language") or "ar")
    if source == "auto":
        source = detected_language() or "ar"
    engine_name = settings.get("translate_engine") or _translate.DEFAULT_ENGINE
    if target and target != "off" and target != source:
        configure_keys(settings)
        pairs = _translate.route(source, target) if engine_name == "argos" else ["direct"]
        missing = _translate.missing(_vc.MODELS_DIR, source, target) if engine_name == "argos" else []
        if not pairs or missing:
            _vc.log("Automatic translation skipped, missing models: "
                    + ", ".join(missing or ["none"]))
            out["notes"].append(AUTO_NOTE_MODEL)
        else:
            on_status(_i18n.t("Translating..."))
            try:
                translated, _count = translate_file(srt, source, target, engine_name,
                                                    progress, cancel,
                                                    quality=bool(settings.get("reading_pass")))
                srt = translated
                out["srt"] = translated
                out["translated"] = translated
            except _vc.Cancelled:
                raise
            except Exception:
                log_exception("Automatic translation failed")
                out["notes"].append(AUTO_NOTE_TRANSLATE)

    if not has_video_stream(video):
        _vc.log("Audio input - skipping the burn step")
        out["notes"].append(AUTO_NOTE_NO_VIDEO)
        return out
    if settings.get("auto_burn", True):
        on_status(_i18n.t("Burning the subtitles into the video (re-encode, takes time)"))
        try:
            out["burned"] = burn(video, srt, job, on_status, auto_style(settings, srt),
                                 top=str(settings.get("position", "Bottom")).lower() == "top")
            _vc.log("Burning finished: " + out["burned"])
        except _vc.Cancelled:
            raise
        except Exception:
            log_exception("Automatic burning failed")
            out["notes"].append(AUTO_NOTE_BURN)
    return out


# ---------- فحص الأدوات ----------
# قايمة الحزم بتيجي من firstrun.REQUIRED نفسها، عشان صفحة الفحص وتاب التثبيت في Tk
# ما يقدروش يختلفوا على «إيه الناقص».
_REQUIRED_KEYS = {"faster_whisper": "whisper", "pysubs2": "subs", "tkinterdnd2": "dnd",
                  "ctranslate2": "ctranslate2", "sentencepiece": "sentencepiece",
                  "fpdf": "pdf", "arabic_reshaper": "arabic", "bidi": "bidi"}

CHECK_ROWS = ("python", "ffmpeg", "whisper", "dnd", "subs", "ctranslate2", "sentencepiece",
              "pdf", "arabic", "bidi", "demucs", "ffsubsync", "subtitle", "models",
              "translation")


def required_packages():
    """(الموديول، اسم الحزمة) لكل حاجة firstrun بيسطّبها. مصدر واحد للحقيقة."""
    return [(module, package) for module, package, _needed in _vc.firstrun.REQUIRED]


def required_key(module):
    return _REQUIRED_KEYS.get(module, module)


def _module_ok(name):
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def check_status():
    """حالة كل أداة: [{key, label, value, state}] وstate: ok / missing / optional."""
    rows = []

    def add(key, label, value, state):
        rows.append({"key": key, "label": label, "value": value, "state": state})

    version = _sys.version.split()[0]
    python_ok = _vc.FROZEN or _sys.version_info[:2] == (3, 11)
    add("python", "Python 3.11", version, "ok" if python_ok else "warn")

    ffmpeg = _vc.tool_path("ffmpeg")
    add("ffmpeg", "ffmpeg", ffmpeg or _i18n.t("not in PATH"), "ok" if ffmpeg else "missing")

    # كل حزمة من firstrun، بنفس القايمة اللي التسطيب بيستخدمها
    for module, package in required_packages():
        ok = _module_ok(module)
        add(required_key(module), package,
            _i18n.t("installed") if ok else _i18n.t("not installed"),
            "ok" if ok else "missing")

    demucs = demucs_available()
    add("demucs", "demucs", _i18n.t("installed") if demucs else _i18n.t("not installed"),
        "ok" if demucs else "optional")

    try:
        sync_ok = bool(_vc.ffsubsync_available())
    except Exception:
        sync_ok = False
    add("ffsubsync", "ffsubsync", _i18n.t("installed") if sync_ok else _i18n.t("not installed"),
        "ok" if sync_ok else "optional")

    try:
        editor = _vc.find_subtitle_edit()
    except Exception:
        editor = ""
    add("subtitle", "Subtitle Edit", editor or _i18n.t("not in PATH"),
        "ok" if editor else "optional")

    # صف موديلات التفريغ: موديلات whisper نفسها (كاش HuggingFace) مش حزم الترجمة
    cached = [name for name in model_sizes() if model_cached(name)]
    add("models", _i18n.t("Transcription models"),
        ", ".join(sorted(cached)) if cached else _i18n.t("none downloaded"),
        "ok" if cached else "optional")

    # صف منفصل وبعنوانه الصح: موديلات الترجمة (Argos)
    try:
        translation = ([name for name in os.listdir(_vc.MODELS_DIR)]
                       if os.path.isdir(_vc.MODELS_DIR) else [])
    except Exception:
        translation = []
    add("translation", _i18n.t("Translation models"),
        ", ".join(sorted(translation)[:4]) if translation else _i18n.t("none downloaded"),
        "ok" if translation else "optional")
    return rows


def missing_packages():
    """حزم pip الناقصة من قايمة firstrun نفسها (ffmpeg مش منهم: مش بيتسطّب بـpip)."""
    return [package for module, package in required_packages() if not _module_ok(module)]


def fix_missing(progress=None, cancel=None):
    """يثبّت الناقص المطلوب بس. بيرجّع نص آخر سطرين من pip."""
    packages = missing_packages()
    if not packages:
        return ""
    if _vc.FROZEN:
        raise RuntimeError(_i18n.t("This version comes with its tools inside it, so there is nothing to install here. "
                                   "Use the normal setup.bat version if a tool is missing."))
    command = [_vc.console_python(), "-m", "pip", "install", "--disable-pip-version-check"] + packages
    _vc.log("Installing: " + " ".join(packages))
    job = {"cancel": cancel or threading.Event(), "proc": None}
    output = _vc.run_cmd(command, job, on_line=(lambda line: progress(str(line).strip()) if progress else None))
    tail = [line for line in str(output or "").strip().splitlines() if line.strip()][-2:]
    return " | ".join(tail)


# ---------- حزمة فصل الموسيقى (demucs) ----------
_MUSIC_PACK = [None]


def demucs_available():
    try:
        return bool(_vc.demucs_available())
    except Exception:
        return False


def music_pack():
    """نفس كائن musicpack.MusicPack بتاع تاب الفحص في Tk، واحد بس في النسخة."""
    if _MUSIC_PACK[0] is None:
        _MUSIC_PACK[0] = _vc.musicpack.MusicPack(
            _vc.APP_DATA, _vc.console_python(), frozen=_vc.FROZEN,
            demucs_cmd=_vc.demucs_command, log=_vc.log,
            on_change=lambda phase, detail="": None,
            available=_vc.demucs_available)
    return _MUSIC_PACK[0]


def musicpack_state():
    """ready / model-missing / missing"""
    try:
        return music_pack().state()
    except Exception:
        return "missing"


def musicpack_busy():
    return bool(music_pack().busy())


def musicpack_elapsed():
    return int(music_pack().elapsed())


def musicpack_phase():
    pack = music_pack()
    return pack.phase, pack.detail


def musicpack_start(model_only=False):
    return bool(music_pack().start(model_only=bool(model_only)))


def musicpack_stop():
    music_pack().stop()


def musicpack_text(detail, seconds):
    return _vc.pack_text(detail, seconds)


def musicpack_failure(detail):
    return _vc.pack_failure(detail)


# ---------- محرر الترجمة ----------
def read_subs(path):
    """srt/ass → [[بداية، نهاية، نص], ...]"""
    return _subtitles.read_subs(path)


def save_subs(path, rows):
    """بيكتب الملف مع نسخة .bak، ويرجّع المسار اللي اتكتب فعلاً.

    ملف .ass مش بيتكتب فوقه نص SRT: زي محرر Tk، بنحفظ نسخة .srt جانبه ونرجّع
    مسارها، فالملف الأصلي ما بيتغيّرش. وقايمة فاضية بترفض الكتابة خالص، عشان
    «اختار الكل ثم امسح ثم احفظ» ما يكتبش ملف صفر فوق ترجمة المستخدم.
    """
    import shutil
    rows = [[float(row[0]), float(row[1]), str(row[2])] for row in rows]
    if not rows:
        raise RuntimeError(_i18n.t("There are no lines in this file."))
    target = str(path)
    if os.path.splitext(target)[1].lower() not in (".srt", ".vtt"):
        target = os.path.splitext(target)[0] + ".srt"
    if os.path.exists(target):
        try:
            shutil.copyfile(target, target + ".bak")
        except Exception:
            log_exception("Could not make a backup copy")
    _vc.write_srt_rows(target, rows)
    _vc.log("Saved: " + target)
    return target


def tidy_rows(rows, family=None):
    """يرتّب السطور: توقيتات متسقة، وكروت في حدود السطرين."""
    family = family or _subtitles.family_from_text(" ".join(str(row[2]) for row in rows[:40]))
    return _subtitles.reflow(_subtitles.fix_timings(rows), family)


def check_rows(rows, family=None):
    """فحص الجودة: بيرجّع قاموس بعدد كل نوع مشكلة."""
    family = family or _subtitles.family_from_text(" ".join(str(row[2]) for row in rows[:40]))
    counts = {}
    for note in _subtitles.issues(rows, family):
        counts[note["kind"]] = counts.get(note["kind"], 0) + 1
    counts["lines"] = len(rows)
    return counts


def family_for_text(text):
    return _subtitles.family_from_text(text)


def open_in_subtitle_edit(path):
    return _vc.open_path_in_subtitle_edit(path)


# ---------- قبل ما نبدأ: الموديل والمساحة ----------
def model_sizes():
    """حجم كل موديل تفريغ بالميجا (نفس أرقام المحرك)."""
    return dict(_vc.MODEL_SIZES_MB)


def model_cached(quality):
    """الموديل نزل خلاص على الجهاز؟"""
    try:
        return bool(_vc.model_cached(quality))
    except Exception:
        log_exception("model_cached failed")
        return False


def free_space_gb():
    try:
        import shutil
        return shutil.disk_usage(_vc.APP_DATA).free / (1024.0 ** 3)
    except Exception:
        log_exception("disk_usage failed")
        return 99.0


def quality_note(quality):
    """رسالة Tk نفسها: موديل كبير، أو أول تشغيل بينزّل الموديل. فاضية لما الموديل جاهز."""
    size = model_sizes().get(quality, 464)
    if quality == "large":
        return _i18n.t("The large model is about 2.9 GB to download and is slower than "
                       "the length of the video on a CPU. It is the most accurate for Arabic.")
    if not model_cached(quality):
        return _i18n.t("The first run downloads the model (about %d MB) and that download "
                       "cannot be cancelled. It stays on the PC after that.") % size
    return ""


def video_hours(path):
    """طول الفيديو بالساعات (صفر لو ffmpeg مش عارف يقراه)."""
    try:
        _size, duration = _vc.probe_video(path)
        return _vc.duration_seconds(duration) / 3600.0
    except Exception:
        log_exception("probe_video failed")
        return 0.0


def preflight(videos, settings):
    """حساب المساحة قبل التشغيل بنفس معادلة Tk: جيجا أساسي + الموديل لو مش منزّل +
    ساعة وربع لكل ساعة فيديو (مضروبة في 2.2 لو فصل الموسيقى شغال)."""
    settings = settings or {}
    quality = settings.get("quality", "small")
    cached = model_cached(quality)
    free = free_space_gb()
    hours = video_hours(videos[0]) if videos else 0.0
    factor = 2.2 if settings.get("demucs") else 1.0
    size_mb = model_sizes().get(quality, 464)
    model_gb = 0.0 if cached else size_mb / 1024.0
    needed = 1.0 + model_gb + hours * 1.2 * factor
    return {"free_gb": round(free, 1), "needed_gb": round(needed, 1),
            "model_mb": 0 if cached else size_mb, "model_cached": cached,
            "hours": round(hours, 2), "enough": free >= needed}

# ---------- آخر تشغيل (الفيديوهات اللي اتحرقت) ----------
def last_run():
    """الفيديوهات اللي اتحرقت في آخر تشغيل ولسه موجودة على الجهاز."""
    try:
        return list(_vc.lastrun.load(_vc.APP_DATA))
    except Exception:
        log_exception("last_run failed")
        return []


def save_last_run(paths):
    try:
        return bool(_vc.lastrun.save(_vc.APP_DATA, list(paths or [])))
    except Exception:
        log_exception("save_last_run failed")
        return False


def last_run_action(paths=None):
    """("open", ملف) لو واحد، ("folder", None) لو أكتر، ("none", None) لو مفيش."""
    items = last_run() if paths is None else list(paths)
    try:
        return _vc.lastrun.action(items)
    except Exception:
        log_exception("last_run_action failed")
        return ("none", None)

# ---------- المزامنة مع الصوت (ffsubsync) ----------
def sync_available():
    try:
        return bool(_vc.ffsubsync_available())
    except Exception:
        log_exception("ffsubsync_available failed")
        return False


def sync_reason():
    """ليه زرار المزامنة مقفول (نص فاضي = شغال)."""
    if sync_available():
        return ""
    if _vc.FROZEN:
        return _i18n.t("Syncing needs ffsubsync, and it is not part of this version. "
                       "The normal setup.bat version can install it.")
    return _i18n.t("Install ffsubsync first: py -3.11 -m pip install ffsubsync")


def sync_with_video(srt, video, on_status=None, cancel=None):
    """بيزامن الترجمة مع صوت الفيديو بـffsubsync، وبيرجّع ملف srt جديد جانب الأصلي.

    نفس أمر Tk بالظبط: جوّه الحزمة البرنامج بينده نفسه في وضع ffsubsync، وبره بينده
    python -m ffsubsync.ffsubsync.
    """
    reason = sync_reason()
    if reason:
        raise RuntimeError(reason)
    target = str(srt) + ".synced.srt"
    job = {"cancel": cancel or threading.Event(), "proc": None}
    if _vc.FROZEN:
        command = [_sys.executable, "--ffsubsync", video, "-i", srt, "-o", target]
    else:
        command = [_vc.console_python(), "-m", "ffsubsync.ffsubsync", video,
                   "-i", srt, "-o", target]
    if on_status:
        on_status(_i18n.t("Syncing the subtitles with the audio..."))
    _vc.log("Syncing: " + " ".join(command))
    _vc.run_cmd(command, job)
    if not os.path.exists(target):
        raise RuntimeError(_i18n.t("Sync failed") + ": no output file")
    _vc.log("Synced: " + target)
    return target

EXPORT_KINDS = ("vtt", "ass", "docx", "pdf")


def pdf_available():
    """مكتبة PDF متسطّبة؟ (fpdf2 + تشكيل العربي)"""
    try:
        return bool(_exports.pdf_available())
    except Exception:
        return False


def export_subs(path, kind):
    """srt/ass → vtt أو ass أو docx أو pdf في فولدر الناتج. بيرجّع (المسار، عدد السطور)."""
    kind = str(kind or "").lower()
    if kind not in EXPORT_KINDS:
        raise RuntimeError("unknown export format: %r" % kind)
    rows = _subtitles.read_subs(path)
    if not rows:
        raise RuntimeError(_i18n.t("No subtitle lines in this file."))
    base = os.path.splitext(os.path.basename(str(path)))[0]
    os.makedirs(_vc.OUT_DIR, exist_ok=True)
    target = _vc.unique_path(os.path.join(_vc.OUT_DIR, base + "." + kind))
    if kind == "vtt":
        _exports.write_vtt(target, rows)
    elif kind == "ass":
        _vc.write_ass_file(target, rows, _vc.load_settings())
    elif kind == "docx":
        _exports.write_docx(target, rows, title=base)
    else:
        if not pdf_available():
            raise RuntimeError(_i18n.t("PDF export needs one extra library (fpdf2) - run the setup again to install it"))
        _exports.write_pdf(target, rows, title=base)
    _vc.log("Exported: " + target)
    return target, len(rows)


def font_for_srt(path):
    """الخط المناسب للغة الترجمة (تلقائي) زي ما Tk بيعمل."""
    try:
        rows = _subtitles.read_subs(path)
        text = " ".join(str(row[2]) for row in rows[:60])
        return _subtitles.font_for(_subtitles.family_from_text(text))
    except Exception:
        return "Arial"

# ---------- المشروع (project.py) ----------
# الواجهة ما بتعرفش project.py: بتنادي من هنا. كل دالة بترجع (قيمة, سبب):
# سبب فاضي معناه نجاح، وسبب مكتوب معناه جملة تتعرض للمستخدم زي ما هي.
# كده أي خطأ في ملف المشروع بيوصل للواجهة كنص، مش استثناء بيوقع النافذة.
PROJECT_EXTENSION = _project.EXTENSION


def project_new(settings=None, output_dir=""):
    return _project.new(settings, output_dir)


def project_add_file(data, video="", srt="", lines=None):
    return _project.add_file(data, video, srt=srt, lines=lines)


def project_summary(data):
    return _project.summary(data)


def project_is_project_file(path):
    return _project.is_project_file(path)


def project_open(path):
    try:
        return _project.load(path), ""
    except _project.ProjectError as error:
        return None, str(error)
    except OSError as error:
        return None, "could not open the project: %s" % error


def project_save(data, path):
    try:
        return _project.save(data, path), ""
    except (_project.ProjectError, OSError) as error:
        return "", str(error)


def project_autosave_path(path):
    return _project.autosave_path(path)


def project_save_autosave(data, path):
    try:
        return _project.save_autosave(data, path), ""
    except (_project.ProjectError, OSError) as error:
        return "", str(error)


def project_discard_autosave(path):
    return _project.discard_autosave(path)


def project_newer_autosave(path):
    return _project.newer_autosave(path)


# ---------- طبقة اللغة (langs.py) ----------
# الواجهة بتسأل هنا: نوع المحتوى، ولهجات اللغة، وخطة الترجمة كاملة.


def content_types():
    return _langs.content_types()


def dialects_for(lang):
    return _langs.dialects_for(lang)


def default_dialect(lang):
    return _langs.default_dialect(lang)


def language_plan(source, target, content="", dialect="", engine=""):
    return _langs.plan(source, target, content or _langs.DEFAULT_CONTENT,
                       dialect, engine)


def dialect_instruction(plan):
    return _langs.dialect_instruction(plan)


def normalize_language_settings(settings):
    return _langs.normalize_settings(settings)


# ---------- تقصير السطور السريعة (اختياري) ----------


def shorten_rows(rows, plan, engine, instruction="", rewriter=None, log=None):
    """بيقصر السطور اللي فوق حد القراءة. بيرجع (الصفوف الجديدة, التقرير).

    مفيش حاجة بتتغير لو مفيش سطور فوق الحد. المحرك لازم يكون واحد بياخد سياق
    (hymt أو index)، وغير كده بترمي EngineError بجملة مفهومة.
    """
    limits = (plan or {}).get("limits") or _subtitles.limits_for("latin")
    call = rewriter or _translate.rewrite_rows
    report_log = log or _vc.log

    def run(items):
        return call(engine, items, instruction=instruction,
                    models_dir=_vc.MODELS_DIR, log=report_log)

    return _tighten.shorten(rows, limits, run, log=report_log)
