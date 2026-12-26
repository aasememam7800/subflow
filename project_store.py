# -*- coding: utf-8 -*-
"""ملف مشروع SubFlow (.subflow) — SQLite من المكتبة القياسية فقط.

ProjectStore مستقل تمامًا عن Tk/Qt وعن engine.py: يحفظ حالة المشروع
(ميديا، سطور، ستايلات، إعدادات، خطوات pipeline، حالة واجهة) بحيث يقفل
المستخدم البرنامج ويرجع يلاقي شغله، ويستكمل بعد crash من autosave منفصل.

قرارات ملزمة:
- لا مفاتيح ترخيص ولا أسرار ولا أصول كبيرة داخل ملف المشروع؛
  waveform والصوت المستخرج في cache قابل للحذف خارج الملف.
- النص الأصلي والمترجم منفصلان دائمًا، والأزمنة start_ms/end_ms صحيحة.
- الميديا المفقودة لا تمنع فتح المشروع في وضع تحرير نصي.
- اللغة: source x target x content_type، واللهجة اختيار فرعي،
  وRTL خاصية سكريبت لا حالة خاصة للعربي.
"""
import brand
import copy
import errno
import hashlib
import json
import os
import shutil
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from project_memory import ProjectMemoryRef

SCHEMA_VERSION = 2
MIN_READER_VERSION = 2
PIPELINE_STEPS = ("extract", "denoise", "separate", "transcribe",
                  "translate", "timing", "burn")
STEP_STATES = ("pending", "running", "done", "failed", "skipped")
_FORBIDDEN_SETTING_WORDS = ("license", "api_key", "apikey", "token",
                            "password", "secret")


class ProjectStoreError(Exception):
    pass


class ProjectStoreCommittedError(ProjectStoreError):
    """النشر التزم فعلًا، لكن فتح/تحقق ما بعد النشر فشل.

    ليست فشلًا عاديًا: ملف الوجهة موجود بهذه الهوية، فلا إعادة محاولة
    عمياء ولا ادعاء أن شيئًا لم يُكتب.
    """

    def __init__(self, message, *, path, project_id="", revision=None):
        super().__init__(message)
        self.path = path
        self.project_id = project_id
        self.revision = revision
        self.committed = True


@dataclass
class Media:
    rel_path: str = ""
    abs_path: str = ""
    size_bytes: int = 0
    duration_ms: int = 0
    fingerprint: str = ""


@dataclass
class Segment:
    idx: int
    start_ms: int
    end_ms: int
    source_text: str = ""
    target_text: str = ""
    style: str = ""
    confidence: float = None  # avg_logprob من faster-whisper عند توفره


@dataclass
class Style:
    name: str
    definition: dict = field(default_factory=dict)


@dataclass
class PipelineStep:
    name: str
    state: str = "pending"
    elapsed_ms: int = 0
    output: str = ""


@dataclass
class Project:
    name: str = ""
    source_lang: str = ""
    target_lang: str = ""
    dialect: str = ""
    content_type: str = ""
    media: Media = field(default_factory=Media)
    segments: list = field(default_factory=list)
    styles: list = field(default_factory=list)
    settings: dict = field(default_factory=dict)
    pipeline: list = field(default_factory=list)
    ui_state: dict = field(default_factory=dict)
    project_id: str = ""   # هوية ثابتة للمشروع عبر النسخ واللقطات
    revision: int = 0      # يزيد مع كل حفظ ملتزم في هذا الملف


def media_fingerprint(path, chunk=1024 * 1024):
    """بصمة جزئية: الحجم + hash أول وآخر ~1MB. لا تقرأ الملف كله."""
    size = os.path.getsize(path)
    h = hashlib.sha256()
    h.update(str(size).encode())
    with open(path, "rb") as fh:
        h.update(fh.read(chunk))
        if size > chunk:
            fh.seek(max(0, size - chunk))
            h.update(fh.read(chunk))
    return h.hexdigest()


_SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS media (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    rel_path TEXT NOT NULL DEFAULT '', abs_path TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    fingerprint TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS segments (
    idx INTEGER PRIMARY KEY,
    start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
    source_text TEXT NOT NULL DEFAULT '', target_text TEXT NOT NULL DEFAULT '',
    style TEXT NOT NULL DEFAULT '', confidence REAL,
    CHECK (end_ms >= start_ms));
CREATE TABLE IF NOT EXISTS styles (
    name TEXT PRIMARY KEY, definition TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pipeline (
    name TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'pending',
    elapsed_ms INTEGER NOT NULL DEFAULT 0, output TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ui_state (
    key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# v2: طابور مهام محفوظ لكل ملف. jobs حالة حالية، وjob_attempts سجل كل
# محاولة (attempt_id) بحيث لا يضيع أثر محاولة منقطعة ولا تُستأنف صامتًا.
_SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    seq INTEGER NOT NULL UNIQUE,
    kind TEXT NOT NULL DEFAULT 'file',
    input_path TEXT NOT NULL,
    input_fingerprint TEXT NOT NULL DEFAULT '',
    settings TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL DEFAULT 'queued' CHECK (state IN
        ('queued','running','completed','failed','cancelled','interrupted')),
    attempt_id TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    checkpoint TEXT NOT NULL DEFAULT '{}',
    outputs TEXT NOT NULL DEFAULT '[]',
    error TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL DEFAULT 0,
    started_at INTEGER,
    finished_at INTEGER);
CREATE INDEX IF NOT EXISTS jobs_state_seq ON jobs(state, seq);
CREATE TABLE IF NOT EXISTS job_attempts (
    attempt_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
    attempt_no INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'running' CHECK (state IN
        ('running','completed','failed','cancelled','interrupted')),
    worker_id TEXT NOT NULL DEFAULT '',
    checkpoint TEXT NOT NULL DEFAULT '{}',
    outputs TEXT NOT NULL DEFAULT '[]',
    error TEXT NOT NULL DEFAULT '',
    started_at INTEGER NOT NULL DEFAULT 0,
    finished_at INTEGER,
    UNIQUE(job_id, attempt_no));
"""

class ProjectStore:
    """فتح/إنشاء ملف مشروع وحفظه وتحميله. كل كتابة داخل transaction."""

    def __init__(self, path):
        self.path = os.path.abspath(os.fspath(path))
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        existed = os.path.exists(self.path) and os.path.getsize(self.path) > 0
        try:
            self._db = sqlite3.connect(self.path)
            self._db.execute("PRAGMA foreign_keys = ON")
            if existed:
                self._check_integrity()
            self._migrate(existed)
        except sqlite3.DatabaseError as exc:
            raise ProjectStoreError("ملف مشروع تالف: %s" % exc) from exc

    # -- داخلي ---------------------------------------------------------
    def _check_integrity(self):
        row = self._db.execute("PRAGMA integrity_check").fetchone()
        if not row or row[0] != "ok":
            raise ProjectStoreError("integrity_check فشل: %s" % (row,))

    def _migrate(self, existed):
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise ProjectStoreError(
                brand.say("ملف المشروع من إصدار أحدث (%d)؛ حدّث {product}") % version)
        if existed and version < SCHEMA_VERSION:
            # نسخة .bak قبل أي ترحيل، دائمًا.
            self._db.commit()
            shutil.copyfile(self.path, self.path + ".bak")
        # ترحيل متسلسل v1 -> v2. .bak مأخوذة أعلاه قبل أي تغيير،
        # وكل خطوة idempotent (IF NOT EXISTS) فإعادة التشغيل بعد انقطاع
        # وسط الترحيل تكمل ولا تفسد.
        with self._db:
            if version < 1:
                self._db.executescript(_SCHEMA_V1)
            if version < 2:
                self._db.executescript(_SCHEMA_V2)
                self._db.execute("PRAGMA user_version = 2")
            self._db.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES"
                " ('min_reader_version', ?)", (str(MIN_READER_VERSION),))
            row = self._db.execute(
                "SELECT value FROM meta WHERE key = 'project_id'").fetchone()
            if not row or not row[0]:
                self._db.execute(
                    "INSERT OR REPLACE INTO meta(key, value) VALUES"
                    " ('project_id', ?)", (uuid.uuid4().hex,))
            self._db.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES"
                " ('revision', '0')")


    # -- إنشاء وحفظ باسم ------------------------------------------------
    @staticmethod
    def _fsync_file(path):
        # r+b لا rb: على Windows الـfsync (FlushFileBuffers) على handle
        # قراءة فقط يفشل، فتنهار create/save_as على المنصة المستهدفة.
        # نفس نمط إصلاح autosave/snapshot على main.
        with open(path, "r+b") as fh:
            os.fsync(fh.fileno())

    @staticmethod
    def _fsync_dir(path):
        # Windows لا يدعم fsync مجلد بهذه الطريقة؛ هذا وحده يُتخطى.
        # أخطاء I/O الحقيقية (قرص/صلاحية على POSIX) لا تُبتلع.
        unsupported = {errno.EINVAL, errno.ENOTSUP,
                       getattr(errno, "EOPNOTSUPP", errno.ENOTSUP)}
        try:
            fd = os.open(path or ".", os.O_RDONLY)
        except OSError as exc:
            if os.name == "nt" and exc.errno in (
                    unsupported | {errno.EACCES, errno.EPERM}):
                return
            raise ProjectStoreError(
                "تعذر فتح مجلد الوجهة للـfsync: %s" % exc) from exc
        try:
            os.fsync(fd)
        except OSError as exc:
            if os.name == "nt" and exc.errno in unsupported:
                return
            raise ProjectStoreError(
                "fsync مجلد الوجهة فشل: %s" % exc) from exc
        finally:
            os.close(fd)

    @classmethod
    def _verify_file(cls, path):
        """integrity + schema قبل نشر ملف جديد ذريًا."""
        try:
            db = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro",
                                 uri=True)
            try:
                row = db.execute("PRAGMA integrity_check").fetchone()
                if not row or row[0] != "ok":
                    raise ProjectStoreError(
                        "integrity_check فشل: %s" % (row,))
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version != SCHEMA_VERSION:
                    raise ProjectStoreError(
                        "schema غير متوقع: %s" % version)
                tables = {r[0] for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                required = {"meta", "media", "segments", "styles",
                            "settings", "pipeline", "ui_state",
                            "jobs", "job_attempts"}
                if not required.issubset(tables):
                    raise ProjectStoreError(
                        "جداول ناقصة: %s" % sorted(required - tables))
            finally:
                db.close()
        except sqlite3.DatabaseError as exc:
            raise ProjectStoreError("ملف مشروع تالف: %s" % exc) from exc

    @classmethod
    def _check_destination(cls, path, overwrite):
        if os.path.isdir(path):
            raise ProjectStoreError("الوجهة مجلد لا ملف مشروع: %s" % path)
        if os.path.lexists(path) and not overwrite:
            raise ProjectStoreError(
                "ملف المشروع موجود؛ overwrite=True مطلوب: %s" % path)
        parent = os.path.dirname(path)
        try:
            if parent:
                os.makedirs(parent, exist_ok=True)
        except OSError as exc:
            raise ProjectStoreError(
                "تعذر تجهيز مجلد الوجهة: %s" % exc) from exc
        return parent

    @classmethod
    def _publish_temp(cls, tmp, destination, parent, overwrite=False,
                      project_id="", revision=None):
        cls._verify_file(tmp)
        cls._fsync_file(tmp)
        try:
            if overwrite:
                os.replace(tmp, destination)
            else:
                # no-clobber ذري: link يفشل EEXIST لو ظهر هدف (حتى صفر
                # بايت) بين الفحص والنشر، ولا يستبدله أبدًا.
                os.link(tmp, destination)
                os.remove(tmp)
        except FileExistsError as exc:
            raise ProjectStoreError(
                "ملف المشروع موجود؛ overwrite=True مطلوب: %s"
                % destination) from exc
        except OSError as exc:
            raise ProjectStoreError(
                "تعذر نشر ملف المشروع (قفل/صلاحية؟): %s" % exc) from exc
        try:
            cls._fsync_dir(parent)
        except ProjectStoreError as exc:
            raise ProjectStoreCommittedError(
                "نُشر ملف المشروع لكن fsync المجلد فشل: %s" % exc,
                path=destination, project_id=project_id,
                revision=revision) from exc

    @classmethod
    def create(cls, path, project=None, *, overwrite=False):
        """إنشاء مشروع جديد بهوية جديدة؛ لا كتابة فوق موجود صامتًا.

        يُبنى في temp بنفس مجلد الوجهة ويُتحقق منه قبل replace ذري،
        ففشل الإنشاء لا يفسد ملفًا موجودًا حتى مع overwrite=True.
        بلا project: schema v2 فارغ وrevision=0. مع project: حفظ كامل
        وrevision=1، ولا تُعدَّل نسخة المتصل.
        """
        destination = os.path.abspath(os.fspath(path))
        if project is not None:
            cls._validate(project)
        parent = cls._check_destination(destination, overwrite)
        tmp = os.path.join(
            parent or ".",
            ".%s.tmp-%s" % (os.path.basename(destination),
                            uuid.uuid4().hex[:12]))
        project_id, revision = "", 0
        try:
            store = cls(tmp)
            try:
                if project is not None:
                    fresh = copy.deepcopy(project)
                    fresh.project_id = ""
                    fresh.revision = 0
                    store.save(fresh)
                project_id, revision = store.project_id, store.revision
            finally:
                store.close()
            cls._publish_temp(tmp, destination, parent,
                              overwrite=overwrite,
                              project_id=project_id, revision=revision)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        try:
            opened = cls(destination)
            cls._verify_file(destination)
            if (opened.project_id != project_id
                    or opened.revision != revision
                    or opened.schema_version != SCHEMA_VERSION):
                opened.close()
                raise ProjectStoreError("تحقق وجهة create فشل بعد النشر")
            return opened
        except ProjectStoreCommittedError:
            raise
        except Exception as exc:
            raise ProjectStoreCommittedError(
                "أُنشئ ملف المشروع والتزم، لكن فتحه/التحقق منه فشل: %s"
                % exc, path=destination, project_id=project_id,
                revision=revision) from exc

    def save_as(self, new_path, project, *, overwrite=False,
                include_jobs=False):
        """نسخة مشروع بهوية جديدة في وجهة أخرى، ذريًا.

        الأصل وproject المتصل لا يتغيران. تُنسخ segments/styles/
        settings/pipeline/ui_state/media. لا job_attempts أبدًا، و
        queued jobs فقط عند include_jobs=True، بلا checkpoint/outputs/error.
        يعيد ProjectStore مفتوحًا على الوجهة؛ الأصل يبقى مفتوحًا.
        """
        destination = os.path.abspath(os.fspath(new_path))
        canonical = os.path.normcase(os.path.realpath(destination))
        source_canonical = os.path.normcase(os.path.realpath(self.path))
        if canonical == source_canonical or (
                os.path.exists(destination)
                and os.path.exists(self.path)
                and os.path.samefile(destination, self.path)):
            raise ProjectStoreError(
                "save_as إلى نفس الملف (alias) مرفوض")
        self._validate(project)
        parent = self._check_destination(destination, overwrite)
        tmp = os.path.join(
            parent or ".",
            ".%s.tmp-%s" % (os.path.basename(destination),
                            uuid.uuid4().hex[:12]))
        project_id, revision = "", 1
        try:
            store = type(self)(tmp)
            try:
                fresh = copy.deepcopy(project)
                fresh.project_id = ""
                fresh.revision = 0
                store.save(fresh)
                if include_jobs:
                    # IDs جديدة، running تصبح interrupted، ولا attempts.
                    # سياسة موثقة: queued فقط. لا running/completed/
                    # failed/cancelled، ولا checkpoint/outputs/error
                    # خارجية قد تشير لملفات مصدر غير موجودة في النسخة.
                    rows = self._db.execute(
                        "SELECT seq, kind, input_path,"
                        " input_fingerprint, settings, created_at,"
                        " updated_at FROM jobs WHERE state='queued'"
                        " ORDER BY seq").fetchall()
                    copied = []
                    for (seq, kind, input_path, fingerprint, settings,
                         created_at, updated_at) in rows:
                        copied.append((
                            uuid.uuid4().hex, seq, kind, input_path,
                            fingerprint, settings, "queued", "{}",
                            "[]", "", created_at, updated_at, None))
                    with store._db:
                        store._db.executemany(
                            "INSERT INTO jobs(job_id, seq, kind,"
                            " input_path, input_fingerprint, settings,"
                            " state, attempt_id, attempt_count,"
                            " checkpoint, outputs, error, created_at,"
                            " updated_at, started_at, finished_at)"
                            " VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?, ?,"
                            " ?, ?, NULL, ?)", copied)
                project_id, revision = store.project_id, store.revision
            finally:
                store.close()
            self._publish_temp(tmp, destination, parent,
                               overwrite=overwrite,
                               project_id=project_id, revision=revision)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        opened = None
        try:
            opened = type(self)(destination)
            self._verify_file(destination)
            if (opened.project_id != project_id
                    or opened.project_id == self.project_id
                    or opened.revision != revision
                    or opened.schema_version != SCHEMA_VERSION):
                raise ProjectStoreError(
                    "تحقق وجهة save_as فشل: هوية/schema/revision")
        except Exception as exc:
            if opened is not None:
                opened.close()
            raise ProjectStoreCommittedError(
                "نُشرت نسخة save_as والتزمت، لكن فتحها/التحقق منها "
                "فشل: %s" % exc, path=destination,
                project_id=project_id, revision=revision) from exc
        return opened

    def close(self):
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def project_id(self):
        row = self._db.execute(
            "SELECT value FROM meta WHERE key = 'project_id'").fetchone()
        return row[0] if row else ""

    @property
    def memory_ref(self):
        return ProjectMemoryRef(self.path, self.project_id)

    @property
    def revision(self):
        row = self._db.execute(
            "SELECT value FROM meta WHERE key = 'revision'").fetchone()
        try:
            return int(row[0]) if row else 0
        except (TypeError, ValueError):
            return 0

    @property
    def schema_version(self):
        return self._db.execute("PRAGMA user_version").fetchone()[0]

    def _bump_revision(self):
        """داخل transaction الحفظ نفسها: مراجعة جديدة أو لا شيء."""
        new = self.revision + 1
        self._db.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES"
            " ('revision', ?)", (str(new),))
        return new

    # -- حفظ وتحميل ----------------------------------------------------
    @staticmethod
    def _validate(project):
        for seg in project.segments:
            if seg.end_ms < seg.start_ms or seg.start_ms < 0:
                raise ProjectStoreError("زمن سطر غير صالح: %r" % (seg,))
        for step in project.pipeline:
            if step.name not in PIPELINE_STEPS:
                raise ProjectStoreError("خطوة pipeline غير معروفة: %s" % step.name)
            if step.state not in STEP_STATES:
                raise ProjectStoreError("حالة خطوة غير معروفة: %s" % step.state)
        for key in project.settings:
            low = str(key).lower()
            if any(word in low for word in _FORBIDDEN_SETTING_WORDS):
                raise ProjectStoreError(
                    "ممنوع حفظ أسرار/مفاتيح في ملف المشروع: %s" % key)

    def save(self, project):
        """حفظ كامل ذري: إما المشروع كله أو لا شيء."""
        self._validate(project)
        meta = {"name": project.name, "source_lang": project.source_lang,
                "target_lang": project.target_lang, "dialect": project.dialect,
                "content_type": project.content_type,
                "saved_at": str(int(time.time())),
                "project_id": project.project_id or self.project_id,
                "min_reader_version": str(MIN_READER_VERSION)}
        m = project.media
        with self._db:
            for table in ("segments", "styles", "settings", "pipeline",
                          "ui_state"):
                self._db.execute("DELETE FROM %s" % table)
            self._db.executemany(
                "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                sorted(meta.items()))
            self._db.execute(
                "INSERT OR REPLACE INTO media VALUES (1, ?, ?, ?, ?, ?)",
                (m.rel_path, m.abs_path, m.size_bytes, m.duration_ms,
                 m.fingerprint))
            self._db.executemany(
                "INSERT INTO segments VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(s.idx, s.start_ms, s.end_ms, s.source_text, s.target_text,
                  s.style, s.confidence) for s in project.segments])
            self._db.executemany(
                "INSERT INTO styles VALUES (?, ?)",
                [(s.name, json.dumps(s.definition, ensure_ascii=False))
                 for s in project.styles])
            self._db.executemany(
                "INSERT INTO settings VALUES (?, ?)",
                [(k, json.dumps(v, ensure_ascii=False))
                 for k, v in sorted(project.settings.items())])
            self._db.executemany(
                "INSERT INTO pipeline VALUES (?, ?, ?, ?)",
                [(p.name, p.state, p.elapsed_ms, p.output)
                 for p in project.pipeline])
            self._db.executemany(
                "INSERT INTO ui_state VALUES (?, ?)",
                [(k, json.dumps(v, ensure_ascii=False))
                 for k, v in sorted(project.ui_state.items())])
            new_revision = self._bump_revision()
        # لا تعديل على project المتصل قبل نجاح commit.
        project.revision = new_revision
        project.project_id = meta["project_id"]

    def save_dirty_segments(self, segments):
        """حفظ تزايدي للسطور المتغيرة فقط، داخل transaction واحدة."""
        for seg in segments:
            if seg.end_ms < seg.start_ms or seg.start_ms < 0:
                raise ProjectStoreError("زمن سطر غير صالح: %r" % (seg,))
        with self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO segments VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(s.idx, s.start_ms, s.end_ms, s.source_text, s.target_text,
                  s.style, s.confidence) for s in segments])
            self._bump_revision()

    def load(self):
        meta = dict(self._db.execute("SELECT key, value FROM meta"))
        row = self._db.execute(
            "SELECT rel_path, abs_path, size_bytes, duration_ms, fingerprint"
            " FROM media WHERE id = 1").fetchone()
        project = Project(
            name=meta.get("name", ""), source_lang=meta.get("source_lang", ""),
            target_lang=meta.get("target_lang", ""),
            dialect=meta.get("dialect", ""),
            content_type=meta.get("content_type", ""),
            media=Media(*row) if row else Media(),
            project_id=meta.get("project_id", ""),
            revision=int(meta.get("revision", "0") or 0)
            if str(meta.get("revision", "0")).lstrip("-").isdigit() else 0)
        project.segments = [Segment(*r) for r in self._db.execute(
            "SELECT idx, start_ms, end_ms, source_text, target_text, style,"
            " confidence FROM segments ORDER BY idx")]
        project.styles = [Style(name, json.loads(defn)) for name, defn in
                          self._db.execute(
                              "SELECT name, definition FROM styles ORDER BY name")]
        project.settings = {k: json.loads(v) for k, v in self._db.execute(
            "SELECT key, value FROM settings")}
        steps = {r[0]: PipelineStep(*r) for r in self._db.execute(
            "SELECT name, state, elapsed_ms, output FROM pipeline")}
        project.pipeline = [steps.get(name, PipelineStep(name))
                            for name in PIPELINE_STEPS]
        project.ui_state = {k: json.loads(v) for k, v in self._db.execute(
            "SELECT key, value FROM ui_state")}
        return project

    # -- autosave واسترداد ---------------------------------------------
    @property
    def autosave_path(self):
        return self.path + ".autosave"

    def autosave_snapshot(self):
        """نسخة autosave منفصلة بكتابة ذرية: temp + fsync + os.replace.
        لا تكتب أبدًا فوق ملف المشروع الأصلي."""
        tmp = self.autosave_path + ".tmp"
        if os.path.exists(tmp):
            os.remove(tmp)
        dest = sqlite3.connect(tmp)
        try:
            self._db.backup(dest)
        finally:
            dest.close()
        with open(tmp, "r+b") as fh:
            os.fsync(fh.fileno())
        os.replace(tmp, self.autosave_path)
        return self.autosave_path

    def snapshot_project(self, project, generation=0):
        """لقطة كاملة متسقة من حالة الذاكرة إلى .autosave، دون لمس الأصل.

        تُبنى في ملف مؤقت جديد عبر save كامل (لا نسخ جزئي)، وتُوسم بهوية
        المشروع ومراجعة الأصل الحالية وجيل اللقطة، ثم fsync واستبدال ذري.
        """
        self._validate(project)
        tmp = self.autosave_path + ".tmp-%s" % uuid.uuid4().hex[:8]
        try:
            snap = ProjectStore(tmp)
            try:
                snap.save(project)
                # الطابور جزء من حالة المشروع: اللقطة تحمل jobs ومحاولاتها
                # كما هي، وإلا ضاع الطابور عند استرداد autosave.
                for table in ("jobs", "job_attempts"):
                    cols = [r[1] for r in self._db.execute(
                        "PRAGMA table_info(%s)" % table)]
                    rows = self._db.execute(
                        "SELECT %s FROM %s" % (", ".join(cols), table)).fetchall()
                    if rows:
                        with snap._db:
                            snap._db.executemany(
                                "INSERT OR REPLACE INTO %s VALUES (%s)"
                                % (table, ", ".join("?" * len(cols))), rows)
                project.revision = self.revision  # save المؤقت لا يغيّر الأصل
                project.project_id = project.project_id or self.project_id
                with snap._db:
                    snap._db.executemany(
                        "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                        [("project_id", project.project_id or self.project_id),
                         ("revision", str(self.revision)),
                         ("snapshot_generation", str(int(generation))),
                         ("snapshot_at", str(int(time.time())))])
            finally:
                snap.close()
            with open(tmp, "r+b") as fh:
                os.fsync(fh.fileno())
            os.replace(tmp, self.autosave_path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return {"path": self.autosave_path,
                "project_id": project.project_id or self.project_id,
                "revision": self.revision,
                "generation": int(generation)}

    @classmethod
    def open_autosave(cls, project_path):
        """فتح نسخة autosave للاسترداد بعد crash، إن وجدت وسليمة."""
        auto = os.path.abspath(os.fspath(project_path)) + ".autosave"
        if not os.path.exists(auto):
            return None
        return cls(auto)

    # -- حل مسار الميديا -------------------------------------------------
    def resolve_media(self, project, search_dirs=()):
        """نسبي ثم مطلق ثم بصمة جزئية في مجلدات البحث، وإلا None
        (المشروع يفتح نصيًا والمستخدم يعمل relink يدوي)."""
        m = project.media
        base = os.path.dirname(self.path)
        candidates = []
        if m.rel_path:
            candidates.append(os.path.join(base, m.rel_path))
        if m.abs_path:
            candidates.append(m.abs_path)
        for cand in candidates:
            if os.path.isfile(cand):
                return cand
        if m.fingerprint:
            for folder in search_dirs:
                for root, _dirs, files in os.walk(folder):
                    for name in files:
                        cand = os.path.join(root, name)
                        try:
                            if (os.path.getsize(cand) == m.size_bytes
                                    and media_fingerprint(cand) == m.fingerprint):
                                return cand
                        except OSError:
                            continue
        return None
