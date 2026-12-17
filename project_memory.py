# -*- coding: utf-8 -*-
"""ذاكرة ترجمة لكل مشروع: ملف جانبي جنب ملف المشروع، مفيش تعديل في جداولهم.

القاعدة اللي بتحمي شغل المستخدم: السطر اللي عدّله بإيده بيتخزن في الذاكرة
معلَّمًا «معدَّل»، وذاكرة المشروع ما بتحلّش محل التعديل ده بعدين. أي تشغيل
تالي بيرجّع نفس الترجمة للسطر المتكرر، فالسطر الواحد ما بياخدش ترجمتين في
نفس الفيلم.

الملف الجانبي اسمه <project>.tm.sqlite: بيتشال أو بيتشحن مع المشروع، وبيحمل
project_id جواه، فلو اتنقل جنب مشروع تاني بيرفض يفتح بدل ما يخلط الترجمات.

نسخة 2 (بعد دمج نموذج القاموس من الفرع التاني):
- المدخل المعتمد ليه نطاق (film/project/user/global) ونوع (mandatory/preferred/dnt)،
  والأضيق نطاقًا بيكسب عند التعارض، والشدة بتتبع النوع.
- مفيش مدخل معتمد من غير موافقة بشرية: origin لازم human و approved_by مش فاضي.
  نتيجة محرك مبتدخلش المعتمد أبدًا، مكانها engine_cache.
- المفتاح فيه صيغة المخاطبة ونوع المحتوى، فالسطر نفسه في السرد والحوار ما بيتلخبطش.
- المطابقة بتطبّع الحروف العربية والترقيم زي ما التفريغ الآلي بيكتبها.
"""
import os
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import tm as _tm

SCHEMA_VERSION = 2

# الأضيق نطاقًا هو اللي بيكسب عند تعارض مصدر واحد.
SCOPES = {"film": 0, "project": 1, "user": 2, "global": 3}
KINDS = ("mandatory", "preferred", "dnt")
MAX_MATCHES = 8

_LETTER_FOLD = {"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627",
                "\u0671": "\u0627", "\u0649": "\u064a", "\u0629": "\u0647",
                "\u0624": "\u0648", "\u0626": "\u064a"}
_DIACRITICS = re.compile(r"[\u064b-\u0652\u0670\u06d6-\u06ed]")
_PUNCT_CHARS = ".,!?;:'\"\u00ab\u00bb-\u2013\u2014()[]{}%\u2026\u060c\u061b\u061f"
_PUNCT = re.compile("[" + re.escape(_PUNCT_CHARS) + "]+")
_SPACES = re.compile(r"\s+")


def normalize(text):
    """تطبيع للمقارنة: تطبيع tm الأساسي + طيّ الحروف العربية ومسح الترقيم."""
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = _tm.normalize(value)
    value = _DIACRITICS.sub("", value)
    value = "".join(_LETTER_FOLD.get(ch, ch) for ch in value)
    value = _PUNCT.sub(" ", value)
    return _SPACES.sub(" ", value).strip()


def severity_for(kind):
    """الشدة بتتبع النوع: الملزم و«ما تترجمش» خطأ، والتفضيلي تحذير."""
    return "error" if str(kind) in ("mandatory", "dnt") else "warning"


def make_entry(source, target, scope="project", kind="mandatory",
               approved_by="", origin="human", name=False):
    """مدخل قاموس. بيرفض أي حاجة مش معتمدة من إنسان."""
    if origin != "human" or not str(approved_by or "").strip():
        raise ValueError("glossary entry requires human approval")
    if scope not in SCOPES:
        raise ValueError("invalid glossary scope")
    if kind not in KINDS:
        raise ValueError("invalid glossary kind")
    if kind == "dnt":
        target = source
    return {"source": str(source), "target": str(target), "scope": scope,
            "kind": kind, "approved_by": str(approved_by), "origin": "human",
            "name": bool(name)}


def matching_entries(text, entries, limit=MAX_MATCHES):
    """مطابقة جزئية، أضيق نطاق بيكسب، وبحد أقصى limit مدخل."""
    wanted = normalize(text)
    by_source = {}
    for entry in entries or []:
        if entry.get("origin") != "human" or not entry.get("approved_by"):
            continue
        key = normalize(entry.get("source"))
        if not key or key not in wanted:
            continue
        current = by_source.get(key)
        if current is None or SCOPES[entry["scope"]] < SCOPES[current["scope"]]:
            by_source[key] = entry
    ordered = sorted(by_source.values(),
                     key=lambda e: (SCOPES[e["scope"]], -len(e["source"])))
    return ordered[:max(1, int(limit))]


def placeholder_names(text, entries):
    """الأسماء بس بتتحول لعلامة قبل الترجمة، وترجع بعدها."""
    mapping, value = {}, str(text or "")
    for position, entry in enumerate(matching_entries(text, entries), 1):
        if not entry.get("name"):
            continue
        token = "\u27e6%d\u27e7" % position
        if entry["source"] in value:
            value = value.replace(entry["source"], token)
            mapping[token] = entry["target"]
    return value, mapping


def restore_names(text, mapping):
    value = str(text or "")
    for token, name in (mapping or {}).items():
        value = value.replace(token, name)
    return value


def apply_glossary(source, target, entries):
    """معالجة لاحقة حتمية. بترجع (نص, مشاكل).

    الإصلاح التلقائي مسموح في حالتين بس: المدخل هو السطر كله، أو المدخل اسم.
    غير كده السطر بيتعلّم، لأن سطر نصه عربي ونصه إنجليزي أوحش من سطر معلَّم.
    """
    matched = matching_entries(source, entries)
    if not matched:
        return target, []
    value, issues = str(target or ""), []
    whole = normalize(source) == normalize(target)
    for entry in matched:
        wanted = entry["target"]
        if normalize(wanted) in normalize(value):
            continue
        source_survives = entry["source"] in value
        if source_survives and entry["kind"] != "dnt" and (whole or entry.get("name")):
            value = value.replace(entry["source"], wanted)
            continue
        severity = severity_for(entry["kind"])
        issues.append({"code": "glossary_" + entry["kind"],
                       "severity": severity,
                       "detail": "%s -> %s" % (entry["source"], wanted),
                       "quarantine": severity == "error"})
    return value, issues


SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memory (
    source TEXT PRIMARY KEY,
    target TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT '',
    edited INTEGER NOT NULL DEFAULT 0,
    updated TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entries (
    source TEXT NOT NULL,
    formality TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'project',
    kind TEXT NOT NULL DEFAULT 'mandatory',
    name INTEGER NOT NULL DEFAULT 0,
    edited INTEGER NOT NULL DEFAULT 0,
    approved_by TEXT NOT NULL,
    origin TEXT NOT NULL DEFAULT 'human',
    engine TEXT NOT NULL DEFAULT '',
    updated TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source, formality, content)
);
CREATE TABLE IF NOT EXISTS engine_cache (
    source TEXT NOT NULL,
    formality TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT '',
    updated TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source, formality, content, engine)
);
"""


def memory_path(project_path):
    """ملف الذاكرة الجانبي لمشروع معيّن."""
    return os.path.abspath(os.fspath(project_path)) + ".tm.sqlite"


class ProjectMemoryError(RuntimeError):
    """An unavailable or mismatched project memory, not a cache miss."""


@dataclass(frozen=True)
class ProjectMemoryRef:
    """Project identity that can cross threads, unlike a SQLite connection."""

    project_path: str
    project_id: str

    def __post_init__(self):
        object.__setattr__(self, "project_path", os.path.abspath(self.project_path))
        if not self.project_id:
            raise ProjectMemoryError("Cannot open project memory without a project ID")

    def open(self):
        # Do not create a new project or adopt the identity of a replacement
        # file at this path. Workers open this reference on their own thread.
        uri = Path(self.project_path).as_uri() + "?mode=ro"
        try:
            db = sqlite3.connect(uri, uri=True)
            try:
                row = db.execute(
                    "SELECT value FROM meta WHERE key = 'project_id'").fetchone()
            finally:
                db.close()
        except sqlite3.Error as exc:
            raise ProjectMemoryError(
                "Cannot verify the project for its translation memory (%s): %s"
                % (self.project_path, exc)) from exc
        if not row or row[0] != self.project_id:
            raise ProjectMemoryError(
                "The project changed on disk; reopen it before using its memory (%s)"
                % self.project_path)
        return ProjectMemory.beside(self.project_path, self.project_id)


class ProjectMemory(object):
    def __init__(self, path, project_id=""):
        self.path = os.path.abspath(os.fspath(path))
        self.project_id = str(project_id or "")
        existed = os.path.lexists(self.path)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self.conn = sqlite3.connect(self.path, timeout=30)
            try:
                with self.conn:
                    self.conn.execute("BEGIN IMMEDIATE")
                    tables = {row[0] for row in self.conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'")}
                    if tables or existed:
                        if not {"meta", "memory"}.issubset(tables):
                            raise ProjectMemoryError("missing project memory tables")
                        stored = self._meta("project_id")
                        if self.project_id and stored != self.project_id:
                            reason = ("this memory belongs to another project" if stored else
                                      "existing project memory has no verified project ID")
                            raise ProjectMemoryError(reason)
                        check = self.conn.execute("PRAGMA quick_check(1)").fetchone()
                        if not check or check[0] != "ok":
                            raise ProjectMemoryError("project memory integrity check failed: %s"
                                                     % (check,))
                    else:
                        self._run_schema(SCHEMA_V1)
                        stored = ""
                    self._migrate(tables)
                    columns = {row[1] for row in self.conn.execute("PRAGMA table_info(entries)")}
                    if "display_source" not in columns:
                        self.conn.execute("ALTER TABLE entries ADD COLUMN "
                                          "display_source TEXT NOT NULL DEFAULT ''")
                    if self.project_id and not stored:
                        self._set_meta("project_id", self.project_id)
            except BaseException:
                self.conn.close()
                raise
        except (OSError, sqlite3.Error, ProjectMemoryError) as exc:
            raise ProjectMemoryError(
                "Could not open project translation memory (%s): %s"
                % (self.path, exc)) from exc

    @classmethod
    def beside(cls, project_path, project_id=""):
        """Open the memory beside the project file."""
        return cls(memory_path(project_path), project_id)

    def _run_schema(self, schema):
        # executescript commits any pending transaction, including the lock.
        for statement in schema.split(";"):
            if statement.strip():
                self.conn.execute(statement)

    def _migrate(self, tables):
        """Upgrade without reporting success if legacy rows cannot be read."""
        version = self._meta("schema_version")
        if version == str(SCHEMA_VERSION):
            if not {"entries", "engine_cache"}.issubset(tables):
                raise ProjectMemoryError("missing v2 project memory tables")
            # Verify columns the app will read/write, even for an empty store.
            self.conn.execute("SELECT source, formality, content, target, scope, kind, "
                              "name, edited, approved_by, origin, engine, updated "
                              "FROM entries LIMIT 0")
            self.conn.execute("SELECT source, formality, content, target, engine, updated "
                              "FROM engine_cache LIMIT 0")
            return
        if version not in ("", "1"):
            raise ProjectMemoryError("unsupported project memory version: %s" % version)
        rows = self.conn.execute("SELECT source, target, engine, edited FROM memory").fetchall()
        self._run_schema(SCHEMA_V2)
        for source, target, engine, edited in rows:
            if edited:
                self.conn.execute(
                    "INSERT OR IGNORE INTO entries (source, target, scope, kind, "
                    "edited, approved_by, origin, engine) VALUES (?, ?, 'project', "
                    "'mandatory', 1, 'user-edit', 'human', ?)",
                    (normalize(source), str(target), str(engine or "")))
            else:
                self.conn.execute(
                    "INSERT OR IGNORE INTO engine_cache (source, target, engine) "
                    "VALUES (?, ?, ?)",
                    (normalize(source), str(target), str(engine or "")))
        self._set_meta("schema_version", str(SCHEMA_VERSION))

    def _meta(self, key):
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else ""

    def _set_meta(self, key, value):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                          (key, str(value)))

    # -- قراءة وكتابة --------------------------------------------------
    def get(self, source, formality="", content=""):
        row = self.conn.execute(
            "SELECT target FROM entries WHERE source = ? AND formality = ? AND content = ? "
            "AND origin = 'human' AND approved_by <> ''",
            (normalize(source), str(formality or ""), str(content or ""))).fetchone()
        return row[0] if row else None

    def is_edited(self, source, formality="", content=""):
        row = self.conn.execute(
            "SELECT edited FROM entries WHERE source = ? AND formality = ? AND content = ?",
            (normalize(source), str(formality or ""), str(content or ""))).fetchone()
        return bool(row and row[0])

    def put(self, source, target, engine="", edited=False, scope="project",
            kind="mandatory", approved_by="", origin="human", formality="",
            content="", name=False):
        """بيحفظ ترجمة معتمدة. لازم موافقة بشرية، وتعديل المستخدم ما بيتلغيش."""
        key = normalize(source)
        if not key or not str(target or "").strip():
            return False
        if origin != "human" or not str(approved_by or "").strip():
            return False
        if scope not in SCOPES or kind not in KINDS:
            return False
        if self.is_edited(source, formality, content) and not edited:
            return False
        if kind == "dnt":
            target = source
        self.conn.execute(
            "INSERT INTO entries (source, formality, content, target, scope, kind, "
            "name, edited, approved_by, origin, engine, display_source) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(source, formality, content) DO UPDATE SET target=excluded.target, "
            "scope=excluded.scope, kind=excluded.kind, name=excluded.name, "
            "approved_by=excluded.approved_by, engine=excluded.engine, "
            "display_source=excluded.display_source, "
            "edited=MAX(entries.edited, excluded.edited), updated=CURRENT_TIMESTAMP",
            (key, str(formality or ""), str(content or ""), str(target).strip(),
             scope, kind, 1 if name else 0, 1 if edited else 0, str(approved_by),
             "human", str(engine or "").lower(), str(source).strip()))
        self.conn.commit()
        return True

    def cache_engine(self, source, target, engine="", formality="", content=""):
        """نتيجة محرك. دي مبتدخلش المعتمد أبدًا."""
        key = normalize(source)
        if not key or not str(target or "").strip():
            return False
        self.conn.execute(
            "INSERT INTO engine_cache (source, formality, content, target, engine) "
            "VALUES (?,?,?,?,?) ON CONFLICT(source, formality, content, engine) "
            "DO UPDATE SET target=excluded.target, updated=CURRENT_TIMESTAMP",
            (key, str(formality or ""), str(content or ""), str(target).strip(),
             str(engine or "").lower()))
        self.conn.commit()
        return True

    def lookup_cache(self, source, engine="", formality="", content=""):
        """نتيجة محرك مخزّنة. من غير engine بيرجّع أحدث محرك ترجم السطر."""
        key = normalize(source)
        if engine:
            row = self.conn.execute(
                "SELECT target FROM engine_cache WHERE source = ? AND formality = ? "
                "AND content = ? AND engine = ?",
                (key, str(formality or ""), str(content or ""),
                 str(engine or "").lower())).fetchone()
        else:
            row = self.conn.execute(
                "SELECT target FROM engine_cache WHERE source = ? AND formality = ? "
                "AND content = ? ORDER BY updated DESC LIMIT 1",
                (key, str(formality or ""), str(content or ""))).fetchone()
        return row[0] if row else None

    def entries(self):
        """كل المداخل المعتمدة، بشكل make_entry، للقاموس."""
        found = []
        for source, target, scope, kind, name, approved in self.conn.execute(
                "SELECT source, target, scope, kind, name, approved_by FROM entries "
                "WHERE origin = 'human' AND approved_by <> ''"):
            found.append({"source": source, "target": target, "scope": scope,
                          "kind": kind, "name": bool(name),
                          "approved_by": approved, "origin": "human"})
        return found

    def glossary_pairs(self, content):
        # Keep original spelling for pre-translation term protection. The
        # normalized key remains the uniqueness/lookup key.
        return dict(self.conn.execute(
            "SELECT COALESCE(NULLIF(display_source, ''), source), target FROM entries "
            "WHERE formality = '' AND content = ? AND origin = 'human' "
            "AND approved_by <> '' ORDER BY source", (content,)))

    def matching_entries(self, text, limit=MAX_MATCHES):
        return matching_entries(text, self.entries(), limit=limit)

    def apply_glossary(self, source, target):
        return apply_glossary(source, target, self.entries())

    # -- إعادة الاستخدام -----------------------------------------------
    def reuse(self, rows, formality="", content="", engine=""):
        """(hits, pending): المعتمد الأول، وبعده كاش المحرك، وفهارس الباقي.

        الكاش مش معتمد: بيوفّر إعادة ترجمة نفس السطر بنفس المحرك، وبيتقدر
        يتشال في أي وقت من غير ما يمس المعتمد.
        """
        hits, pending = {}, []
        for index, row in enumerate(rows):
            found = self.get(row[2], formality, content)
            if not found:
                found = self.lookup_cache(row[2], engine=engine,
                                          formality=formality, content=content)
            if found:
                hits[index] = found
            else:
                pending.append(index)
        return hits, pending

    def remember(self, rows, results, engine="", edited_indices=(), formality="",
                 content="", approved_by="", cache=True):
        """بيحفظ نتيجة الترجمة. edited_indices: سطور عدّلها المستخدم.

        من غير approved_by (الافتراضي) النتيجة بتتحفظ في كاش المحرك بس،
        ومبتدخلش المعتمد.
        """
        edited = set(int(index) for index in edited_indices)
        saved = 0
        for index, row in enumerate(rows):
            if index >= len(results):
                continue
            text = results[index]
            if isinstance(text, (list, tuple)):
                text = text[2]
            if index in edited:
                saved += 1 if self.put(row[2], text, engine=engine, edited=True,
                                       approved_by=approved_by or "user-edit",
                                       formality=formality, content=content) else 0
            elif approved_by:
                saved += 1 if self.put(row[2], text, engine=engine,
                                       approved_by=approved_by,
                                       formality=formality, content=content) else 0
            elif cache:
                saved += 1 if self.cache_engine(row[2], text, engine=engine,
                                                formality=formality,
                                                content=content) else 0
        return saved

    def stats(self):
        total = self.conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        edited = self.conn.execute("SELECT COUNT(*) FROM entries WHERE edited = 1").fetchone()[0]
        cached = self.conn.execute("SELECT COUNT(*) FROM engine_cache").fetchone()[0]
        return {"entries": int(total), "edited": int(edited), "cached": int(cached)}

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def summary(rows, hits, glossary_lines=0):
    """أرقام التصدير: كام سطر جه من الذاكرة، وكام استخدم مصطلحًا، وكام اترجم دلوقتي."""
    total = len(rows)
    from_memory = len(hits or {})
    return {"total": total, "from_memory": from_memory,
            "glossary": int(glossary_lines or 0),
            "translated": max(0, total - from_memory)}


def describe(counts):
    """جملة واحدة تتعرض للمستخدم في التصدير."""
    counts = counts or {}
    total = int(counts.get("total", 0))
    if not total:
        return ""
    return ("%d of %d lines came from memory, %d used a glossary term, "
            "%d were translated now"
            % (int(counts.get("from_memory", 0)), total,
               int(counts.get("glossary", 0)), int(counts.get("translated", 0))))

