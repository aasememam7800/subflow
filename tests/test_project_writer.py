# -*- coding: utf-8 -*-
"""كاتب تسلسلي: تجميع، dirty generations، flush barrier، تزامن، locked."""
import os
import sqlite3
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import project_controller as pc  # noqa: E402
import project_writer as pw  # noqa: E402


class FakeTimer:
    instances = []

    def __init__(self, delay, fn):
        self.delay, self.fn = delay, fn
        self.cancelled = False
        self.daemon = False
        FakeTimer.instances.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        if not self.cancelled:
            self.fn()


class FakeController:
    """يسجل خيط كل نداء؛ flush قابل للفشل المبرمج."""

    def __init__(self, path):
        self.path = path
        self.thread_ids = {threading.get_ident()}
        self.rows = {}
        self.replaced = None
        self.flush_calls = 0
        self.failures = []          # استثناءات تُرفع تباعًا عند flush
        self.flush_gate = None      # Event: flush ينتظره (حفظ جارٍ)
        self.closed = False

    def _touch(self):
        self.thread_ids.add(threading.get_ident())

    def update_segment(self, row):
        self._touch()
        self.rows[row.idx] = row

    def replace_project(self, view):
        self._touch()
        self.replaced = view
        self.rows = {r.idx: r for r in view.segments}

    def view(self):
        self._touch()
        return pc.ProjectView(segments=list(self.rows.values()))

    def flush(self):
        self._touch()
        self.flush_calls += 1
        if self.flush_gate is not None:
            self.flush_gate.wait(5)
        if self.failures:
            raise self.failures.pop(0)
        return True

    def close(self, flush=True):
        self._touch()
        self.closed = True


def make_writer(**kw):
    FakeTimer.instances = []
    holder = {}

    def factory(path):
        holder["controller"] = FakeController(path)
        return holder["controller"]

    writer = pw.SerialProjectWriter(
        "ignored.subflow", controller_factory=factory,
        timer_factory=FakeTimer, sleep=lambda s: None, **kw)
    return writer, holder["controller"]


def row(idx, text):
    return pc.SegmentRow(idx, idx * 1000, idx * 1000 + 500, "src", text)


def test_coalescing_latest_wins_one_write():
    writer, ctrl = make_writer()
    writer.submit_update(row(0, "أول"))
    writer.submit_update(row(0, "ثانٍ"))
    writer.submit_update(row(0, "أخير"))
    writer.submit_update(row(1, "سطر آخر"))
    assert ctrl.flush_calls == 0            # لا كتابة قبل debounce/flush
    assert writer.is_dirty
    assert writer.dirty_segment_ids == frozenset({0, 1})
    # كل تعديل أعاد ضبط المؤقت؛ السابق ملغي
    assert FakeTimer.instances[-1].delay == 0.65
    assert all(t.cancelled for t in FakeTimer.instances[:-1])
    FakeTimer.instances[-1].fire()          # autosave
    assert writer.flush() is False          # الحاجز ينتظر autosave قبله
    assert ctrl.flush_calls == 1            # كتابة واحدة مجمّعة
    assert ctrl.rows[0].target_text == "أخير"
    assert not writer.is_dirty
    assert writer.saved_generation == writer.generation == 4
    writer.close()


def test_dirty_survives_failure_then_recovers():
    writer, ctrl = make_writer()
    ctrl.failures = [RuntimeError("قرص ممتلئ")]
    writer.submit_update(row(0, "نص"))
    try:
        writer.flush()
        raise AssertionError("كان يجب أن يفشل flush")
    except RuntimeError:
        pass
    assert writer.is_dirty                  # لا نجاح زائف
    assert writer.saved_generation == 0
    assert writer.last_error is not None
    assert writer.flush() is True           # إعادة محاولة تنجح
    assert not writer.is_dirty
    assert writer.saved_generation == 1
    writer.close()


def test_locked_retries_bounded():
    writer, ctrl = make_writer(max_retries=3)
    ctrl.failures = [sqlite3.OperationalError("database is locked"),
                     sqlite3.OperationalError("database is busy")]
    writer.submit_update(row(0, "نص"))
    assert writer.flush() is True
    assert ctrl.flush_calls == 3            # محاولتان فاشلتان + نجاح

    ctrl.failures = [sqlite3.OperationalError("database is locked")] * 5
    writer.submit_update(row(0, "جديد"))
    try:
        writer.flush()
        raise AssertionError("كان يجب أن يستنفد الإعادات")
    except sqlite3.OperationalError:
        pass
    assert ctrl.flush_calls == 3 + 3        # محدودة: 3 فقط
    assert writer.is_dirty
    writer.close(flush=False)


def test_flush_barrier_excludes_later_edits():
    writer, ctrl = make_writer()
    gate = threading.Event()
    ctrl.flush_gate = gate
    writer.submit_update(row(0, "قبل الحاجز"))
    result = {}
    flusher = threading.Thread(
        target=lambda: result.setdefault("wrote", writer.flush()))
    flusher.start()
    # انتظر دخول flush فعليًا ثم عدّل أثناء الحفظ الجاري
    for _ in range(500):
        if ctrl.flush_calls:
            break
        threading.Event().wait(0.01)
    writer.submit_update(row(1, "أثناء الحفظ"))
    gate.set()
    flusher.join(5)
    assert result["wrote"] is True
    assert writer.dirty_segment_ids == frozenset({1})   # اللاحق باقٍ dirty
    assert writer.saved_generation == 1
    ctrl.flush_gate = None
    assert writer.flush() is True
    assert not writer.is_dirty
    writer.close()


def test_concurrent_submitters_single_io_thread():
    writer, ctrl = make_writer()

    def submit_many(base):
        for i in range(50):
            writer.submit_update(row(base + i, "نص %d" % i))

    threads = [threading.Thread(target=submit_many, args=(n * 1000,))
               for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert writer.generation == 400
    assert writer.flush() is True
    assert len(ctrl.rows) == 400
    assert not writer.is_dirty
    writer.close()
    # Controller أُنشئ ولم يُلمس إلا على خيط I/O واحد، ليس خيط الاختبار
    assert len(ctrl.thread_ids) == 1
    assert threading.get_ident() not in ctrl.thread_ids
    assert ctrl.closed


def test_replace_supersedes_pending_and_view_keeps_dirty():
    writer, ctrl = make_writer()
    writer.submit_update(row(0, "قديم"))
    view = pc.ProjectView(name="مشروع", segments=[row(5, "جديد")])
    writer.submit_replace(view)
    shown = writer.view()                   # يشمل المجمّع دون حفظ
    assert [r.idx for r in shown.segments] == [5]
    assert writer.is_dirty                  # العرض لا يمسح dirty
    assert ctrl.flush_calls == 0
    assert writer.flush() is True
    assert ctrl.replaced.name == "مشروع"
    assert set(ctrl.rows) == {5}            # التعديل السابق للاستبدال سقط
    assert not writer.is_dirty
    writer.close()


def test_close_flush_failure_keeps_writer_open():
    writer, ctrl = make_writer()
    ctrl.failures = [RuntimeError("فشل")]
    writer.submit_update(row(0, "نص"))
    try:
        writer.close()
        raise AssertionError("كان يجب أن يفشل الإغلاق")
    except RuntimeError:
        pass
    assert not ctrl.closed                  # لم يُغلق بصمت فوق فشل
    writer.close()                          # إعادة محاولة تنجح وتغلق
    assert ctrl.closed
    try:
        writer.submit_update(row(1, "بعد الإغلاق"))
        raise AssertionError("كان يجب رفض التعديل بعد الإغلاق")
    except ValueError:
        pass


def test_real_controller_round_trip():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "مشروع.subflow")
        with pw.SerialProjectWriter(path, debounce_ms=5000) as writer:
            writer.submit_update(row(0, "أهلاً"))
            writer.submit_update(row(0, "أهلاً بالعالم"))
            writer.submit_update(row(1, "سطر ثانٍ"))
            assert writer.flush() is True
        with pc.ProjectController(path) as ctrl:
            texts = {r.idx: r.target_text for r in ctrl.view().segments}
        assert texts == {0: "أهلاً بالعالم", 1: "سطر ثانٍ"}


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all passed")
