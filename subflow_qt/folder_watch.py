# -*- coding: utf-8 -*-
"""Non-recursive watch snapshots, copy settling and the local activity journal."""
import os
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass


POLL_INTERVALS = (2, 5, 10, 30, 60)
DEFAULT_POLL_SECONDS = 5
SETTLE_SECONDS = 10


@dataclass(frozen=True)
class Fingerprint:
    device: int
    inode: int
    size: int
    mtime: int

    @classmethod
    def from_stat(cls, info):
        return cls(info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)

    def replaced(self, other):
        # Some shares report a zero inode. Size/mtime still guard a copy there,
        # but a same-name overwrite after conversion is not a new arrival.
        return bool(self.inode and other.inode and
                    (self.device, self.inode) != (other.device, other.inode))

    def matches(self, other):
        # Windows DirEntry.stat may omit device and file identity even when
        # os.stat/fstat supply them. Do not mistake that for a changed copy.
        return (self.size, self.mtime) == (other.size, other.mtime) and not self.replaced(other)


class UnsafeFolder(OSError):
    pass


def scan_directory(folder, extensions, excluded):
    """Call off the GUI thread: even scandir/stat can stall on a share."""
    folder_key = os.path.normcase(os.path.realpath(folder))
    for root in excluded:
        root_key = os.path.normcase(os.path.realpath(root))
        try:
            inside = os.path.commonpath((folder_key, root_key)) == root_key
        except ValueError:  # Different drives on Windows.
            inside = False
        if inside:
            raise UnsafeFolder(folder)
    files = {}
    with os.scandir(folder) as entries:
        # اسم مرتّب، مش ترتيب الدليل: os.scandir بيرجّع بترتيب فهرسة الـNTFS
        # (غالبًا ترتيب الإنشاء، وبيتغيّر لما ملف يتشال ويتعمل تاني)، فطابور
        # المتابعة كان بياخد الملفات بترتيب مش ثابت من جهاز لجهاز ومن تشغيل
        # لتشغيل. الترتيب ده هو اللي الاختبارات بتعتمد عليه.
        for entry in sorted(entries, key=lambda item: item.name.lower()):
            if not entry.name.lower().endswith(extensions):
                continue
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:  # A rename/removal during this scan.
                continue
            except OSError as error:
                files[entry.path] = str(error)
            else:
                if stat.S_ISREG(info.st_mode):
                    files[entry.path] = Fingerprint.from_stat(info)
    return files


def check_input(path, expected):
    """Check again in the conversion thread, immediately before reading media."""
    current = os.stat(path, follow_symlinks=False)
    if not stat.S_ISREG(current.st_mode) or not expected.matches(Fingerprint.from_stat(current)):
        return False
    # An editor/copy tool can hold an exclusive handle even if metadata settles.
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) |
                         getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        info = os.fstat(descriptor)
        return stat.S_ISREG(info.st_mode) and Fingerprint.from_stat(current).matches(Fingerprint.from_stat(info))
    finally:
        os.close(descriptor)


class _ArrivalWriter:
    def __init__(self, db):
        self._db = db

    def add(self, path):
        now = time.time()
        return self._db.execute("INSERT INTO arrivals VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (None, path, now, now, "settling", "watch_waiting_copy", "", "")).lastrowid

    def update(self, item_id, state, reason="", detail="", output=""):
        self._db.execute("UPDATE arrivals SET state=?, reason=?, detail=?, output=?, updated=? WHERE id=?",
                         (state, reason, detail, output, time.time(), item_id))


class History:
    """Durable arrival rows without a SQLite handle between operations."""
    def __init__(self, path):
        self.path = path

    @contextmanager
    def _connection(self):
        # A SQLite connection's own context manager commits or rolls back;
        # it doesn't close the handle. Release it on success and on error.
        with closing(sqlite3.connect(self.path, timeout=0.2)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def initialize(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with self._connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS arrivals (
                id INTEGER PRIMARY KEY, path TEXT NOT NULL, seen REAL NOT NULL, updated REAL NOT NULL,
                state TEXT NOT NULL, reason TEXT NOT NULL, detail TEXT NOT NULL,
                output TEXT NOT NULL)""")
            db.execute("""CREATE INDEX IF NOT EXISTS arrival_outcomes ON arrivals(updated)
                WHERE state NOT IN ('settling', 'ready', 'running')""")
            # SubFlow claims a single session. Any unfinished rows left by a
            # previous process are uncertain, not successes to infer or retry.
            db.execute("""UPDATE arrivals SET state='interrupted', reason='watch_restart', detail='', updated=?
                WHERE state IN ('settling', 'ready', 'running')""", (time.time(),))

    @contextmanager
    def transaction(self):
        with self._connection() as db:
            yield _ArrivalWriter(db)

    def update(self, item_id, state, reason="", detail="", output=""):
        with self.transaction() as writer:
            writer.update(item_id, state, reason, detail, output)

    def summaries(self):
        with self._connection() as db:
            last_outcome = db.execute("""SELECT * FROM arrivals WHERE state NOT IN ('settling', 'ready', 'running')
                ORDER BY updated DESC, id DESC LIMIT 1""").fetchone()
            last_issue = db.execute("""SELECT * FROM arrivals WHERE state NOT IN ('settling', 'ready', 'running', 'done')
                ORDER BY updated DESC, id DESC LIMIT 1""").fetchone()
        return last_outcome, last_issue

    def recent(self, limit, before=None):
        with self._connection() as db:
            if before is None:
                return db.execute("SELECT * FROM arrivals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return db.execute("SELECT * FROM arrivals WHERE id < ? ORDER BY id DESC LIMIT ?",
                              (before, limit)).fetchall()


@dataclass
class Candidate:
    item_id: int
    sample: Fingerprint | str
    stable_since: float
    sampled_at: float
    samples: int = 1
    state: str = "settling"
    reason: str = "watch_waiting_copy"
    detail: str = ""


class Inbox:
    """Track arrivals by snapshot rather than OS change events or mtime age."""
    def __init__(self, history):
        self.history = history
        self.previous = None
        self.pending = {}

    def _mark(self, writer, item, state, reason="", detail=""):
        if (item.state, item.reason, item.detail) == (state, reason, detail):
            return False
        writer.update(item.item_id, state, reason, detail)
        item.state, item.reason, item.detail = state, reason, detail
        return True

    def observe(self, files, now, interval):
        if self.previous is None:
            self.previous = files  # The first successful scan is the baseline.
            return True
        additions = files.keys() - self.previous.keys()
        # A same-name atomic replacement is a separate arrival where the
        # filesystem reports a usable inode. Editing an existing file isn't.
        for path in files.keys() & self.previous.keys():
            if self._replaced(path, files[path]):
                additions.add(path)
        if not additions and not self.pending:
            self.previous = files
            return False  # No SQLite connection or writes on idle snapshots.
        changed = False
        with self.history.transaction() as writer:
            for path in list(self.pending):
                if path not in files or self._replaced(path, files[path]):
                    writer.update(self.pending.pop(path).item_id, "skipped", "watch_removed")
                    changed = True
            for path in sorted(additions, key=os.path.normcase):
                self.pending[path] = Candidate(writer.add(path), files[path], now, now)
                changed = True
            for path, item in self.pending.items():
                sample = files[path]
                # Sleep/offline time isn't evidence that the copy was stable.
                if item.sample != sample or now - item.sampled_at > interval * 2 + 2:
                    item.sample, item.stable_since, item.samples = sample, now, 1
                elif now > item.sampled_at:
                    item.samples += 1
                item.sampled_at = now
                if isinstance(sample, str):
                    changed |= self._mark(writer, item, "settling", "watch_unreadable", sample)
                elif sample.size == 0:
                    changed |= self._mark(writer, item, "settling", "watch_empty_file")
                elif item.samples >= 3 and now - item.stable_since >= SETTLE_SECONDS:
                    changed |= self._mark(writer, item, "ready", "watch_ready_reason")
                elif item.reason != "watch_read_retry":
                    changed |= self._mark(writer, item, "settling", "watch_waiting_copy")
        self.previous = files
        return changed

    def _replaced(self, path, sample):
        before = self.previous.get(path)
        return isinstance(before, Fingerprint) and isinstance(sample, Fingerprint) and before.replaced(sample)

    def next_ready(self):
        return next(((path, item) for path, item in self.pending.items() if item.state == "ready"), None)

    def claim(self, path):
        item = self.pending[path]
        with self.history.transaction() as writer:
            self._mark(writer, item, "running")
        return self.pending.pop(path)

    def defer(self, path, item, detail):
        # The worker found a race or an exclusive handle. Require a new full
        # stability window instead of handing it straight back to the worker.
        if path not in (self.previous or {}) or path in self.pending:
            self.history.update(item.item_id, "skipped", "watch_removed", detail)
            return
        item.sample, item.stable_since, item.sampled_at, item.samples = "", 0, 0, 0
        with self.history.transaction() as writer:
            self._mark(writer, item, "settling", "watch_read_retry", detail)
        self.pending[path] = item

    def stop(self, reason):
        if self.pending:
            with self.history.transaction() as writer:
                for item in self.pending.values():
                    writer.update(item.item_id, "interrupted", reason)
        self.pending.clear()
        self.previous = None
