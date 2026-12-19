# -*- coding: utf-8 -*-
"""Diagnostic only: run each test in one file in its own process, with a cap.

Written for diag/rightclick, not for merging. On 2026-12-19 shard 2 of the
Windows build stopped inside tests/test_qt_right_click.py and never reported
which test it was in, so this prints one line per test: ok, FAIL, or HANG with
the seconds it burned. A hang here names the test; a clean sweep here means the
stall needs the files that ran before it in the shard.
"""
import importlib.util
import os
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.environ.get("DIAG_TARGET", "tests/test_qt_right_click.py")
CAP = int(os.environ.get("DIAG_CAP_SECONDS", "90"))


def load_target():
    path = os.path.join(ROOT, TARGET)
    sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"),
                    os.path.join(ROOT, "tests")]
    spec = importlib.util.spec_from_file_location("diag_target", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    module = load_target()
    module_name = os.path.basename(TARGET)[:-3]
    ids = []
    for name in sorted(dir(module)):
        obj = getattr(module, name)
        if (isinstance(obj, type) and issubclass(obj, unittest.TestCase)
                and obj.__module__ == module.__name__):
            for method in unittest.TestLoader().getTestCaseNames(obj):
                ids.append("%s.%s" % (name, method))
    print("TOTAL %d test(s) in %s" % (len(ids), TARGET), flush=True)
    hangs = []
    for tid in ids:
        started = time.time()
        code = (
            "import sys, unittest;"
            "sys.path[:0]=[%r,%r,%r];"
            "suite=unittest.TestLoader().loadTestsFromName(%r);"
            "result=unittest.TextTestRunner(verbosity=2).run(suite);"
            "sys.exit(0 if result.wasSuccessful() else 1)"
        ) % (ROOT, os.path.join(ROOT, "tools"),
             os.path.join(ROOT, "tests"), module_name + "." + tid)
        try:
            proc = subprocess.run([sys.executable, "-u", "-c", code],
                                  capture_output=True, text=True, timeout=CAP)
        except subprocess.TimeoutExpired:
            hangs.append(tid)
            print("HANG   %6.1fs %s" % (time.time() - started, tid), flush=True)
            continue
        status = "ok" if proc.returncode == 0 else "FAIL(%d)" % proc.returncode
        print("%-9s %6.1fs %s" % (status, time.time() - started, tid),
              flush=True)
        if proc.returncode != 0:
            print((proc.stdout or "")[-3000:], flush=True)
            print((proc.stderr or "")[-3000:], flush=True)
    print("SUMMARY hangs=%d %s" % (len(hangs), hangs), flush=True)
    return 1 if hangs else 0


if __name__ == "__main__":
    raise SystemExit(main())
