# -*- coding: utf-8 -*-
"""ربط تجريبي بين واجهة Tk وملف المشروع، خلف علم معطّل افتراضيًا.

هذا الموديول لا يستورد tkinter أبدًا: الواجهة تمرر دوال الحوار والحالة،
والاختبارات تمرر بدائل. عند إطفاء العلم لا يُستورد ProjectSession ولا
JobQueue ولا يُلمس أي ملف مشروع؛ مسار SRT الحالي هو الرجوع الكامل.
عند التفعيل فقط: فحص استرداد صريح قبل الفتح، جلسة عبر
ProjectSession (Controller/Writer خلفها)، وطابور JobQueue يحوّل
running إلى interrupted عند الإقلاع دون أي استئناف أو ادعاء تلقائي.
"""
import os
from dataclasses import dataclass, field

FLAG_SETTING = "project_file_experimental"
FLAG_ENV = "SUBFLOW_PROJECT_FILE"
_TRUE = {"1", "true", "on", "yes"}
_FALSE = {"0", "false", "off", "no", ""}


def flag_enabled(settings=None, environ=None):
    """العلم معطّل افتراضيًا؛ البيئة تتغلب على الإعدادات عند وجودها."""
    environ = os.environ if environ is None else environ
    if FLAG_ENV in environ:
        return str(environ.get(FLAG_ENV, "")).strip().lower() in _TRUE
    return bool((settings or {}).get(FLAG_SETTING, False))


@dataclass
class SaveState:
    enabled: bool = False
    path: str = ""
    dirty: bool = False
    generation: int = 0
    saved_generation: int = 0
    interrupted_jobs: list = field(default_factory=list)
    message: str = ""

    def text(self):
        if not self.enabled:
            return ""
        if not self.path:
            return "Project file (experimental): no project open"
        state = "unsaved changes" if self.dirty else "saved"
        text = "Project: %s — %s (generation %d/%d)" % (
            os.path.basename(self.path), state,
            self.saved_generation, self.generation)
        if self.interrupted_jobs:
            text += " — %d interrupted job(s), not resumed" % len(
                self.interrupted_jobs)
        if self.message:
            text += " — " + self.message
        return text


class TkProjectAdapter:
    """نقطة الربط الوحيدة بين Tk وطبقة المشروع.

    ask_recovery(offer) -> choice id أو None للإلغاء؛ لا فتح بلا قرار
    صريح عند إغلاق غير نظيف. on_status(SaveState) يعرض الحالة.
    المصانع قابلة للحقن للاختبار؛ الافتراضي استيراد كسول عند التفعيل.
    """

    def __init__(self, enabled=False, ask_recovery=None, on_status=None,
                 session_factory=None, queue_factory=None,
                 inspect_fn=None, apply_fn=None):
        self.enabled = bool(enabled)
        self._ask_recovery = ask_recovery
        self._on_status = on_status
        self._session_factory = session_factory
        self._queue_factory = queue_factory
        self._inspect_fn = inspect_fn
        self._apply_fn = apply_fn
        self._session = None
        self._queue = None
        self._interrupted = []
        self._message = ""

    # -- حالة -----------------------------------------------------------
    @property
    def is_open(self):
        return self._session is not None

    def status(self):
        if not self.enabled:
            return SaveState(enabled=False)
        if self._session is None:
            return SaveState(enabled=True, message=self._message)
        return SaveState(
            enabled=True, path=self._session.path,
            dirty=bool(self._session.is_dirty),
            generation=int(self._session.generation),
            saved_generation=int(self._session.saved_generation),
            interrupted_jobs=list(self._interrupted),
            message=self._message)

    def _emit(self):
        state = self.status()
        if self._on_status is not None:
            self._on_status(state)
        return state

    def poll_status(self):
        """لنداء Tk الدوري (after): يعيد الحالة الحالية ويعرضها."""
        return self._emit()

    # -- فتح واسترداد ---------------------------------------------------
    def _load_defaults(self):
        if self._inspect_fn is None or self._apply_fn is None:
            import project_session as _session_mod
            self._inspect_fn = self._inspect_fn or _session_mod.inspect_recovery
            self._apply_fn = self._apply_fn or _session_mod.apply_recovery
            self._session_factory = (self._session_factory
                                     or _session_mod.ProjectSession)
        if self._queue_factory is None:
            import job_queue as _queue_mod
            self._queue_factory = _queue_mod.JobQueue

    def open_project(self, path):
        """يفتح مشروعًا عند التفعيل فقط؛ يعيد SaveState أو None عند إلغاء
        الاسترداد. بلا علم: لا لمس للملف ولا استيراد لطبقة المشروع."""
        if not self.enabled:
            return self._emit()
        if self.is_open:
            self.close()
        self._load_defaults()
        offer = self._inspect_fn(path)
        if offer.status not in ("clean", "no_session"):
            choice = (self._ask_recovery(offer)
                      if self._ask_recovery is not None else None)
            if not choice or choice == "keep_for_inspection":
                self._message = "recovery postponed; project not opened"
                self._emit()
                return None
            if choice not in offer.option_ids():
                raise ValueError("recovery choice not offered: %r" % (choice,))
            self._apply_fn(path, choice)
            self._message = "recovery applied: %s" % choice
        else:
            self._message = ""
        session = self._session_factory(path)
        try:
            queue = self._queue_factory(path)
        except BaseException:
            session.close(flush=False)
            raise
        self._session = session
        self._queue = queue
        # interrupted تُعرض فقط؛ لا claim ولا requeue تلقائيًا أبدًا.
        self._interrupted = [job.job_id for job in queue.list("interrupted")]
        return self._emit()

    # -- تحرير وحفظ -----------------------------------------------------
    def _ensure_open(self):
        if not self.enabled or self._session is None:
            raise RuntimeError("no experimental project is open")

    def submit_update(self, row):
        self._ensure_open()
        self._session.submit_update(row)
        return self._emit()

    def submit_replace(self, view):
        self._ensure_open()
        self._session.submit_replace(view)
        return self._emit()

    def flush(self):
        self._ensure_open()
        self._session.flush()
        return self._emit()

    def requeue_interrupted(self, job_id):
        """الاستئناف قرار صريح من المستخدم، مهمة واحدة في كل مرة."""
        self._ensure_open()
        self._queue.requeue(job_id)
        self._interrupted = [j for j in self._interrupted if j != job_id]
        return self._emit()

    def close(self, flush=True):
        if self._session is None:
            return self._emit()
        session, queue = self._session, self._queue
        # الجلسة أولًا: clean لا تُكتب إلا بعد flush ناجح؛ فشلها يبقي
        # كل شيء مفتوحًا لإعادة المحاولة بدل إغلاق صامت.
        session.close(flush=flush)
        self._session = None
        self._queue = None
        self._interrupted = []
        if queue is not None:
            queue.close()
        self._message = ""
        return self._emit()
