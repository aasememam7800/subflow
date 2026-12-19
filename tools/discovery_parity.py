#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوّابة التطابق: قائمة الاختبارات عند البوّابة الساكنة = قائمة الـrunner.

البوّابة الساكنة (docs_refs/recurring_errors) بتقرا الشجرة من غير تنفيذ،
والـrunner بيستورد ويبني suite. التحليل الساكن مش هيطابق وقت التشغيل ١٠٠٪،
فبدل ما ندّعي التطابق، الخطوة دي بتشغّل الـrunner الحقيقي وتقارن.

القواعد:
- نفس مجموعة الملفات بالظبط: tests/**/test_*.py. أي فرق في المجموعة نفسها
  بيتقال صريح وبيفشل، ومفيش استثناءات ولا allowlist.
- ملف مش قابل للاستيراد في البيئة دي (Qt مش مثبّت مثلًا) بيتسجل "مش متحقق
  بالتنفيذ" وبيتطبع، مش بيتحسب لا اتفاق ولا اختلاف.
- فرق في الأسماء بين البوّابة والـrunner = فشل، وبيتطبع الاسم في أي ناحية.
"""
import argparse
import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import docs_refs  # noqa: E402


def load_runner():
    spec = importlib.util.spec_from_file_location(
        "subflow_run_tests", str(ROOT / "tools" / "run_tests.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def files_the_gate_walks(root):
    return sorted(path for path in (root / "tests").rglob("test_*.py")
                  if docs_refs.collected_by_runner(str(root), str(path)))


def files_the_runner_walks(root):
    return sorted(path for path in (root / "tests").rglob("test_*.py"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--show-unverified", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root)
    runner = load_runner()

    gate_files = files_the_gate_walks(root)
    runner_files = files_the_runner_walks(root)
    failures = 0
    print("discovery parity: %d file(s) at the gate, %d at the runner"
          % (len(gate_files), len(runner_files)))
    if [str(p) for p in gate_files] != [str(p) for p in runner_files]:
        only_gate = sorted(set(gate_files) - set(runner_files))
        only_runner = sorted(set(runner_files) - set(gate_files))
        print("  FILE SET DIFFERS: the two must walk the same paths")
        for path in only_gate:
            print("    gate only  : %s" % path.relative_to(root))
        for path in only_runner:
            print("    runner only: %s" % path.relative_to(root))
        failures += 1

    unverified = []
    compared = 0
    for path in gate_files:
        relative = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        gate_names = docs_refs.collected_tests(tree)
        plain, methods, _issues = runner.discover_ast(path)
        try:
            module = runner.load_module(path)
        except Exception as error:  # noqa: BLE001 - the reason is the report
            unverified.append((relative, "%s: %s" % (type(error).__name__, error)))
            continue
        suite, _problems = runner.build_suite(module, methods)
        runner_names = set(plain) | {test.id().rpartition(".")[2] for test in suite}
        compared += 1
        if gate_names != runner_names:
            failures += 1
            print("  DIFF %s" % relative)
            for name in sorted(gate_names - runner_names):
                print("    the gate calls it a test, the runner does not: %s" % name)
            for name in sorted(runner_names - gate_names):
                print("    the runner collects it, the gate does not: %s" % name)

    print("  compared by execution: %d file(s)" % compared)
    if unverified:
        print("  NOT verified by execution: %d file(s) (the gate's answer for "
              "these is unconfirmed)" % len(unverified))
        for relative, reason in (unverified if args.show_unverified else unverified[:5]):
            print("    %s (%s)" % (relative, reason.splitlines()[0][:120]))
        if not args.show_unverified and len(unverified) > 5:
            print("    ... %d more; run with --show-unverified"
                  % (len(unverified) - 5))
    if failures:
        print("  %d difference(s): the gate and the runner disagree" % failures)
        return 1
    print("  every file that could be executed agrees with the gate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
