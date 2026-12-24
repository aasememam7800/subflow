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

The caller's block is the write. Anything raised inside it, and any failure of
the rename itself, leaves the destination untouched and removes the temp file.
"""
import errno
import contextlib
import os
import shutil
import tempfile
import time
from contextlib import contextmanager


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
    folder = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(folder, exist_ok=True)
    descriptor, temp = tempfile.mkstemp(
        prefix="." + os.path.basename(path) + ".", suffix=".part", dir=folder)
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
