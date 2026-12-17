# -*- coding: utf-8 -*-
"""Regression tests for the two 2026-12-17 blockers.

1. video_clean: the nested report() progress callback was shadowed by
   ``report = qc.confidence_report(...)``, so report(100) raised
   TypeError: 'dict' object is not callable on every successful run.
2. tm: the shared sqlite connection must work across threads
   (fixed on main by PR #36; kept here as a guard).
"""
import ast
import os
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import tm  # noqa: E402


class TmThreadTests(unittest.TestCase):
    def test_cross_thread_get_put_stats(self):
        memory = tm.open_memory(os.path.join(tempfile.mkdtemp(), "tm.sqlite"))
        memory.put("hello", "مرحبا", "argos")
        out, errs = [], []

        def work():
            try:
                out.append(memory.get("hello", "argos"))
                memory.put("bye", "وداعا", "argos")
                out.append(memory.stats()["entries"])
            except Exception as error:  # noqa: BLE001
                errs.append(error)

        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
        self.assertEqual(errs, [])
        self.assertEqual(out, ["مرحبا", 2])
        memory.close()

    def test_concurrent_workers(self):
        memory = tm.open_memory(os.path.join(tempfile.mkdtemp(), "tm.sqlite"))
        errs = []

        def work(index):
            try:
                for number in range(250):
                    memory.put("s%d-%d" % (index, number), "t%d" % number, "argos")
                    assert memory.get("s%d-%d" % (index, number), "argos") == "t%d" % number
            except Exception as error:  # noqa: BLE001
                errs.append(error)

        threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errs, [])
        self.assertEqual(memory.stats()["entries"], 2000)
        memory.close()


class VideoCleanShadowTests(unittest.TestCase):
    def test_report_callback_not_shadowed(self):
        with open(os.path.join(HERE, "video_clean.py"), encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        hits = []
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef):
                nested = {node.name for node in fn.body
                          if isinstance(node, ast.FunctionDef)}
                for node in ast.walk(fn):
                    if isinstance(node, ast.Assign):
                        for target in node.targets:
                            if isinstance(target, ast.Name) and target.id in nested:
                                hits.append((fn.name, target.id, node.lineno))
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
