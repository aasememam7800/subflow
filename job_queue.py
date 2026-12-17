# -*- coding: utf-8 -*-
"""طابور مهام محفوظ لكل ملف داخل ملف المشروع (مخطط v2)، بلا ربط واجهة.

قرارات ملزمة:
- الانتقالات: queued -> running -> completed/failed/cancelled، وعند
  الإقلاع running -> interrupted في معاملة واحدة وبلا بدء تلقائي؛
  الاستئناف قرار صريح عبر requeue ثم claim بمحاولة جديدة.
- عاملان لا يأخذان نفس job: الادعاء claim داخل BEGIN IMMEDIATE وشرط
  state='queued'، وحالة running والمحاولة attempt_id ملتزمة (committed)
  قبل أن يرجع claim، أي قبل أي أثر خارجي يبدأه العامل.
- كل محاولة لها مخرجات مؤقتة خاصة بها؛ النشر publish يتحقق من كل
  الملفات أولًا (وجود وبصمة وحجم ونفس نظام الملفات) ثم os.replace
  لكل ملف، فلا يظهر مخرج نهائي نصف مكتوب. نقل مجموعة ملفات ليس ذريًا
  كوحدة واحدة؛ التحقق المسبق يضيّق النافذة، وانقطاع بعد النقل وقبل
  التسجيل يترك job interrupted تُعاد صراحة وتكتب فوق المخرج ذريًا.
- لا أسرار في settings/checkpoint، كما في بقية ملف المشروع.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from dataclasses import dataclass, field

from project_store import ProjectStore, _FORBIDDEN_SETTING_WORDS

JOB_STATES = ("queued", "running", "completed", "failed", "cancelled",
              "interrupted")
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class JobQueueError(Exception):
    pass


@dataclass
class Job:
    job_id: str
    seq: int
    kind: str = "file"
    input_path: str = ""
    input_fingerprint: str = ""
    settings: dict = field(default_factory=dict)
    state: str = "queued"
    attempt_id: str = None
    attempt_count: int = 0
    checkpoint: dict = field(default_factory=dict)
    outputs: list = field(default_factory=list)
    error: str = ""
    created_at: int = 0
    updated_at: int = 0
    started_at: int = None
    finished_at: int = None


def _check_no_secrets(obj, where):
    if isinstance(obj, dict):
        for key, value in obj.items():
            low = str(key).lower()
            if any(word in low for word in _FORBIDDEN_SETTING_WORDS):
                raise JobQueueError(
                    "ممنوع حفظ أسرار/مفاتيح في %s: %s" % (where, key))
            _check_no_secrets(value, where)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            _check_no_secrets(value, where)


def _dumps(obj, where):
    _check_no_secrets(obj, where)
    try:
        return json.dumps(obj, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise JobQueueError("%s غير قابل للحفظ JSON: %s" % (where, exc))


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class JobQueue:
    """طابور محفوظ في ملف المشروع نفسه.

    recover_on_startup=True هو سلوك الإقلاع: أي running من جلسة سابقة
    تصبح interrupted فورًا وبلا تشغيل. نسخ العمال داخل نفس الجلسة
    تمرر False حتى لا تقاطع عاملًا حيًا.
    """

    def __init__(self, project_path, recover_on_startup=True):
        self.path = os.path.abspath(os.fspath(project_path))
        ProjectStore(self.path).close()  # ترحيل المخطط مع .bak عند الحاجة
        self._db = sqlite3.connect(self.path, timeout=10.0,
                                   isolation_level=None)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA busy_timeout = 10000")
        self._db.execute("PRAGMA synchronous = FULL")
        self.recovered = (self._recover_interrupted()
                          if recover_on_startup else [])

    def close(self):
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- داخلي ---------------------------------------------------------
    def _txn(self, fn):
        self._db.execute("BEGIN IMMEDIATE")
        try:
            result = fn()
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")
        return result

    @staticmethod
    def _row_to_job(row):
        return Job(job_id=row[0], seq=row[1], kind=row[2], input_path=row[3],
                   input_fingerprint=row[4], settings=json.loads(row[5]),
                   state=row[6], attempt_id=row[7], attempt_count=row[8],
                   checkpoint=json.loads(row[9]), outputs=json.loads(row[10]),
                   error=row[11], created_at=row[12], updated_at=row[13],
                   started_at=row[14], finished_at=row[15])

    _COLS = ("job_id, seq, kind, input_path, input_fingerprint, settings,"
             " state, attempt_id, attempt_count, checkpoint, outputs, error,"
             " created_at, updated_at, started_at, finished_at")

    def _get_row(self, job_id):
        return self._db.execute(
            "SELECT %s FROM jobs WHERE job_id = ?" % self._COLS,
            (job_id,)).fetchone()

    def _recover_interrupted(self):
        now = int(time.time())

        def work():
            ids = [r[0] for r in self._db.execute(
                "SELECT job_id FROM jobs WHERE state = 'running' ORDER BY seq")]
            if ids:
                self._db.execute(
                    "UPDATE job_attempts SET state = 'interrupted',"
                    " finished_at = ?, error = 'انقطعت الجلسة أثناء العمل'"
                    " WHERE state = 'running'", (now,))
                self._db.execute(
                    "UPDATE jobs SET state = 'interrupted', updated_at = ?,"
                    " error = 'انقطعت الجلسة أثناء العمل؛ أعد الإدراج صراحة'"
                    " WHERE state = 'running'", (now,))
            return ids
        return self._txn(work)

    # -- إدراج وقراءة ----------------------------------------------------
    def enqueue(self, input_path, settings=None, kind="file",
                input_fingerprint=""):
        if not str(input_path).strip():
            raise JobQueueError("مدخل المهمة فارغ")
        settings_json = _dumps(settings or {}, "settings")
        job_id = uuid.uuid4().hex
        now = int(time.time())

        def work():
            seq = self._db.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM jobs").fetchone()[0]
            self._db.execute(
                "INSERT INTO jobs (job_id, seq, kind, input_path,"
                " input_fingerprint, settings, state, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?)",
                (job_id, seq, kind, str(input_path), input_fingerprint,
                 settings_json, now, now))
            return job_id
        return self._txn(work)

    def get(self, job_id):
        row = self._get_row(job_id)
        return self._row_to_job(row) if row else None

    def list(self, state=None):
        if state is not None and state not in JOB_STATES:
            raise JobQueueError("حالة غير معروفة: %s" % state)
        sql = "SELECT %s FROM jobs" % self._COLS
        args = ()
        if state:
            sql += " WHERE state = ?"
            args = (state,)
        return [self._row_to_job(r) for r in
                self._db.execute(sql + " ORDER BY seq", args)]

    # -- ادعاء وانتقالات -------------------------------------------------
    def claim(self, job_id=None, worker_id=""):
        """ادعاء ذري: queued -> running بمحاولة جديدة، ملتزم قبل الرجوع.

        يرجع Job أو None إن لا مهمة قابلة للادعاء (أخذها عامل آخر أو
        ليست queued). interrupted لا تُدّعى مباشرة؛ requeue صريح أولًا.
        """
        now = int(time.time())
        attempt_id = uuid.uuid4().hex

        def work():
            if job_id:
                row = self._db.execute(
                    "SELECT job_id, attempt_count FROM jobs"
                    " WHERE job_id = ? AND state = 'queued'",
                    (job_id,)).fetchone()
            else:
                row = self._db.execute(
                    "SELECT job_id, attempt_count FROM jobs"
                    " WHERE state = 'queued' ORDER BY seq LIMIT 1").fetchone()
            if not row:
                return None
            jid, attempt_no = row[0], row[1] + 1
            self._db.execute(
                "INSERT INTO job_attempts (attempt_id, job_id, attempt_no,"
                " state, worker_id, started_at) VALUES (?, ?, ?, 'running',"
                " ?, ?)", (attempt_id, jid, attempt_no, str(worker_id), now))
            cur = self._db.execute(
                "UPDATE jobs SET state = 'running', attempt_id = ?,"
                " attempt_count = ?, started_at = ?, finished_at = NULL,"
                " error = '', updated_at = ?"
                " WHERE job_id = ? AND state = 'queued'",
                (attempt_id, attempt_no, now, now, jid))
            if cur.rowcount != 1:  # لا يحدث تحت BEGIN IMMEDIATE، دفاع أخير
                raise JobQueueError("تعارض ادعاء على المهمة %s" % jid)
            return jid
        claimed = self._txn(work)
        return self.get(claimed) if claimed else None

    def claim_next(self, worker_id=""):
        return self.claim(None, worker_id)

    def _finish(self, job_id, attempt_id, state, outputs=None, error=""):
        now = int(time.time())
        outputs_json = _dumps(outputs, "outputs") if outputs is not None else None

        def work():
            row = self._db.execute(
                "SELECT state, attempt_id FROM jobs WHERE job_id = ?",
                (job_id,)).fetchone()
            if not row:
                raise JobQueueError("مهمة غير موجودة: %s" % job_id)
            if row[0] != "running" or row[1] != attempt_id:
                raise JobQueueError(
                    "محاولة قديمة أو مهمة ليست running: %s" % job_id)
            if outputs_json is not None:
                self._db.execute(
                    "UPDATE jobs SET outputs = ? WHERE job_id = ?",
                    (outputs_json, job_id))
                self._db.execute(
                    "UPDATE job_attempts SET outputs = ? WHERE attempt_id = ?",
                    (outputs_json, attempt_id))
            self._db.execute(
                "UPDATE jobs SET state = ?, error = ?, finished_at = ?,"
                " updated_at = ? WHERE job_id = ?",
                (state, str(error), now, now, job_id))
            self._db.execute(
                "UPDATE job_attempts SET state = ?, error = ?,"
                " finished_at = ? WHERE attempt_id = ?",
                (state, str(error), now, attempt_id))
            return self.get(job_id)
        return self._txn(work)

    def complete(self, job_id, attempt_id, outputs=None):
        return self._finish(job_id, attempt_id, "completed", outputs)

    def fail(self, job_id, attempt_id, error):
        return self._finish(job_id, attempt_id, "failed", error=error)

    def cancel(self, job_id):
        """إلغاء صريح من queued/interrupted/running. إلغاء running يجعل
        أي checkpoint/complete لاحق من العامل مرفوضًا كمحاولة قديمة."""
        now = int(time.time())

        def work():
            row = self._db.execute(
                "SELECT state, attempt_id FROM jobs WHERE job_id = ?",
                (job_id,)).fetchone()
            if not row:
                raise JobQueueError("مهمة غير موجودة: %s" % job_id)
            if row[0] not in ("queued", "interrupted", "running"):
                raise JobQueueError("لا إلغاء من حالة %s" % row[0])
            self._db.execute(
                "UPDATE jobs SET state = 'cancelled', finished_at = ?,"
                " updated_at = ? WHERE job_id = ?", (now, now, job_id))
            if row[0] == "running" and row[1]:
                self._db.execute(
                    "UPDATE job_attempts SET state = 'cancelled',"
                    " finished_at = ? WHERE attempt_id = ?", (now, row[1]))
            return self.get(job_id)
        return self._txn(work)

    def requeue(self, job_id):
        """استئناف صريح فقط: interrupted/failed/cancelled -> queued،
        مع بقاء checkpoint لاستكمال العمل لا من الصفر إن أمكن."""
        now = int(time.time())

        def work():
            cur = self._db.execute(
                "UPDATE jobs SET state = 'queued', attempt_id = NULL,"
                " error = '', finished_at = NULL, updated_at = ?"
                " WHERE job_id = ? AND state IN"
                " ('interrupted', 'failed', 'cancelled')", (now, job_id))
            if cur.rowcount != 1:
                row = self._get_row(job_id)
                raise JobQueueError(
                    "لا إعادة إدراج من حالة %s"
                    % (row[6] if row else "غير موجودة"))
            return self.get(job_id)
        return self._txn(work)

    def checkpoint(self, job_id, attempt_id, checkpoint, outputs=None):
        """نقطة تحقق أثناء العمل؛ ترفض محاولة قديمة أو مهمة ملغاة."""
        now = int(time.time())
        cp_json = _dumps(checkpoint or {}, "checkpoint")
        out_json = _dumps(outputs, "outputs") if outputs is not None else None

        def work():
            cur = self._db.execute(
                "UPDATE jobs SET checkpoint = ?, updated_at = ?"
                " WHERE job_id = ? AND state = 'running' AND attempt_id = ?",
                (cp_json, now, job_id, attempt_id))
            if cur.rowcount != 1:
                raise JobQueueError(
                    "نقطة تحقق من محاولة قديمة: %s" % job_id)
            self._db.execute(
                "UPDATE job_attempts SET checkpoint = ? WHERE attempt_id = ?",
                (cp_json, attempt_id))
            if out_json is not None:
                self._db.execute(
                    "UPDATE jobs SET outputs = ? WHERE job_id = ?",
                    (out_json, job_id))
                self._db.execute(
                    "UPDATE job_attempts SET outputs = ? WHERE attempt_id = ?",
                    (out_json, attempt_id))
            return self.get(job_id)
        return self._txn(work)

    # -- مخرجات مؤقتة ونشر ذري -------------------------------------------
    def attempt_temp_dir(self, job_id, attempt_id, base_dir):
        if not (_ID_RE.match(job_id or "") and _ID_RE.match(attempt_id or "")):
            raise JobQueueError("معرّف مهمة/محاولة غير صالح")
        path = os.path.join(os.path.abspath(os.fspath(base_dir)),
                            ".subflow-tmp", job_id, attempt_id)
        os.makedirs(path, exist_ok=True)
        return path

    def publish_outputs(self, job_id, attempt_id, files):
        """نشر مخرجات محاولة: تحقق كامل أولًا ثم os.replace لكل ملف.

        files: قائمة dict فيها temp وfinal واختياريًا sha256/size.
        يرفض قبل لمس أي نهائي إن نقص ملف أو اختلفت بصمة أو اختلف
        نظام الملفات (النقل عبر أقراص ليس ذريًا). يسجل المخرجات في
        المهمة والمحاولة بعد النقل، وتبقى running حتى complete.
        """
        job = self.get(job_id)
        if not job or job.state != "running" or job.attempt_id != attempt_id:
            raise JobQueueError("نشر من محاولة قديمة: %s" % job_id)
        prepared = []
        for item in files:
            temp = os.path.abspath(os.fspath(item["temp"]))
            final = os.path.abspath(os.fspath(item["final"]))
            if not os.path.isfile(temp):
                raise JobQueueError("مخرج مؤقت مفقود: %s" % temp)
            size = os.path.getsize(temp)
            if item.get("size") is not None and int(item["size"]) != size:
                raise JobQueueError("حجم مخرج مختلف: %s" % temp)
            digest = _sha256(temp)
            if item.get("sha256") and item["sha256"] != digest:
                raise JobQueueError("بصمة مخرج مختلفة: %s" % temp)
            parent = os.path.dirname(final) or "."
            os.makedirs(parent, exist_ok=True)
            if os.stat(temp).st_dev != os.stat(parent).st_dev:
                raise JobQueueError(
                    "مخرج مؤقت ونهائي على نظامي ملفات مختلفين: %s" % final)
            prepared.append((temp, final, size, digest))
        outputs = []
        for temp, final, size, digest in prepared:
            # r+b لا rb: fsync على handle قراءة فقط يفشل على Windows
            # (Errno 9) — كشفه أول تشغيل كامل للاختبارات العادية في CI.
            with open(temp, "r+b") as fh:
                os.fsync(fh.fileno())
            os.replace(temp, final)
            outputs.append({"path": final, "size": size, "sha256": digest})
        self.checkpoint(job_id, attempt_id,
                        dict(job.checkpoint, published=True), outputs)
        return outputs
