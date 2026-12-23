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
import os
import shutil
import tempfile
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


def temp_name(path):
    """The temp name this module would use for a destination, for tests and cleanup."""
    folder = os.path.dirname(os.path.abspath(path)) or "."
    return os.path.join(folder, "." + os.path.basename(path) + ".XXXXXX.part")


@contextmanager
def atomic_write(path, encoding="utf-8", newline=None, errors=None):
    """Open a text handle whose contents reach path only if the block completes.

    The handle is a normal text file object: write to it as you would to the
    destination. Do not close it yourself; leaving the block closes it after the
    flush and fsync.
    """
    folder = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(folder, exist_ok=True)
    descriptor, temp = tempfile.mkstemp(
        prefix="." + os.path.basename(path) + ".", suffix=".part", dir=folder)
    try:
        with os.fdopen(descriptor, "w", encoding=encoding, newline=newline,
                       errors=errors) as handle:
            descriptor = None  # the file object owns it now
            yield handle
            handle.flush()
            os.fsync(handle.fileno())
        if os.path.exists(path):
            _keep_mode(path, temp)
        os.replace(temp, path)
        _sync_folder(folder)
    except BaseException:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        _remove_quietly(temp)
        raise
