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
import translate as _translate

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
    return _vc.load_settings()


def save_settings(settings):
    _vc.save_settings(settings)


def claim_session():
    """نفس قفل النسخة الواحدة بتاع تطبيق Tk، فمفيش نسختين (Tk وQt) يشتغلوا مع بعض.

    لو نسخة تانية شغالة بترفع نافذتها وبنرجّع False. ولو مش أصحاب الجلسة
    مش بنكتب الإعدادات (نفس سلوك Tk بالظبط).
    """
    owner = bool(_vc.acquire_single_instance())
    _vc._OWNS_SETTINGS[0] = owner
    return owner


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


def translate_engines(settings=None):
    """المحركات المتاحة دلوقتي: Argos/MyMemory/(جوجل لو مسموح)/ومحركات الـAPI لو المفتاح موجود."""
    names = list(_translate.ENGINES)
    keys = settings or {}
    if str(keys.get("deepl_key") or "").strip():
        names.append("deepl")
    if str(keys.get("google_cloud_key") or "").strip():
        names.append("google_cloud")
    return [(_translate.ENGINE_LABEL[name], name) for name in names]


def default_engine():
    return _translate.DEFAULT_ENGINE


def configure_keys(settings):
    _translate.configure({"deepl": settings.get("deepl_key"),
                          "google_cloud": settings.get("google_cloud_key")})


def translate_missing(src, dst):
    """حزم Argos الناقصة للزوج ده (قايمة فاضية = جاهز)."""
    return list(_translate.missing(_vc.MODELS_DIR, src, dst))


def translate_model_mb(pairs):
    return _translate.total_size_mb(pairs)


def install_model(pair, progress, cancel):
    _translate.install(_vc.MODELS_DIR, pair, progress=progress, cancel=cancel)


def translate_file(path, src, dst, engine, progress, cancel):
    """نفس خطوات تاب الترجمة في Tk: قراءة، ترجمة، إعادة تقطيع، كتابة. بيرجّع (المسار، عدد السطور)."""
    rows = _subtitles.read_subs(path)
    if not rows:
        raise RuntimeError(_i18n.t("No subtitle lines in this file."))
    result = _translate.translate_rows(_vc.MODELS_DIR, src, dst, rows, engine=engine,
                                       progress=progress, cancel=cancel, log=_vc.log)
    family = _subtitles.family_for(dst)
    result = _subtitles.reflow(_subtitles.fix_timings(result), family)
    name = os.path.splitext(os.path.basename(path))[0]
    target = _vc.unique_path(os.path.join(_vc.OUT_DIR, "%s_%s.srt" % (name, dst)))
    os.makedirs(_vc.OUT_DIR, exist_ok=True)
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
                                                    progress, cancel)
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
