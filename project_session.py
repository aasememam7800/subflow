# -*- coding: utf-8 -*-
"""علامة جلسة واسترداد إغلاق غير نظيف، بلا ربط واجهة.

العقد:
- قبل قبول أي تعديل تُكتب علامة جلسة «open» ذريًا (temp + fsync +
  os.replace) بهوية المشروع ومراجعة البداية.
- العلامة لا تصبح «clean» إلا بعد flush ناجح وإغلاق مرتب للكاتب.
  أي قتل/انهيار قبل ذلك يتركها «open» كما هي.
- inspect_recovery يفحص فقط ولا يغيّر أي ملف: integrity_check و
  user_version وهوية المشروع والمراجعة وجيل اللقطة، ثم يعيد خيارات
  صريحة للواجهة. لا استبدال صامت للأصل أبدًا.
- الاسترداد من لقطة كاملة متسقة فقط، وبقرار صريح عبر apply_recovery،
  مع الاحتفاظ بنسخة رجوع من الأصل الحالي ونسخة من مصدر الاسترداد.
- لقطة تالفة أو مختلفة الهوية لا تُعرض للاسترداد؛ الخيارات ترجع
  للأساسي السليم أو .bak السليم برسالة صريحة.
"""
import json
import os
import shutil
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from urllib.parse import quote

import project_store as _ps
from project_memory import ProjectMemoryRef
import project_writer as _pw

MARKER_SUFFIX = ".session.json"
SNAPSHOT_SUFFIX = ".autosave"
BAK_SUFFIX = ".bak"
_REQUIRED_TABLES = {"meta", "media", "segments", "styles", "settings",
                    "pipeline", "ui_state"}


class ProjectSessionError(Exception):
    def __init__(self, message, offer=None):
        super().__init__(message)
        self.offer = offer


@dataclass
class RecoveryOption:
    id: str                 # restore_snapshot | open_base | restore_bak |
    #                         discard_recovery | keep_for_inspection
    label: str
    description: str = ""


@dataclass
class RecoveryOffer:
    status: str             # clean | no_session | unclean | marker_tampered |
    #                         snapshot_corrupt | snapshot_identity_mismatch |
    #                         base_corrupt
    message: str
    options: list = field(default_factory=list)   # list[RecoveryOption]
    project_path: str = ""
    snapshot_path: str = ""
    project_id: str = ""
    base_revision: int = -1
    snapshot_revision: int = -1
    snapshot_generation: int = -1

    def option_ids(self):
        return [o.id for o in self.options]


@dataclass
class RecoveryResult:
    choice: str
    project_path: str
    rollback_paths: list = field(default_factory=list)
    message: str = ""


def marker_path(project_path):
    return os.path.abspath(os.fspath(project_path)) + MARKER_SUFFIX


def snapshot_path(project_path):
    return os.path.abspath(os.fspath(project_path)) + SNAPSHOT_SUFFIX


def _atomic_write_json(path, data):
    tmp = path + ".tmp-%s" % uuid.uuid4().hex[:8]
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _unique_archive(path, tag):
    stamp = time.strftime("%Y%m%d%H%M%S")
    return "%s.%s-%s-%s" % (path, tag, stamp, uuid.uuid4().hex[:6])


def _inspect_db(path):
    """فحص قراءة فقط بلا ترحيل وبلا لمس الملف. يعيد dict أو None+سبب."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        return None, "غير موجود"
    uri = "file:%s?mode=ro" % quote(path)
    try:
        db = sqlite3.connect(uri, uri=True)
        try:
            row = db.execute("PRAGMA integrity_check").fetchone()
            if not row or row[0] != "ok":
                return None, "integrity_check فشل: %s" % (row,)
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version < 1 or version > _ps.SCHEMA_VERSION:
                return None, "user_version غير مدعوم: %s" % version
            tables = {r[0] for r in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if not _REQUIRED_TABLES.issubset(tables):
                return None, "جداول ناقصة: %s" % sorted(
                    _REQUIRED_TABLES - tables)
            meta = dict(db.execute("SELECT key, value FROM meta"))
            # تحميل فعلي للسطور: لقطة ناقصة البنية لا تُعرض أبدًا.
            db.execute("SELECT idx, start_ms, end_ms FROM segments"
                       " ORDER BY idx").fetchall()
        finally:
            db.close()
    except sqlite3.DatabaseError as exc:
        return None, "قاعدة تالفة: %s" % exc
    def _int(key):
        try:
            return int(meta.get(key, ""))
        except (TypeError, ValueError):
            return -1
    return {"project_id": meta.get("project_id", ""),
            "revision": _int("revision"),
            "snapshot_generation": _int("snapshot_generation"),
            "user_version": version}, ""


def _read_marker(path):
    """(marker dict أو None، حالة: absent|clean|open|tampered، سبب)."""
    if not os.path.isfile(path):
        return None, "absent", ""
    try:
        with open(path, encoding="utf-8") as fh:
            marker = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "tampered", "علامة جلسة غير مقروءة: %s" % exc
    if not isinstance(marker, dict):
        return None, "tampered", "علامة جلسة ليست كائنًا"
    state = marker.get("state")
    if state not in ("open", "clean"):
        return None, "tampered", "حالة علامة غير معروفة: %r" % (state,)
    for key in ("session_id", "project_id"):
        if not isinstance(marker.get(key), str) or not marker[key]:
            return None, "tampered", "علامة بلا %s صالح" % key
    for key in ("base_revision", "last_snapshot_generation"):
        if not isinstance(marker.get(key), int) or marker[key] < 0:
            return None, "tampered", "علامة بلا %s صالح" % key
    return marker, state, ""


def inspect_recovery(project_path):
    """فحص بلا أي تعديل؛ يعيد RecoveryOffer بخيارات للواجهة."""
    project_path = os.path.abspath(os.fspath(project_path))
    snap = snapshot_path(project_path)
    bak = project_path + BAK_SUFFIX
    marker, marker_state, marker_reason = _read_marker(
        marker_path(project_path))
    base, base_reason = _inspect_db(project_path)
    snapshot, snap_reason = _inspect_db(snap)
    backup, _bak_reason = _inspect_db(bak)
    snap_exists = os.path.isfile(snap)

    offer = RecoveryOffer(
        status="clean", message="", project_path=project_path,
        snapshot_path=snap,
        project_id=(marker or {}).get("project_id", "")
        or (base or {}).get("project_id", ""),
        base_revision=(base or {}).get("revision", -1),
        snapshot_revision=(snapshot or {}).get("revision", -1),
        snapshot_generation=(snapshot or {}).get("snapshot_generation", -1))

    if marker_state == "clean" and base is not None:
        offer.message = "إغلاق نظيف؛ لا استرداد مطلوبًا."
        offer.options = [RecoveryOption("open_base", "فتح المشروع")]
        return offer
    if marker_state == "absent" and not snap_exists and base is not None:
        offer.status = "no_session"
        offer.message = "لا جلسة سابقة؛ لا استرداد مطلوبًا."
        offer.options = [RecoveryOption("open_base", "فتح المشروع")]
        return offer
    if marker_state == "absent" and not snap_exists and base is None \
            and not os.path.isfile(project_path):
        offer.status = "no_session"
        offer.message = "مشروع جديد؛ لا استرداد مطلوبًا."
        offer.options = [RecoveryOption("open_base", "إنشاء المشروع")]
        return offer

    # من هنا: إغلاق غير نظيف أو علامة ملعوب فيها أو أصل تالف.
    problems = []
    if marker_state == "open":
        problems.append("الجلسة السابقة لم تُغلق بشكل نظيف.")
    elif marker_state == "tampered":
        offer.status = "marker_tampered"
        problems.append("علامة الجلسة ملعوب فيها أو تالفة (%s)؛ "
                        "لن تُصدَّق وحدها." % marker_reason)
    elif marker_state == "absent":
        problems.append("توجد لقطة استرداد بلا علامة جلسة.")
    if base is None and os.path.isfile(project_path):
        problems.append("ملف المشروع الأساسي تالف (%s)." % base_reason)

    # هل اللقطة صالحة للعرض؟ سلامة + هوية + مراجعة/جيل لا يتراجعان.
    snapshot_usable = False
    if snap_exists and snapshot is None:
        if offer.status == "clean":
            offer.status = "snapshot_corrupt"
        problems.append("لقطة الاسترداد تالفة (%s) ولن تُستخدم."
                        % snap_reason)
    elif snapshot is not None:
        expected_ids = {i for i in (
            (marker or {}).get("project_id", ""),
            (base or {}).get("project_id", "")) if i}
        if not snapshot["project_id"] or (
                expected_ids and snapshot["project_id"] not in expected_ids) \
                or len(expected_ids) > 1:
            if offer.status == "clean":
                offer.status = "snapshot_identity_mismatch"
            problems.append("هوية لقطة الاسترداد لا تطابق هذا المشروع؛ "
                            "لن تُستخدم.")
        elif marker is not None and snapshot["snapshot_generation"] >= 0 \
                and snapshot["snapshot_generation"] \
                < marker["last_snapshot_generation"]:
            problems.append("جيل اللقطة أقدم مما سجلته العلامة؛ "
                            "لن تُستخدم.")
        elif base is not None and snapshot["revision"] >= 0 \
                and base["revision"] >= 0 \
                and snapshot["revision"] < base["revision"]:
            problems.append("مراجعة اللقطة أقدم من الأساسي؛ "
                            "استردادها تراجع ولن تُعرض.")
        else:
            snapshot_usable = True

    if offer.status == "clean":
        offer.status = "base_corrupt" if base is None else "unclean"

    options = []
    if snapshot_usable:
        options.append(RecoveryOption(
            "restore_snapshot", "استرداد لقطة الجلسة",
            "يستبدل الأساسي بعد الاحتفاظ بنسخة رجوع منه ومن اللقطة."))
    if base is not None:
        options.append(RecoveryOption(
            "open_base", "فتح الأساسي كما هو",
            "تُحفظ اللقطة والعلامة في نسخ مؤرشفة قبل الفتح."))
    if backup is not None and (base is None or not snapshot_usable):
        bak_ids = {i for i in ((marker or {}).get("project_id", ""),
                               (snapshot or {}).get("project_id", "")) if i}
        if not backup["project_id"] or not bak_ids \
                or backup["project_id"] in bak_ids:
            options.append(RecoveryOption(
                "restore_bak", "استرداد النسخة الاحتياطية .bak",
                "يستبدل الأساسي بعد الاحتفاظ بنسخة رجوع منه."))
    if snap_exists or marker_state != "absent":
        options.append(RecoveryOption(
            "discard_recovery", "تجاهل الاسترداد",
            "تُؤرشف اللقطة والعلامة ولا يُلمس الأساسي."))
    options.append(RecoveryOption(
        "keep_for_inspection", "إبقاء كل شيء للفحص اليدوي",
        "لا يتغير أي ملف."))
    offer.options = options
    offer.message = " ".join(problems) or "يلزم قرار استرداد صريح."
    return offer


def _archive(path, tag, rollbacks):
    if os.path.isfile(path):
        dest = _unique_archive(path, tag)
        shutil.copyfile(path, dest)
        rollbacks.append(dest)
        os.remove(path)
        return dest
    return None


def apply_recovery(project_path, choice):
    """تنفيذ قرار صريح واحد من خيارات inspect_recovery.

    الاستبدال لا يحدث إلا هنا وباختيار معلن، وبعد نسخة رجوع من الأصل
    الحالي ونسخة من مصدر الاسترداد، وتأكد سلامة النسخة المؤقتة قبل
    os.replace. keep_for_inspection لا يغيّر شيئًا.
    """
    project_path = os.path.abspath(os.fspath(project_path))
    offer = inspect_recovery(project_path)
    if choice not in offer.option_ids():
        raise ProjectSessionError(
            "خيار استرداد غير معروض لهذه الحالة: %r (المتاح: %s)"
            % (choice, offer.option_ids()), offer=offer)
    if choice == "keep_for_inspection":
        return RecoveryResult(choice, project_path,
                              message="لم يتغير أي ملف.")
    rollbacks = []
    snap = snapshot_path(project_path)
    marker = marker_path(project_path)
    if choice in ("restore_snapshot", "restore_bak"):
        source = snap if choice == "restore_snapshot" \
            else project_path + BAK_SUFFIX
        info, reason = _inspect_db(source)
        if info is None:
            raise ProjectSessionError(
                "مصدر الاسترداد لم يعد سليمًا (%s)؛ لم يُستبدل شيء."
                % reason, offer=offer)
        # نسخ رجوع أولًا: الأصل الحالي كما هو، ومصدر الاسترداد.
        if os.path.isfile(project_path):
            dest = _unique_archive(project_path, "pre-recovery")
            shutil.copyfile(project_path, dest)
            rollbacks.append(dest)
        dest = _unique_archive(source, "recovery-source")
        shutil.copyfile(source, dest)
        rollbacks.append(dest)
        tmp = project_path + ".restore-%s" % uuid.uuid4().hex[:8]
        try:
            shutil.copyfile(source, tmp)
            info, reason = _inspect_db(tmp)
            if info is None:
                raise ProjectSessionError(
                    "نسخة الاسترداد المؤقتة غير سليمة (%s)؛ "
                    "لم يُستبدل الأصل." % reason, offer=offer)
            # r+b لا rb: fsync على handle قراءة فقط يفشل على Windows
            # (Errno 9) — كشفه أول تشغيل كامل للاختبارات العادية في CI.
            with open(tmp, "r+b") as fh:
                os.fsync(fh.fileno())
            os.replace(tmp, project_path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        _archive(snap, "resolved-snapshot", rollbacks)
        _archive(marker, "resolved-session", rollbacks)
        return RecoveryResult(
            choice, project_path, rollbacks,
            "استُرد المشروع؛ نسخ الرجوع محفوظة بجانبه.")
    # open_base / discard_recovery: الأساسي لا يُلمس، والبقايا تُؤرشف.
    _archive(snap, "discarded-snapshot", rollbacks)
    _archive(marker, "discarded-session", rollbacks)
    return RecoveryResult(choice, project_path, rollbacks,
                          "أُرشفت بقايا الجلسة ولم يُلمس الأساسي.")


class ProjectSession:
    """جلسة تحرير: علامة open قبل التعديلات، clean بعد إغلاق مرتب فقط."""

    def __init__(self, path, writer_factory=None, **writer_kwargs):
        self._path = os.path.abspath(os.fspath(path))
        offer = inspect_recovery(self._path)
        if offer.status not in ("clean", "no_session"):
            raise ProjectSessionError(
                "يلزم قرار استرداد صريح قبل فتح جلسة جديدة: %s"
                % offer.message, offer=offer)
        # لقطة جلسة نظيفة سابقة لا تصلح استردادًا لجلسة جديدة: تُؤرشف.
        _archive(snapshot_path(self._path), "previous-session", [])
        factory = writer_factory or _pw.SerialProjectWriter
        self._writer = factory(self._path, **writer_kwargs)
        self._accepting = False
        self._closed = False
        try:
            project_id, revision = self._writer.identity()
            if not project_id:
                raise ProjectSessionError("المشروع بلا هوية؛ لا جلسة آمنة.")
            self._marker = {
                "state": "open",
                "session_id": uuid.uuid4().hex,
                "project_id": project_id,
                "base_revision": int(revision),
                "last_snapshot_generation": 0,
                "started_at": int(time.time()),
                "pid": os.getpid(),
            }
            _atomic_write_json(marker_path(self._path), self._marker)
        except BaseException:
            self._writer.close(flush=False)
            raise
        self._accepting = True

    @property
    def path(self):
        return self._path

    @property
    def memory_ref(self):
        self._ensure_accepting()
        return ProjectMemoryRef(self._path, self._marker["project_id"])

    @property
    def is_dirty(self):
        return self._writer.is_dirty

    @property
    def generation(self):
        return self._writer.generation

    @property
    def saved_generation(self):
        return self._writer.saved_generation

    def _ensure_accepting(self):
        if not self._accepting or self._closed:
            raise ProjectSessionError("الجلسة لا تقبل تعديلات الآن.")

    def submit_update(self, row):
        self._ensure_accepting()
        self._writer.submit_update(row)

    def submit_replace(self, view):
        self._ensure_accepting()
        self._writer.submit_replace(view)

    def view(self, timeout=None):
        return self._writer.view(timeout=timeout)

    def snapshot(self, timeout=None):
        """لقطة كاملة متسقة بلا حفظ الأصل؛ العلامة تُحدّث بعد نجاحها."""
        self._ensure_accepting()
        info = self._writer.snapshot(timeout=timeout)
        self._marker["last_snapshot_generation"] = int(info["generation"])
        self._marker["last_snapshot_revision"] = int(info["revision"])
        self._marker["last_snapshot_at"] = int(time.time())
        _atomic_write_json(marker_path(self._path), self._marker)
        return info

    def flush(self, timeout=None):
        """حفظ الأصل ثم لقطة مطابقة؛ فشل أيهما يبقي العلامة open."""
        self._ensure_accepting()
        wrote = self._writer.flush(timeout=timeout)
        self.snapshot(timeout=timeout)
        return wrote

    def close(self, flush=True, timeout=None):
        """clean فقط بعد flush ولقطة وإغلاق كاتب مرتب؛ وإلا تبقى open
        والجلسة قابلة لإعادة المحاولة إن كان الكاتب ما زال مفتوحًا."""
        if self._closed:
            return
        if flush:
            self.flush(timeout=timeout)
        else:
            # تجاهل صريح: لقطة التعديلات المرفوضة تُؤرشف لا تُعرض لاحقًا.
            rollbacks = []
            _archive(snapshot_path(self._path), "discarded-snapshot",
                     rollbacks)
        self._writer.close(flush=False, timeout=timeout)
        self._accepting = False
        marker = dict(self._marker)
        marker.update({"state": "clean", "closed_at": int(time.time()),
                       "discarded": not flush})
        _atomic_write_json(marker_path(self._path), marker)
        self._marker = marker
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close(flush=exc[0] is None)
