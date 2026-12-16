# -*- coding: utf-8 -*-
"""ذاكرة ترجمة لكل مشروع: ملف جانبي جنب ملف المشروع، مفيش تعديل في جداولهم.

القاعدة اللي بتحمي شغل المستخدم: السطر اللي عدّله بإيده بيتخزن في الذاكرة
معلَّمًا «معدَّل»، وذاكرة المشروع ما بتحلّش محل التعديل ده بعدين. أي تشغيل
تالي بيرجّع نفس الترجمة للسطر المتكرر، فالسطر الواحد ما بياخدش ترجمتين في
نفس الفيلم.

الملف الجانبي اسمه <project>.tm.sqlite: بيتشال أو بيتشحن مع المشروع، وبيحمل
project_id جواه، فلو اتنقل جنب مشروع تاني بيرفض يفتح بدل ما يخلط الترجمات.
"""
import os
import sqlite3

import tm as _tm

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memory (
    source TEXT PRIMARY KEY,
    target TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT '',
    edited INTEGER NOT NULL DEFAULT 0,
    updated TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def memory_path(project_path):
    """ملف الذاكرة الجانبي لمشروع معيّن."""
    return os.path.abspath(os.fspath(project_path)) + ".tm.sqlite"


class ProjectMemoryError(RuntimeError):
    """الملف الجانبي مش بتاع المشروع ده."""


class ProjectMemory(object):
    def __init__(self, path, project_id=""):
        self.path = os.path.abspath(os.fspath(path))
        folder = os.path.dirname(self.path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self.project_id = str(project_id or "")
        stored = self._meta("project_id")
        if stored and self.project_id and stored != self.project_id:
            self.conn.close()
            raise ProjectMemoryError("this memory belongs to another project")
        if self.project_id and not stored:
            self._set_meta("project_id", self.project_id)

    @classmethod
    def beside(cls, project_path, project_id=""):
        """الذاكرة اللي جنب المشروع."""
        return cls(memory_path(project_path), project_id)

    # -- داخلي ---------------------------------------------------------
    def _meta(self, key):
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else ""

    def _set_meta(self, key, value):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                          (key, str(value)))
        self.conn.commit()

    # -- قراءة وكتابة --------------------------------------------------
    def get(self, source):
        row = self.conn.execute("SELECT target FROM memory WHERE source = ?",
                                (_tm.normalize(source),)).fetchone()
        return row[0] if row else None

    def is_edited(self, source):
        row = self.conn.execute("SELECT edited FROM memory WHERE source = ?",
                                (_tm.normalize(source),)).fetchone()
        return bool(row and row[0])

    def put(self, source, target, engine="", edited=False):
        """بيحفظ ترجمة معتمدة. تعديل المستخدم ما بيتلغيش بترجمة محرك بعدها."""
        key = _tm.normalize(source)
        if not key or not str(target or "").strip():
            return False
        if self.is_edited(source) and not edited:
            return False
        self.conn.execute(
            "INSERT INTO memory (source, target, engine, edited) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(source) DO UPDATE SET target=excluded.target, "
            "engine=excluded.engine, edited=MAX(memory.edited, excluded.edited), "
            "updated=CURRENT_TIMESTAMP",
            (key, str(target).strip(), str(engine or "").lower(), 1 if edited else 0))
        self.conn.commit()
        return True

    # -- إعادة الاستخدام -----------------------------------------------
    def reuse(self, rows):
        """(hits, pending): السطور اللي عندها ترجمة معتمدة، وفهارس الباقي."""
        hits, pending = {}, []
        for index, row in enumerate(rows):
            found = self.get(row[2])
            if found:
                hits[index] = found
            else:
                pending.append(index)
        return hits, pending

    def remember(self, rows, results, engine="", edited_indices=()):
        """بيحفظ نتيجة الترجمة. edited_indices: سطور عدّلها المستخدم."""
        edited = set(int(index) for index in edited_indices)
        saved = 0
        for index, row in enumerate(rows):
            if index < len(results):
                text = results[index]
                if isinstance(text, (list, tuple)):
                    text = text[2]
                if self.put(row[2], text, engine=engine, edited=index in edited):
                    saved += 1
        return saved

    def stats(self):
        total = self.conn.execute("SELECT COUNT(*) FROM memory").fetchone()[0]
        edited = self.conn.execute("SELECT COUNT(*) FROM memory WHERE edited = 1").fetchone()[0]
        return {"entries": int(total), "edited": int(edited)}

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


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
