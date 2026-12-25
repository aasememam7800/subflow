# -*- coding: utf-8 -*-
"""سجل الأحداث: JSONL منظّم بجانب السجل النصّي، ومنه بيتولّد التقرير.

المشكلة اللي بيحلّها: السجل النصّي بيقول «حصل كذا» من غير خيط ولا معرّف ولا
خيط تنفيذ، فسؤال «الصف مش ظهر» مش بيتوصل بحاجة. هنا كل حدث بيحمل نفس العمود
الفقري: وقت، ورقم متسلسل، واسم حدث من كتالوج، ومستوى، ومعرّف جلسة، والخيط
اللي كتبه، وموضع الكود اللي كتبه. وفوقهم معرّفات الترابط: action للفتة، وrun
للمحاولة (نفس attempt_id بتاع الطابور)، وspan لخطوة مقيسة بأب.

الخصوصية مش بتنضاف بعدين: مفيش حقل نص حر في المخطط. المسارات بتتكتب كتوكن،
والنصوص بتتكتب كأعداد، وأي مفتاح مش معلَن في الكتالوج بيتشال ويتعدّ.

الكتابة من نفس المكان اللي بيكتب السجل النصّي (video_clean.log)، فمفيش مسار
كود يقدر يكتب في واحد ومش التاني.

الحجم محدود بشيئين: SESSION_BYTES للجلسة، وبعدها ميزانية واحدة EXEMPT_BYTES
للأحداث اللي بتقفل حاجة (بدايات ونهايات مع بعض)، وبعد الميزانية سطر
log.stopped واحد والكتابة تقف. يعني أقصى ملف = السقف + الميزانية، مش مفتوح.

استثناء لازم يتقال: سطور الخطأ مش محدودة بالسقف ده. الشاهد بيكتب ui.stalled
عند 5 و30 و120 ثانية في نفس الحلقة (episode)، والنبضة بتصفّر العد، فحلقة
واحدة بتطلع تلات سطور وتلات ملفات stacks. أربع حلقات في جلسة واحدة = اتناشر
سطر واتناشر ملف، ومفيش log.stopped فيهم. يعني السقف والميزانية بيحكموا
الأحداث العادية والأحداث اللي بتقفل حاجة، والخطأ ليه عدّاد لكل حلقة.
"""
import atexit
import datetime
import faulthandler
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time

PART_BYTES = 8 * 1024 * 1024        # حجم الجزء الواحد
SESSION_BYTES = 64 * 1024 * 1024    # سقف الجلسة كلها
DEFAULT_PART_BYTES = PART_BYTES
DEFAULT_SESSION_BYTES = SESSION_BYTES
KEEP_SESSIONS = 10                  # آخر عشر جلسات
KEEP_FAILED = 5                     # وأكتر خمس جلسات فشلت، في حدود المدة
KEEP_DAYS = 14                      # أو أسبوعين، الأقل
STALL_SECONDS = (5, 30, 120)        # متى الشاهد بيكتب إن الخيط الرئيسي واقف

# كتالوج الأحداث: الاسم، والحقول المطلوبة، والحقول المسموحة. أي حدث مش هنا
# بيترفض، وأي حقل مش هنا بيتشال. ده اللي بيمنع حقل جديد يسرّب نفسه.
CATALOGUE = {
    "session.start": (("version", "python", "platform"), ("frozen", "source")),
    "session.end": (("exit_code", "uptime_s"), ("failed",)),
    "log.line": (("chars", "lines"), ()),
    "log.rotated": (("part", "bytes"), ()),
    "log.trimmed": (("cap_bytes", "kept"), ("dropped",)),
    "log.stopped": (("exempt_bytes", "cap_bytes"), ()),
    "log.suppressed": (("count",), ()),
    "log.field_dropped": (("ev", "keys"), ("count",)),
    "log.field_missing": (("ev", "keys"), ()),
    "log.unknown_event": (("ev",), ()),
    "action.start": (("kind",), ("mode", "count")),
    "action.end": (("kind", "ok"), ("ms",)),
    "run.start": (("kind",), ("mode", "lang")),
    "run.end": (("ok",), ("ms", "state")),
    "span.start": (("name",), ("parent",)),
    "span.end": (("name",), ("ms", "parent")),
    "watchdog.on": (("reason",), ()),
    "watchdog.absent": (("reason",), ()),
    "log.no_text_log": (("chars",), ()),
    "ui.stalled": (("for_s", "stacks", "top_frame"), ("main_thread", "top_thread", "frame_rule")),
    "app.crash": (("kind", "frames", "where"), ("thread",)),
    "close.requested": (("origin", "control"), ()),
    "close.dialog": (("control",), ()),
    "close.previous_unclean": (("session", "last_ev"), ()),
    "close.modal": (("shown", "buttons"), ()),
    "close.answer": (("yes",), ()),
    "close.worker_stop": (("requested_at_ms", "stopped_at_ms", "waited_ms",
                           "clock_backwards", "since_answer_ms"), ()),
    "close.forced": (("reason", "requested_at_ms", "stopped_at_ms", "waited_ms",
                      "clock_backwards", "since_answer_ms"), ()),
    "close.state_after_loop": (("exit_code", "ms_since_answer"), ()),
}

_LEVELS = ("info", "warn", "error")
# أحداث بتتقفل أو بتفسّر غياب: ممنوع السقف يمنعها، وإلا خطوة قفلت بتبان مفتوحة
# أحداث بتقفل حاجة أو بتفسّر غياب. ممنوع السقف يمنعها، وليها هي كمان سقف:
# البدايات والنهايات بتتكتب مع بعض، وبعد ميزانيتها بيتكتب سطر واحد وبعدها يقف.
ALWAYS = ("span.start", "span.end", "action.start", "action.end", "run.start",
          "run.end", "session.end", "app.crash", "ui.stalled", "watchdog.on",
          "watchdog.absent", "log.stopped", "close.requested", "close.modal",
          "close.answer", "close.worker_stop", "close.state_after_loop",
          "close.forced", "close.dialog", "close.previous_unclean")
EXEMPT_BYTES = 1 * 1024 * 1024
PAIR_RESERVE = 400                  # سطر البداية محجوز له سطر النهاية
START_EVENTS = ("span.start", "action.start", "run.start")
END_EVENTS = ("span.end", "action.end", "run.end")
# الأحداث اللي بتقفل الجلسة أو بتفسّر غيابها: بتتكتب بعد السقف وبعد الوقوف،
# ومن غيرها الجلسة اللي بتشرح العطل بتبان مقطوعة في نصها
TERMINAL_EVENTS = ("log.stopped", "session.end", "watchdog.absent")
_LOCK = threading.RLock()
_LOCAL = threading.local()
_STATE = {}
_BEAT = threading.Event()
_THREADS = {}
_ORIGINAL_EXCEPTHOOK = [None]
_ORIGINAL_THREADHOOK = [None]
_FAULT_FILE = [None]


# ---------------------------------------------------------------- الحالة

def _state():
    if not _STATE:
        _STATE.update({
            "dir": "", "path": "", "handle": None, "part": 0, "part_bytes": 0,
            "total": 0, "seq": 0, "session": "", "started": 0.0, "trimmed": False,
            "suppressed": 0, "stalled_at": 0, "stop": None, "watchdog": None,
            "failed": False, "key": b"", "unknown": 0, "enabled": False,
            "open": 0,
        })
    return _STATE


def is_on():
    return bool(_state()["enabled"])


def session_id():
    return _state()["session"]


def session_dir():
    return _state()["dir"]


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _stamp(moment):
    return moment.strftime("%Y%m%d-%H%M%S")


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (moment.microsecond // 1000)


# ---------------------------------------------------------------- المفتاح

def _key():
    """مفتاح التوكن، لكل تنصيب. بيتخزن في مجلد بيانات البرنامج ومش بيدخل تقرير."""
    state = _state()
    if state["key"]:
        return state["key"]
    folder = os.path.dirname(state["dir"]) if state["dir"] else ""
    path = os.path.join(folder, "events.key") if folder else ""
    key = b""
    if path:
        try:
            with open(path, "rb") as handle:
                key = handle.read()
        except OSError:
            key = b""
        if len(key) < 32:
            key = secrets.token_bytes(32)
            try:
                handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(handle, "wb") as stream:
                    stream.write(key)
            except OSError:
                pass
    if not key:
        key = b"no-key-installed"      # جلسة بلا مجلد: التوكن مش قابل للربط بأي حال
    state["key"] = key
    return key


def token(path):
    """مرجع ثابت للمسار، 8 حروف. من غير المفتاح مش ممكن يترجع للمسار."""
    try:
        text = os.path.normcase(os.path.abspath(str(path)))
    except Exception:
        text = str(path)
    return hmac.new(_key(), text.encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:8]


def path_data(path, kind):
    """المسار زي ما بيدخل الحدث: دور وتوكن وامتداد وطول اسم، ومفيش اسم."""
    name = os.path.basename(str(path or ""))
    stem, ext = os.path.splitext(name)
    return {"kind": str(kind), "ref": token(path), "ext": ext[:8], "name_len": len(stem)}


# ---------------------------------------------------------------- الترابط

def context():
    """معرّفات الترابط الحالية في الخيط ده، عشان تتنقل لخيط تاني."""
    ids = getattr(_LOCAL, "ids", None) or {}
    return {name: ids[name] for name in ("action", "run", "span") if ids.get(name)}


def adopt(ids):
    """بياخد سياق خيط الأب جوّه الخيط الجديد. من غيره السبب بيتقطع عند الخيط."""
    fresh = {}
    for name, value in dict(ids or {}).items():
        if name in ("action", "run", "span") and value:
            fresh[name] = str(value)
    _LOCAL.ids = fresh
    return context()


def bind(**ids):
    """بيحط معرّف أو أكتر في السياق الحالي، وبيرجّع اللي كان قبلها للاسترجاع."""
    before = context()
    current = dict(getattr(_LOCAL, "ids", None) or {})
    for name, value in ids.items():
        if name not in ("action", "run", "span"):
            raise ValueError("unknown correlation id: %s" % name)
        if value:
            current[name] = str(value)
        else:
            current.pop(name, None)
    _LOCAL.ids = current
    return before


def unbind(before):
    current = {}
    for name, value in dict(before or {}).items():
        if value:
            current[name] = str(value)
    _LOCAL.ids = current


class span(object):
    """خطوة مقيسة: بداية ونهاية، وبينهم أب. الخطوة اللي مش بتقفل بتبان."""

    def __init__(self, name, parent=None):
        self.name = str(name)
        self.parent = parent or (getattr(_LOCAL, "ids", None) or {}).get("span") or ""
        self.id = secrets.token_hex(4)
        self.started = 0.0
        self.before = None

    def __enter__(self):
        self.before = bind(span=self.id)
        emit("span.start", {"name": self.name, "parent": self.parent})
        self.started = time.monotonic()
        return self

    def __exit__(self, kind, error, tb):
        emit("span.end", {"name": self.name, "parent": self.parent,
                          "ms": int((time.monotonic() - self.started) * 1000)})
        unbind(self.before)
        return False


# ---------------------------------------------------------------- الكتابة

def _site(depth=2):
    """موضع الكود اللي كتب الحدث: ملف:دالة. أول إطار بره الملف ده."""
    try:
        frame = sys._getframe(depth)
        while frame is not None:
            name = os.path.basename(frame.f_code.co_filename)
            if name != "events.py":
                return "%s:%s" % (name, frame.f_code.co_name)
            frame = frame.f_back
    except Exception:
        pass
    return "?"


def _thread_fields():
    thread = threading.current_thread()
    name = thread.name or "?"
    if name == "MainThread":
        role = "main"
    elif name == "subflow-watchdog":
        role = "watchdog"
    elif name.startswith("subflow-"):
        role = name[len("subflow-"):]
    else:
        role = "worker"
    return {"name": name, "role": role}


def _error_data():
    kind, error, tb = sys.exc_info()
    if kind is None:
        return None
    frames = 0
    where = ""
    while tb is not None:
        frames += 1
        name = os.path.basename(tb.tb_frame.f_code.co_filename)
        if name != "events.py":
            where = "%s:%d" % (name, tb.tb_lineno)
        tb = tb.tb_next
    return {"type": kind.__name__, "frames": frames, "where": where}


def _open_part(state, index):
    path = os.path.join(state["dir"], "events.jsonl" if index == 0
                        else "events.%d.jsonl" % index)
    # سطر بسطر: انهيار أو تعليق ما ياخدش معاه آخر السطور اللي كانت في المخزن
    handle = open(path, "a", encoding="utf-8", buffering=1)
    state["handle"] = handle
    state["path"] = path
    state["part"] = index
    state["part_bytes"] = os.path.getsize(path) if os.path.exists(path) else 0
    return handle


def _next_seq(state):
    state["seq"] = state["seq"] + 1
    return state["seq"]


def _write_line(state, record, level):
    line = json.dumps(record, ensure_ascii=False) + "\n"
    size = len(line.encode("utf-8"))
    state["handle"].write(line)
    state["part_bytes"] += size
    state["total"] += size
    if level != "info":
        state["handle"].flush()


def _write(record, level):
    """سطر واحد. التدوير والسقف هنا، مش عند اللي بيكتب."""
    state = _state()
    if not state["handle"]:
        return
    estimate = len(json.dumps(record, ensure_ascii=False)) + 16
    if state["part_bytes"] + estimate > PART_BYTES:
        state["handle"].flush()
        state["handle"].close()
        closed, closed_bytes = state["part"], state["part_bytes"]
        _open_part(state, closed + 1)
        thread = _thread_fields()
        marker = {"ts": _iso(_now()), "ev": "log.rotated", "lvl": "info",
                  "session": state["session"], "thread": thread["name"],
                  "role": thread["role"], "code": "events.py:_write",
                  "data": {"part": closed + 1, "bytes": closed_bytes}}
        marker["seq"] = _next_seq(state)
        _write_line(state, marker, "info")
    record["seq"] = _next_seq(state)
    _write_line(state, record, level)
    if state["total"] >= SESSION_BYTES and not state["trimmed"]:
        state["trimmed"] = True
        state["suppressed"] = 0
        emit("log.trimmed", {"cap_bytes": SESSION_BYTES, "kept": "warn+error",
                             "dropped": "info"}, lvl="warn")


def emit(ev, data=None, lvl="info"):
    """حدث واحد. بيرجّع السطر اللي اتكتب، أو None لو الجلسة مقفولة أو الحدث مرفوض."""
    state = _state()
    if not state["enabled"] or not state["handle"]:
        return None
    if lvl not in _LEVELS:
        lvl = "info"
    if ev not in CATALOGUE:
        state["unknown"] = state["unknown"] + 1
        if state["unknown"] in (1, 10, 100, 1000):
            emit("log.unknown_event", {"ev": str(ev)}, lvl="warn")
        return None
    required, allowed = CATALOGUE[ev]
    given = dict(data or {})
    missing = [name for name in required if name not in given]
    if missing:
        emit("log.field_missing", {"ev": ev, "keys": missing}, lvl="warn")
        return None
    extra = sorted(name for name in given if name not in allowed and name not in required)
    for name in extra:
        given.pop(name, None)
    with _LOCK:
        if lvl == "error":
            # أي خطأ في الجلسة بيخليها «فشلت»: من غير كده الجلسة اللي بتشرح
            # العطل هي أول اللي بيتمسح في التنضيف
            state["failed"] = True
        # الأحداث اللي بتقفل حاجة (نهاية خطوة، نهاية لفتة، نهاية تشغيل) بتتكتب
        # حتى بعد السقف: خطوة بدأت ومقفلتش هي بالظبط القراءة الغلط اللي بنمنعها
        # بعد الوقوف: الأحداث العادية بتترفض، واللي بتقفل حاجة وبتفسّر النهاية
        # بتتكتب - خطوة بدأت ومقفلتش هي القراءة الغلط اللي السجل بيمنعها
        if state.get("stopped") and ev not in TERMINAL_EVENTS and ev not in END_EVENTS:
            return None
        exempt = ev in ALWAYS or ev in ("log.trimmed", "log.suppressed")
        if state["trimmed"] and not exempt and lvl == "info":
            state["suppressed"] = state["suppressed"] + 1
            if state["suppressed"] % 500 == 0:
                emit("log.suppressed", {"count": state["suppressed"]}, lvl="warn")
            return None
        if state["trimmed"] and exempt and ev not in TERMINAL_EVENTS:
            # الميزانية بتحجز للاتنين مع بعض: بداية من غير نهاية هي القراءة
            # الغلط اللي السجل ده موجود لمنعها، فمينفعش تصرف بالترتيب.
            # والحجز بيتحفظ ضد كل حاجة، مش ضد البداية اللي بعده بس: سطر
            # ui.stalled بيوصل من خيط تاني والسبان مفتوح، وده بالظبط وقت
            # ما بيوصل، فمينفعش ياكل المكان اللي نهاية السبان محتاجاه.
            needed = PAIR_RESERVE if ev in START_EVENTS else 200
            held = state["open"] * 200
            room = EXEMPT_BYTES - state["exempt"] - held
            closing = ev in END_EVENTS and state["open"] > 0
            if ev in END_EVENTS and not closing:
                # نهاية من غير بداية مفتوحة مالهاش حاجة تقفلها: بتتشال بدل ما
                # تتكتب لوحدها أو توقف الجلسة
                return None
            if closing or lvl == "error":
                # النهاية بايتاتها محجوزة من ساعة البداية، والخطأ هو سبب وجود
                # السجل كله فبيتكتب مهما كانت الميزانية
                pass
            elif needed > room:
                state["stopped"] = True
                emit("log.stopped", {"exempt_bytes": state["exempt"],
                                     "cap_bytes": SESSION_BYTES}, lvl="warn")
                return None
            state["exempt"] = state["exempt"] + 200
        record = {"ts": _iso(_now()), "ev": ev, "lvl": lvl,
                  "session": state["session"]}
        for name, value in (getattr(_LOCAL, "ids", None) or {}).items():
            if value:
                record[name] = value
        thread = _thread_fields()
        record["thread"] = thread["name"]
        record["role"] = thread["role"]
        record["code"] = _site(2)
        if given:
            record["data"] = given
        error = _error_data()
        if error:
            record["err"] = error
        _write(record, lvl)
        # العد بيتحسب لكل بداية في الجلسة، مش للبدايات اللي بعد السقف بس:
        # سبان بدأ قبل ما الجلسة تعدّي السقف له نهاية محتاجة نفس الحجز
        if ev in START_EVENTS:
            state["open"] = state["open"] + 1
        elif ev in END_EVENTS and state["open"] > 0:
            state["open"] = state["open"] - 1
    if extra:
        emit("log.field_dropped", {"ev": ev, "keys": extra, "count": len(extra)}, lvl="warn")
    return record


def text_line(text, written=True):
    """سطر السجل النصّي، من غير النص نفسه: طوله وعدد سطوره بس.

    written=False معناها إن السطر النصّي ما اتكتبش (مفيش ملف سجل)، فبنكتب
    حدث بيقول كده بدل حدث بيدّعي إن سطر اتكتب. النداء الواحد يا بيكتب الاتنين
    يا بيقول إنه كتب واحد.
    """
    value = str(text or "")
    if not written:
        return emit("log.no_text_log", {"chars": len(value)}, lvl="warn")
    return emit("log.line", {"chars": len(value), "lines": value.count("\n") + 1})


# ---------------------------------------------------------------- الشاهد

def beat():
    """الخيط الرئيسي بينبّض كل ثانية. غياب النبض هو اللي بيبان."""
    state = _state()
    if state.get("enabled"):
        state["beat_seen"] = True
    _BEAT.set()


_MACHINERY = ("threading.py", "queue.py")


def _frame_text(frame):
    return "%s:%d in %s" % (os.path.basename(frame.f_code.co_filename),
                            frame.f_lineno, frame.f_code.co_name)


def _outer_frame(frame):
    """أول إطار بره الشاهد في الخيط ده."""
    while frame is not None:
        if os.path.basename(frame.f_code.co_filename) != "events.py":
            return _frame_text(frame)
        frame = frame.f_back
    return "?"


def _product_frame(frames, thread_id):
    """أول إطار في كود المنتج لخيط: مش threading ولا queue ولا الشاهد."""
    frame = frames.get(thread_id)
    while frame is not None:
        name = os.path.basename(frame.f_code.co_filename)
        if name not in _MACHINERY and name != "events.py":
            return _frame_text(frame)
        frame = frame.f_back
    return "?"


def _waited_on(frame):
    """الخيط اللي الإطار ده مستني عليه، لو الإطار في join/انتظار خيط."""
    candidate = frame.f_locals.get("self") if frame is not None else None
    if isinstance(candidate, threading.Thread):
        return candidate
    return None


def _blocked_frame():
    """أعمق إطار في الخيط الرئيسي، ومعه الملف والسطر."""
    main_id = _THREADS.get("main")
    if main_id is None:
        main_id = threading.main_thread().ident
    return _outer_frame(sys._current_frames().get(main_id))


def _blocking_thread():
    """الخيط اللي الوقفة بتحصل فيه فعلًا: (اسمه، إطاره، القاعدة اللي اتختار بيها).

    الخيط الرئيسي هنا بيستنى على عمّال، فسطر بيقول `threading.py ... join` مش
    بيقول لحد مين اللي واقف. لو إطار الرئيسي في آلة انتظار، بنسجل الخيط اللي
    مستني عليه؛ ولو مش معروف من الإطار، أول خيط مش ديمون ومش الشاهد وإطاره في
    كود المنتج. القاعدة بتتكتب في السجل عشان السطر يبقى مقروء من غير تخمين.
    """
    main_id = _THREADS.get("main")
    if main_id is None:
        main_id = threading.main_thread().ident
    frames = sys._current_frames()
    frame = frames.get(main_id)
    text = _outer_frame(frame)
    main_name = threading.main_thread().name
    if os.path.basename(str(text).split(":")[0]) not in _MACHINERY:
        return main_name, text, "main-thread"
    target = _waited_on(frame)
    if target is not None and target.ident in frames:
        return target.name, _product_frame(frames, target.ident), "waiting-on-thread"
    watchdog = _state().get("watchdog")
    for thread in threading.enumerate():
        if thread is threading.current_thread() or thread is watchdog:
            continue
        if thread.daemon or thread.ident is None or thread.ident == main_id:
            continue
        candidate = _product_frame(frames, thread.ident)
        if candidate != "?":
            return thread.name, candidate, "first-product-thread"
    return main_name, text, "main-thread"


def _scrub_text(text):
    """بيشيل مسارات المستخدم من نص خام (dumps مش JSON، فمفيش حقول نحميها)."""
    home = os.path.expanduser("~")
    app_data = os.path.dirname(state_dir())
    for real, token in ((app_data, "<appdata>"), (home, "<home>")):
        if real and len(real) > 3:
            # البادئة نفسها بحروف صغيرة كمان: normcase بيولّدها كده
            for shape in (real, real.replace("\\", "/")):
                text = re.sub(re.escape(shape), token, text, flags=re.IGNORECASE)
    # اسم البروفايل ممكن يكون فيه مسافة: بنقف عند الفاصل التالي مش عند أول مسافة
    text = re.sub(r"[A-Za-z]:\\Users\\[^\\\r\n]+", r"<home>", text, flags=re.IGNORECASE)
    text = re.sub(r"[A-Za-z]:/Users/[^/\r\n]+", r"<home>", text, flags=re.IGNORECASE)
    return text


def state_dir():
    return _state()["dir"]


def _scrub_file(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        cleaned = _scrub_text(text)
        if cleaned != text:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(cleaned)
    except OSError:
        pass


def _scrub_folder(folder):
    """كل ملف خام في الجلسة بيتنضّف عند القفل: stacks وfault مش JSON."""
    if not folder:
        return
    stacks = os.path.join(folder, "stacks")
    for name in ("fault.txt",):
        _scrub_file(os.path.join(folder, name))
    try:
        for name in os.listdir(stacks):
            _scrub_file(os.path.join(stacks, name))
    except OSError:
        pass


def _dump_stacks(state, moment):
    folder = os.path.join(state["dir"], "stacks")
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, moment.strftime("%Y%m%d-%H%M%S") + ".txt")
        with open(path, "w", encoding="utf-8") as handle:
            faulthandler.dump_traceback(file=handle, all_threads=True)
        _scrub_file(path)
        return os.path.join("stacks", os.path.basename(path))
    except Exception:
        return ""


def _watchdog():
    """خيط منفصل: لو الخيط الرئيسي وقف ينبّض، بيكتب مين كان واقف فين."""
    state = _state()
    stop = state["stop"]
    waited = 0.0
    while not stop.wait(1.0):
        if _BEAT.is_set():
            _BEAT.clear()
            waited = 0.0
            state["stalled_at"] = 0
            continue
        waited += 1.0
        for limit in STALL_SECONDS:
            if waited >= limit and state["stalled_at"] < limit:
                state["stalled_at"] = limit
                moment = _now()
                # العيّنة بتتاخد عند القرار، قبل الـdump: الـdump والتنضيف
                # بياخدوا وقت، ولو العيّنة اتاخدت بعديهم السطر اللي بيتسجل
                # بيبقى اللي الخيط وصل له بعد ما نافذة الوقفة قفلت - أو
                # join بتاع خيط الشاهد نفسه. سطر بيشاور على مكان غلط أسوأ من
                # إننا ما نسجلش سطر خالص.
                thread_name, top_frame, rule = _blocking_thread()
                stacks = _dump_stacks(state, moment)
                state["failed"] = True
                emit("ui.stalled", {"for_s": int(waited), "stacks": stacks,
                                    "top_frame": top_frame, "top_thread": thread_name,
                                    "frame_rule": rule,
                                    "main_thread": "blocked"}, lvl="error")
                break


def _crash(kind, error, where="", thread=""):
    try:
        frames = 0
        tb = getattr(error, "__traceback__", None)
        while tb is not None:
            frames += 1
            tb = tb.tb_next
        emit("app.crash", {"kind": getattr(kind, "__name__", str(kind)), "frames": frames,
                           "where": where or "?", "thread": thread or ""}, lvl="error")
    except Exception:
        pass


def _hook_excepthook(original):
    def hook(kind, error, tb):
        _crash(kind, error, thread="main")
        if original is not None:
            original(kind, error, tb)
    return hook


def _hook_threadhook(original):
    def hook(args):
        _crash(args.exc_type, args.exc_value, thread=getattr(args.thread, "name", ""))
        if original is not None:
            original(args)
    return hook


# ---------------------------------------------------------------- دورة الحياة

def _scrub_previous(folder, limit=5, max_bytes=2 * 1024 * 1024):
    """جلسات قبل كده: أي dump سايب بيتنضّف في مكانه قبل التنضيف.

    الانهيار الصلب مش بيعدي على end_session، فده الطريق اللي بيمسك اللي اتساب.
    """
    try:
        found = []
        for name in os.listdir(folder):
            if not name.startswith("session-"):
                continue
            path = os.path.join(folder, name)
            if os.path.isdir(path):
                found.append((os.path.getmtime(path), path))
    except OSError:
        return
    # حد للشغل عند الإقلاع: أحدث خمس جلسات بس، وملف أكبر من الحد بيتخطى
    for _moment, path in sorted(found, reverse=True)[:limit]:
        stacks = os.path.join(path, "stacks")
        targets = [os.path.join(path, "fault.txt")]
        try:
            targets += [os.path.join(stacks, name) for name in os.listdir(stacks)]
        except OSError:
            pass
        for target in targets:
            try:
                if os.path.getsize(target) <= max_bytes:
                    _scrub_file(target)
            except OSError:
                pass


def _prune(folder, keep=KEEP_SESSIONS, days=KEEP_DAYS):
    """بيمسح الجلسات القديمة عند البدء بس، وبيسيب أي جلسة فشلت."""
    try:
        names = [name for name in os.listdir(folder) if name.startswith("session-")]
    except OSError:
        return []
    found = []
    for name in names:
        path = os.path.join(folder, name)
        if not os.path.isdir(path):
            continue
        try:
            found.append((os.path.getmtime(path), name, path))
        except OSError:
            continue
    found.sort(reverse=True)
    cutoff = time.time() - days * 24 * 3600
    removed = []
    failed_kept = 0
    for index, (moment, name, path) in enumerate(found):
        is_failed = os.path.exists(os.path.join(path, "failed"))
        if is_failed:
            # الاستثناء بيتحسب على الفاشلة نفسها، مش على ترتيبها في العشر
            # الأحدث: ست فشلات ورا بعض في أول القايمة ما يعدّوش الخمسة
            failed_kept = failed_kept + 1
            if moment >= cutoff and failed_kept <= KEEP_FAILED:
                continue
        elif index < keep and moment >= cutoff:
            continue
        try:
            shutil.rmtree(path)
            removed.append(name)
        except OSError:
            pass
    return removed


def _atexit_end():
    """الجلسة بتتقفل عند الخروج حتى لو محدش نادى end_session."""
    try:
        if is_on():
            end_session(0)
    except Exception:
        pass


def watch(reason=""):
    """بيشغّل الشاهد. بيتنادى من نقطة واحدة بتملك نبض فعلي (مؤقت Qt).

    من غير نداء زي ده مفيش شاهد، لأن جلسة من غير نبض هتتهم البرنامج بالتعليق
    وهي ساكتة. الغياب نفسه بيتكتب في الجلسة عشان يبقى معروف مش مخفي.
    """
    state = _state()
    if not state["enabled"]:
        return False
    if state.get("watchdog") is not None:
        return True
    stop = threading.Event()
    state["stop"] = stop
    thread = threading.Thread(target=_watchdog, name="subflow-watchdog", daemon=True)
    state["watchdog"] = thread
    thread.start()
    state["watched"] = True
    emit("watchdog.on", {"reason": str(reason or "beat source attached")})
    return True


def start_session(folder, version="", source="", platform_name=None,
                  watchdog=False, part_bytes=None, session_bytes=None):
    """بيفتح جلسة جديدة: مجلد، ملف، مفتاح، هوكس الانهيار، والشاهد."""
    global PART_BYTES, SESSION_BYTES
    stop_session()
    PART_BYTES = int(part_bytes) if part_bytes else DEFAULT_PART_BYTES
    SESSION_BYTES = int(session_bytes) if session_bytes else DEFAULT_SESSION_BYTES
    state = _state()
    moment = _now()
    name = "session-%s-%s" % (_stamp(moment), secrets.token_hex(2))
    path = os.path.join(str(folder), name)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return ""
    with _LOCK:
        state.update({"dir": path, "handle": None, "part": 0, "part_bytes": 0,
                      "total": 0, "seq": 0, "session": secrets.token_hex(4),
                      "started": time.time(), "trimmed": False, "suppressed": 0,
                      "stalled_at": 0, "failed": False, "enabled": True,
                      "exempt": 0, "stopped": False, "watched": False, "beat_seen": False,
                      "key": b"", "unknown": 0})
        _open_part(state, 0)
    try:
        open(os.path.join(path, "failed"), "w").close()
    except OSError:
        pass
    _scrub_previous(str(folder))
    _prune(str(folder))
    _THREADS["main"] = threading.main_thread().ident
    try:
        fault = open(os.path.join(path, "fault.txt"), "a", encoding="utf-8")
        _FAULT_FILE[0] = fault
        faulthandler.enable(file=fault, all_threads=True)
    except Exception:
        pass
    if _ORIGINAL_EXCEPTHOOK[0] is None:
        _ORIGINAL_EXCEPTHOOK[0] = sys.excepthook
        sys.excepthook = _hook_excepthook(_ORIGINAL_EXCEPTHOOK[0])
    if _ORIGINAL_THREADHOOK[0] is None:
        _ORIGINAL_THREADHOOK[0] = getattr(threading, "excepthook", None)
        threading.excepthook = _hook_threadhook(_ORIGINAL_THREADHOOK[0])
    atexit.register(_atexit_end)
    emit("session.start", {"version": str(version), "python": sys.version.split()[0],
                           "platform": platform_name or sys.platform,
                           "frozen": bool(getattr(sys, "frozen", False)),
                           "source": str(source)})
    if watchdog:
        watch("asked for at start")
    return path


def end_session(exit_code=0):
    """بيقفل الجلسة: سطر نهاية، وعلامة فشل لو حصل، وبعدها الشاهد بيقف."""
    state = _state()
    if not state["enabled"]:
        return ""
    moment = time.time()
    if not state.get("watched"):
        # سطر واحد بيقول اللي اتشاف فعلًا: مفيش شاهد اشتغل، وهل كان فيه نبض.
        # الصياغة مش «مفيش مصدر نبض» لأن ده ممكن يكون كذب لو مصدر كان موجود
        # والشاهد ما اشتغلش لسبب تاني.
        reason = ("the watchdog never started; a beat was recorded, so a source existed"
                  if state.get("beat_seen")
                  else "the watchdog never started and no beat was recorded")
        emit("watchdog.absent", {"reason": reason}, lvl="warn")
    failed = bool(state["failed"])
    state["failed"] = failed
    emit("session.end", {"exit_code": int(exit_code), "uptime_s": int(moment - state["started"]),
                         "failed": failed},
         lvl="warn" if failed else "info")
    folder = state["dir"]
    _scrub_folder(folder)
    if failed:
        try:
            open(os.path.join(folder, "failed"), "w").close()
        except OSError:
            pass
    else:
        # جلسة قفلت نضيفة بتشيل العلامة: العلامة من أول ثانية، والقفل النضيف
        # هو اللي بيشيلها، فالانهيار بيسيبها موجودة حتى لو مفيش end_session
        try:
            os.remove(os.path.join(folder, "failed"))
        except OSError:
            pass
    stop_session()
    return folder


def stop_session():
    """بيوقف الشاهد ويقفل الملف. آمن يتنادى أكتر من مرة."""
    state = _state()
    stop = state.get("stop")
    if stop is not None:
        stop.set()
        thread = state.get("watchdog")
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(2.0)
        state["stop"] = None
        state["watchdog"] = None
    handle = state.get("handle")
    if handle is not None:
        try:
            handle.flush()
            handle.close()
        except Exception:
            pass
    state["handle"] = None
    state["enabled"] = False
    fault = _FAULT_FILE[0]
    if fault is not None:
        try:
            faulthandler.disable()
            fault.close()
        except Exception:
            pass
    _FAULT_FILE[0] = None
