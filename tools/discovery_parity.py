#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوّابة التطابق: قايمة الاختبارات عند البوّابتين الساكنتين = قايمة الـrunner.

البوّابتين (docs_refs وrecurring_errors) بيقروا الشجرة من غير تنفيذ، والـrunner
بيستورد ويبني suite. التحليل الساكن مش هيطابق وقت التشغيل ١٠٠٪، فبدل ما ندّعي
التطابق، الخطوة دي بتشغّل الـrunner الحقيقي وتقارن.

القواعد:
- نفس مجموعة الملفات بالظبط: tests/**/test_*.py. أي فرق في المجموعة نفسها
  بيتقال صريح وبيفشل، ومفيش استثناءات ولا allowlist.
- المقارنة بالأسماء المؤهلة (Class.method)، مش باسم الميثود لوحده: طريقتين
  بنفس الاسم على classين مختلفين حاجة واحدة ناقصة لازم تبان.
- ملف مش قابل للاستيراد في البيئة دي بيتسجل "مش متحقق بالتنفيذ" وبيتطبع، مش
  بيتحسب اتفاق. SystemExit من الاستيراد بيتعامل زيه، مش بيوقف الأداة.
- البوّابتين الاتنين بيتقارنوا بالـrunner، وبعضهم ببعض.
- المقارنة بتتعمل من جذر المستودع. الـrunner في CI بيتشغّل من الجذر كمان، فده
  نفس السياق. لو حد شغّل الأداة من cwd تاني، أي اكتشاف بيعتمد على cwd (ملف
  بيتقري بمسار نسبي وقت الاستيراد مثلًا) بيخرج عن الضمانة — الحالة
  "cwd dependency measured" في الـself-test بتقيس الفرق ده وبتطبعه.
"""
import argparse
import ast
import io
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import docs_refs  # noqa: E402
import recurring_errors  # noqa: E402


def load_runner():
    spec = importlib.util.spec_from_file_location(
        "subflow_run_tests", str(ROOT / "tools" / "run_tests.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def gate_plain_names(tree):
    """أسماء test_* على مستوى الوحدة اللي البوّابة بتعتبرها دوال عادية."""
    return {node.name for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")}


def files_the_runner_walks(root):
    """نفس قاعدة run_tests.py:436-437 بالظبط: tests/**/test_*.py بلا __pycache__."""
    return sorted(path for path in (root / "tests").rglob("test_*.py")
                  if "__pycache__" not in path.parts)


def files_the_gate_walks(root):
    """نفس القايمة، مفلترة بقاعدة البوّابة — عشان أي فرق في الفلتر يبان."""
    return [path for path in files_the_runner_walks(root)
            if docs_refs.collected_by_runner(str(root), str(path))]


def compare(root, show_unverified=False, stream=None, gate=None):
    """يرجّع رمز الخروج: 0 لو كل اللي اتنفذ متطابق، 1 لو فيه فرق."""
    stream = stream or sys.stdout
    # الاكتشاف بيتعمل من جذر المستودع، والاستيراد كمان: ملف في tests/ بيقرا مسار
    # نسبي وقت الاستيراد بيحلّه من الـcwd، فتشغيل الأداة من فولدر تاني كان
    # بيغيّر الإجابة بدل ما يغيّرها اللي بيتقاس. بنغيّر الـcwd للجذر هنا، مرة
    # واحدة، قبل أي استيراد. لو الجذر مش موجود بنقولها ونفشل، مش بنكمل من
    # فولدر تاني وندّعي إننا قارنّا.
    root = Path(root).resolve()
    try:
        os.chdir(str(root))
    except OSError as error:
        print("discovery parity: cannot work from %s: %s" % (root, error), file=stream)
        return 1
    runner = load_runner()
    # نفس اللي run_tests.py بيعمله قبل أي استيراد
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    tests_dir = str(root / "tests")
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)

    gate_files = files_the_gate_walks(root)
    runner_files = files_the_runner_walks(root)
    mismatch_count = 0  # فروق مقاسة بين البوّابتين والـrunner
    problem_count = 0   # عيب في البوّابة أو في الـrunner نفسه
    no_evidence = False  # مفيش أي ملف اتقارن بالتنفيذ
    print("discovery parity: root %s (cwd normalised to it), %d file(s) at the gates, "
          "%d at the runner" % (root, len(gate_files), len(runner_files)), file=stream)
    if gate_files != runner_files:
        print("  FILE SET DIFFERS: the two must walk the same paths", file=stream)
        for path in sorted(set(gate_files) - set(runner_files)):
            print("    gates only : %s" % path.relative_to(root), file=stream)
        for path in sorted(set(runner_files) - set(gate_files)):
            print("    runner only: %s" % path.relative_to(root), file=stream)
        mismatch_count += 1

    gate = gate or docs_refs.collected_tests
    unverified = []
    compared = 0
    for path in gate_files:
        relative = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        from_docs = gate(tree, qualified=True)
        from_register = recurring_errors.collected_tests(tree, qualified=True)
        if from_docs != from_register:
            mismatch_count += 1
            print("  GATES DISAGREE %s" % relative, file=stream)
            for name in sorted(from_docs - from_register):
                print("    docs_refs only: %s" % name, file=stream)
            for name in sorted(from_register - from_docs):
                print("    recurring_errors only: %s" % name, file=stream)
        plain, methods, issues = runner.discover_ast(path)
        try:
            module = runner.load_module(path)
        except (Exception, SystemExit) as error:  # noqa: BLE001 - the reason is the report
            unverified.append((relative, "%s: %s" % (type(error).__name__, error)))
            continue
        suite, problems = runner.build_suite(module, methods)
        # الدالة العادية لازم تكون callable بعد الاستيراد: `test_a = None`
        # بعد تعريفها بيخلي الـrunner يرفضها، والـAST لوحده مش شايف ده.
        plain = [name for name in plain
                 if callable(getattr(module, name, None))]
        rebound = [name for name in gate_plain_names(tree)
                   if name not in plain]
        for name in rebound:
            problem_count += 1
            print("  REBOUND %s: the AST calls %s a test, but after import it "
                  "is not callable" % (relative, name), file=stream)
        runner_names = set(plain) | {test.id().rpartition(".")[0].rpartition(".")[2]
                                     + "." + test.id().rpartition(".")[2]
                                     for test in suite}
        compared += 1
        # مخرجات الـrunner نفسها: مشاكل اكتشاف ومشاكل تجميع، منفصلة عن فروق
        # الأسماء. أي واحدة فيهم = فشل، لأن الملف مش نظيف أصلًا.
        for issue in issues:
            problem_count += 1
            print("  DISCOVERY PROBLEM %s: %s" % (relative, issue), file=stream)
        for problem in problems:
            problem_count += 1
            print("  BUILD PROBLEM %s: %s" % (relative, problem), file=stream)
        if from_docs != runner_names:
            mismatch_count += 1
            print("  DIFF %s" % relative, file=stream)
            for name in sorted(from_docs - runner_names):
                print("    the gates call it a test, the runner does not: %s"
                      % name, file=stream)
            for name in sorted(runner_names - from_docs):
                print("    the runner collects it, the gates do not: %s"
                      % name, file=stream)

    # الحصيلة بتتقسم تلاتة، كل واحد بيقول هو إيه وكام: فروق مقاسة، عيوب في
    # البوّابة أو الـrunner، وملفات مش متحقق منها بالتنفيذ. الرقم الواحد كان
    # بيخلط التلاتة، فحكم أحمر بيقول "١ فرق" وهو مافيش حاجة اختلفت — كان في
    # ملفات بس مش متحقق منها. اللي بيقرا الأحمر لازم يعرف السبب من غير اللوج.
    if compared == 0:
        no_evidence = True
    failures = (mismatch_count + problem_count + (1 if no_evidence else 0)
                + (1 if unverified else 0))
    print("  MISMATCHES: %d measured difference(s) between the gates and the runner"
          % mismatch_count, file=stream)
    print("  PROBLEMS  : %d problem(s) in the gates or the runner itself"
          % problem_count, file=stream)
    print("  UNVERIFIED: %d file(s) could not be executed here, so the gates' "
          "answer for them is unconfirmed" % len(unverified), file=stream)
    print("  EVIDENCE  : %d file(s) compared by execution%s"
          % (compared, ", none at all" if no_evidence else ""), file=stream)
    if unverified:
        shown = unverified if show_unverified else unverified[:5]
        for relative, reason in shown:
            print("    not executed: %s (%s)"
                  % (relative, reason.splitlines()[0][:120]), file=stream)
        if not show_unverified and len(unverified) > 5:
            print("    ... %d more; run with --show-unverified"
                  % (len(unverified) - 5), file=stream)
    if failures:
        reasons = []
        if mismatch_count:
            reasons.append("%d measured mismatch(es)" % mismatch_count)
        if problem_count:
            reasons.append("%d problem(s)" % problem_count)
        if no_evidence:
            reasons.append("no evidence at all")
        if unverified:
            reasons.append("%d unverified file(s)" % len(unverified))
        print("  RED: %s" % ", ".join(reasons), file=stream)
        return 1
    print("  GREEN: no measured mismatches, no problems, nothing unverified",
          file=stream)
    return 0


def self_test():
    """أربع حالات: اتفاق، ميثود ناقصة على class تانية، SystemExit، وut.TestCase."""
    failures = 0
    scratch = Path(tempfile.mkdtemp(prefix="parity-selftest-"))
    (scratch / "tests").mkdir()
    (scratch / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (scratch / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (scratch / "tests" / "test_ok.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        pass\n", encoding="utf-8")

    def case(name, want, gate=None):
        nonlocal failures
        code = compare(scratch, stream=open("/dev/null", "w"), gate=gate)
        ok = code == want
        failures += 0 if ok else 1
        print("SELF-TEST %s: %s -> exit %d (wanted %d)"
              % ("PASS" if ok else "FAIL", name, code, want))

    case("agreeing fixtures", 0)

    # طريقتين بنفس الاسم على classين، وواحدة منهم مش اختبار حقيقي: لو الأداة
    # قارنت الاسم المجرد، الاسم الموجود على class A بيغطي الناقص على B.
    (scratch / "tests" / "test_two_classes.py").write_text(
        "import unittest\n\n\nclass A(unittest.TestCase):\n"
        "    def test_same(self):\n        pass\n\n\n"
        "class B:\n    def test_same(self):\n        pass\n", encoding="utf-8")

    def bare_names_gate(tree, qualified=False):
        # نسخة متساهلة عن قصد: أسماء مجردة، زي الخطأ اللي الأداة لازم تمسكه
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name.startswith("test_"):
                names.add(node.name)
        return names

    case("a method lost on another class", 1, gate=bare_names_gate)
    # بنفس الشجرة، البوّابة الحقيقية بتتفق على الأسماء، بس الـrunner بيرجع
    # مشكلة تجميع لـclass B (مش TestCase) — والملف المشكوك فيه بيفشل.
    case("the same fixture with the real gate", 1)

    # ملف بيطلع بـSystemExit عند الاستيراد: يتسجل unverified، الأداة تكمّل
    # وتطبع، وتفشل لأن فيه ملف مش متحقق (مش توقف ولا تعدّي)
    exiting = Path(tempfile.mkdtemp(prefix="parity-exit-"))
    (exiting / "tests").mkdir()
    (exiting / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (exiting / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (exiting / "tests" / "test_ok.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        pass\n", encoding="utf-8")
    (exiting / "tests" / "test_exits.py").write_text(
        "import sys\nsys.exit(3)\n", encoding="utf-8")
    code = compare(exiting, stream=open("/dev/null", "w"))
    ok = code == 1
    failures += 0 if ok else 1
    print("SELF-TEST %s: a module that calls sys.exit -> exit %d (wanted 1, "
          "the rest still compared)" % ("PASS" if ok else "FAIL", code))

    # ارتداد ut.TestCase: البوّابة الحقيقية بتقبله، ونسخة بترفضه لازم تفشل
    (scratch / "tests" / "test_module_alias.py").write_text(
        "import unittest as ut\n\n\nclass T(ut.TestCase):\n"
        "    def test_aliased(self):\n        pass\n", encoding="utf-8")

    def literal_name_gate(tree, qualified=False):
        # النسخة اللي كان فيها الارتداد: الاسم الحرفي unittest بس
        names = set()
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    if isinstance(base, ast.Attribute) and base.attr == "TestCase" \
                            and isinstance(base.value, ast.Name) \
                            and base.value.id == "unittest":
                        for item in node.body:
                            if isinstance(item, ast.FunctionDef) \
                                    and item.name.startswith("test_"):
                                names.add("%s.%s" % (node.name, item.name)
                                          if qualified else item.name)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name.startswith("test_"):
                names.add(node.name)
        return names

    # دالة عادية اتعملها rebind لـNone بعد التعريف: الـAST بيشوفها، والـrunner
    # بيرفضها. لازم تتفشل، مش تعدّي.
    rebound = Path(tempfile.mkdtemp(prefix="parity-rebound-"))
    (rebound / "tests").mkdir()
    (rebound / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (rebound / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (rebound / "tests" / "test_ok.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        pass\n", encoding="utf-8")
    (rebound / "tests" / "test_rebound.py").write_text(
        "def test_gone():\n    pass\n\n\ntest_gone = None\n", encoding="utf-8")
    code = compare(rebound, stream=open("/dev/null", "w"))
    ok = code == 1
    failures += 0 if ok else 1
    print("SELF-TEST %s: a plain test rebound to None -> exit %d (wanted 1)"
          % ("PASS" if ok else "FAIL", code))

    # ملف الـrunner بيرجع فيه مشكلة اكتشاف (طريقة async): لازم تفشل
    broken = Path(tempfile.mkdtemp(prefix="parity-issues-"))
    (broken / "tests").mkdir()
    (broken / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (broken / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (broken / "tests" / "test_ok.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        pass\n", encoding="utf-8")
    (broken / "tests" / "test_async_method.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    async def test_b(self):\n        pass\n", encoding="utf-8")
    code = compare(broken, stream=open("/dev/null", "w"))
    ok = code == 1
    failures += 0 if ok else 1
    print("SELF-TEST %s: a runner discovery problem -> exit %d (wanted 1)"
          % ("PASS" if ok else "FAIL", code))

    # مجموعة كلها مش قابلة للاستيراد: صفر مقارنات لازم تفشل مش تنجح
    dead = Path(tempfile.mkdtemp(prefix="parity-dead-"))
    (dead / "tests").mkdir()
    (dead / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (dead / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (dead / "tests" / "test_dead.py").write_text(
        "import a_module_that_does_not_exist\n\n\ndef test_a():\n    pass\n",
        encoding="utf-8")
    code = compare(dead, stream=open("/dev/null", "w"))
    ok = code != 0
    failures += 0 if ok else 1
    print("SELF-TEST %s: every module unimportable -> exit %d (wanted non-zero)"
          % ("PASS" if ok else "FAIL", code))

    # شجرة نضيفة للاتنين: ut.TestCase مع البوّابة الحقيقية لازم تعدّي
    clean = Path(tempfile.mkdtemp(prefix="parity-alias-"))
    (clean / "tests").mkdir()
    (clean / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (clean / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (clean / "tests" / "test_ok.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        pass\n", encoding="utf-8")
    (clean / "tests" / "test_module_alias.py").write_text(
        "import unittest as ut\n\n\nclass T(ut.TestCase):\n"
        "    def test_aliased(self):\n        pass\n", encoding="utf-8")
    code = compare(clean, stream=open("/dev/null", "w"))
    ok = code == 0
    failures += 0 if ok else 1
    print("SELF-TEST %s: ut.TestCase with the real gate -> exit %d (wanted 0)"
          % ("PASS" if ok else "FAIL", code))
    code = compare(clean, stream=open("/dev/null", "w"), gate=literal_name_gate)
    ok = code == 1
    failures += 0 if ok else 1
    print("SELF-TEST %s: ut.TestCase with the literal-name regression -> exit %d "
          "(wanted 1)" % ("PASS" if ok else "FAIL", code))

    # هل الاكتشاف بيعتمد على الـcwd؟ fixture بيستورد ملف بمسار نسبي، والنتيجة
    # لازم تتطابق أو تختلف بشكل مقاس ومطبوع، مش مفترض.
    cwdroot = Path(tempfile.mkdtemp(prefix="parity-cwd-"))
    (cwdroot / "tests").mkdir()
    (cwdroot / "tools").mkdir()
    (cwdroot / "data").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (cwdroot / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (cwdroot / "data" / "values.txt").write_text("42\n", encoding="utf-8")
    (cwdroot / "tests" / "test_relative.py").write_text(
        "import pathlib\n\n"
        "_ = pathlib.Path('data/values.txt').read_text(encoding='utf-8')\n\n"
        "def test_reads_a_relative_file():\n    assert _\n", encoding="utf-8")
    elsewhere = tempfile.mkdtemp(prefix="parity-elsewhere-")
    here = os.getcwd()
    try:
        os.chdir(str(cwdroot))
        from_root = compare(cwdroot, stream=open("/dev/null", "w"))
        os.chdir(elsewhere)
        from_elsewhere = compare(cwdroot, stream=open("/dev/null", "w"))
    finally:
        os.chdir(here)
    same = from_root == from_elsewhere
    print("SELF-TEST %s: cwd dependency measured -> from repo root %d, from "
          "%s %d (%s)"
          % ("PASS" if not same else "NOTE", from_root, elsewhere,
             from_elsewhere,
             "the result changes with cwd" if not same
             else "the result does not change with cwd"))
    print("  cwd root run : %s -> exit %d" % (cwdroot, from_root))
    print("  cwd other run: %s -> exit %d" % (elsewhere, from_elsewhere))

    # الحصيلة بتتقري كتلاتة أرقام منفصلة. الحالات دي بتقيس النص والأرقام،
    # مش رمز الخروج بس: الرقم الواحد كان بيخلط التلاتة.
    def case_text(name, root, want, needles, gate=None):
        nonlocal failures
        buffer = io.StringIO()
        code = compare(root, stream=buffer, gate=gate)
        printed = buffer.getvalue()
        missing = [needle for needle in needles if needle not in printed]
        ok = code == want and not missing
        failures += 0 if ok else 1
        print("SELF-TEST %s: %s -> exit %d (wanted %d)%s"
              % ("PASS" if ok else "FAIL", name, code, want,
                 "" if not ok else ", says it"))
        if missing:
            print("    missing from the summary: %r" % (missing,))
            print("    summary was:\n%s" % "\n".join(
                "      " + line for line in printed.splitlines()[-8:]))

    empty = Path(tempfile.mkdtemp(prefix="parity-empty-"))
    (empty / "tests").mkdir()
    (empty / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (empty / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    case_text("no evidence at all reads as no evidence", empty, 1,
              ["MISMATCHES: 0 measured", "UNVERIFIED: 0 file(s)",
               "EVIDENCE  : 0 file(s) compared by execution, none at all",
               "RED: no evidence at all"])

    mixed = Path(tempfile.mkdtemp(prefix="parity-mixed-"))
    (mixed / "tests").mkdir()
    (mixed / "tools").mkdir()
    for name in ("run_tests.py", "docs_refs.py", "recurring_errors.py"):
        (mixed / "tools" / name).write_text(
            (ROOT / "tools" / name).read_text(encoding="utf-8"), encoding="utf-8")
    (mixed / "tests" / "test_ok.py").write_text(
        "import unittest\n\n\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        pass\n", encoding="utf-8")
    (mixed / "tests" / "test_dead.py").write_text(
        "import a_module_that_does_not_exist\n\n\ndef test_a():\n    pass\n",
        encoding="utf-8")

    def extra_test_gate(tree, qualified=False):
        """بوّابة بتقول إن فيه اختبار زيادة في الملف القابل للتنفيذ: فرق واحد."""
        names = set(docs_refs.collected_tests(tree, qualified=qualified))
        if any(isinstance(node, ast.ClassDef) and node.name == "T"
               for node in tree.body):
            names.add("Ghost.test_extra")
        return names

    # البوّابتين الاتنين بياخدوا نفس الاختبار الزيادة، عشان الفرق الوحيد
    # المقاس يبقى بين البوّابة والـrunner مش بين البوّابتين نفسهم.
    original_register = recurring_errors.collected_tests
    recurring_errors.collected_tests = extra_test_gate
    try:
        case_text("one measured difference and one unverified group", mixed, 1,
                  ["MISMATCHES: 1 measured", "PROBLEMS  : 0 problem(s)",
                   "UNVERIFIED: 1 file(s)",
                   "RED: 1 measured mismatch(es), 1 unverified file(s)"],
                  gate=extra_test_gate)
    finally:
        recurring_errors.collected_tests = original_register

    case_text("a clean run says it is clean", clean, 0,
              ["MISMATCHES: 0 measured", "UNVERIFIED: 0 file(s)",
               "GREEN: no measured mismatches, no problems, nothing unverified"])

    print("self-test: 13 case(s), %d failure(s)" % failures)
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--show-unverified", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    return compare(args.root, show_unverified=args.show_unverified)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
