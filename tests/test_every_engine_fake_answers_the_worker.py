# -*- coding: utf-8 -*-
"""كل بديل وهمي للمحرك بيجاوب على كل سؤال العامل بيسأله.

الباب: `subflow_qt/worker.py`. العامل بينادي على المحرك باسم دوال، والاختبارات
بتحط محرك وهمي مكانه. لما العامل بدأ يسأل `begin_batch()`، البدائل ما كانتش
بتعرف تجاوب: الخيط مات في أول ملف، وتسع شاشات وقعت على «العامل ما اشتغلش»
و`is_busy` - عيب في نقطة مشتركة، ما ظهرش في ملف الاختبار اللي بيخص التغيير.

الحارس ده بيسأل السؤال اللي ما اتسألش: إيه الدوال اللي العامل بيناديها، وهل
البديل الوهمي بيعرف يجاوب عليها كلها؟
"""
import io
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

WORKER = os.path.join(ROOT, "subflow_qt", "worker.py")


def engine_calls():
    """أسماء الدوال اللي العامل بيناديها على المحرك، من الملف نفسه."""
    source = io.open(WORKER, encoding="utf-8").read()
    return sorted(set(re.findall(r"\bengine\.([A-Za-z_][A-Za-z0-9_]*)\s*\(", source)))


class EveryEngineFakeAnswersTheWorker(unittest.TestCase):
    def test_the_worker_calls_at_least_one_thing_on_the_engine(self):
        calls = engine_calls()
        self.assertTrue(calls, "the scan found no engine calls; the pattern went stale")
        self.assertIn("begin_batch", calls)

    def test_the_shared_fake_answers_every_call(self):
        import test_qt

        missing = [name for name in engine_calls()
                   if not hasattr(test_qt.FakeEngine, name)]
        self.assertEqual(
            missing, [],
            "tests/test_qt.FakeEngine cannot answer %r, so the worker thread dies "
            "on the first file and every window suite fails on 'the worker never "
            "started'" % (missing,))

    def test_every_fake_in_the_tree_answers_every_call(self):
        """أي صنف في الاختبارات اسمه FakeEngine أو بيورث منه."""
        import test_qt

        fakes = [("tests/test_qt.py:FakeEngine", test_qt.FakeEngine)]
        for name in sorted(os.listdir(TESTS)):
            if not name.startswith("test_") or not name.endswith(".py"):
                continue
            module_name = name[:-3]
            try:
                module = __import__(module_name)
            except Exception:
                continue
            for attribute in vars(module).values():
                if not isinstance(attribute, type) or attribute is test_qt.FakeEngine:
                    continue
                if not issubclass(attribute, test_qt.FakeEngine):
                    continue
                fakes.append(("%s:%s" % (module_name, attribute.__name__), attribute))
        for label, fake in fakes:
            missing = [call for call in engine_calls() if not hasattr(fake, call)]
            self.assertEqual(missing, [],
                             "%s cannot answer %r" % (label, missing))

    def test_every_replacement_for_process_one_accepts_the_batch(self):
        """أي دالة بتتحط مكان process_one لازم تقبل نفس الكلمات المفتاحية.

        `engine.process_one` بينادي `_vc.process_one` ب`batch=`، فبديل بيقبل
        الخمسة الأوائل بس بيرمي TypeError في أول ملف - وده اللي وقع
        tests/test_qt_live_lines عليه بعد ما اتحاد الحارس على الأصناف.
        """
        import inspect

        problems = []
        for name in sorted(os.listdir(TESTS)):
            if not name.startswith("test_") or not name.endswith(".py"):
                continue
            if name == "test_process_one_signatures.py":
                # ده حارس التوقيعات نفسه: فيه نصوص فيها «def process_one» كعيّنة
                continue
            source = io.open(os.path.join(TESTS, name), encoding="utf-8").read()
            for match in re.finditer(r"def (fake_process_one|process_one)\(([^)]*)\)", source):
                label, signature = match.group(1), match.group(2)
                if "batch" not in signature:
                    problems.append("%s: def %s(%s)" % (name, label, signature.strip()))
        self.assertEqual(problems, [],
                         "these replacements for process_one cannot accept the batch "
                         "keyword the engine now passes: %r" % (problems,))


if __name__ == "__main__":
    unittest.main()
