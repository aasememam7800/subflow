"""A destination holds the old file or the new one, and never half of either.

Opening a destination with "w" throws its old bytes away before a single new
byte lands. If the write is interrupted in that window - the process is closed,
killed, or crashes - what is left under the name the person is waiting for is
an empty or partial file that looks like output. For a path a person picked in
a Save dialog that file may be the only copy of something they cannot make
again.

So every write of that kind goes through here. The bytes are written to a temp
file in the destination's own folder, flushed and fsynced, and renamed over the
destination only once the write has finished. An interruption then leaves the
destination exactly as it was, plus a temp file nothing reads. The rename is
atomic on one directory on both POSIX and Windows, which is why the temp file is
created beside the destination rather than in the system temp folder.

That leftover is the one thing the rule leaves behind. Before a writer creates
its own temp, it removes the ones that carry this same destination's prefix and
are old enough to be abandoned - and it never lets that decide whether the save
succeeded. See `part_prefix` and `_sweep_stale_parts`.

What that cleanup does not do, said here so nobody reads more into it:

- it does not sweep temps written before this pattern existed, in either of two
  shapes: the old name-beside-the-file name (`.subs.docx.<random>.part`), and a
  digest temp written before the path was case-folded - on Windows a mixed-case
  path hashes differently now, so that temp is not recognised either. Both are
  left where they are; only the prefix this module computes today is swept;
- a save that fails can still have swept the old temps of that destination,
  because the sweep runs before the write rather than after it;
- a temp older than the hour can still belong to a write that is merely slow,
  and sweeping it makes that writer fail visibly while the destination keeps the
  other writer's content - which is the failure this rule prefers to a wrong
  delete;
- the updater's own temp naming and cleanup are a separate mechanism, not
  covered by any of this.

The caller's block is the write. Anything raised inside it, and any failure of
the rename itself, leaves the destination untouched and removes the temp file.
"""
import errno
import contextlib
import hashlib
import logging
import os
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager

LOGGER = logging.getLogger("subflow.atomic_write")


def _sync_folder(folder):
    """Make the rename durable where the platform allows it.

    Windows cannot open a directory for fsync, so this is best-effort there and
    never raises: the rename is already atomic, and a lost directory entry after
    a power cut is a different failure from a file left half written.
    """
    try:
        descriptor = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        try:
            os.close(descriptor)
        except OSError:
            pass


# On Windows the destination can be open in another thread for a moment, and
# replacing it is then a sharing violation rather than a failure. The retry is
# here, in the one rule, so every writer gets it instead of each caller
# remembering to wrap os.replace.
# Five attempts, ~110 ms of sleeping in total: the observed Windows failure was
# a momentary sharing violation while another thread held the destination, and
# editor_document.save_sidecar runs on the UI thread, so the budget is sized to
# stay inside a frame rather than freeze the window.
REPLACE_ATTEMPTS = 5
REPLACE_PAUSE = 0.01


class AtomicWriteError(OSError):
    """The write did not land, and this names the destination that survived.

    A subclass of OSError so every caller that already turns OSError into its
    own displayable error keeps doing exactly that - memory_io's MemoryIOError
    and project's ProjectError both wrap it without knowing it exists.
    """

    def __init__(self, destination, attempts, reason):
        self.destination = destination
        self.attempts = attempts
        super(AtomicWriteError, self).__init__(
            "could not replace %s after %d attempt(s): %s"
            % (destination, attempts, reason))


# Our own writers race each other: autosave over a manual save, two exports of
# one file, eight threads saving one project. The retry below cannot help with
# that - it is our own process holding the destination for a moment, and a
# bounded retry is a race with a budget, not a queue. It lost that race on
# Windows: run 51561125203 gave up after five attempts on a project save.
#
# So writers to one destination queue on a lock, and the retry stays for what a
# lock cannot reach: a scanner, a sync client, or another process holding the
# destination. Both halves are needed; either one alone leaves a failure mode.
#
# The lock is per destination, not one lock for the module: two saves to
# different files have no reason to wait for each other, and a global lock would
# turn every export into a queue behind the slowest one. Locks are kept for the
# life of the process - they are a few dozen bytes each and the number of
# destinations a person saves to in one run is small, but it does mean the map
# only grows. Dropping a lock while another thread holds it would hand the next
# writer a different lock for the same file, which is the race itself.
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def destination_lock(path):
    """The lock every writer of this destination takes. RLock: a caller that
    writes the same path from inside its own write must not deadlock."""
    key = os.path.normcase(os.path.abspath(path))
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = _LOCKS[key] = threading.RLock()
        return lock


def _replace(temp, destination):
    last = None
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(temp, destination)
            return
        except PermissionError as error:
            last = error
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EBUSY):
                raise
            last = error
        time.sleep(REPLACE_PAUSE * (attempt + 1))
    raise AtomicWriteError(destination, REPLACE_ATTEMPTS, last)


def _keep_mode(destination, temp):
    """mkstemp makes 0600; the destination's own permissions are the ones to keep."""
    try:
        shutil.copymode(destination, temp)
    except OSError:
        pass


def _remove_quietly(path):
    try:
        os.unlink(path)
    except OSError:
        pass


# A process killed between the fsync and the rename leaves its temp file beside
# the destination. Nothing reads it, so without this it would sit there for
# good. An hour is long past any write this app does: a save still running an
# hour later is not a save any more.
STALE_PART_AGE_SECONDS = 60 * 60


def part_prefix(path):
    """The temp-name prefix that belongs to this destination and no other.

    The prefix is a digest of the destination's full path, not of its file name,
    so a temp for `subs.docx.bak` can never look like a temp for `subs.docx`, and
    two destinations in one folder never share a prefix. The path is normalised
    with `os.path.normcase` first: on Windows the same file reached as
    `C:\\Docs\\Subs.docx` and `c:\\docs\\subs.docx` is one destination, and
    without it the sweep would not recognise its own leftovers. It is short on
    purpose: a long document name plus a random suffix is what runs into the
    Windows path limit, and a temp does not need to be readable to be swept.
    """
    full = os.path.normcase(os.path.abspath(path))
    digest = hashlib.sha1(full.encode("utf-8")).hexdigest()
    return ".subflow-part-%s." % digest[:16]


def _sweep_stale_parts(folder, prefix):
    """Remove this destination's own temps that are old enough to be abandoned.

    What the name and the age prove: the file is a temp this destination left,
    and it is older than any write here takes. What they cannot prove is that no
    process still owns it - a write that took more than an hour would have its
    temp swept by another save to the same destination. That is the honest
    limit, and it is why the sweep touches nothing else: not a neighbouring
    destination, not a temp of unknown age.
    """
    try:
        entries = os.listdir(folder)
    except OSError:
        return
    now = time.time()
    for entry in entries:
        if not (entry.startswith(prefix) and entry.endswith(".part")):
            continue
        candidate = os.path.join(folder, entry)
        try:
            if now - os.path.getmtime(candidate) < STALE_PART_AGE_SECONDS:
                continue
        except OSError:
            continue
        _remove_quietly(candidate)


def _sync_file(path):
    """Push the temp file's own bytes to the device before it is renamed."""
    # O_RDWR مش O_RDONLY: على ويندوز الفلاش بيترفض على مقبض من غير صلاحية كتابة،
    # وO_RDONLY هنا كان هيوقّع كل حفظ ذرّي، مش تصدير الـPDF لوحده.
    descriptor = os.open(path, os.O_RDWR)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@contextmanager
def atomic_path(path):
    """A temp path beside the destination that becomes it only if the block completes.

    For writers that take a path rather than a handle - zipfile and fpdf both
    do. This is the one implementation of the rule: atomic_write is written on
    top of it, so there is a single place where a file is flushed, fsynced and
    renamed.

    What it guarantees: a process that dies inside the block leaves the
    destination exactly as it was, and a completed block leaves the destination
    replaced by the temp file's bytes, flushed and fsynced.

    What it does not guarantee: that the rename itself survives a power cut on
    every platform. The directory is fsynced where the platform allows it, and
    that is best effort on Windows, which cannot open a directory to fsync it.
    """
    # القفل على الهدف نفسه: الحفظ التلقائي والحفظ اليدوي بيتزاحموا على نفس
    # الملف، واللي بيخسر كان بياخد الخطأ بعد خمس محاولات - يعني تعديل ضايع.
    # الهدف بيتقفل من أول الملف المؤقت لحد ما الاسم يتغيّر، لأن التسلسل هو
    # اللي بيمنع الاتنين من إنهم يشيلوا بعض.
    with destination_lock(path):
        folder = os.path.dirname(os.path.abspath(path)) or "."
        os.makedirs(folder, exist_ok=True)
        prefix = part_prefix(path)
        # قبل ما نعمل الملف المؤقت بتاعنا، بنشيل اللي سابته كتابة ماتت لنفس
        # الهدف. التنضيف ما بيقررش نجاح الحفظ: أي حاجة تفشل هنا بتتسجل وبتتساب
        # والحفظ بيكمل
        try:
            _sweep_stale_parts(folder, prefix)
        except Exception as error:
            LOGGER.warning("could not sweep stale parts beside %s: %s", path, error)
        descriptor, temp = tempfile.mkstemp(prefix=prefix, suffix=".part", dir=folder)
        os.close(descriptor)
        try:
            yield temp
            _sync_file(temp)
            if os.path.exists(path):
                _keep_mode(path, temp)
            _replace(temp, path)
            _sync_folder(folder)
        except BaseException:
            _remove_quietly(temp)
            raise


def unique_path(path):
    """اسم جديد لو الاسم موجود: رقم في الآخر بدل ما نمسح ملف قديم.

    القاعدة واحدة في كل النواتج اللي اسمها بيتحسب من اسم تاني: تقرير تمريرة
    القراءة جنب الترجمة، وتقرير المشكلة اللي المستخدم بيبعته. الاتنين كانوا
    باسم ثابت، فالتاني كان بيمسح الأول في صمت - والملف اللي بيفضل بيبان كأنه
    الوحيد اللي اتكتب أصلًا.

    الفحص والكتابة مش حاجة واحدة: ده بيختار اسم مش موجود دلوقتي، والكتابة عليه
    بتحصل بعده. اتنين بيكتبوا في نفس اللحظة على نفس المشاركة الشبكية ممكن
    يختاروا نفس الاسم؛ اللي بيمنع ده مش هنا.
    """
    if not os.path.exists(path):
        return path
    folder, name = os.path.split(path)
    stem, ext = os.path.splitext(name)
    counter = 2
    while True:
        candidate = os.path.join(folder, "%s_%d%s" % (stem, counter, ext))
        if not os.path.exists(candidate):
            return candidate
        counter += 1


@contextmanager
def atomic_write(path, encoding="utf-8", newline=None, errors=None):
    """Open a text handle whose contents reach path only if the block completes.

    The handle is a normal text file object: write to it as you would to the
    destination. Do not close it yourself; leaving the block closes it after the
    flush and fsync, and the file is renamed into place by atomic_path.
    """
    with atomic_path(path) as temp:
        with open(temp, "w", encoding=encoding, newline=newline,
                  errors=errors) as handle:
            yield handle
            # flush بس: الـfsync بيتعمل مرة واحدة في atomic_path، على الملف
            # المقفول - قاعدة واحدة في مكان واحد
            handle.flush()
