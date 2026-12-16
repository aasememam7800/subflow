# -*- coding: utf-8 -*-
"""كاتب تسلسلي وautosave مجمّع فوق ProjectController، بلا ربط واجهة.

العقد:
- خيط I/O واحد يملك ProjectController (وبالتالي اتصال SQLite) من لحظة
  إنشائه حتى إغلاقه؛ لا خيط آخر يلمس Controller أو Store.
- التعديلات تُجمّع في ذاكرة الكاتب حسب segment (الأحدث يفوز) ولا تُطبّق
  على Controller إلا عند autosave أو flush أو view، فتندمج دفعات الكتابة
  المتقاربة في كتابة واحدة.
- debounce قابل للحقن (timer_factory) للاختبار الحتمي؛ الافتراضي
  threading.Timer. كل تعديل يعيد ضبط المؤقت.
- dirty generations: كل تعديل له جيل متزايد. لا يُمسح dirty إلا عن جيل
  نجح حفظه فعلًا؛ تعديل يصل أثناء حفظ جارٍ يبقى dirty، وفشل الحفظ يبقي
  الدفعة كلها dirty ليعاد المحاولة، بلا نجاح زائف أبدًا.
- flush حاجز (barrier): ينتظر حفظ كل ما قُدّم قبله، ولا يشمل ما بعده.
- locked/busy: إعادة محدودة بتراجع، ثم خطأ صريح يبقي dirty.
"""
import queue
import threading
import time

import project_controller as _pc

DEFAULT_DEBOUNCE_MS = 650
_LOCKED_WORDS = ("locked", "busy")


class ProjectWriterError(Exception):
    pass


def _is_locked(exc):
    msg = str(exc).lower()
    return any(word in msg for word in _LOCKED_WORDS)


class _Job:
    __slots__ = ("kind", "target_seq", "flush", "done", "result", "error")

    def __init__(self, kind, target_seq=0, flush=True):
        self.kind = kind                # save | view | snapshot | identity | close
        self.target_seq = target_seq
        self.flush = flush
        self.done = threading.Event()
        self.result = None
        self.error = None


class SerialProjectWriter:
    """واجهة آمنة للخيوط؛ كل I/O فعلي على خيط واحد مخصص."""

    def __init__(self, path, debounce_ms=DEFAULT_DEBOUNCE_MS,
                 controller_factory=None, timer_factory=None,
                 max_retries=3, retry_backoff_s=0.05, sleep=None):
        if not 0 <= debounce_ms <= 5000:
            raise ValueError("debounce_ms خارج نطاق معقول: %r" % debounce_ms)
        self._path = path
        self._debounce_s = debounce_ms / 1000.0
        self._controller_factory = controller_factory or _pc.ProjectController
        self._timer_factory = timer_factory or threading.Timer
        self._max_retries = max(1, int(max_retries))
        self._retry_backoff_s = retry_backoff_s
        self._sleep = sleep or time.sleep

        self._lock = threading.Lock()
        self._queue = queue.Queue()
        self._pending_rows = {}         # idx -> (seq, SegmentRow)
        self._pending_replace = None    # (seq, ProjectView)
        self._seq = 0                   # جيل آخر تعديل مقدّم
        self._saved_seq = 0             # آخر جيل حُفظ فعلًا
        self._dirty = {}                # idx -> seq (أو -1 للبنيوي)
        self._timer = None
        self._closed = False
        self._last_error = None

        self._ready = threading.Event()
        self._init_error = None
        self._thread = threading.Thread(
            target=self._run, name="subflow-project-writer", daemon=True)
        self._thread.start()
        self._ready.wait()
        if self._init_error is not None:
            self._thread.join()
            raise self._init_error

    # -- حالة (قراءة آمنة من أي خيط) ------------------------------------
    @property
    def is_dirty(self):
        with self._lock:
            return bool(self._dirty)

    @property
    def dirty_segment_ids(self):
        with self._lock:
            return frozenset(i for i in self._dirty if i >= 0)

    @property
    def generation(self):
        with self._lock:
            return self._seq

    @property
    def saved_generation(self):
        with self._lock:
            return self._saved_seq

    @property
    def last_error(self):
        with self._lock:
            return self._last_error

    # -- تقديم تعديلات (بلا I/O) -----------------------------------------
    def submit_update(self, row):
        """تجميع تعديل سطر؛ الأحدث لنفس idx يفوز قبل أي كتابة."""
        _pc.row_to_segment(row)         # تحقق فوري: خطأ الآن لا عند الحفظ
        with self._lock:
            self._ensure_open_locked()
            self._seq += 1
            self._pending_rows[row.idx] = (self._seq, row)
            self._dirty[row.idx] = self._seq
            self._schedule_locked()

    def submit_replace(self, view):
        """تعديل بنيوي كامل؛ يلغي تعديلات سطور سابقة له لم تُحفظ بعد."""
        _pc.view_to_project(view)       # تحقق فوري
        with self._lock:
            self._ensure_open_locked()
            self._seq += 1
            self._pending_replace = (self._seq, view)
            self._pending_rows = {
                i: v for i, v in self._pending_rows.items()
                if v[0] > self._seq}
            self._dirty = {i: s for i, s in self._dirty.items()
                           if s > self._seq}
            self._dirty[-1] = self._seq
            self._schedule_locked()

    # -- حواجز ------------------------------------------------------------
    def flush(self, timeout=None):
        """حاجز: يحفظ كل ما قُدّم قبل النداء وينتظر النتيجة.

        يرجع True إن كُتب شيء. عند فشل يرفع الخطأ ويبقى dirty كما هو.
        """
        with self._lock:
            self._ensure_open_locked()
            target = self._seq
            self._cancel_timer_locked()
        job = _Job("save", target_seq=target)
        self._queue.put(job)
        if not job.done.wait(timeout):
            raise ProjectWriterError("flush لم يكتمل في الوقت المحدد")
        if job.error is not None:
            raise job.error
        return job.result

    def snapshot(self, timeout=None):
        """لقطة كاملة تشمل المجمّع حتى الآن، دون حفظ الأصل أو مسح dirty."""
        with self._lock:
            self._ensure_open_locked()
            target = self._seq
        job = _Job("snapshot", target_seq=target)
        self._queue.put(job)
        if not job.done.wait(timeout):
            raise ProjectWriterError("snapshot لم يكتمل في الوقت المحدد")
        if job.error is not None:
            raise job.error
        return job.result

    def identity(self, timeout=None):
        """(project_id, revision) من خيط الملكية نفسه."""
        with self._lock:
            self._ensure_open_locked()
        job = _Job("identity")
        self._queue.put(job)
        if not job.done.wait(timeout):
            raise ProjectWriterError("identity لم يكتمل في الوقت المحدد")
        if job.error is not None:
            raise job.error
        return job.result

    def view(self, timeout=None):
        """لقطة تشمل التعديلات المجمّعة غير المحفوظة، دون حفظها."""
        with self._lock:
            self._ensure_open_locked()
            target = self._seq
        job = _Job("view", target_seq=target)
        self._queue.put(job)
        if not job.done.wait(timeout):
            raise ProjectWriterError("view لم يكتمل في الوقت المحدد")
        if job.error is not None:
            raise job.error
        return job.result

    def close(self, flush=True, timeout=None):
        """إغلاق نظيف. فشل flush يرفع ويبقي الكاتب مفتوحًا لإعادة المحاولة؛
        close(flush=False) يتخلص صراحة من غير المحفوظ."""
        with self._lock:
            if self._closed:
                return
            target = self._seq
            self._cancel_timer_locked()
        job = _Job("close", target_seq=target, flush=flush)
        self._queue.put(job)
        if not job.done.wait(timeout):
            raise ProjectWriterError("close لم يكتمل في الوقت المحدد")
        if job.error is not None:
            raise job.error
        self._thread.join(timeout)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close(flush=exc[0] is None)

    # -- داخلي: مؤقت debounce ---------------------------------------------
    def _ensure_open_locked(self):
        if self._closed:
            raise ValueError("SerialProjectWriter مغلق")

    def _schedule_locked(self):
        self._cancel_timer_locked()
        timer = self._timer_factory(self._debounce_s, self._on_debounce)
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _cancel_timer_locked(self):
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_debounce(self):
        with self._lock:
            if self._closed:
                return
            target = self._seq
            self._timer = None
        # autosave بلا انتظار: خطؤه يُسجل في last_error ويبقى dirty،
        # والتعديل التالي أو flush صريح يعيد المحاولة.
        self._queue.put(_Job("save", target_seq=target))

    # -- داخلي: خيط I/O الوحيد ---------------------------------------------
    def _run(self):
        try:
            controller = self._controller_factory(self._path)
        except BaseException as exc:    # يصل للمُنشئ كما هو
            self._init_error = exc
            self._ready.set()
            return
        self._ready.set()
        while True:
            job = self._queue.get()
            try:
                if job.kind == "save":
                    job.result = self._save(controller, job.target_seq)
                elif job.kind == "view":
                    job.result = self._view(controller, job.target_seq)
                elif job.kind == "snapshot":
                    job.result = self._snapshot(controller, job.target_seq)
                elif job.kind == "identity":
                    job.result = (controller.project_id, controller.revision)
                elif job.kind == "close":
                    if job.flush:
                        self._save(controller, job.target_seq)
                    controller.close(flush=False)
                    with self._lock:
                        self._closed = True
                        if not job.flush:
                            self._pending_rows.clear()
                            self._pending_replace = None
                            self._dirty.clear()
                    job.done.set()
                    return
            except BaseException as exc:
                job.error = exc
                with self._lock:
                    self._last_error = exc
            job.done.set()

    def _take_batch(self, target_seq):
        """سحب ما قُدّم حتى target_seq فقط؛ ما بعده يبقى مجمّعًا."""
        with self._lock:
            replace = None
            if (self._pending_replace is not None
                    and self._pending_replace[0] <= target_seq):
                replace = self._pending_replace
                self._pending_replace = None
            rows = {i: v for i, v in self._pending_rows.items()
                    if v[0] <= target_seq}
            for i in rows:
                del self._pending_rows[i]
            return replace, rows

    def _restore_batch(self, replace, rows):
        """إعادة دفعة فاشلة تحت أي تعديلات أحدث وصلت أثناء المحاولة."""
        with self._lock:
            if replace is not None and self._pending_replace is None:
                self._pending_replace = replace
            for idx, (seq, row) in rows.items():
                current = self._pending_rows.get(idx)
                if current is None or current[0] < seq:
                    self._pending_rows[idx] = (seq, row)

    def _apply(self, controller, replace, rows):
        if replace is not None:
            controller.replace_project(replace[1])
        for idx in sorted(rows):
            if replace is None or rows[idx][0] > replace[0]:
                controller.update_segment(rows[idx][1])

    def _save(self, controller, target_seq):
        replace, rows = self._take_batch(target_seq)
        if replace is None and not rows:
            return False
        try:
            self._apply(controller, replace, rows)
            wrote = self._flush_with_retry(controller)
        except BaseException:
            self._restore_batch(replace, rows)
            raise
        # نجاح فعلي فقط يمسح dirty، وعن أجيال هذه الدفعة حصرًا.
        with self._lock:
            self._dirty = {i: s for i, s in self._dirty.items()
                           if s > target_seq}
            if target_seq > self._saved_seq:
                self._saved_seq = target_seq
            self._last_error = None
        return bool(wrote)

    def _view(self, controller, target_seq):
        replace, rows = self._take_batch(target_seq)
        try:
            self._apply(controller, replace, rows)
            return controller.view()
        finally:
            # العرض لا يحفظ: الدفعة تعود مجمّعة وdirty كما هو.
            self._restore_batch(replace, rows)

    def _snapshot(self, controller, target_seq):
        replace, rows = self._take_batch(target_seq)
        try:
            self._apply(controller, replace, rows)
            return controller.snapshot(generation=target_seq)
        finally:
            self._restore_batch(replace, rows)  # اللقطة لا تحفظ الأصل

    def _flush_with_retry(self, controller):
        attempt = 0
        while True:
            try:
                return controller.flush()
            except Exception as exc:
                attempt += 1
                if not _is_locked(exc) or attempt >= self._max_retries:
                    raise
                self._sleep(self._retry_backoff_s * attempt)
