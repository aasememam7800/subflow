# -*- coding: utf-8 -*-
"""الملف اللي بيتقفل في نص الكتابة: القديم يفضل، أو الجديد يكتمل، ومش نص ملف.

The property: a destination a person picked holds either its old bytes or the
complete new ones - never zero bytes under the name they are waiting for, never
half a file. The proof is a process that dies inside the write, because a polite
close is exactly what the code under test already survives.

Measured before the fix: killed inside the write, a 17,898,015-byte TMX came
back 0 bytes, because the destination is truncated at open.
"""
import os
import subprocess
import sys
import time
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import atomic_write  # noqa: E402
import memory_io  # noqa: E402
import qc  # noqa: E402
import text_translate  # noqa: E402

PAIRS = [("SubFlow", "سب فلو"), ("cue", "سطر"), ("burn-in", "حرق")]

# The child writes real pairs into the destination and then dies inside the
# write. On POSIX that is SIGKILL; on Windows it is os._exit, which is the same
# mechanism the app's own force close uses (engine.exit_now). Either way nothing
# is flushed and nothing is cleaned up, which is the case being tested.
CHILD = '''# -*- coding: utf-8 -*-
import os
import signal
import sys
import threading
import time

sys.path.insert(0, __ROOT__)
import memory_io

TARGET = __TARGET__
MARKER = __MARKER__
FOLDER = os.path.dirname(TARGET) or "."
BEFORE = os.path.getsize(TARGET) if os.path.exists(TARGET) else None


def die():
    if hasattr(signal, "SIGKILL"):
        os.kill(os.getpid(), signal.SIGKILL)
    os._exit(0)


def watch():
    """Kill the process once the write has actually started.

    The write is visible either as a temp file beside the destination (after the
    fix) or as the destination changing size (before it). Waiting for one of the
    two is what makes the kill land inside the write on both trees, instead of
    racing a sleep.
    """
    while True:
        try:
            names = os.listdir(FOLDER)
        except OSError:
            names = []
        if any(name.endswith(".part") for name in names):
            die()
        if BEFORE is None:
            if os.path.exists(TARGET):
                die()
        else:
            try:
                if os.path.getsize(TARGET) != BEFORE:
                    die()
            except OSError:
                pass
        time.sleep(0.002)


threading.Thread(target=watch, daemon=True).start()
memory_io.write_pairs(TARGET, [("source %d" % index, "هدف %d" % index) for index in range(200000)])
with open(MARKER, "w", encoding="utf-8") as handle:
    handle.write("the write returned")
'''


# The same death, driven through any writer that takes (path, rows). The
# watchdog kills the moment the write becomes visible, so the kill lands inside
# the write on both trees.
WRITER_CHILD = '''# -*- coding: utf-8 -*-
import importlib
import os
import signal
import sys
import threading
import time

sys.path.insert(0, __ROOT__)
module = importlib.import_module(__MODULE__)

TARGET = __TARGET__
MARKER = __MARKER__
FOLDER = os.path.dirname(TARGET) or "."
BEFORE = os.path.getsize(TARGET) if os.path.exists(TARGET) else None


def die():
    if hasattr(signal, "SIGKILL"):
        os.kill(os.getpid(), signal.SIGKILL)
    os._exit(0)


def watch():
    while True:
        try:
            names = os.listdir(FOLDER)
        except OSError:
            names = []
        if any(name.endswith(".part") for name in names):
            die()
        if BEFORE is None:
            if os.path.exists(TARGET):
                die()
        else:
            try:
                if os.path.getsize(TARGET) != BEFORE:
                    die()
            except OSError:
                pass
        time.sleep(0.002)


threading.Thread(target=watch, daemon=True).start()
rows = [(float(index), float(index) + 1.0, "line %d" % index) for index in range(120000)]
getattr(module, __FUNC__)(TARGET, rows)
with open(MARKER, "w", encoding="utf-8") as handle:
    handle.write("the write returned")
'''


def seed(path, payload):
    with open(path, "wb") as handle:
        handle.write(payload)


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def leftovers(folder):
    return [name for name in os.listdir(folder) if name.endswith(".part")]


class InterruptedExportTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for name in os.listdir(self.folder):
            try:
                os.unlink(os.path.join(self.folder, name))
            except OSError:
                pass
        os.rmdir(self.folder)

    def path(self, name):
        return os.path.join(self.folder, name)

    def _die_inside_the_write(self, target):
        script = (CHILD.replace("__ROOT__", repr(ROOT))
                       .replace("__TARGET__", repr(target))
                       .replace("__MARKER__", repr(self.path("finished"))))
        child = self.path("child.py")
        with open(child, "w", encoding="utf-8") as handle:
            handle.write(script)
        subprocess.run([sys.executable, child], timeout=180, check=False)
        # If the marker exists the write returned and the kill landed outside
        # it, so the case proves nothing and must not pass quietly.
        self.assertFalse(os.path.exists(self.path("finished")),
                         "the write finished before the process died; "
                         "the kill did not land inside it")

    def test_tmx_killed_mid_write_keeps_the_old_bytes(self):
        target = self.path("memory.tmx")
        payload = b"<?xml version=\"1.0\"?>\n<tmx>old bytes</tmx>\n" * 500
        seed(target, payload)
        self._die_inside_the_write(target)
        self.assertEqual(read(target), payload)

    def test_csv_killed_mid_write_keeps_the_old_bytes(self):
        target = self.path("glossary.csv")
        payload = "source,target\nSubFlow,سب فلو\n".encode("utf-8-sig") * 500
        seed(target, payload)
        self._die_inside_the_write(target)
        self.assertEqual(read(target), payload)

    def test_killed_mid_write_leaves_no_file_where_none_existed(self):
        target = self.path("memory.tmx")
        self._die_inside_the_write(target)
        self.assertFalse(os.path.exists(target),
                         "a killed write left a file under the destination name")

    def test_a_completed_write_is_complete_and_leaves_no_temp(self):
        target = self.path("memory.tmx")
        self.assertEqual(memory_io.write_tm(target, PAIRS), 3)
        self.assertEqual(memory_io.read_tm(target), PAIRS)
        self.assertEqual(leftovers(self.folder), [])

        csv_target = self.path("glossary.csv")
        self.assertEqual(memory_io.write_glossary(csv_target, PAIRS), 3)
        self.assertEqual(memory_io.read_glossary(csv_target), PAIRS)
        self.assertEqual(leftovers(self.folder), [])

    def test_a_failed_replace_leaves_the_destination_and_removes_the_temp(self):
        target = self.path("memory.tmx")
        payload = b"the bytes that must survive\n" * 100
        seed(target, payload)
        original = os.replace

        def refuse(source, destination):
            raise OSError("the rename was refused")

        os.replace = refuse
        try:
            with self.assertRaises(memory_io.MemoryIOError):
                memory_io.write_tm(target, PAIRS)
        finally:
            os.replace = original
        self.assertEqual(read(target), payload)
        self.assertEqual(leftovers(self.folder), [])

    def _die_inside_a_writer(self, module_name, function_name, target):
        script = (WRITER_CHILD.replace("__ROOT__", repr(ROOT))
                              .replace("__MODULE__", repr(module_name))
                              .replace("__FUNC__", repr(function_name))
                              .replace("__TARGET__", repr(target))
                              .replace("__MARKER__", repr(self.path("finished-writer"))))
        child = self.path("child-writer.py")
        with open(child, "w", encoding="utf-8") as handle:
            handle.write(script)
        subprocess.run([sys.executable, child], timeout=180, check=False)
        self.assertFalse(os.path.exists(self.path("finished-writer")),
                         "%s finished before the process died; the kill did not "
                         "land inside the write" % function_name)

    def test_every_subtitle_and_output_writer_keeps_the_old_bytes(self):
        cases = (("subtitles", "write_srt", "out.srt"),
                 ("subtitles", "write_ass", "out.ass"),
                 ("exports", "write_vtt", "out.vtt"),
                 ("exports", "write_txt", "out.txt"),
                 ("exports", "write_ssa", "out.ssa"))
        payload = ("the bytes that must survive\r\n" * 200).encode("utf-8")
        for module_name, function_name, name in cases:
            with self.subTest(writer=function_name):
                target = self.path(name)
                seed(target, payload)
                self._die_inside_a_writer(module_name, function_name, target)
                self.assertEqual(read(target), payload,
                                 "%s lost the file it was writing over" % function_name)


    def test_a_destination_that_never_lets_go_fails_loudly_and_bounded(self):
        # Windows holds a destination open for a moment and os.replace raises a
        # sharing violation. The retry is bounded and the give-up names the
        # destination, so a stuck file is an error rather than a hang.
        target = self.path("memory.tmx")
        payload = b"the bytes that must survive\n" * 100
        seed(target, payload)
        original = os.replace
        attempts = []

        def refuse(source, destination):
            attempts.append(destination)
            raise PermissionError(13, "Access is denied")

        os.replace = refuse
        try:
            started = time.time()
            with self.assertRaises(memory_io.MemoryIOError) as caught:
                memory_io.write_tm(target, PAIRS)
            elapsed = time.time() - started
        finally:
            os.replace = original

        message = str(caught.exception)
        self.assertIn(target, message, "the error does not name the destination")
        self.assertIn("attempt", message)
        self.assertEqual(len(attempts), atomic_write.REPLACE_ATTEMPTS,
                         "the retry is not bounded by REPLACE_ATTEMPTS")
        self.assertLess(elapsed, 1.0,
                        "the give-up took %.2fs, which is a frozen window, not a retry" % elapsed)
        self.assertEqual(read(target), payload)
        self.assertEqual(leftovers(self.folder), [])


    def test_the_other_writers_go_through_the_same_rule(self):
        calls = []

        class Recorder(object):
            def __init__(self, real):
                self.real = real

            def __call__(self, path, **kwargs):
                calls.append(path)
                return self.real(path, **kwargs)

        for module, run in ((qc, lambda path: qc.write_report(path, [])),
                            (text_translate, lambda path: text_translate.write_lines(path, ["سطر"]))):
            real = module.atomic_write
            module.atomic_write = Recorder(real)
            try:
                run(self.path("out-" + module.__name__))
            finally:
                module.atomic_write = real
        self.assertEqual(len(calls), 2, "a writer bypassed atomic_write: %r" % (calls,))


if __name__ == "__main__":
    unittest.main()
