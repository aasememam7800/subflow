# -*- coding: utf-8 -*-
"""مرونة محركات الترجمة: سياسة وقاطع دائرة وحصص، بلا واجهة.

القاعدة الحاكمة: الفلترة بالمسموح قبل أي ترتيب، ولا انتقال صامت
لمدفوع أو أونلاين. السماح لازم يكون صريحًا في السياسة، وكل محاولة
تتسجل بـengine_id وسبب التبديل.
"""
import random
import time
from dataclasses import dataclass, field

# ترتيب التفضيل بعد الفلترة فقط.
PREFERRED_ORDER = ("hy-mt3", "index", "argos", "deepl", "google_cloud",
                   "google", "mymemory")

TRANSIENT = "transient"      # شبكة/429/5xx: retry محدود ثم fallback
UNAVAILABLE = "unavailable"  # غير جاهز/غير مدعوم: fallback
OUTPUT = "output"            # مخرجات فارغة/مشوهة: fallback
CONFIG = "config"            # إعداد/مفتاح: fail-fast
POLICY = "policy"            # سياسة/أمن/حصة صلبة: fail-fast
UNKNOWN = "unknown"


@dataclass(frozen=True)
class EngineDescriptor:
    engine_id: str
    online: bool = False
    paid: bool = False
    ready: bool = True


@dataclass(frozen=True)
class Policy:
    allow_online: bool = False
    allow_paid: bool = False
    order: tuple = PREFERRED_ORDER


@dataclass
class Attempt:
    engine_id: str
    ok: bool
    reason: str = ""
    error_kind: str = ""
    chars: int = 0


class FailFastError(RuntimeError):
    def __init__(self, engine_id, kind, message):
        super().__init__(message)
        self.engine_id = engine_id
        self.kind = kind


class QuotaExceeded(FailFastError):
    pass


def classify_error(error):
    text = str(error or "").lower()
    status = getattr(error, "code", None) or getattr(error, "status", None)
    if status in (401, 403) or any(s in text for s in (
            "api key", "unauthorized", "forbidden", "not available in this build",
            "invalid language pair", "distinct languages")):
        return CONFIG
    if status == 429 or (isinstance(status, int) and status >= 500) or any(
            s in text for s in ("429", "rate limit", "quota", "timed out",
                                "timeout", "connection", "temporarily",
                                "503", "502", "500", "unavailable")):
        # quota هنا حد مزود عابر؛ حصة المستخدم الصلبة QuotaExceeded منفصلة.
        return TRANSIENT
    if any(s in text for s in ("not installed", "not available", "no model",
                                "unsupported")):
        return UNAVAILABLE
    if any(s in text for s in ("empty", "unusable", "returned", "refusal",
                                "warning")):
        return OUTPUT
    return UNKNOWN


def estimate_chars(texts):
    return sum(len(str(t or "")) for t in texts)


@dataclass
class _Breaker:
    failures: int = 0
    opened_at: float = None
    half_open_in_flight: bool = False


class EngineResilience:
    """حالة جلسة واحدة: قاطع لكل محرك + حصص مدفوع + سجل محاولات."""

    def __init__(self, clock=time.monotonic, sleep=time.sleep,
                 rng=random.random, failure_threshold=3, cooldown=60.0,
                 max_retries=2, backoff_base=0.5, quotas=None,
                 warn_ratio=0.8):
        self.clock = clock
        self.sleep = sleep
        self.rng = rng
        self.failure_threshold = max(1, int(failure_threshold))
        self.cooldown = float(cooldown)
        self.max_retries = max(0, int(max_retries))
        self.backoff_base = float(backoff_base)
        self.quotas = dict(quotas or {})       # engine_id -> حد حروف
        self.warn_ratio = float(warn_ratio)
        self.used = {}                          # engine_id -> حروف مستخدمة
        self.breakers = {}
        self.attempts = []
        self.warnings = []

    # ---- سياسة وترتيب ----
    def allowed(self, descriptors, policy=None):
        policy = policy or Policy()
        by_id = {d.engine_id: d for d in descriptors}
        result = []
        for engine_id in policy.order:
            d = by_id.get(engine_id)
            if d is None or not d.ready:
                continue
            if d.online and not policy.allow_online:
                continue
            if d.paid and not policy.allow_paid:
                continue
            result.append(d)
        return result

    # ---- قاطع دائرة ----
    def _breaker(self, engine_id):
        return self.breakers.setdefault(engine_id, _Breaker())

    def breaker_state(self, engine_id):
        b = self._breaker(engine_id)
        if b.opened_at is None:
            return "closed"
        if self.clock() - b.opened_at >= self.cooldown:
            return "half_open"
        return "open"

    def _record_failure(self, engine_id, kind):
        b = self._breaker(engine_id)
        if kind in (CONFIG, POLICY):
            b.failures = self.failure_threshold
            b.opened_at = self.clock()
            return
        b.failures += 1
        if b.failures >= self.failure_threshold:
            b.opened_at = self.clock()

    def _record_success(self, engine_id):
        b = self._breaker(engine_id)
        b.failures = 0
        b.opened_at = None
        b.half_open_in_flight = False

    # ---- حصص ----
    def quota_status(self, engine_id, chars=0):
        limit = self.quotas.get(engine_id)
        if not limit:
            return {"limit": None, "used": self.used.get(engine_id, 0),
                    "ratio": 0.0, "warning": False, "exceeded": False}
        used = self.used.get(engine_id, 0)
        ratio = (used + chars) / float(limit)
        return {"limit": limit, "used": used, "ratio": ratio,
                "warning": ratio >= self.warn_ratio,
                "exceeded": used + chars > limit}

    def _charge(self, engine_id, chars):
        status = self.quota_status(engine_id, chars)
        if status["exceeded"]:
            raise QuotaExceeded(engine_id, POLICY,
                                "paid quota exceeded for %s" % engine_id)
        if status["warning"]:
            self.warnings.append(
                "quota warning: %s at %.0f%%" % (engine_id, status["ratio"] * 100))
        self.used[engine_id] = self.used.get(engine_id, 0) + chars

    # ---- تشغيل ----
    def run(self, descriptors, call, texts=(), policy=None, validate=None):
        """call(descriptor) -> نتيجة. يرجع (نتيجة, engine_id, attempts).

        validate(result) -> (ok, reason) اختياري لمخرجات غير صالحة.
        """
        chars = estimate_chars(texts)
        candidates = self.allowed(descriptors, policy)
        if not candidates:
            raise FailFastError("", POLICY, "no allowed translation engine")
        last_error = None
        for descriptor in candidates:
            engine_id = descriptor.engine_id
            state = self.breaker_state(engine_id)
            if state == "open":
                self.attempts.append(Attempt(engine_id, False,
                                             "circuit open", UNAVAILABLE))
                continue
            if descriptor.paid:
                try:
                    self._charge(engine_id, chars)
                except QuotaExceeded as error:
                    self.attempts.append(Attempt(engine_id, False, str(error),
                                                 POLICY, chars))
                    raise
            retries = 0
            while True:
                try:
                    result = call(descriptor)
                    if validate is not None:
                        ok, reason = validate(result)
                        if not ok:
                            raise _OutputError(reason)
                except _OutputError as error:
                    self._record_failure(engine_id, OUTPUT)
                    self.attempts.append(Attempt(engine_id, False, str(error),
                                                 OUTPUT, chars))
                    last_error = error
                    break
                except Exception as error:
                    kind = classify_error(error)
                    if kind in (CONFIG, POLICY):
                        self._record_failure(engine_id, kind)
                        self.attempts.append(Attempt(engine_id, False,
                                                     str(error), kind, chars))
                        raise FailFastError(engine_id, kind, str(error))
                    if kind == TRANSIENT and retries < self.max_retries:
                        retries += 1
                        delay = self.backoff_base * (2 ** (retries - 1))
                        delay += self.rng() * self.backoff_base
                        self.sleep(delay)
                        continue
                    self._record_failure(engine_id, kind)
                    self.attempts.append(Attempt(engine_id, False, str(error),
                                                 kind, chars))
                    last_error = error
                    break
                self._record_success(engine_id)
                self.attempts.append(Attempt(engine_id, True, "", "", chars))
                return result, engine_id, list(self.attempts)
        raise FailFastError("", UNKNOWN,
                            "no translation engine worked: %s" % last_error)


class _OutputError(RuntimeError):
    pass
