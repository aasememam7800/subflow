# -*- coding: utf-8 -*-
"""الحد الفاصل بين الواجهة الجديدة (PySide6) والمحرك.

الواجهة الجديدة ما تستوردش video_clean مباشرة، بتستورد الملف ده بس. كده لو اتغيّر
شكل المحرك الداخلي (أو اتنقل لملف تاني) بنعدّل هنا بس وما نلمسش الواجهة.
المحرك نفسه (process_one وغيره) مش بيتغيّر: بنناديه زي ما تاب التفريغ في Tk بيناديه.
"""
import childproc
import gc
import os
import subprocess as _subprocess
import tempfile
import threading
import traceback

import sys as _sys
import threading

import brand
import exports as _exports
import i18n as _i18n
import video_clean as _vc
import events  # noqa: E402
import subtitles as _subtitles
import langs as _langs
import memory_io as _memory_io
import filestate as _filestate
import qc as _qc
import tm as _tm
import translation_qa as _qa
import text_translate as _text_translate
import translate as _translate
import editor_document as _edoc

APP_VERSION = _vc.APP_VERSION
ENGINE_VERSION = _vc.ENGINE_VERSION
Cancelled = _vc.Cancelled
# محرك المستخدم مش قادر يشتغل: التشغيل بيوقف، ومش بيستبدله بمحرك تاني
EngineNotAvailable = _translate.EngineNotAvailable
QUALITIES = list(_vc.QUALITIES)
DEVICES = list(_vc.DEVICES)


def cuda_available():
    """فيه كارت NVIDIA شغال؟ الفحص كله في video_clean، وهنا بنلفّه للواجهة."""
    try:
        return bool(_vc.cuda_available())
    except Exception:
        return False
LANGUAGES = list(_vc.LANGUAGES)
INPUT_EXTS = tuple(_vc.INPUT_EXTS)


def new_job():
    """نفس شكل job اللي المحرك مستنيه: {"cancel": Event, "proc": None}."""
    return {"cancel": threading.Event(), "proc": None}


class Batch(object):
    """دفعة ملفات: الموديل بيتحمّل مرة واحدة وبيتحرر لما الدفعة تقفل.

    الموديل ملك الدفعة مش ملك العملية. كاش على مستوى العملية بيعيش أطول من
    اللي عمله، و«بيتحرر لما الدفعة تخلص» بيبقى «بيتحرر لما حد يفتكر يقفله».
    """

    def __init__(self):
        self._model = None
        self._key = None

    @staticmethod
    def _key_for(name, args):
        return (str(name), str((args or {}).get("device")),
                str((args or {}).get("compute_type")))

    def cached(self, name, args):
        """الموديل لو الدفعة شايلاه بنفس الإعدادات، وإلا None."""
        if self._model is not None and self._key == self._key_for(name, args):
            return self._model
        return None

    def remember(self, name, args, model):
        # موديل تاني بيحل محل الأول: اتنين مع بعض في نفس العملية مش استكمال
        self.close()
        self._key = self._key_for(name, args)
        self._model = model

    def close(self):
        self._model = None
        self._key = None
        gc.collect()


def begin_batch():
    return Batch()


def process_one(video, settings, job, on_status, on_progress, on_cue=None, batch=None):
    return _vc.process_one(video, settings, job, on_status, on_progress,
                           on_cue=on_cue, batch=batch)


def completeness_for(srt_path):
    """حكم اكتمال التفريغ اللي المحرك كتبه جنب الترجمة.

    process_one بيكتب تقرير ثقة فيه "completeness" (verdict/last_end/
    duration/tail_gap). القارئ نفسه في qc، عشان واجهة Tk تقرا نفس الحكم بنفس
    الطريقة بدل ما يبقى فيه قارئين بيتفقوا بالصدفة.
    """
    return _qc.completeness_for(srt_path)


def friendly_error(error):
    return _vc.friendly_error(error)


def render(value):
    """رسالة المحرك المؤجلة (مفتاح + معاملات) → نص باللغة الحالية."""
    return _vc.render(value)


def log(text):
    _vc.log(text)


def beat():
    """النبض من الخيط الرئيسي: غيابه هو اللي الشاهد بيقيسه."""
    events.beat()


def end_session(exit_code=0):
    return events.end_session(exit_code)


def watch(reason=""):
    return events.watch(reason)


def bind(**ids):
    return events.bind(**ids)


def unbind(before):
    events.unbind(before)


def token(path):
    """مرجع مسار من غير المسار نفسه، للحدث المنظّم."""
    return events.token(path)


def event(name, data=None, lvl="info"):
    return events.emit(name, data, lvl)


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


def data_dir():
    """مجلد بيانات البرنامج (فيه settings.json والسجلات والجلسة)."""
    return _vc.APP_DATA


def output_dir():
    return _vc.OUT_DIR


def work_dir():
    return _vc.WORK_DIR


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
    # الحجب هنا مش عند اللي بينادي: صفحة الإعدادات بتبعت قاموس جاهز، فأي
    # حماية في مكان النداء بتتخطى. لو القراءة فشلت والملف موجود، اللي في الإيد
    # افتراضات - وكتابتها بتمسح إعدادات المستخدم الحقيقية.
    if not settings_read_ok():
        log_exception("settings not saved: the file exists but could not be read")
        return False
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


def settings_read_ok():
    """هل آخر قراءة للإعدادات جابت الملف فعلًا؟

    video_clean بترجّع الافتراضيات لو القراءة فشلت، وعلامة القراءة الناجحة
    عندها في _LAST_LOAD. من غير السؤال ده، أي فشل قراءة يتحوّل لحفظ فوق ملف
    المستخدم - وده كان بيضيّع الإعدادات كلها.
    """
    try:
        if str(_vc._LAST_LOAD[0] or "") == str(_vc.SETTINGS_PATH):
            return True
        # ملف مش موجود خالص حاجة تانية: أول تشغيل مفيش إعدادات تتكتب فوقها،
        # فالحفظ بيعمل الملف - والهجرة لازم تشتغل عشان الصفوف القديمة تتراجع.
        return not os.path.exists(_vc.SETTINGS_PATH)
    except Exception:
        return False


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


def raise_other_window(wait=None):
    """بيحاول يجيب نافذة النسخة التانية قدام المستخدم. بيرجّع True لو نجح.

    النافذة بتبان بعد ما الواجهة تتبني، فمحاولة واحدة في لحظة الإقلاع بترجع
    False وهي حيّة. بنستنى لحد ما تظهر (wait بالثواني، والافتراضي من المحرك).

    على غير ويندوز بيرجّع False من غير ما يرمي أي استثناء.
    """
    try:
        pid = other_window_pid()
        if not pid:
            return False
        return bool(_vc.raise_running_copy(pid, wait=wait))
    except Exception:
        log_exception("raise_other_window failed")
        return False


def open_in_running_copy(paths, wait=None):
    """ملفات من قايمة كليك يمين: بنديها للنسخة اللي ماسكة الجلسة.

    بيرجّع True لو نسخة شغالة خدتها، والنسخة دي بعدها بتقفل من غير نافذة.
    """
    try:
        return bool(_vc.open_in_running_copy(paths, wait=wait))
    except Exception:
        log_exception("open_in_running_copy failed")
        return False


def stop_child(job):
    """بيقطع الأمر الجاري (ffmpeg) حالًا: الخروج ما بيستناش خطوة طويلة تخلص."""
    try:
        return bool(_vc.stop_child(job))
    except Exception:
        log_exception("stop_child failed")
        return False


def release_lock():
    """فك القفل بنداء صريح من مسار الخروج، مش بالاعتماد على atexit."""
    try:
        return bool(_vc.release_lock())
    except Exception:
        log_exception("release_lock failed")
        return False


def exit_now(code=0):
    """خروج صريح: بعد ما الملفات اتكتبت والقفل اتنضف، العملية ما تفضلش عايشة.

    النسخة اللي بتفضل عايشة من غير نافذة هي «النسخة الشبح» اللي بتمنع الفتح
    بعد كده: ملف الجلسة باسمها وعملية حية، فالقفل بيتعبر حي للأبد.
    """
    os._exit(int(code))


def describe_argv(argv):
    """سطر الإقلاع للسجل: الخيارات زي ما هي، والمسارات باسم الملف بس."""
    return _vc.describe_argv(argv)


def take_open_paths():
    """الملفات اللي اتسلّمت للنسخة دي من كليك يمين. بتتنادى من خيط الواجهة."""
    try:
        return list(_vc.take_open_paths())
    except Exception:
        return []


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
    """كل محركات النسخة: تلقائي والمحلي والأونلاين، في قايمة واحدة.

    القايمة نفسها جاية من translate.engine_choices: مفيش خيار يتكرر، ومفيش
    محرك بيتشال منها عشان إعداد مقفول أو مفتاح ناقص. اللي بيقول السبب هو
    engine_blocker، والواجهة بتعرضه جنب الاختيار.
    """
    return _translate.engine_choices(settings or {})


_KEYS_LOADED = [False]


def _ensure_keys(settings):
    """المفاتيح بتتقرا مرة عند بدء التشغيل. لو الواجهة سألت قبل كده، بنقراها
    هنا: سؤال «فيه مفتاح؟» ما ينفعش يترد عليه «لأ» من غير ما نسأل القبو أصلاً.

    مرة واحدة بس: لو القبو بيرمي، كل سؤال كان هيعيد المحاولة الفاشلة.
    """
    if _KEYS_LOADED[0] or not settings:
        return
    try:
        configure_keys(settings)
    except Exception:
        log_exception("configure_keys failed while answering an engine question")


def online_engines_enabled(settings=None):
    """المستخدم فعّل المحركات الأونلاين بنفسه؟ (الافتراضي: لأ)"""
    return bool((settings or {}).get("online_engines"))


def online_engine(name):
    """المحرك ده بيبعت النص بره الجهاز؟"""
    return _translate.is_online_engine(name)


def online_allowed():
    """المحرك مفعّل دلوقتي للأونلاين؟ (بيتحدد من الإعدادات)"""
    return _translate.online_allowed()


def translate_engine_paid(name):
    """المحرك ده بيبعت النص بره الجهاز؟ (الاسم اللي بطاقة البدء بتنادي بيه)

    الواجهة بتسأل السؤال ده في `preflight.py:465، :476، :602` عشان تنوّر
    «على الجهاز» أو «أونلاين»، والدالة دي مكانتش موجودة هنا خالص - كانت
    موجودة بس على الـfakes في الاختبارات وأداة الصور. كل نداء كان بيرمي
    AttributeError جوّه try/except، فكل محرك كان بيتصنّف محلي، والشريحة كانت
    منوّرة على الجهاز حتى والمحرك أونلاين، وضغط «أونلاين» ما كانش بيعمل حاجة.

    كلمة «paid» هي كلمة الواجهة القديمة؛ السؤال الحقيقي هو «النص بيسيب الجهاز؟»،
    وده اللي `online_engine` بيجاوب عليه من نفس القايمة اللي الترجمة بتستخدمها.
    """
    return online_engine(name)


def engine_capabilities(name):
    """قدرات المحرك: سياق/قاموس/صيغة مخاطبة/حجم دفعة."""
    return _translate.capabilities(name)


def default_engine():
    return _translate.DEFAULT_ENGINE


KEYRING_SERVICE = brand.PRODUCT_NAME
KEY_FIELDS = ("deepl_key", "google_cloud_key")


def _keyring():
    """keyring لو متاح، وإلا None. مفيش استثناء بيطلع للمستخدم."""
    try:
        import keyring
        keyring.get_keyring()
        return keyring
    except Exception:
        return None


def load_keys(settings, state=None):
    """مفاتيح الـAPI: المخزّن في Credential Manager هو المرجع.

    المفتاح المخزّن بيكسب لو موجود. قيمة في ملف الإعدادات بتُستخدم بس لما مفيش
    مفتاح مخزّن، وبتتنقل للـCredential Manager بعدها. الترتيب قبل كده كان
    بالعكس: أي قيمة في الملف كانت بتكتب فوق المفتاح المخزّن، فقيمة قديمة في
    الملف كانت بتمسح مفتاح أحدث اتحفظ بعدها - نفس العيب اللي الفرع ده موجود
    عشان يمنعه، في الاتجاه التاني.

    القبو اللي بيرمي استثناء حاجة تانية خالص من «مفيش مفتاح»: بنرجّع "" ونسجّل
    الحالة `vault_failed` في `state`، وما بننقلش وما بنكتبش حاجة. الرجوع لقيمة
    الملف في الحالة دي معناه إن قبو مش مقروء بيخفّض المستخدم لمفتاح قديم بصمت،
    وممكن يكتبه فوق المفتاح السليم.

    ولما المفتاح المخزّن يتأكد، نسخة الملف القديمة بتتشال من الإعدادات في
    الذاكرة (الكتابة على القرص بتحصل في أول حفظ عادي - ما بنكتبش إعدادات من
    هنا). لو سيبناها، أول قراءة فاشلة بعد كده هتلاقيها هي المرجع.
    """
    store = _keyring()
    values = {}
    state = state if state is not None else {}
    for field in KEY_FIELDS:
        file_value = str(settings.get(field) or "")
        stored = ""
        unreadable = False
        if store is not None:
            try:
                stored = store.get_password(KEYRING_SERVICE, field) or ""
            except Exception:
                unreadable = True
                log_exception("could not read %s from Credential Manager" % field)
        if unreadable:
            values[field] = ""
            state[field] = "vault_failed"
            continue
        if stored:
            values[field] = stored
            state[field] = "stored"
            if file_value:
                settings[field] = ""
                log("Cleared the settings-file copy of %s: the stored key is the reference"
                    % field)
            continue
        values[field] = file_value
        state[field] = "file" if file_value else "missing"
        if store is not None and file_value:
            # النسخة القديمة اللي المفتاح فيها في الملف بس: بننقله مرة واحدة
            try:
                store.set_password(KEYRING_SERVICE, field, file_value)
                log("Moved %s from the settings file into Credential Manager" % field)
            except Exception:
                log_exception("could not move %s into Credential Manager" % field)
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
    state = {}
    keys = load_keys(settings, state)
    _translate.configure({"deepl": keys.get("deepl_key"),
                          "google_cloud": keys.get("google_cloud_key")},
                         key_state={"deepl": state.get("deepl_key", ""),
                                    "google_cloud": state.get("google_cloud_key", "")})
    _KEYS_LOADED[0] = True
    # نفس القرار بيوصل للمحرك: الأونلاين مقفول إلا لو المستخدم فعّله
    _translate.set_online_allowed(bool((settings or {}).get("online_engines")))


def translate_route(src, dst):
    """حزم الطريق للزوج (فاضية = مفيش طريق أصلًا، مش «جاهز»)."""
    return list(_translate.route(src, dst))


def translate_has_route(src, dst):
    return _translate.has_route(src, dst)


def translate_missing(src, dst):
    """حزم Argos الناقصة للزوج ده (قايمة فاضية = جاهز)."""
    return list(_translate.missing(_vc.MODELS_DIR, src, dst))


def translate_model_mb(pairs):
    return _translate.total_size_mb(pairs)


def models_dir():
    """المجلد اللي حزم الترجمة بتتنزّل فيه - اللي نافذة التنزيل بتقوله للمستخدم."""
    return _vc.MODELS_DIR


def model_download_state(pair):
    """بايتات الحزمة اللي نزلت لحد دلوقتي (صفر لو مفيش جزء محفوظ)."""
    return _translate.install_state(_vc.MODELS_DIR, pair)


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


# ---------- تصدير واستيراد القاموس وذاكرة الترجمة ----------

def export_glossary(path, settings):
    """بيكتب قاموس المستخدم في ملف CSV/TSV/TMX، وبيرجّع عدد الأسطر المكتوبة."""
    pairs = list(parse_glossary((settings or {}).get("glossary_text") or "").items())
    if not pairs:
        raise _memory_io.MemoryIOError("القاموس فاضي: مفيش حاجة تتصدّر")
    return _memory_io.write_glossary(path, pairs)


def encoding_key(path):
    """مفتاح الذاكرة: المسار + الحجم + وقت التعديل.

    المسار لوحده ما يكفيش: ملف بنفس الاسم اتغيّر بعد كده لازم يتسأل عنه تاني.
    """
    try:
        stat = os.stat(path)
        return "%s|%d|%d" % (os.path.abspath(path), stat.st_size, stat.st_mtime_ns)
    except OSError:
        return os.path.abspath(str(path or ""))


def remembered_encoding(settings, path):
    """الترميز اللي المستخدم اختاره للملف ده قبل كده، أو ""."""
    table = (settings or {}).get("file_encodings") or {}
    if not isinstance(table, dict):
        return ""
    return str(table.get(encoding_key(path)) or "")


def remember_encoding(settings, path, encoding):
    """بيحفظ اختيار المستخدم للملف ده، عشان ما يتسألش عنه تاني."""
    if not encoding:
        return
    table = dict((settings or {}).get("file_encodings") or {})
    table[encoding_key(path)] = str(encoding)
    settings["file_encodings"] = table


def import_glossary(path, settings, encoding=""):
    """بيدمج قاموس من ملف في نص القاموس اللي المستخدم شايفه.

    بيرجّع {"read": اللي في الملف، "added": اللي اتضاف فعلًا، "total": إجمالي القاموس}.
    الأصل الموجود ما بيتغيّرش، فاستيراد ملف تاني ما بيدمّرش شغل المستخدم.
    """
    pairs = _memory_io.read_glossary(path, encoding or None)
    if not pairs:
        raise _memory_io.MemoryIOError("الملف مفيهوش أزواج (أصل، ترجمة)")
    text, added = _memory_io.merge_glossary_text(
        (settings or {}).get("glossary_text") or "", pairs)
    settings["glossary_text"] = text
    return {"read": len(pairs), "added": added,
            "total": len(parse_glossary(text))}


def export_tm(path, source_lang="", target_lang=""):
    """بيكتب ذاكرة الترجمة في CSV/TSV/TMX، وبيرجّع عدد الأسطر المكتوبة."""
    memory = tm_memory()
    if memory is None:
        raise _memory_io.MemoryIOError("ذاكرة الترجمة مش مفتوحة")
    # قراءة مباشرة للجدول: tm.py مابيعرضش سرد، ومش بنلمسه هنا.
    rows = memory.conn.execute(
        "SELECT source, target FROM tm ORDER BY source").fetchall()
    return _memory_io.write_tm(path, rows, source_lang or "", target_lang or "")


def import_tm(path, encoding=""):
    """بيدمج ذاكرة من ملف في ذاكرة الترجمة.

    الأسطر المستوردة بتتخزن بمحرك فاضي، والقراءة بقت بتقبلها زي أي سطر معتمد،
    فترجمة اتستوردت من أداة تانية بتتستخدم فعلًا بدل ما تتحفظ وتقعد.
    """
    memory = tm_memory()
    if memory is None:
        raise _memory_io.MemoryIOError("ذاكرة الترجمة مش مفتوحة")
    pairs = _memory_io.read_tm(path, encoding or None)
    if not pairs:
        raise _memory_io.MemoryIOError("الملف مفيهوش أزواج (أصل، ترجمة)")
    # الصفوف الموجودة بتتخطى (ما بنستبدلش ترجمة موجودة)، والباقي بيتكتب في
    # معاملة واحدة: لو أي صف وقع، الاستيراد كله بيرجع زي ما كان.
    fresh = [(source, target) for source, target in pairs
             if not memory.get(source, "")]
    added = memory.put_many(fresh, "") if fresh else 0
    return {"read": len(pairs), "added": int(added),
            "total": int(memory.stats().get("entries", 0))}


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
        # الاسم ثابت كان بيخلي تمريرة تانية على نفس الملف تمسح تقرير الأولى في
        # صمت: التقرير دليل على اللي حصل، فاسمه بيفضل زي أي ناتج تاني
        path = _qc.write_report(_vc.unique_path(base + "_quality.csv"), report)
    except Exception:
        log_exception("Reading pass: could not write the report")
    _vc.log("Reading pass: %d card(s), %d changed (%d split, %d fixed, %d dropped), %d fast"
            % (summary["cards"], summary["changed"], summary["split"],
               summary["fixed"], summary["dropped"], summary.get("fast", 0)))
    return fixed, path


def _translate_texts(engine_name, src, dst, texts):
    """نصوص من مسار المستندات والنصوص، بنفس المحرك اللي المستخدم اختاره.

    المسار ده كان بينده `translate_texts` مباشرة، ودي طريق Argos بس: الاختيار
    كان بيتجاهَل، فالمستخدم اللي مختار Hy-MT3 أو DeepL كان بياخد Argos أو رسالة
    «مفيش حزمة». الصفوف هنا وعاء للنص بس (مفيش توقيتات)، والترجمة بتعدي على نفس
    التوجيه اللي بيستخدمه تاب الترجمة، فكل محرك بيتصرف زي ما هو معرّف.
    """
    rows = [[float(index), float(index + 1), str(text)]
            for index, text in enumerate(texts)]
    translated = _translate.translate_rows(
        _vc.MODELS_DIR, src, dst, rows, engine=str(engine_name or "auto"),
        log=_vc.log)
    return [row[2] for row in translated]


def translate_document(path, src, dst, engine_name, progress, cancel):
    """مستند (docx/xlsx/odt/epub/csv): نصه بيتستخرج ويترجم، والناتج .txt."""
    def translate(texts):
        return _translate_texts(engine_name, src, dst, texts)

    def report(done, total):
        if progress:
            progress(done, total)

    return _text_translate.translate_document(path, src, dst, translate,
                                               progress=report, cancel=cancel)


def translate_text_file(path, src, dst, engine_name, progress, cancel):
    """ترجمة ملف نصي: سطر بسطر، والناتج نص مش ترجمة لأن مفيش توقيتات.

    المحرك هو نفسه المستخدم في الترجمة العادية، فالفرق في الشكل مش في الجودة.
    """
    def translate(texts):
        return _translate_texts(engine_name, src, dst, texts)

    def report(done, total):
        if progress:
            progress(done, total)

    return _text_translate.translate_text_file(path, src, dst, translate,
                                                progress=report, cancel=cancel)


def translate_file(path, src, dst, engine, progress, cancel, on_engine=None, glossary=None,
                   corrections=None, quality=False):
    """نفس خطوات تاب الترجمة في Tk: قراءة، ترجمة، إعادة تقطيع، كتابة. بيرجّع (المسار، عدد السطور).

    لو المحرك "auto" بيجرّب المحركات بالترتيب، وبيبلّغ اللي نجح عن طريق on_engine.
    """
    _LAST_TRANSLATE.clear()
    rows = _subtitles.read_subs(path)
    if not rows:
        raise RuntimeError(_i18n.t("No subtitle lines in this file."))
    # لغة كل سطر من التقرير اللي جنب الترجمة: ملف فيه أكتر من لغة بيتترجم
    # سطر سطر من لغته. الملف العادي (لغة واحدة، أو تقرير قديم) بيمشي زي الأول.
    _cue_languages = _qc.languages_for_rows(rows, _qc.cue_languages(path))
    rows, _mapping, stats = _subtitles.clean_rows(rows)
    if _cue_languages and len(_mapping) == len(rows):
        _cue_languages = [_cue_languages[index] if 0 <= index < len(_cue_languages) else ""
                          for index in _mapping]
    else:
        _cue_languages = []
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
        try:
            pending = []
            for index, row in enumerate(rows):
                # مفتاح الذاكرة بلغة السطر نفسه: سطر اتفرّغ بالإنجليزي ما ينفعش
                # يتخزن ولا يتقرا تحت الزوج العربي، وإلا الذاكرة ترجّع الترجمة
                # الغلط في التشغيل الجاي
                cue_source = (_cue_languages[index]
                              if _cue_languages and index < len(_cue_languages) else "") or src
                if cue_source == dst:
                    # سطر بلغة الهدف: بيتساب بنصه زي ما هو، ومالوش مفتاح في
                    # الذاكرة لأنه ما اترجمش
                    hits[index] = row[2]
                    continue
                known = memory.get(row[2], engine, source_lang=cue_source, target_lang=dst)
                if not known:
                    # سطر مستورد من ملف ذاكرة بيتخزن بمحرك فاضي وبزوج لغة فاضي:
                    # بيتستخدم زي أي سطر معتمد، وإلا الاستيراد كان بيحفظ وما
                    # بيفيدش. البحث التاني ده هو اللي بيلقطه.
                    # وزوج اللغة بيتبعت هنا كمان: الحماية اللي بتسأل عن خط
                    # حروف الصف لازم تشتغل وقت اختيار الصف، مش بعد ما النص
                    # يبقى في الإيد وتيجي مراجعة الجودة ترفضه وتسيب السطر
                    # من غير ترجمة.
                    known = memory.get(row[2], "", source_lang=cue_source, target_lang=dst)
                if known and _qa.is_untranslated_cue(row[2], known, src, dst):
                    # صف قديم في الذاكرة ترجمته هي نفسه: مش دليل ترجمة،
                    # فبيتعامل كأنه مش موجود ويتترجم من جديد
                    known = ""
                if known:
                    hits[index] = known
                else:
                    pending.append(index)
            if hits:
                _vc.log("Translation memory: %d of %d line(s) came from earlier runs" % (len(hits), len(rows)))
        except Exception:
            # الذاكرة كاش: أي عطل فيها بيتسجل والترجمة بتكمل من غيرها،
            # بدل ما الملف كله يفشل على قراءة كاش.
            log_exception("translation memory read failed, translating every line")
            hits = {}
            pending = list(range(len(rows)))
        rows_for_engine = [rows[index] for index in pending]
    else:
        pending = list(range(len(rows)))
        rows_for_engine = rows

    sources_for_engine = ([_cue_languages[index] if 0 <= index < len(_cue_languages) else ""
                           for index in pending] if _cue_languages else None)
    if sources_for_engine is not None and not any(sources_for_engine):
        # مفيش ولا سطر بلغة معروفة: مفيش داعي لأي وسيط، والمسار القديم زي ما هو
        sources_for_engine = None
    language_report = {}
    # الوسيطين دول بيتقالوا بس لما يكون فيه لغات سطور: أي مستدعي أو بديل
    # لـtranslate_rows ليه توقيعه الخاص ما يتكسرش بوسيط فاضي
    language_kwargs = ({"sources": sources_for_engine, "report": language_report}
                       if sources_for_engine else {})

    if not rows_for_engine:
        result = []
        used = engine
    elif auto:
        result, used, failures = _translate.translate_rows_with_fallback(
            _vc.MODELS_DIR, src, dst, rows_for_engine, engine="auto",
            progress=progress, cancel=cancel, log=_vc.log, **language_kwargs)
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
                                           **language_kwargs)
        used = engine

    engine_result = result
    if hits:
        result = _tm.merge_rows(rows, pending, engine_result, hits)

    if not auto:
        # Explicit selection chooses an engine, not permission to publish its
        # invalid full output. Validate the complete result, including cache
        # hits, before writing any new memory rows or the subtitle file.
        valid, reason = _translate.validate_output(rows, [row[2] for row in result], src, dst)
        if not valid:
            raise _translate.EngineError(reason)

    # الحكم على السطر بيتاخد قبل أي كتابة في الذاكرة: السطر اللي الترجمة بترفضه
    # مايتخزنش، لأنه لو اتخزن هيرجع من الذاكرة في التشغيل الجاي كأنه ترجمة
    # معتمدة. الفحص هنا مش زينة، فهو شرط للكتابة.
    blocked = []
    blocked_known = True
    try:
        _report = _qa.check_rows(rows, result, src=src, dst=dst)
        blocked = list(_qa.viewer_blocked_lines(_report))
    except Exception:
        blocked_known = False
        log_exception("could not check the translated rows for blocked lines")

    if memory is not None and engine_result:
        if not blocked_known:
            # «الفحص مش متاح» مش «صفر سطر محجوب»: من غير حكم موثوق ما بنكتبش
            # صفوف جديدة خالص، بدل ما نخزّن سطر مرجوع ومش عارفين.
            _vc.log("Translation memory: not updated because the line check did not run")
        else:
            blocked_set = set(blocked)
            try:
                stored = 0
                skipped = 0
                held = 0
                for index, translated in zip(pending, engine_result):
                    if index >= len(rows):
                        continue
                    if index in blocked_set:
                        # سطر محجوب: بيتعرض بنصه الأصلي، ومايتخزنش
                        held += 1
                        continue
                    cue_source = (_cue_languages[index]
                                  if _cue_languages and index < len(_cue_languages) else "") or src
                    if cue_source == dst:
                        # ما اترجمش أصلًا (سطر بلغة الهدف)، فما يتخزنش
                        continue
                    if _qa.is_untranslated_cue(rows[index][2], translated[2], cue_source, dst):
                        # سطر رجع زي ما هو: مش ترجمة، وما بيتخزنش. تخزينه بيعني
                        # إن التشغيل الجاي بيرجّعه من الذاكرة، فالعيب بيكرر نفسه
                        # حتى بعد ما المستخدم يصلّحه بإيده.
                        skipped += 1
                        continue
                    if memory.put(rows[index][2], translated[2], used,
                                  source_lang=cue_source, target_lang=dst):
                        stored += 1
                if skipped:
                    _vc.log("Translation memory: %d line(s) came back unchanged and were not stored" % skipped)
                if held:
                    _vc.log("Translation memory: %d blocked line(s) were not stored" % held)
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
        _LAST_TRANSLATE["glossary_lost"] = int(missing)
        if missing:
            _vc.log("Glossary: %d placeholder(s) did not come back from the engine" % missing)
    if corrections:
        applied = 0
        for row in result:
            row[2], count = _translate.apply_corrections(row[2], corrections)
            applied += count
        if applied:
            _vc.log("Corrections: %d replacement(s) after translating" % applied)
    # سطر محجوب: بيتعلّم بنصه الأصلي وبيتعدّ، والملف بيتكتب كامل. المستخدم
    # بيشوف سطر محتاج تصليح، مش ملف فشل - وده الفرق بين عيب في سطر وعيب في شغل.
    for index in blocked:
        if 0 <= index < len(result):
            result[index][2] = rows[index][2]
    if blocked:
        _vc.log("Translation: %d line(s) stayed blocked and keep their source text: %s"
                % (len(blocked), ",".join(str(i + 1) for i in blocked[:5])))

    family = _subtitles.family_for(dst)
    # السطر المحجوب بيتعرف بالمنشأ، مش بالمطابقة: الترتيب بيرتّب، وإعادة
    # التقطيع بتقسّم، والتوازن بيلم - فالفهرس بيتحرك والتوقيت بيتغيّر. الصف
    # النهائي بيعرف من أي صف أصلي جه، فالسطر المحجوب بيفضل معروف.
    blocked_set = {index for index in blocked if 0 <= index < len(result)}
    order = sorted(range(len(result)), key=lambda place: float(result[place][0]))
    ordered = [result[place] for place in order]
    blocked_ordered = {place for place, index in enumerate(order) if index in blocked_set}
    result, sources = _subtitles.reflow_with_source(
        _subtitles.fix_timings(ordered), family, hard_breaks=blocked_ordered)
    blocked_places = [(place, round(float(result[place][0]), 3),
                       round(float(result[place][1]), 3))
                      for place, source in enumerate(sources) if source in blocked_ordered]
    name = os.path.splitext(os.path.basename(path))[0]
    target = _vc.unique_path(os.path.join(_vc.OUT_DIR, "%s_%s.srt" % (name, dst)))
    os.makedirs(_vc.OUT_DIR, exist_ok=True)
    if quality:
        result, _report = quality_pass(result, family, {"reading_pass": True}, target)
    _subtitles.write_srt(target, result)
    _write_translation_document(path, rows, result, dst, target, blocked_places)
    try:
        gate = _translate.last_qa()
    except Exception:
        gate = {}
    if gate.get("failed"):
        _LAST_TRANSLATE["qa_failed"] = str(gate.get("failed"))
    return target, len(result), len(blocked)


def friendly_engine_error(engine, error):
    return _vc.friendly_engine_error(engine, error)


def engine_choices(settings=None):
    return _translate.engine_choices(settings)


def engine_needs_key(name):
    return _translate.engine_needs_key(name)


def engine_blocker(name, settings=None, src="", dst=""):
    """ليه المحرك ده مش قادر يشتغل دلوقتي (كود)، أو "" لو شغال.

    بنقرا المفاتيح قبل ما نجاوب: «فيه مفتاح؟» ما ينفعش يترد عليها «لأ» من
    غير ما نسأل القبو أصلاً. الدالة كانت بتسأل من غير القراءة دي، فمفتاح
    مخزّن كان بيتقال عليه «مفيش مفتاح».
    """
    _ensure_keys(settings)
    return _translate.engine_blocker(name, settings, src, dst, models_dir=_vc.MODELS_DIR)


def missing_models(src="", dst=""):
    """الحزم الناقصة للزوج ده: [(الزوج, ميجا)]، عشان البطاقة تقول الاسم والحجم."""
    return _translate.missing_models(_vc.MODELS_DIR, src, dst)


def engine_note(name, settings=None, src="", dst=""):
    """النص اللي بيتكتب جنب المحرك: السبب، أو إفصاح عن اللي بيطلع من الجهاز."""
    _ensure_keys(settings)
    return _translate.engine_note(name, settings, src, dst, models_dir=_vc.MODELS_DIR)


def engine_run_problem(name, settings=None, src="", dst=""):
    """سبب إن التشغيل مش هينفع يمشي بالمحرك ده (كود)، أو "" لو ينفع.

    أوسع من engine_blocker: بيشمل محرك النسخة دي مش فيه، وموديل Argos الناقص
    للزوج المطلوب. التشغيل بيسأل السؤال ده قبل ما يترجم، والبطاقة بتسأله قبل ما
    تسمح بالبدء — نفس السؤال، فالنص اللي جنب المحرك واللي بيحصل ما يختلفوش.
    """
    _ensure_keys(settings)
    return _translate.run_problem(_vc.MODELS_DIR, name, settings, src, dst)


def engine_label(name, short=False):
    """اسم المحرك للعرض: اللي في القايمة، وإلا الاسم اللي جاي زي ما هو."""
    label = str(_translate.ENGINE_LABEL.get(str(name or "").strip().lower()) or name or "")
    if short and " (" in label:
        label = label.split(" (", 1)[0]
    return label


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
    """top=True بتحط الترجمة فوق: المحرك بيعملها بعلامة {\an8} جوه كل سطر.

    النسخة اللي السطور المحجوبة فيها فاضية بتتعمل هنا وبتتمسح هنا في finally:
    مكان واحد بيملك عمرها، فالنجاح والإلغاء والاستثناء كلهم بيمسحوها.
    """
    source, temp, _reason = burn_source(srt)
    try:
        return _vc.burn_subs(video, source, job, on_status, style, top=bool(top))
    finally:
        _discard(temp)

def burn_vertical(video, srt, job, on_status, style):
    """حرق عمودي: نفس قاعدة الحجب، لأن دي طريق تانية للحرق.

    الحرق العمودي بيرسم الكابشن بنفسه (vertical_output) فمش بيعدي على
    burn_subs؛ القاعدة بتتطبق هنا على الملف اللي بيقراه فعلًا، من نفس القارئ
    الواحد اللي الحرق الأفقي والمعاينة بيقروا منه.
    """
    source, temp, _reason = burn_source(srt)
    try:
        return _vc.burn_vertical(video, source, job, on_status, style)
    finally:
        _discard(temp)


def video_track(video):
    """إجابة ffprobe زي ما هي: True/False، أو None لو مش معروفة.

    `has_video_stream` تحت بتخمّن على الامتداد لما الإجابة مش معروفة، وده
    قرار المحرك. اللي بيعرض للمستخدم بينادي الدالة دي عشان يقول «مش عارف»
    بدل ما يوريه تخمين على إنه قياس.
    """
    return _vc.video_track(video)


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
    return _vc.burn_style(settings.get("font_size", _subtitles.DEFAULT_FONT_SIZE),
                          dict(_vc.COLORS).get(settings.get("font_color", "White"), "#FFFFFF"),
                          settings.get("position", "Bottom"),
                          # "" مش رقم: نفس المُحلّل اللي البانل والكتّاب بيستخدموه.
                          # int("") هنا كان بيرمي ValueError قبل الحرق خالص.
                          _subtitles.outline_width(settings.get("outline")), font=font)


AUTO_NOTE_TIDY = "tidy"
AUTO_NOTE_TRANSLATE = _filestate.NOTE_TRANSLATE
AUTO_NOTE_NO_VIDEO = "no_video"
AUTO_NOTE_BURN = _filestate.NOTE_BURN
AUTO_NOTE_BLOCKED = "blocked_cues"
AUTO_NOTE_ALREADY = _filestate.NOTE_ALREADY
AUTO_NOTE_TRANSLATE_FAILED = _filestate.NOTE_TRANSLATE_FAILED


_LAST_MERGE = {}


def last_merge_report():
    """آخر دمج: كام سطر اتساب وكام اتحدّث وكام أصله اتغيّر (أو {} لو مفيش)."""
    return dict(_LAST_MERGE)


_LAST_TRANSLATE = {}


def last_translate_report():
    """آخر ترجمة: كام اسم محمي رجع ناقص، وهل فحص النسخ/الحذف اشتغل (أو {})."""
    return dict(_LAST_TRANSLATE)


def merge_kept_edits(machine, source, target_lang):
    """ترجمة المحرك الجديدة بتندمج مع السطور اللي المستخدم عدّلها بإيده.

    بتترجع مسار الملف النهائي: ملف الترجمة المعدّل لو الدمج حصل، وإلا ملف
    المحرك زي ما هو.

    الحالات اللي مش دمج (كلها بترجع ملف المحرك، وبتتكتب في السجل):
    - مفيش ملف تعديل بنفس المفتاح (نفس الملف الأصلي ونفس اللغة الهدف):
      أول ترجمة للملف ده، أو الملف المعدّل اتمسح. مفيش حاجة تتحمي.
    - عدد السطور مختلف بين الترجمة القديمة والجديدة: مفيش مقابلة مضمونة بين
      سطر وسطر، فبنرفض نخمّن. ملف المستخدم بيفضل زي ما هو، والترجمة الجديدة
      بتفضل في ملفها، والحرق بيمشي بالجديدة عشان الفيديو ما ياخدش ترجمة قديمة.
    - ملف التعديل تالف أو من إصدار أحدث: بنتجاهله بدل ما نقراه غلط.
    - أي استثناء في الدمج: الترجمة نفسها نجحت، فما بنفشلش التشغيل بسبب الدمج.

    الموديول اللي فيه القرار (editor_document) مابيستوردش أي حاجة من البرنامج
    (المكتبة القياسية بس)، فمفيش استيراد دائري بينه وبين المحرك.
    """
    _LAST_MERGE.clear()
    try:
        target = _edoc.find_document(_vc.OUT_DIR, source, target_lang, exclude=machine)
        if not target:
            return machine
        document = _edoc.attach(target, _subtitles.read_subs(target))
        if not document.protected():
            return machine
        report = _edoc.merge_translation(
            document, _subtitles.read_subs(machine), _subtitles.read_subs(source),
            write=lambda rows: save_subs(document.target_file, rows),
            source_file=source, target_lang=target_lang, machine_file=machine)
        if not report.aligned:
            _LAST_MERGE.update({"refused": True,
                                "reason": str(getattr(report, "reason", "") or ""),
                                "edited": str(target), "machine": str(machine)})
            _vc.log("Re-translation: kept the edited file %s as it is (%d line(s) there, "
                    "%d in the new translation), the new translation is in %s"
                    % (os.path.basename(target), len(document), len(_subtitles.read_subs(machine)),
                       os.path.basename(machine)))
            return machine
        _LAST_MERGE.update({"kept": int(report.kept), "refreshed": int(report.refreshed),
                            "stale": int(report.stale), "aligned": bool(report.aligned),
                            "translated": int(getattr(report, "translated", 0)),
                            "unverified": int(getattr(report, "unverified", 0)),
                            "edited": str(document.target_file),
                            "sidecar": bool(getattr(report, "sidecar_saved", True))})
        merged = document.target_file
        if os.path.abspath(str(merged)) != os.path.abspath(str(machine)):
            try:
                os.remove(machine)      # نسخة المحرك الخام اتدمجت، مالهاش لازمة
            except OSError:
                pass
        _vc.log("Re-translation: kept %d edited line(s), refreshed %d, %d out of date (%s)"
                % (report.kept, report.refreshed, report.stale, os.path.basename(merged)))
        return merged
    except Exception as error:
        # الدمج فشل: الترجمة الجديدة هي اللي هتتسلّم، وتعديلات المستخدم لسه في
        # ملفه. ده بيتسجل في التقرير كمان، مش في السجل بس، عشان الشاشة تقوله.
        _LAST_MERGE.update({"failed": True, "reason": str(error)[:200],
                            "edited": str(locals().get("target", "") or ""),
                            "machine": str(machine)})
        log_exception("Could not merge the kept edits, keeping the new translation")
        return machine


def burn_copy_rows(rows, blocked_indexes):
    """نسخة للحرق: السطور المحجوبة فيها فاضية، وتوقيتها زي ما هو.

    الملف اللي المستخدم بيفتحه بيفضل فيه نص المصدر على السطر المحجوب، عشان يشوف
    إيه اللي محتاج تصليح. المشاهد ما ينفعش يشوف النص ده: لو السطر مش مترجم،
    الأحسن يعدي صامت بدل ما يعدي بلغة مش لغته.
    """
    blanked = [list(row) for row in rows]
    for index in blocked_indexes:
        if 0 <= index < len(blanked):
            # مسافة مش نص فاضي: القارئ بيسيب الكارت الفاضي بره، والمسافة بتتحفظ
            # وتتعرض زي مفيش حاجة. التوقيت بيفضل مكانه في الحالتين.
            blanked[index][2] = " "
    return blanked


def export_rows(srt, rows):
    """السطور اللي بيتكتب منها التصدير: المحجوب فيها مسافة، مش نص المصدر.

    نفس القرار اللي الحرق بياخده، ولنفس السبب: السطر اللي الترجمة رفضته -
    طلع زي الأصل بالظبط، أو أقصر من نص الأصل - ما ينفعش يوصل للمشاهد في أي
    صيغة. الملف اللي المستخدم بيفتحه بيفضل فيه نص المصدر عشان يشوف إيه اللي
    محتاج تصليح، والحرق بيسيبه صامت؛ التصدير كان بيسيب النص، فالصيغة اللي
    بتتسلّم كانت بتقول إن السطر ده مترجم وهو مش مترجم.

    التوقيت بيفضل مكانه: مسافة مش نص فاضي، زي burn_copy_rows. ولو كل السطور
    محجوبة بنرفض بدل ما نطلّع ملف فاضي - ملف فاضي بيبان زي ملف اتظبط.
    """
    blocked, why = _document_blocked(srt, rows)
    if why:
        _vc.log("Export: the blocked set could not be applied - %s; the file is exported as it is"
                % why)
        return [list(row) for row in rows], []
    if not blocked:
        return [list(row) for row in rows], []
    if len(blocked) >= len(rows):
        raise RuntimeError(
            "Every line in this subtitle file is blocked, so the export would be an empty "
            "subtitle. Repair one line and export again.")
    return burn_copy_rows(rows, blocked), blocked


def _discard(path):
    """مسح ملف مؤقت: ملف مش موجود مايوقفش التنضيف."""
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


def _document_blocked(srt, rows):
    """السطور المحجوبة من مستند الترجمة اللي جنب الملف: (الأرقام، سبب الرفض).

    الحجب حقيقة على السطر في مستند الترجمة (editor_document)، مش ملف تاني
    جنبه: ملفين يقعدوا يختلفوا على نفس الملف هو بالظبط اللي بنهرب منه.
    المستند اللي ما بيوصفش الملف ده ما بيتصدقش كله - مفيش تفضيض جزئي.
    """
    document = _edoc.load_sidecar(srt)
    if document is None:
        if os.path.exists(_edoc.sidecar_path(srt)):
            return [], "the record beside the file is unreadable"
        return [], ""
    blocked = document.blocked()
    if not blocked:
        return [], ""
    if len(document.cues) != len(rows):
        return [], "the record beside the file describes a different number of lines"
    for index in blocked:
        if not (0 <= index < len(rows)):
            return [], "the record names a line this file does not have"
        if document.cues[index].mark != _edoc.digest(rows[index][2]):
            return [], "the record does not describe this file any more"
    return blocked, ""


def burn_source(srt):
    """اللي الحرق بيقراه فعلًا: نسخة السطور المحجوبة فيها مسافة، أو الملف زي ما هو.

    بيرجّع (المسار، المؤقت اللي لازم يتمسح، السبب). السبب بيتكتب في سجل التشغيل
    لما فيه مستند ومش مستخدم، وبيسكت خالص لما مفيش مستند: ملف قديم أو ملف من
    مكان تاني ما كانش ليه الحماية دي أصلًا.
    """
    try:
        rows = _subtitles.read_subs(srt)
    except Exception:
        return str(srt), "", ""
    blocked, why = _document_blocked(srt, rows)
    if why:
        _vc.log("Burn: the blocked set could not be applied - %s; the file is burned as it is"
                % why)
        return str(srt), "", why
    if not blocked:
        return str(srt), "", ""
    if len(blocked) >= len(rows):
        raise RuntimeError(
            "Every line in this subtitle file was blocked, so burning it would produce "
            "an empty subtitle track. Repair one line and burn again.")
    handle, temp = tempfile.mkstemp(prefix="burn-", suffix=".srt")
    os.close(handle)
    try:
        _subtitles.write_srt(temp, burn_copy_rows(rows, blocked))
    except BaseException:
        _discard(temp)
        raise
    _vc.log("Burn: %d blocked line(s) blanked in the burned copy: %s"
            % (len(blocked), ",".join(str(place + 1) for place in blocked[:5])))
    return temp, temp, ""


def _write_tidy_document(srt, document, rows, sources, blocked):
    """مستند الترجمة بعد الترتيب التلقائي: نفس الحجب على السطور اللي طلعت منه.

    sources: فهرس الصف الأصلي لكل سطر نهائي (من reflow_with_source)، فالسطر
    المحجوب وقطعته بيفضلوا محجوبين، والباقي زي ما هو.
    """
    wanted = {place for place, source in enumerate(sources) if source in blocked}
    document.sync(rows)
    for index, cue in enumerate(document.cues):
        cue.blocked = index in wanted
    document.target_file = str(srt)
    if not _edoc.save_sidecar(document, srt):
        _vc.log("Automatic tidy: the translation document was not written, so the "
                "blocked lines are not recorded beside the file")


def _write_translation_document(source_path, source_rows, rows, target_lang, target, blocked_places):
    """مستند الترجمة اللي جنب الملف: مصدر كل سطر، والحجب على السطور المحجوبة.

    بيتكتب في نفس اللحظة اللي الملف بيتكتب فيها، من نفس الصفوف، فمفيش مطابقة
    بعدين. الحجب هنا حقيقة على السطر: بيعدي مع المستند في كل حفظ.
    """
    try:
        document = _edoc.record_translation(rows, source_rows, source_file=source_path,
                                            target_lang=target_lang, target_file=target)
        for place, _start, _end in blocked_places:
            if 0 <= place < len(document.cues):
                document.cues[place].blocked = True
        if not _edoc.save_sidecar(document, target):
            _vc.log("Translation document not written: the blocked set will not travel with the file")
    except Exception:
        log_exception("Translation document not written")


_ENGINE_PROBLEM_TEXT = {
    "engine_missing": "this build has no engine with that name",
    "models_missing": "its offline models are not installed",
    "key_missing": "no API key is saved for it",
    "key_vault_failed": "its saved API key could not be read",
    "online_off": "online engines are off",
    "no_route": "it has no offline route for this language pair",
}


def _engine_stop_message(chosen, problem, fallback=""):
    """سبب وقوف التشغيل: المحرك اللي المستخدم اختاره، واللي كان هيشتغل مكانه.

    الاتنين بالاسم في نفس الرسالة، لأن «محرك تاني اشتغل» و«مفيش ترجمة» هما
    الضرر اللي الفتحة دي بتقفله؛ الرسالة بتقول اللي حصل واللي كان ممكن يحصل.
    """
    reason = _i18n.t(_ENGINE_PROBLEM_TEXT.get(problem) or problem)
    chosen_label = engine_label(chosen, short=True)
    # البديل بيتسمّى لو كان محرك حقيقي غير اللي اتختار. «auto» سلسلة مش محرك:
    # اللي كانت هتشتغل منها مش معروف قبل ما تشتغل، فاسمها مش اسم اللي كان
    # هيشتغل، وقول «Auto» هنا ادعاء عن حاجة ما حصلتش.
    nameable = str(fallback or "").lower()
    if (nameable and nameable != str(chosen).lower()
            and nameable in _translate.engine_ids() and nameable != "auto"):
        return _i18n.t("%s was chosen for this run and cannot run here: %s. "
                       "It stopped instead of switching to %s.") % (
            chosen_label, reason, engine_label(fallback, short=True))
    # مفيش بديل مسمّى كان هيتشغّل: ما بنقولش إن فيه واحد كان مستني
    return _i18n.t("%s cannot run here: %s. Nothing was translated, and no "
                   "other engine was used.") % (chosen_label, reason)


def auto_after(video, srt, settings, on_status, job=None, progress=None,
               on_engine=None):
    """الخطوات اللي بعد التفريغ لما «الخطوات الجاية» شغالة: ترتيب السطور، ترجمة، حرق.

    نفس ترتيب تاب التفريغ في Tk: الترتيب بيحصل دايمًا، والترجمة والحرق بس لو
    auto_flow شغال. بيرجّع قاموس فيه الملفات اللي اتطلعت، وملاحظات اللي اتخطى،
    ورسالة الخطأ الحقيقية لكل خطوة فشلت، وحالة الملف:

    {"srt", "lines", "translated", "burned", "notes": [...],
     "errors": [{"step": "translate", "message": "..."}], "state": "done",
     "already_in": "", "engine": ""}

    الحالة من filestate: تم / تم من غير ترجمة / تم من غير حرق / تم من غير
    ترجمة ولا حرق. الفشل ما بيتدفنش في notes بس، لأن الملف كان بيتحسب ناجح.
    "already_in" بتتحط لما اللغة المطلوبة تطلع هي نفس لغة الملف: الحالة تفضل
    «تم»، والسبب بيمشي للواجهة بدل ما الترجمة تتخطّى من غير كلمة.

    "engine" هو المحرك اللي ترجم فعلًا (مفيد مع auto اللي بيختار)، و"on_engine"
    بيتبعت له نفس الاسم: الفحص الشامل بيسجّل بيه أي محرك اشتغل بدل ما يفترض.
    """
    settings = settings or {}
    job = job or new_job()
    cancel = job.get("cancel") or threading.Event()
    on_status = on_status or (lambda text: None)
    progress = progress or (lambda *args: None)
    out = {"srt": srt, "lines": 0, "translated": "", "burned": "", "notes": [],
           "errors": [], "state": _filestate.DONE, "already_in": "", "engine": "",
           "translation": ""}

    def note(code, step=None, error=None):
        """تسجيل خطوة اتخطّت أو فشلت: رمز في notes، ورسالة الخطأ لو فيه."""
        out["notes"].append(code)
        if error is not None:
            out["errors"].append({"step": step or code,
                                  "message": str(error)[:300] or error.__class__.__name__})
        out["state"] = _filestate.state_for(out["notes"])

    def finish():
        out["state"] = _filestate.state_for(out["notes"])
        # السبب بيتحسب من نفس الملاحظات، فالصف والتقرير يقولو «وقعت» ولا
        # «اتخطّت» بدل ما الاتنين يبقوا «من غير ترجمة» وخلاص.
        out["translation"] = _filestate.translation_reason(out["notes"])
        return out

    family = current_family(settings, srt)
    try:
        rows = _subtitles.read_subs(srt)
        # الحجب حقيقة على السطر في المستند اللي جنب الملف. الترتيب بيعيد بناء
        # الصفوف، فبيتنقل مع السطر اللي طلع منه - ومن غير كده المستند ما بقاش
        # يوصف الملف، والحرق كان يرفضه كله ويمشي بنص المصدر.
        document = _edoc.attach(srt, rows)
        blocked = set(document.blocked())
        fixed, sources = _subtitles.reflow_with_source(
            _subtitles.fix_timings(rows), family, hard_breaks=blocked)
        # بعد التفريغ: تمريرة جودة القراءة (مقفولة افتراضيًا)
        fixed, _report = quality_pass(fixed, family, settings, srt)
        if blocked and len(sources) != len(fixed):
            # مش قادرين نعرف أي سطر نهائي جه من السطر المحجوب، فمفيش ترتيب:
            # ملف بيتبني من غير ما نعرف حكم الحجب عليه أسوأ من ملف ما اترتبش.
            _vc.log("Automatic tidy skipped: the reading pass changed the number of "
                    "lines, so the blocked lines could not be carried to the new ones")
            note(AUTO_NOTE_TIDY, step=AUTO_NOTE_TIDY,
                 error="the reading pass changed the number of lines, so the tidy was "
                       "skipped to keep the blocked lines recorded")
        else:
            _subtitles.write_srt(srt, fixed)
            if blocked:
                _write_tidy_document(srt, document, fixed, sources, blocked)
            out["lines"] = len(fixed)
            _vc.log("Automatic tidy: %d lines" % len(fixed))
    except _vc.Cancelled:
        raise
    except Exception as error:
        log_exception("Automatic tidy failed")
        note(AUTO_NOTE_TIDY, error=error)

    if not settings.get("auto_flow"):
        return finish()

    target = str(settings.get("auto_translate_to") or "off")
    # اللغة اللي الملف بيها فعلًا: المكتشفة من التفريغ، أو اللي المستخدم حددها.
    # "auto" مش لغة، والـ"ar" الافتراضية مش اكتشاف — فلو مفيش واحدة منهم، اللغة
    # مش معروفة، والكود ما بيدّعيش إنه عارفها.
    chosen = str(settings.get("language") or "")
    if chosen == "auto":
        chosen = ""
    established = detected_language() or chosen
    source = established
    # المحرك اللي المستخدم اختاره للتشغيل ده. الاسم الفاضي معناه إنه مااختارش،
    # وساعتها الافتراضي هو اللي بيشتغل - ده مش استبدال لاختيار.
    chosen_engine = str(settings.get("translate_engine") or "")
    engine_name = chosen_engine or _translate.DEFAULT_ENGINE
    if target and target != "off" and not established:
        # مفيش لغة معروفة: الترجمة بتتخطّى والسبب بيتقال. التخمين بالـ"ar" كان
        # بيخلّي أي محرك يترجم الملف عربي، ولو الهدف عربي كان بيدّعي إن الملف
        # أصلًا عربي ويسكته. الملف بيفضل زي ما اتفشّر، والحرق بيكمل على النص ده.
        _vc.log("Automatic translation skipped: the source language was not detected")
        note(AUTO_NOTE_TRANSLATE, step=AUTO_NOTE_TRANSLATE,
             error="the source language was not detected, so the subtitles stay as "
                   "transcribed and are not translated")
    elif target and target != "off" and target == established:
        # الملف أصلًا باللغة المطلوبة: مفيش ترجمة تتعمل، وده مش فشل ومش تخطّي
        # صامت. الحالة تفضل «تم» (المخرج فعلًا باللغة المطلوبة)، والسبب
        # بيتكتب في السجل وفي ملاحظات الملف عشان صف الترجمة يقول ليه.
        _vc.log("Automatic translation not needed: the transcript is already %s" % target)
        note(AUTO_NOTE_ALREADY, step=AUTO_NOTE_TRANSLATE)
        out["already_in"] = target
    elif target and target != "off":
        configure_keys(settings)
        # الاختيار ما بيتستبدلش بصامت: محرك النسخة دي مش فيه، أو موديل Argos
        # ناقص، أو مفتاح ناقص، أو الأونلاين مقفول — الملف بيوقف ويقول السبب،
        # بدل ما يترجم بمحرك تاني أو يتخطى الترجمة ويسيبه «تم من غير ترجمة».
        problem = _translate.run_problem(_vc.MODELS_DIR, engine_name, settings,
                                         source, target)
        # الحالة اللي مفيش فيها لغة معروفة اتخطّت فوق قبل ما نوصل هنا، فمفيش
        # فرع تاني للمحرك في الحالة دي: أي مشكلة هنا وقف بيقول سببه.
        if problem:
            raise _translate.EngineNotAvailable(
                _engine_stop_message(chosen_engine or engine_name, problem,
                                     str(settings.get("translate_engine_fallback") or "")))
        else:
            on_status(_i18n.t("Translating..."))

            def note_engine(name):
                """المحرك اللي ترجم فعلًا: في out، ولللي طلبه (الفحص الشامل)."""
                out["engine"] = str(name or "")
                if on_engine is None:
                    return
                try:
                    on_engine(name)
                except Exception:
                    log_exception("on_engine failed")

            try:
                # نفس اللي الترجمة التفاعلية بتبعته: القاموس والتصحيحات من
                # الإعدادات. الشغل التلقائي كان بيترجم من غيرهم، فالملف نفسه
                # بيطلع مختلف حسب مين اللي بدأ الترجمة.
                translated, _count, _blocked = translate_file(
                    srt, source, target, engine_name, progress, cancel,
                    on_engine=note_engine,
                    glossary=parse_glossary(settings.get("glossary_text")),
                    corrections=parse_corrections(settings.get("corrections_text")),
                    quality=bool(settings.get("reading_pass")))
                # إعادة الترجمة بتحمي السطور اللي المستخدم عدّلها بإيده
                translated = merge_kept_edits(translated, srt, target)
                srt = translated
                out["srt"] = translated
                out["translated"] = translated
                if not out["engine"]:
                    # محرك صريح: translate_file بيندي on_engine في مسار auto
                    # بس، والاسم هنا هو اللي اشتغل فعلًا في الحالتين.
                    note_engine(engine_name)
            except _vc.Cancelled:
                raise
            except Exception as error:
                log_exception("Automatic translation failed")
                note(AUTO_NOTE_TRANSLATE_FAILED, step=AUTO_NOTE_TRANSLATE, error=error)

    if not has_video_stream(video):
        _vc.log("Audio input - skipping the burn step")
        # ملف صوت: مفيش حرق أصلاً، فالحالة تفضل «تم» والملاحظة للشرح بس
        out["notes"].append(AUTO_NOTE_NO_VIDEO)
        return finish()
    # سطر محجوب في الملف اللي بيتحرق معناها المشاهد بيشوف نص بلغة مش بلغته.
    # الملف اللي المستخدم بيفتحه بيفضل زي ما هو (النص الأصلي على السطر المحجوب،
    # عشان يشوف إيه اللي محتاج تصليح)، والحرق بياخد نسخة السطور المحجوبة فيها
    # فاضية: صمت على السطر بدل سطر مش مقروء.
    try:
        _rows = _subtitles.read_subs(srt)
    except Exception:
        _rows = []
    blocked, _why = _document_blocked(srt, _rows)
    if blocked:
        out["blocked_cues"] = [place + 1 for place in blocked]
        if len(blocked) >= len(_rows):
            # كل السطور محجوبة: دي ترجمة فشلت، مش ترجمة فيها فراغات
            note(AUTO_NOTE_BLOCKED, step=AUTO_NOTE_TRANSLATE,
                 error="all %d cues were blocked, so there is nothing to burn; "
                       "the subtitle file is kept for repair" % len(blocked))
            return finish()
        out["notes"].append(AUTO_NOTE_BLOCKED)
        out["state"] = _filestate.state_for(out["notes"])
    if settings.get("auto_burn", True):
        # النص اللي بيتحرق بيتقال: ملف بيتحرق بنص المصدر بعد ترجمة وقعت مش
        # زي ملف اتحرق بترجمته، واللي بيقرا السجل لازم يعرف إيه اللي اتحرق.
        source_text = not out["translated"]
        out["burn_text"] = "source" if source_text else "translated"
        if source_text:
            _vc.log("Burning the source text: there is no translation for this file")
        on_status(_i18n.t("Burning the subtitles into the video (re-encode, takes time)"))
        try:
            out["burned"] = burn(video, srt, job, on_status, auto_style(settings, srt),
                                 top=str(settings.get("position", "Bottom")).lower() == "top")
            _vc.log("Burning finished: " + out["burned"])
        except _vc.Cancelled:
            raise
        except Exception as error:
            log_exception("Automatic burning failed")
            note(AUTO_NOTE_BURN, error=error)
    return finish()


# ---------- فحص الأدوات ----------
# قايمة الحزم بتيجي من firstrun.REQUIRED نفسها، عشان صفحة الفحص وتاب التثبيت في Tk
# ما يقدروش يختلفوا على «إيه الناقص».
_REQUIRED_KEYS = {"faster_whisper": "whisper", "pysubs2": "subs", "tkinterdnd2": "dnd",
                  "ctranslate2": "ctranslate2", "sentencepiece": "sentencepiece",
                  "fpdf": "pdf", "arabic_reshaper": "arabic", "bidi": "bidi"}

CHECK_ROWS = ("python", "ffmpeg", "whisper", "dnd", "subs", "ctranslate2", "sentencepiece",
              "pdf", "arabic", "bidi", "uharfbuzz", "demucs", "ffsubsync", "subtitle", "models",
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


# ---------- الأداة بتشتغل فعلًا، ولا المسار بس موجود؟ ----------
_VERSION_CACHE = {}


def forget_tool_versions():
    """بعد تسطيب أو إصلاح: الإجابة القديمة مش صالحة."""
    _VERSION_CACHE.clear()


def tool_version(name, timeout=6, refresh=False):
    """بيسأل الأداة إصدارها فعليًا ويرجّع (شغالة؟، أول سطر من ردّها).

    وجود المسار مش دليل إن الأداة بتشتغل: ملف ناقص أو مكتبة ناقصة بيسيبوا
    المسار موجود والتشغيل بيفشل بعدها. السؤال بيتنفّذ مرة واحدة وبيتخزّن،
    لأن الإجابة مش بتتغيّر غير بعد تسطيب.
    """
    if not refresh and name in _VERSION_CACHE:
        return _VERSION_CACHE[name]
    result = (False, "")
    try:
        if name == "ffsubsync":
            command = [_vc.console_python(), "-m", "ffsubsync", "--version"]
        else:
            command = [_vc.tool_path(name) or name, "-version"]
        done = _subprocess.run(command, stdout=_subprocess.PIPE,
                               stderr=_subprocess.STDOUT, timeout=timeout,
                               creationflags=getattr(_vc, "NO_WINDOW", 0))
        lines = (done.stdout or b"").decode("utf-8", "replace").strip().splitlines()
        first = lines[0].strip() if lines else ""
        if done.returncode == 0:
            result = (True, first)
        elif name == "ffsubsync":
            # مش مضمون إن ffsubsync بيعرف --version: بنجرّب -h قبل ما نقول مش شغال
            done = _subprocess.run(command[:-1] + ["-h"], stdout=_subprocess.PIPE,
                                   stderr=_subprocess.STDOUT, timeout=timeout,
                                   creationflags=getattr(_vc, "NO_WINDOW", 0))
            lines = (done.stdout or b"").decode("utf-8", "replace").strip().splitlines()
            if done.returncode == 0 and lines:
                result = (True, lines[0].strip())
    except Exception:
        log_exception("asking %s for its version failed" % name)
        result = (False, "")
    _VERSION_CACHE[name] = result
    return result


def check_status():
    """حالة كل أداة: [{key, label, value, state}] وstate: ok / missing / optional."""
    rows = []

    def add(key, label, value, state):
        rows.append({"key": key, "label": label, "value": value, "state": state})

    version = _sys.version.split()[0]
    python_ok = _vc.FROZEN or _sys.version_info[:2] == (3, 11)
    add("python", "Python 3.11", version, "ok" if python_ok else "warn")

    # بنشغّل الأداتين ونسألهم إصدارهم: وجود المسار لوحده مش دليل
    ffmpeg_ok, ffmpeg_line = tool_version("ffmpeg")
    probe_ok, probe_line = tool_version("ffprobe")
    if ffmpeg_ok and probe_ok:
        add("ffmpeg", "ffmpeg", "%s | %s" % (ffmpeg_line, probe_line), "ok")
    else:
        add("ffmpeg", "ffmpeg",
            ", ".join(name for name, ok in (("ffmpeg", ffmpeg_ok), ("ffprobe", probe_ok)) if not ok),
            "missing")

    # كل حزمة من firstrun، بنفس القايمة اللي التسطيب بيستخدمها
    for module, package in required_packages():
        ok = _module_ok(module)
        add(required_key(module), package,
            _i18n.t("installed") if ok else _i18n.t("not installed"),
            "ok" if ok else ("optional" if module == "uharfbuzz" else "missing"))

    demucs = demucs_available()
    add("demucs", "demucs", _i18n.t("installed") if demucs else _i18n.t("not installed"),
        "ok" if demucs else "optional")

    # ffsubsync بيتشغّل فعلًا ويسأل عن إصداره: الاستيراد لوحده مش دليل
    sync_ok, sync_line = tool_version("ffsubsync")
    if sync_ok:
        add("ffsubsync", "ffsubsync", sync_line, "ok")
    else:
        try:
            sync_found = bool(_vc.ffsubsync_available())
        except Exception:
            sync_found = False
        add("ffsubsync", "ffsubsync",
            _i18n.t("installed") if sync_found else _i18n.t("not installed"), "optional")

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
    # الأمر من firstrun، وهو نفس الملف المثبّت بالبصمة اللي أول تشغيل بيستخدمه.
    # `pip install <اسم>` الحر هنا كان بيقدر يحرّك الجهاز بعيد عن المجموعة اللي
    # setup.bat ثبّتها للتو، ويجيب إصدار مش اللي البرنامج اتجرب عليه.
    command = _vc.firstrun.install_command()
    if not command:
        raise RuntimeError(_i18n.t(
            "The pinned package list is missing from the program folder, so nothing can "
            "be installed from it. Run setup.bat again or reinstall the app."))
    _vc.log("Installing from " + _vc.firstrun.PINNED_REQUIREMENTS + ": " + " ".join(packages))
    job = {"cancel": cancel or threading.Event(), "proc": None}
    output = _vc.run_cmd(command, job, on_line=(lambda line: progress(str(line).strip()) if progress else None))
    tail = [line for line in str(output or "").strip().splitlines() if line.strip()][-2:]
    forget_tool_versions()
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
    """srt/ass → [[بداية، نهاية، نص], ...]

    مسار فاضي معناه «مفيش ترجمة اتكتبت»، مش ملف مفقود: الملف اللي مافيهوش
    كلام بيرجع من التفريغ بـsrt فاضي، وقرايته كانت بترمي FileNotFoundError
    على '' في subtitles._subtitle_bytes، والواجهة كانت بتسجّلها كأنها عطل في
    عدّ السطور («counting low confidence lines failed») والملف يتحسب «تم».
    مسار مش موجود فعلًا بيفضل يرمي زي الأول، عشان الخطأ الحقيقي ما يتدفنش.
    """
    if not path:
        return []
    return _subtitles.read_subs(path)


def save_subs(path, rows):
    """Save the real subtitle format, with a backup before atomic replacement."""
    import shutil
    import tempfile
    rows = [[float(row[0]), float(row[1]), str(row[2])] for row in rows]
    if not rows:
        raise RuntimeError(_i18n.t("There are no lines in this file."))
    target = str(path)
    extension = os.path.splitext(target)[1].lower()
    if extension == ".ass":
        # Preserve the existing ASS-to-SRT copy behavior and the original ASS.
        target = os.path.splitext(target)[0] + ".srt"
        extension = ".srt"
    if extension not in (".srt", ".vtt", ".ssa"):
        raise RuntimeError(_i18n.t("This subtitle format cannot be saved here. Use Save As."))
    if extension == ".vtt":
        writer = lambda temporary: _subtitles.write_edited_vtt(temporary, target, rows)
    elif extension == ".ssa":
        writer = lambda temporary: _subtitles.write_edited_ssa(temporary, target, rows)
    else:
        writer = lambda temporary: _vc.write_srt_rows(temporary, rows)
    fd, temporary = tempfile.mkstemp(prefix=".subflow-save-", suffix=extension,
                                     dir=os.path.dirname(os.path.abspath(target)))
    os.close(fd)
    try:
        writer(temporary)
        if os.path.exists(target):
            shutil.copy2(target, target + ".bak")
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

    _vc.log("Saved: " + target)
    return target


def tidy_rows(rows, family=None):
    """يرتّب السطور: توقيتات متسقة، وكروت في حدود السطرين."""
    family = family or _subtitles.family_from_text(" ".join(str(row[2]) for row in rows[:40]))
    return _subtitles.reflow(_subtitles.fix_timings(rows), family)


def tidy_plan(rows, family=None):
    """نفس tidy_rows، بس مع ملخص اللي هيتغيّر — الواجهة بتعلنه وتستأذن قبله."""
    return _langs.tidy_plan(rows, family)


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


def preflight(videos, settings, hours=None, estimated=False):
    """حساب المساحة قبل التشغيل بنفس معادلة Tk: جيجا أساسي + الموديل لو مش منزّل +
    ساعة وربع لكل ساعة فيديو (مضروبة في 2.2 لو فصل الموسيقى شغال).

    `hours` بييجي من اللي الطابور عارفه، عشان اللي على خيط الواجهة ما يشغّلش
    ffprobe وهو واقف. `estimated` معناها إن الرقم ده حد أدنى: فيه ملفات مدتها
    لسه مش معروفة، والسطر بيقول كده بدل ما يبان قرار.
    """
    settings = settings or {}
    quality = settings.get("quality", "small")
    cached = model_cached(quality)
    free = free_space_gb()
    if hours is None:
        hours = video_hours(videos[0]) if videos else 0.0
        estimated = False
    factor = 2.2 if settings.get("demucs") else 1.0
    size_mb = model_sizes().get(quality, 464)
    model_gb = 0.0 if cached else size_mb / 1024.0
    needed = 1.0 + model_gb + hours * 1.2 * factor
    return {"free_gb": round(free, 1), "needed_gb": round(needed, 1),
            "model_mb": 0 if cached else size_mb, "model_cached": cached,
            "hours": round(hours, 2), "hours_estimated": bool(estimated),
            "enough": free >= needed}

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

EXPORT_KINDS = ("vtt", "ass", "ssa", "txt", "docx", "pdf")


def pdf_available():
    """مكتبة PDF متسطّبة؟ (fpdf2 + تشكيل العربي)"""
    try:
        return bool(_exports.pdf_available())
    except Exception:
        return False


def export_subs(path, kind):
    """srt/ass → vtt أو ass أو ssa أو txt أو docx أو pdf في فولدر الناتج. بيرجّع (المسار، عدد السطور)."""
    kind = str(kind or "").lower()
    if kind not in EXPORT_KINDS:
        raise RuntimeError("unknown export format: %r" % kind)
    rows = _subtitles.read_subs(path)
    if not rows:
        raise RuntimeError(_i18n.t("No subtitle lines in this file."))
    # المحجوب ما بيتصدّرش: نفس القرار اللي الحرق بياخده، من نفس المستند.
    rows, blocked = export_rows(path, rows)
    base = os.path.splitext(os.path.basename(str(path)))[0]
    os.makedirs(_vc.OUT_DIR, exist_ok=True)
    target = _vc.unique_path(os.path.join(_vc.OUT_DIR, base + "." + kind))
    if kind == "vtt":
        _exports.write_vtt(target, rows)
    elif kind == "ass":
        _vc.write_ass_file(target, rows, _vc.load_settings())
    elif kind == "ssa":
        # نفس ستايل الحرق، بصيغة SSA القديمة (v4.00) بدل ASS (v4.00+)
        style = _vc.load_settings()
        sample = " ".join(str(row[2]) for row in rows[:5])
        family = _subtitles.family_from_text(sample) if sample.strip() else "arabic"
        _exports.write_ssa(target, rows,
                           font=style.get("font_name") or _subtitles.font_for(family),
                           size=int(style.get("font_size", _subtitles.DEFAULT_FONT_SIZE)
                         or _subtitles.DEFAULT_FONT_SIZE),
                           color=dict(_vc.COLORS).get(style.get("font_color", "White"), "#FFFFFF"),
                           # «بدون حدود» (0) اختيار حقيقي، و"" غياب: القرار في
                           # مُحلّل واحد بدل نسخة تانية من القاعدة هنا
                           outline=_subtitles.outline_width(style.get("outline")),
                           position=style.get("position", "Bottom"))
    elif kind == "txt":
        _exports.write_txt(target, rows)
    elif kind == "docx":
        _exports.write_docx(target, rows, title=base)
    else:
        if not pdf_available():
            raise RuntimeError(_i18n.t("PDF export needs one extra library (fpdf2) - run the setup again to install it"))
        _exports.write_pdf(target, rows, title=base)
    if blocked:
        _vc.log("Exported: %s (%d blocked line(s) blanked: %s)"
                % (target, len(blocked), ",".join(str(place + 1) for place in blocked[:5])))
    else:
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


def preview_burn(video, srt, job, on_status, style, top=False, seconds=30):
    """بيحرق أول 30 ثانية بس. نفس أسلوب burn_subs بالظبط، بس بـ-t.

    الحرق الكامل في video_clean.burn_subs ومش بيتغيّر؛ ده مدخل زيادة للواجهة
    عشان المستخدم يشوف الشكل قبل ما يستنى حرق الملف كله. والمعاينة بتقرا نفس
    اللي الحرق الكامل بيقراه: السطور المحجوبة بتطلع فاضية فيها كمان.
    """
    source, temp, _reason = burn_source(srt)
    try:
        return _preview_burn_source(video, source, job, on_status, style, top, seconds)
    finally:
        _discard(temp)


def _preview_burn_source(video, srt, job, on_status, style, top, seconds):
    import shutil
    import tempfile
    ffmpeg = _vc.tool_path("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(_i18n.t("ffmpeg is not in PATH"))
    if not _vc.has_video_stream(video):
        raise RuntimeError(_i18n.t("Burning needs a file with a video track, and this file has none"))
    os.makedirs(_vc.OUT_DIR, exist_ok=True)
    # كل معاينة ليها فولدرها. الفولدر الثابت `WORK_DIR/burn` كان بيخلي معاينتين
    # في نفس الوقت ياخدوا نفس المكان: واحدة بتشيل فولدر التانية وهي شغالة،
    # والـsubtitles بتاعتها بتتبدّل تحت رجليها. نفس الغلطة اللي في #360، من
    # الباب اللي جنبها.
    os.makedirs(_vc.WORK_DIR, exist_ok=True)
    burn_dir = tempfile.mkdtemp(prefix="burn-", dir=_vc.WORK_DIR)
    _vc.write_burnable_srt(srt, os.path.join(burn_dir, "subs.srt"), top=bool(top))
    name = _vc.fit_name(os.path.splitext(os.path.basename(video))[0])
    target = _vc.unique_path(os.path.join(_vc.OUT_DIR, name + "_preview.mp4"))
    if on_status:
        on_status(_i18n.t("Burning the subtitles into the video (re-encode, takes time)"))
    command = [ffmpeg, "-y", "-t", str(int(seconds)), "-i", video,
               "-vf", "subtitles=subs.srt:force_style='%s'" % (style or "FontName=Arial,FontSize=18"),
               "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
               "-c:a", "aac", "-b:a", "160k", target]
    try:
        _vc.run_cmd(command, job, cwd=burn_dir)
    except BaseException:
        _vc._remove_quietly(target)
        raise
    finally:
        shutil.rmtree(burn_dir, ignore_errors=True)
    _vc.log("Preview burned: " + target)
    return target


def audio_peaks(path, buckets=220, should_stop=None, chunk_bytes=1 << 16):
    """أعمدة الموجة من الصوت نفسه (ffmpeg → pcm)، مرجّعة 0..1.

    لو ffmpeg مش موجود أو الملف مش مقروء بترجّع قايمة فاضية، والواجهة بترسم
    شكل من السطور بدل ما الشاشة تبقى فاضية.

    الذاكرة محدودة بعدد الأعمدة: البايتات بتتقري شريحة شريحة، وكل 100 مللي
    (400 عينة على 4 كيلوهرتز) بتتحول لقمة واحدة، والقايمة بتتقصّر بالنص لما
    تعدّي 4 أضعاف عدد الأعمدة. فاللي بيتحفظ قايمة صغيرة، مش تفريغ الملف.

    والقمة مش المتوسط: المتوسط بيمسح الطفرة على عرض الشريحة كلها، فنقرة نص
    ثانية كانت بتطلع بلوك 8 ثواني (قياس على ملف 30 ثانية فيه نغمة نص ثانية
    عند 10 ثانية: الأساس 4 أعمدة فوق 0.2، والمتوسط 55 عمود من 7.5 لـ14.9
    ثانية). القمة بتحافظ على مكان الصوت وعرضه.

    و`should_stop` بيتسأل بين الشرائح: الإلغاء بيقفل العملية ويرجّع [] بدل ما
    يستنى التفريغ كله.
    """
    import array
    import subprocess
    ffmpeg = _vc.tool_path("ffmpeg")
    if not ffmpeg or not path:
        return []
    try:
        proc = childproc.spawn(
            [ffmpeg, "-v", "quiet", "-i", path, "-ac", "1", "-ar", "4000",
             "-f", "s16le", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except Exception:
        log_exception("audio_peaks failed")
        return []

    bin_samples = max(1, PEAK_BIN_SAMPLES)
    keep = max(4, 4 * int(buckets or 1))
    bins = []
    pending = array.array("h")

    def shorten(values):
        """نصّ القايمة بالاحتفاظ بقمة كل جوز: الذاكرة تفضل محدودة والدقة تقل بنص."""
        for index in range(len(values) // 2):
            left = values[2 * index]
            right = values[2 * index + 1]
            values[index] = left if left > right else right
        del values[len(values) // 2:]

    try:
        while True:
            if should_stop is not None:
                try:
                    stopping = bool(should_stop())
                except Exception:
                    stopping = False
                if stopping or proc.poll() is not None:
                    _kill_quietly(proc)
                    return []
            chunk = proc.stdout.read(chunk_bytes)
            if not chunk:
                break
            pending.frombytes(chunk[:len(chunk) // 2 * 2])
            while len(pending) >= bin_samples:
                piece = pending[:bin_samples]
                del pending[:bin_samples]
                peak = max(max(piece), -min(piece)) / 32768.0
                bins.append(peak)
                if len(bins) >= keep:
                    shorten(bins)
        if len(pending):
            piece = pending[:]
            bins.append(max(max(piece), -min(piece)) / 32768.0)
        proc.wait(timeout=30)
    except Exception:
        _kill_quietly(proc)
        log_exception("audio_peaks failed")
        return []
    finally:
        try:
            if proc.stdout is not None:
                proc.stdout.close()
        except Exception:
            _vc.diag.swallowed()

    if not bins:
        return []
    peaks = []
    for index in range(buckets):
        left = index * len(bins) // buckets
        right = max(left + 1, (index + 1) * len(bins) // buckets)
        peaks.append(max(bins[left:right]))
    top = max(peaks) or 1.0
    return [min(1.0, value / top) for value in peaks]


# 100 مللي على 4 كيلوهرتز: أضيق من أي كارت، وواسع كفاية إن القايمة تفضل صغيرة.
PEAK_BIN_SAMPLES = 400


def _kill_quietly(proc):
    """إغلاق عملية بلا ضجة: الإلغاء مسار عادي مش خطأ.

    وبيموّت الشجرة معاها: قراءة القمم بتشغّل ffmpeg، وffmpeg بيطلّع عملية
    تانية. `proc.kill()` كان بيسيب الطفل شغال بعد ما القارئ يقفل.
    """
    childproc.kill_tree(proc)
    try:
        proc.wait(timeout=5)
    except Exception:
        _vc.diag.swallowed()


def outputs_for(video, srt="", txt="", extras=(), burned=""):
    """اللي الملف ده طلّعه فعلًا، بمسارات موجودة على الجهاز بس.

    المصادر هي نفس مخارج المحرك: الصوت المستخرج، نسخة الصوت المنزوع الضوضاء،
    فصل demucs (vocals / music)، نسخة الصوت النضيف، الترجمة، النص، والفيديو
    المحروق. أي ملف مش موجود مش بيتحط في القايمة.
    """
    out = []

    def add(kind, path):
        path = str(path or "")
        if path and os.path.isfile(path):
            out.append({"kind": kind, "path": path})

    add("audio", os.path.join(_vc.WORK_DIR, "audio.wav"))
    add("denoised", os.path.join(_vc.WORK_DIR, "speech_clean.wav"))
    separated = os.path.join(_vc.WORK_DIR, "sep", "htdemucs", "audio")
    add("vocals", os.path.join(separated, "vocals.wav"))
    add("music", os.path.join(separated, "no_vocals.wav"))
    for path in list(extras or []):
        name = str(path).lower()
        if name.endswith("_clean.mp4"):
            add("clean_video", path)
        elif name.endswith(".wav"):
            add("audio_copy", path)
        elif name.endswith("_subtitled.mp4"):
            add("burned", path)
    add("srt", srt)
    add("txt", txt)
    add("burned", burned)
    return out
