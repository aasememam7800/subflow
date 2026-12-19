#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوّابة إحالات الوثائق: كل مسار اختبار وكل اسم اختبار مذكور في الوثائق موجود فعلًا.

المشكلة اللي البوّابة دي اتعملت عشانها: كوميت وثائق عدّل مسارات وأسماء اختبارات،
وفضلت أربع إحالات قديمة غلط في docs/. مفيش فحص بيلقط ده: الوثيقة بتقرا كأنها
دقيقة، واللي بيدور على الاختبار اللي بيتكلم عنه بيدور على ملف مش موجود. نفس
الحكاية حصلت قبل كده في allowlist: سبب مكتوب بإحالة على `tests/test_qt_drop.py`
والملف ده مش في الشجرة أصلًا.

القاعدة هنا:
- الملفات اللي بتتقرا: docs/**/*.md، وملفات الجذر (*.md وREADME*)، وtools/*allowlist*.txt
  (فيها reason: بس).
- كل مسار ملف اختبار (tests/... أو test_x.py) مذكور لازم يكون موجود.
- كل اسم اختبار (test_x) لازم يكون دالة test_* في الشجرة أو اسم ملف اختبار.
- الوثيقة اللي بتحكي تاريخ (ملف اتشال، اختبار اتمسح) لازم تقول كده بعلامة
  صريحة: `<!-- not-in-tree: السبب -->` في markdown، أو `# not-in-tree: السبب`
  في ملفات الـallowlist. والعلامة نفسها بتتفحص: لو الحاجة اللي marked اتوجدت
  تاني، العلامة بقت قديمة والبوّابة بتفشل.
- في ملفات الـallowlist بيتفحص `reason:` بس. سطر `module:`/`name:` بيعرّف
  الحاجة اللي اتشالت، فغيابه هو الموضوع، مش إحالة ميتة.

كل سطر معاه علامة بيتطبع في المخرجات، فمفيش علامة بتشتغل في السر.

الاستخدام:
    python tools/docs_refs.py
    python tools/docs_refs.py --root .
    python tools/docs_refs.py --self-test
"""
import argparse
import os
import re
import sys

PATH_RE = re.compile(r"(?<![\w/.-])((?:tests|tools|docs|subflow_qt|bench|e2e|preview-e2e)"
                     r"/[A-Za-z0-9_./-]+\.(?:py|md|txt|json|yml|yaml))")
MODULE_RE = re.compile(r"(?<![\w./-])(test_[A-Za-z0-9_]+\.py)")
NAME_RE = re.compile(r"(?<![\w.])(test_[A-Za-z0-9_]+)(?![\w.*])")
MD_MARKER = re.compile(r"<!--\s*not-in-tree:\s*(.*?)\s*-->")
TXT_MARKER = re.compile(r"#\s*not-in-tree:\s*(.*)$")
REASON_LINE = re.compile(r"^\s*reason\s*:", re.IGNORECASE)


def walk(root):
    """كل الملفات اللي البوّابة بتقراها، بلا .git ولا __pycache__."""
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__",
                                                      "node_modules", ".venv"))
        for name in sorted(names):
            yield os.path.join(base, name)


def inventory(root):
    """أسماء الاختبارات وملفات الاختبار اللي في الشجرة، مرة واحدة."""
    methods = set()
    modules = set()
    for path in walk(root):
        if not path.endswith(".py"):
            continue
        name = os.path.basename(path)
        if name.startswith("test_") and os.sep + "tests" + os.sep in path + os.sep:
            # الاسم بالامتداد وبلا امتداد: الوثائق بتحيل على الاتنين
            # (`tests/test_qt.py` كمسار، و`test_editor_rows` كاسم ملف).
            modules.add(name)
            modules.add(name[:-3])
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        for match in re.finditer(r"^\s*(?:async\s+)?def\s+(test_[A-Za-z0-9_]+)\s*\(",
                                 text, re.MULTILINE):
            methods.add(match.group(1))
    return methods, modules


def targets(root):
    """الوثائق: docs/**/*.md، وملفات الجذر (*.md وREADME*)، وtools/*allowlist*.txt."""
    found = []
    # ملفات الجذر: README ووصف البناء والوثائق اللي جنب الكود. الإحالة الغلط
    # بتتكتب في المكان اللي الناس بتقرا فيه الأول، مش في docs بس.
    try:
        for name in sorted(os.listdir(root)):
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            if name.lower().startswith("readme") and name.endswith((".md", ".txt")):
                found.append(path)
            elif name.endswith(".md"):
                found.append(path)
    except OSError:
        pass
    docs = os.path.join(root, "docs")
    for base, dirs, names in os.walk(docs):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__"))
        for name in sorted(names):
            if name.endswith(".md"):
                found.append(os.path.join(base, name))
    tools = os.path.join(root, "tools")
    if os.path.isdir(tools):
        for name in sorted(os.listdir(tools)):
            if name.endswith(".txt") and "allowlist" in name:
                found.append(os.path.join(tools, name))
    return found


def references(line, root, methods, modules):
    """الإحالات في سطر واحد: (النوع، الاسم) لكل حاجة بتشاور على الشجرة."""
    found = []
    working = line
    for match in PATH_RE.finditer(working):
        token = match.group(1)
        found.append(("path", token, os.path.exists(os.path.join(root, token))))
    working = PATH_RE.sub(lambda m: " " * len(m.group(0)), working)
    for match in MODULE_RE.finditer(working):
        token = match.group(1)
        found.append(("module", token, token in modules))
    working = MODULE_RE.sub(lambda m: " " * len(m.group(0)), working)
    for match in NAME_RE.finditer(working):
        token = match.group(1)
        found.append(("test", token, token in methods or token in modules))
    return found


def marker_of(line, path):
    if path.endswith(".md"):
        match = MD_MARKER.search(line)
    else:
        match = TXT_MARKER.search(line)
    return match.group(1).strip() if match else None


def blocks(lines):
    """فقرات: بلوكات متصلة من سطور غير فاضية، بأرقام سطورها.

    العلامة بتتكتب مرة واحدة في الفقرة اللي بتحكي تاريخ، مش في كل سطر: فقرة
    كاملة هي الوحدة اللي القارئ بيقراها كلام واحد.
    """
    block = []
    for number, line in enumerate(lines, start=1):
        if line.strip():
            block.append((number, line))
        elif block:
            yield block
            block = []
    if block:
        yield block


def scan(root="."):
    """(dead, exempt, stale, files, checked) — الحساب كله في دالة واحدة تتختبر."""
    methods, modules = inventory(root)
    dead = []
    exempt = []
    stale = []
    files = targets(root)
    checked = 0
    for path in files:
        relative = os.path.relpath(path, root).replace(os.sep, "/")
        in_allowlist = relative.startswith("tools/")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                lines = handle.read().splitlines()
        except OSError as error:
            dead.append((relative, 0, "cannot read the file: %s" % error))
            continue
        for block in blocks(lines):
            found = []
            reason = None
            for number, line in block:
                if in_allowlist and not REASON_LINE.match(line):
                    continue
                if reason is None:
                    reason = marker_of(line, path)
                for kind, token, exists in references(line, root, methods, modules):
                    found.append((number, kind, token, exists))
            if not found:
                continue
            checked += len(found)
            if reason is not None:
                flat = [(kind, token, exists) for _number, kind, token, exists in found]
                exempt.append((relative, block[0][0], flat, reason))
                if all(exists for _kind, _token, exists in flat):
                    stale.append((relative, block[0][0], flat, reason))
                continue
            for number, kind, token, exists in found:
                if not exists:
                    dead.append((relative, number, "%s %s" % (
                        {"path": "path", "module": "test file", "test": "test name"}[kind],
                        token)))
    return dead, exempt, stale, files, checked


def report(root=".", stream=None):
    stream = stream or sys.stdout
    dead, exempt, stale, files, checked = scan(root)
    print("docs references: %d file(s), %d reference(s) checked"
          % (len(files), checked), file=stream)
    for path, number, what in dead:
        print("  DEAD %s:%d  %s is not in the tree" % (path, number, what),
              file=stream)
    if exempt:
        print("  declared not in the tree (%d line(s), printed so a marker is "
              "never silent):" % len(exempt), file=stream)
        for path, number, found, reason in exempt:
            names = ", ".join(dict.fromkeys(token for _kind, token, _exists in found))
            print("    %s:%d  %s  -- %s" % (path, number, names, reason),
                  file=stream)
    for path, number, found, reason in stale:
        names = ", ".join(dict.fromkeys(token for _kind, token, _exists in found))
        print("  STALE MARKER %s:%d  %s exists, but the line is marked "
              "not-in-tree (%s)" % (path, number, names, reason), file=stream)
    if dead or stale:
        print("  %d dead reference(s), %d stale marker(s)"
              % (len(dead), len(stale)), file=stream)
        return 1
    print("  every reference resolves", file=stream)
    return 0


# ---------------------------------------------------------------- self-test

def _write(root, relative, text):
    path = os.path.join(root, relative)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def self_test():
    """شجرة صغيرة بحالات مكسورة وسليمة، وكل حالة بتتأكد لوحدها."""
    import tempfile

    failures = 0
    cases = []

    def case(name, setup, want):
        scratch = tempfile.mkdtemp(prefix="docs-refs-selftest-")
        _write(scratch, "tests/test_live.py",
               "import unittest\n\n\nclass T(unittest.TestCase):\n"
               "    def test_a_method(self):\n        pass\n")
        _write(scratch, "tools/some_allowlist.txt", "# nothing yet\n")
        _write(scratch, "docs/guide.md", "see `tests/test_live.py` and "
                                         "`test_a_method`\n")
        setup(scratch)
        code = report(scratch, stream=open(os.devnull, "w"))
        verdict = "PASS" if code == want else "FAIL"
        if code != want:
            failures += 1
        print("SELF-TEST %s: %s -> exit %d (wanted %d)"
              % (verdict, name, code, want))
        print("")
        cases.append(name)

    def add_dead_path(scratch):
        _write(scratch, "docs/guide.md", "see `tests/test_gone.py`\n")

    def add_dead_name(scratch):
        _write(scratch, "docs/guide.md", "see `test_never_written`\n")

    def add_marked(scratch):
        _write(scratch, "docs/guide.md",
               "`tests/test_gone.py` was deleted <!-- not-in-tree: removed in "
               "the page-suite retirement -->\n")

    def add_stale_marker(scratch):
        _write(scratch, "docs/guide.md",
               "`tests/test_live.py` exists <!-- not-in-tree: no reason -->\n")

    def add_allowlist_reason(scratch):
        _write(scratch, "tools/some_allowlist.txt",
               "module: tests/test_gone.py\n"
               "reason: the tests moved to tests/test_also_gone.py\n")

    def add_allowlist_key(scratch):
        _write(scratch, "tools/some_allowlist.txt",
               "module: tests/test_gone.py\nreason: the behaviour went with it\n")

    def add_allowlist_marked(scratch):
        _write(scratch, "tools/some_allowlist.txt",
               "module: tests/test_gone.py\n"
               "reason: the old file tests/test_gone.py is gone "
               "# not-in-tree: this reason is about the deletion itself\n")

    cases_setup = [
        ("a dead file path", add_dead_path, 1),
        ("a dead test name", add_dead_name, 1),
        ("a dead reference marked as history", add_marked, 0),
        ("a marker on something that exists", add_stale_marker, 1),
        ("an allowlist reason naming a file that is gone", add_allowlist_reason, 1),
        ("an allowlist key naming the deleted module", add_allowlist_key, 0),
        ("an allowlist reason marked as history", add_allowlist_marked, 0),
    ]
    print("self-test: the gate must fail on a dead reference and pass on a marked one")
    for name, setup, want in cases_setup:
        case(name, setup, want)
    print("self-test: %d case(s), %d failure(s)" % (len(cases), failures))
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))), help="the tree to read")
    parser.add_argument("--self-test", action="store_true",
                        help="prove the gate fails on a dead reference")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    return report(args.root)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
