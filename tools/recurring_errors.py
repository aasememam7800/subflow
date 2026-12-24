#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""سجل الأخطاء المتكررة: كل عطل رجع أكتر من مرة، وله اختبار بيمنع رجوعه.

المشكلة اللي السجل ده اتعمل عشانها: في أخطاء بتصلح وبترجع تاني بعد أسبوع، وكل
مرة بتصلح من أول وجديد لأن محدش كتب إنها رجعت قبل كده ولا مين بيحرسها. القاعدة
2 في الدستور بتقول إن الفحص اللي مش قادر يفشل أسوأ من مفيش فحص، والقاعدة 3
بتقول إن الاختبار لازم يتوري إنه بيفشل. السجل بيحوّل الاتنين لحاجة بتتفحص:

- كل بند بيقول العطل رجع إمتى وفين الدليل، ومرتين على الأقل — البند اللي حصل
  مرة واحدة عطل، مش عطل متكرر، ومكانه في الـPR مش هنا.
- كل بند مربوط باختبار موجود بالفعل في الشجرة (مسار + اسم الدالة). الفحص
  بيتأكد إن الملف موجود والاسم جوّاه، فبند من غير اختبار بيفشل البناء.
- الاختبار اللي بيتشال أو يتغيّر اسمه بيسيب البند معلّق في الهوا، والفحص
  بيلقط ده في نفس اللحظة.

الاستخدام:
    python tools/recurring_errors.py
    python tools/recurring_errors.py --registry docs/recurring-errors.json
    python tools/recurring_errors.py --self-test
"""
import argparse
import ast
import datetime
import json
import os
import re
import sys

DEFAULT_REGISTRY = os.path.join("docs", "recurring-errors.json")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def read_text(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def test_definitions(path):
    """أسماء الاختبارات اللي الـrunner بيجمعها من الملف ده، من الـAST."""
    try:
        source = read_text(path)
    except OSError:
        return set()
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return set()
    return collected_tests(tree)


def collected_tests(tree, qualified=False):
    """أسماء الاختبارات اللي tools/run_tests.py بيجمعها من وحدة واحدة.

    القواعد من run_tests.py نفسه: دالة `test_*` على مستوى الوحدة (sync أو
    async)، وطريقة `test_*` متزامنة جوه class بيورث unittest.TestCase فعليًا
    ومعرّف في نفس الوحدة. الوراثة بتتحل من الاستيراد الحقيقي مش من شكل الاسم:
    `from unittest import TestCase as Case` بيخلي `Case` هو TestCase، وclass
    بيرث أب عادي اسمه `OrdinaryTestCase` مش TestCase حتى لو اسمه بيوحي بكده.
    البوّابة دي مش بتدّعي إنها مطابقة للـrunner: بتثبت إن فيه تعريف مطابق
    للقواعد المكتوبة في docs/quality-gates.md. المطابقة الفعلية بتتحرس بالتنفيذ
    في tools/discovery_parity.py، اللي بيشغّل build_suite الحقيقي على نفس
    الملفات ويقارن بقايمة البوّابة ويفشل على أي فرق.
    الحد المعروف: إعادة تعريف اسم مستورد بعد الاستيراد (shadowing) مش بتتحل
    ساكنًا — خطوة الـparity هي اللي بتمسكها.
    """
    module_aliases = {}   # الاسم المحلي -> اسم الموديول الحقيقي
    case_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "unittest" or alias.name.startswith("unittest."):
                    # `import a.b` بيربط `a` بس بالموديول الأعلى؛ المسار الكامل
                    # بيتحل عند الاستخدام. `import a.b as c` بيربط c بالكامل.
                    if alias.asname:
                        module_aliases[alias.asname] = alias.name
                    else:
                        top = alias.name.split(".")[0]
                        module_aliases[top] = top
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module == "unittest" or module.startswith("unittest."):
                for alias in node.names:
                    if alias.name == "TestCase":
                        case_names.add(alias.asname or alias.name)
    classes = {node.name: node for node in tree.body
               if isinstance(node, ast.ClassDef)}

    def is_test_case(name, seen=None):
        node = classes.get(name)
        if node is None:
            return False
        seen = seen if seen is not None else set()
        if name in seen:
            return False
        seen.add(name)
        for base in node.bases:
            if isinstance(base, ast.Name):
                if base.id in case_names:
                    return True
                if base.id in classes and is_test_case(base.id, seen):
                    return True
            elif isinstance(base, ast.Attribute) and base.attr == "TestCase":
                # المسار الكامل بيتقرا، والاسم المستعار بيتحوّل لاسم الموديول
                # الحقيقي: ut.TestCase مع import unittest as ut هو unittest.TestCase.
                parts = []
                node = base
                while isinstance(node, ast.Attribute):
                    parts.append(node.attr)
                    node = node.value
                if isinstance(node, ast.Name):
                    parts.append(node.id)
                    parts.reverse()
                    head, rest = parts[0], parts[1:]
                    real = module_aliases.get(head)
                    if real is not None:
                        dotted = ".".join([real] + rest)
                        if dotted in ("unittest.TestCase", "unittest.case.TestCase"):
                            return True
        return False

    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name.startswith("test_"):
            names.add(node.name)
        elif isinstance(node, ast.ClassDef) and is_test_case(node.name):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) \
                        and item.name.startswith("test_"):
                    names.add("%s.%s" % (node.name, item.name) if qualified
                              else item.name)
    return names


def _text(value):
    """النص الفاضي والقيمة الغايبة زي بعض: null مش معرّف ولا ملاحظة."""
    return "" if value is None else str(value).strip()


def evidence_problems(entry, root, where, seen_ids=None):
    problems = []
    occurrences = entry.get("occurrences")
    if not isinstance(occurrences, list):
        return ["%s: occurrences is not a list" % where]
    if len(occurrences) < 2:
        problems.append("%s: %d occurrence(s); a recurring error needs at least 2"
                        % (where, len(occurrences)))
    seen_occurrences = set()
    for index, occurrence in enumerate(occurrences, start=1):
        label = "%s occurrence %d" % (where, index)
        if not isinstance(occurrence, dict):
            problems.append("%s: not an object" % label)
            continue
        date = _text(occurrence.get("date"))
        if not DATE.match(date):
            problems.append("%s: date %r is not YYYY-MM-DD" % (label, date))
        else:
            # تاريخ حقيقي، مش نص شكله تاريخ: 2026-02-31 و2026-13-01 بيفشلوا
            try:
                datetime.date.fromisoformat(date)
            except ValueError:
                problems.append("%s: %s is not a real calendar date" % (label, date))
        evidence = _text(occurrence.get("evidence"))
        if not evidence:
            problems.append("%s: no evidence" % label)
        elif evidence.startswith("http://") or evidence.startswith("https://"):
            pass
        elif not os.path.exists(os.path.join(root, evidence)):
            problems.append("%s: evidence %s is not in the tree" % (label, evidence))
        if not _text(occurrence.get("note")):
            problems.append("%s: no note saying what happened" % label)
        # الواقعة نفسها ليها معرّف: مرجع الدليل بيقول فين اتشافت، والمعرّف
        # بيقول إنها هي. من غير المعرّف، واقعتين بدليلين مختلفين لنفس الحادثة
        # بيتحسبوا اتنين وهما واحد.
        raw_id = occurrence.get("id")
        occurrence_id = raw_id.strip() if isinstance(raw_id, str) else ""
        if not occurrence_id:
            problems.append("%s: no id, so this cannot be told apart from another "
                            "telling of the same occurrence" % label)
        elif seen_ids is not None:
            if occurrence_id in seen_ids:
                problems.append("%s: occurrence id %s is used twice; two "
                                "references to one occurrence are one occurrence"
                                % (label, occurrence_id))
            seen_ids.add(occurrence_id)
        # واقعتين متساويتين في التاريخ والدليل هما واقعة واحدة مكتوبة مرتين،
        # والسجل معناه إن العطل رجع — مش إن السطر اتكرر.
        key = (date, evidence)
        if key in seen_occurrences:
            problems.append("%s: the same occurrence as an earlier one (%s, %s); "
                            "a repeated error needs two that can be told apart"
                            % (label, date or "no date", evidence or "no evidence"))
        seen_occurrences.add(key)
    return problems


def runner_collects(path):
    """الـrunner بيكتشف tests/**/test_*.py بس (tools/run_tests.py: rglob).

    اختبار في مسار تاني موجود في الشجرة، بس الـCI مش بيجمعه — فالبند بيبقى
    مربوط بحرس مش بيعمل حاجة.
    """
    parts = path.replace("\\", "/").split("/")
    if not parts or parts[0] != "tests" or len(parts) < 2:
        return False
    name = parts[-1]
    return name.startswith("test_") and name.endswith(".py")


def bound_tests(entry):
    """الاختبارات المربوطة بالبند: نص واحد أو ليستة.

    البند اللي حرسه أكتر من اختبار (زي عطل ظهر مرتين بشكلين) لازم يربط
    الاتنين: ربط واحد منهم بيسيب النص بيدّعي إن العيلة كلها محروسة، وواحد
    منها يرجع من غير ما الفحص يتحرك.
    """
    value = entry.get("test")
    if isinstance(value, list):
        return [str(item).strip() for item in value]
    return [str(value).strip()] if value is not None else []


def test_problems(entry, root, where):
    problems = []
    references = bound_tests(entry)
    if not references or not any(references):
        return ["%s: no test bound to it" % where]
    for reference in references:
        if not reference:
            problems.append("%s: a bound test is empty" % where)
            continue
        problems.extend(one_test_problems(reference, root, where))
    return problems


def one_test_problems(reference, root, where):
    problems = []
    path, _, name = reference.partition("::")
    full = os.path.join(root, path)
    if not os.path.isfile(full):
        return ["%s: test file %s is not in the tree" % (where, path)]
    if not name:
        # مسار ملف من غير اسم اختبار مش اختبار: الملف ممكن يكون موجود وفاضي من
        # أي اختبار، وساعتها البند ملوش حرس.
        return ["%s: %s names a file, not a test; write path::test_name"
                % (where, path)]
    if not name.startswith("test_"):
        problems.append("%s: %s is not a test name" % (where, name))
    elif name not in test_definitions(full):
        problems.append("%s: %s has no %s" % (where, path, name))
    if not runner_collects(path):
        problems.append("%s: %s is not a path the test runner collects "
                        "(tests/**/test_*.py), so the test it names never runs "
                        "in CI" % (where, path))
    return problems


def problems(registry, root="."):
    """كل المشاكل في السجل: بنود من غير دليل متكرر، أو من غير اختبار موجود."""
    if not isinstance(registry, dict):
        return ["the registry is not an object"]
    entries = registry.get("errors")
    if not isinstance(entries, list) or not entries:
        return ["the registry has no entries"]
    found = []
    seen = set()
    seen_occurrences = set()
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            found.append("entry %d: not an object" % index)
            continue
        identifier = str(entry.get("id", ""))
        where = identifier or ("entry %d" % index)
        if not SLUG.match(identifier):
            found.append("%s: id is not a slug" % where)
        if identifier in seen:
            found.append("%s: the id is used twice" % where)
        seen.add(identifier)
        if not str(entry.get("summary", "")).strip():
            found.append("%s: no summary" % where)
        if not str(entry.get("guard", "")).strip():
            found.append("%s: no guard saying what stops it coming back" % where)
        found.extend(evidence_problems(entry, root, where, seen_occurrences))
        found.extend(test_problems(entry, root, where))
    return found


def report(registry_path=DEFAULT_REGISTRY, root=".", stream=None):
    stream = stream or sys.stdout
    try:
        registry = json.loads(read_text(os.path.join(root, registry_path)
                                        if not os.path.isabs(registry_path)
                                        else registry_path))
    except OSError as error:
        print("cannot read %s: %s" % (registry_path, error), file=stream)
        return 1
    except ValueError as error:
        print("%s is not valid JSON: %s" % (registry_path, error), file=stream)
        return 1
    entries = registry.get("errors") if isinstance(registry, dict) else None
    print("recurring errors: %d entr(ies) in %s"
          % (len(entries) if isinstance(entries, list) else 0, registry_path),
          file=stream)
    found = problems(registry, root)
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        occurrences = entry.get("occurrences")
        count = len(occurrences) if isinstance(occurrences, list) else 0
        print("  %-34s %d occurrence(s)  %s"
              % (entry.get("id", "?"), count, ", ".join(bound_tests(entry)) or "(no test)"),
              file=stream)
    for problem in found:
        print("  PROBLEM: %s" % problem, file=stream)
    if found:
        print("  %d problem(s): an error without a repeated occurrence and a "
              "test that exists is a note, not a register entry" % len(found),
              file=stream)
        return 1
    print("  every entry names a repeated occurrence and a test that is in the tree",
          file=stream)
    return 0


# ---------------------------------------------------------------- self-test

def _registry(**overrides):
    entry = {
        "id": "an-example-error",
        "summary": "something came back",
        "guard": "the test asserts the behaviour that came back",
        "occurrences": [
            {"id": "first-telling", "date": "2026-12-18",
             "evidence": "docs/guide.md", "note": "first"},
            {"id": "second-telling", "date": "2026-12-19",
             "evidence": "https://example.invalid/pr/1", "note": "second"},
        ],
        "test": "tests/test_live.py::test_a_method",
    }
    entry.update(overrides)
    return {"version": 1, "errors": [entry]}


def self_test():
    import tempfile

    scratch = tempfile.mkdtemp(prefix="recurring-errors-selftest-")
    os.makedirs(os.path.join(scratch, "docs"))
    os.makedirs(os.path.join(scratch, "tests"))
    with open(os.path.join(scratch, "docs", "guide.md"), "w", encoding="utf-8") as handle:
        handle.write("# guide\n")
    with open(os.path.join(scratch, "tests", "test_documented.py"), "w",
              encoding="utf-8") as handle:
        handle.write('"""Example:\n\ndef test_ghost():\n    pass\n"""\n')
    with open(os.path.join(scratch, "tests", "test_lookalike.py"), "w",
              encoding="utf-8") as handle:
        handle.write("class OrdinaryTestCase:\n    pass\n\n\n"
                     "class T(OrdinaryTestCase):\n"
                     "    def test_ghost(self):\n        pass\n")
    with open(os.path.join(scratch, "tests", "test_submodule.py"), "w",
              encoding="utf-8") as handle:
        handle.write("import unittest.case\n\n\n"
                     "class T(unittest.case.TestCase):\n"
                     "    def test_submodule(self):\n        pass\n")
    with open(os.path.join(scratch, "tests", "test_module_alias.py"), "w",
              encoding="utf-8") as handle:
        handle.write("import unittest as ut\n\n\nclass T(ut.TestCase):\n"
                     "    def test_aliased(self):\n        pass\n")
    with open(os.path.join(scratch, "tests", "test_dotted.py"), "w",
              encoding="utf-8") as handle:
        handle.write("import unittest\n\n\nclass T(unittest.case.TestCase):\n"
                     "    def test_dotted(self):\n        pass\n")
    with open(os.path.join(scratch, "tests", "test_renamed.py"), "w",
              encoding="utf-8") as handle:
        handle.write("from unittest import TestCase as Case\n\n\n"
                     "class T(Case):\n    def test_renamed(self):\n        pass\n")
    with open(os.path.join(scratch, "tests", "test_plain_class.py"), "w",
              encoding="utf-8") as handle:
        handle.write("class T:\n    def test_ghost(self):\n        pass\n")
    with open(os.path.join(scratch, "tests", "test_async_class.py"), "w",
              encoding="utf-8") as handle:
        handle.write("import unittest\n\n\nclass T(unittest.TestCase):\n"
                     "    async def test_ghost(self):\n        pass\n")
    os.makedirs(os.path.join(scratch, "checks"))
    with open(os.path.join(scratch, "checks", "test_ghost.py"), "w",
              encoding="utf-8") as handle:
        handle.write("def test_ghost():\n    pass\n")
    with open(os.path.join(scratch, "tests", "test_live.py"), "w",
              encoding="utf-8") as handle:
        handle.write("import unittest\n\n\nclass T(unittest.TestCase):\n"
                     "    def test_a_method(self):\n        pass\n"
                     "    def test_another_method(self):\n        pass\n")

    cases = [
        ("a healthy registry", _registry(), 0),
        ("one occurrence only", _registry(occurrences=[
            {"date": "2026-12-19", "evidence": "docs/guide.md", "note": "once"}]), 1),
        ("a test file that is gone", _registry(test="tests/test_gone.py::test_a_method"), 1),
        ("a test name that is not in the file", _registry(
            test="tests/test_live.py::test_never_written"), 1),
        # البند اللي حرسه أكتر من اختبار بيربطهم كلهم؛ لو واحد منهم بس مش
        # موجود، الفحص بيسقط - وإلا النص بيدّعي حرس على عيلة ناقصة.
        ("a list of tests where one is missing", _registry(test=[
            "tests/test_live.py::test_a_method",
            "tests/test_live.py::test_never_written"]), 1),
        ("a list of tests that all exist", _registry(test=[
            "tests/test_live.py::test_a_method",
            "tests/test_live.py::test_another_method"]), 0),
        ("an empty list of tests", _registry(test=[]), 1),
        ("no test at all", _registry(test=""), 1),
        ("evidence that is not in the tree", _registry(occurrences=[
            {"date": "2026-12-18", "evidence": "docs/missing.md", "note": "a"},
            {"date": "2026-12-19", "evidence": "docs/missing.md", "note": "b"}]), 1),
        ("no guard", _registry(guard=""), 1),
        ("the same occurrence written twice", _registry(occurrences=[
            {"date": "2026-12-19", "evidence": "docs/guide.md", "note": "once"},
            {"date": "2026-12-19", "evidence": "docs/guide.md", "note": "again"}]), 1),
        ("a file named with no test in it", _registry(test="tests/test_live.py"), 1),
        ("two evidence references to one occurrence", _registry(occurrences=[
            {"id": "one-happening", "date": "2026-12-18",
             "evidence": "docs/guide.md", "note": "seen in the doc"},
            {"id": "one-happening", "date": "2026-12-18",
             "evidence": "https://example.invalid/pr/1", "note": "seen in the PR"}]),
         1),
        ("an occurrence whose id is false", _registry(occurrences=[
            {"id": False, "date": "2026-12-18", "evidence": "docs/guide.md",
             "note": "a"},
            {"id": "second-telling", "date": "2026-12-19",
             "evidence": "https://example.invalid/pr/1", "note": "b"}]), 1),
        ("an occurrence whose id is an empty list", _registry(occurrences=[
            {"id": [], "date": "2026-12-18", "evidence": "docs/guide.md",
             "note": "a"},
            {"id": "second-telling", "date": "2026-12-19",
             "evidence": "https://example.invalid/pr/1", "note": "b"}]), 1),
        ("a class whose base only looks like TestCase", _registry(
            test="tests/test_lookalike.py::test_ghost"), 1),
        ("unittest.case imported without an alias", _registry(
            test="tests/test_submodule.py::test_submodule"), 0),
        ("unittest imported under another module name", _registry(
            test="tests/test_module_alias.py::test_aliased"), 0),
        ("unittest.case.TestCase written in full", _registry(
            test="tests/test_dotted.py::test_dotted"), 0),
        ("TestCase imported under another name", _registry(
            test="tests/test_renamed.py::test_renamed"), 0),
        ("a test that is a method of a plain class", _registry(
            test="tests/test_plain_class.py::test_ghost"), 1),
        ("a test that is an async class method", _registry(
            test="tests/test_async_class.py::test_ghost"), 1),
        ("a test defined only inside a docstring", _registry(
            test="tests/test_documented.py::test_ghost"), 1),
        ("an occurrence whose id is null", _registry(occurrences=[
            {"id": None, "date": "2026-12-18", "evidence": "docs/guide.md",
             "note": "a"},
            {"id": "second-telling", "date": "2026-12-19",
             "evidence": "https://example.invalid/pr/1", "note": "b"}]), 1),
        ("an occurrence whose note is null", _registry(occurrences=[
            {"id": "first-telling", "date": "2026-12-18",
             "evidence": "docs/guide.md", "note": None},
            {"id": "second-telling", "date": "2026-12-19",
             "evidence": "https://example.invalid/pr/1", "note": "b"}]), 1),
        ("an occurrence with no id", _registry(occurrences=[
            {"id": "", "date": "2026-12-18", "evidence": "docs/guide.md",
             "note": "a"},
            {"id": "second-telling", "date": "2026-12-19",
             "evidence": "https://example.invalid/pr/1", "note": "b"}]), 1),
        ("a test the runner never collects", _registry(
            test="checks/test_ghost.py::test_ghost"), 1),
        ("a date that is not a calendar date", _registry(occurrences=[
            {"date": "2026-02-31", "evidence": "docs/guide.md", "note": "a"},
            {"date": "2026-12-19", "evidence": "docs/guide.md", "note": "b"}]), 1),
        ("no entries", {"version": 1, "errors": []}, 1),
    ]
    failures = 0
    print("self-test: the register must refuse an entry it cannot vouch for")
    for name, registry, want in cases:
        path = os.path.join(scratch, "registry.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(registry, handle)
        code = report(path, scratch, stream=open(os.devnull, "w"))
        verdict = "PASS" if code == want else "FAIL"
        if code != want:
            failures += 1
        print("SELF-TEST %s: %s -> exit %d (wanted %d)"
              % (verdict, name, code, want))
    print("self-test: %d case(s), %d failure(s)" % (len(cases), failures))
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))), help="the tree to read")
    parser.add_argument("--registry", default=DEFAULT_REGISTRY,
                        help="the register, relative to --root")
    parser.add_argument("--self-test", action="store_true",
                        help="prove the register refuses an entry without a test")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    return report(args.registry, args.root)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
