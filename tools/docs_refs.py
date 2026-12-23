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
import ast
import os
import pathlib
import re
import sys

PATH_RE = re.compile(r"(?<![\w/.-])((?:tests|tools|docs|subflow_qt|bench|e2e|preview-e2e)"
                     r"/[A-Za-z0-9_./-]+\.(?:py|md|txt|json|yml|yaml))")
MODULE_RE = re.compile(r"(?<![\w./-])(test_[A-Za-z0-9_]+\.py)")
NAME_RE = re.compile(r"(?<![\w.])(test_[A-Za-z0-9_]+)(?![\w.*])")
# الزوج المكتوب صريح: المسار والاسم ورا بعض بـ::. ده اللي بيتفحص كزوج،
# مش كل ملف مذكور في الفقرة.
PAIR_RE = re.compile(r"([A-Za-z0-9_][A-Za-z0-9_./-]*\.py)::(test_[A-Za-z0-9_]+)")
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


def collected_by_runner(root, path):
    """هل الـrunner بيقرا الملف ده أصلًا؟ tests/**/test_*.py بس."""
    relative = os.path.relpath(path, root).replace(os.sep, "/")
    parts = relative.split("/")
    if len(parts) < 2 or parts[0] != "tests":
        return False
    name = parts[-1]
    return name.startswith("test_") and name.endswith(".py")


def inventory(root):
    """أسماء الاختبارات وملفات الاختبار اللي في الشجرة، مرة واحدة."""
    methods = set()
    modules = set()
    for path in walk(root):
        # الـrunner بيجمع tests/**/test_*.py بس. دالة helper اسمها test_*
        # في ملف برّه المجلد ده مش اختبار، ومش بتصلّح إحالة في الوثائق.
        if not collected_by_runner(root, path):
            continue
        name = os.path.basename(path)
        if name.startswith("test_") and os.sep + "tests" + os.sep in path + os.sep:
            # الاسم بالامتداد وبلا امتداد: الوثائق بتحيل على الاتنين
            # (`tests/test_qt.py` كمسار، و`test_editor_rows` كاسم ملف).
            modules.add(name)
            modules.add(name[:-3])
        # نفس قاعدة definitions(): الـAST بيسأل عن دوال حقيقية، والنص كان
        # بيقبل `def test_x` مكتوب جوه توثيق أو تعليق.
        methods |= definitions(path)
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


def definitions(path):
    """أسماء الاختبارات اللي الـrunner بيجمعها من ملف اختبار واحد، من الـAST."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            source = handle.read()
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


def _owner(name, root):
    """أي ملف اختبار فيه الدالة دي — للرسالة بس."""
    found = []
    for path in sorted(pathlib.Path(root).rglob("test_*.py")):
        if "__pycache__" in path.parts:
            continue
        if name in definitions(str(path)):
            found.append(path.relative_to(root).as_posix())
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
    """(الأسماء المستثناة، السبب) من العلامة، أو None.

    الشكل: not-in-tree: <اسم>[, <اسم>...] | <سبب مكتوب>
    العلامة بتستثني الإحالات اللي بتسميها بالظبط، مش الفقرة كلها: أي إحالة
    تانية معطوبة في نفس الفقرة بتفضل تفشل.
    """
    if path.endswith(".md"):
        match = MD_MARKER.search(line)
    else:
        match = TXT_MARKER.search(line)
    if not match:
        return None
    body = match.group(1).strip()
    names, separator, reason = body.partition("|")
    tokens = [token.strip() for token in names.split(",") if token.strip()]
    return tokens, (reason.strip() if separator else "")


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


def block_problems(relative, block, root, methods, modules, pairs=()):
    """مشاكل بلوك واحد: إحالة ميتة، أو اسم اختبار منسوب لملف مش فيه.

    pairs هي الأزواج المكتوبة صريح `path::test_name`: دي بتتفحص كأزواج، والملف
    اللي جانبها هو اللي لازم يكون فيه الاسم — مش أي ملف تاني في الفقرة.
    """
    paired = set()
    for number, path, name in pairs:
        full = os.path.join(root, path)
        if not os.path.isfile(full):
            continue
        if not collected_by_runner(root, full):
            # ملف برّه tests/**/test_*.py: الـrunner مش بيقراه، فالإحالة عليه
            # ميتة حتى لو الاسم موجود في اختبار حقيقي في مكان تاني.
            paired.add(name)
            block.append((number, "test",
                          "%s is written with %s, which the test runner never "
                          "collects (tests/**/test_*.py)" % (name, path), False))
            continue
        paired.add(name)
        if name in definitions(os.path.join(root, path)):
            continue
        where = _owner(name, root)
        block.append((number, "test",
                      "%s is written with %s, but %s has no %s%s" % (
                          name, path, path, name,
                          (" (it is in %s)" % ", ".join(where))
                          if where else ""), False))
    found = []
    for number, kind, token, exists in block:
        if not exists:
            found.append((number, token, "%s %s" % (
                {"path": "path", "module": "test file", "test": "test name"}[kind],
                token)))
    # الزوج هو اللي بيتفحص: الملف المذكور جانب الاسم لازم يكون هو اللي فيه
    # الاختبار. الفحص على مستوى الفقرة كان بيسيب ثغرة: لو الفقرة ذكرت الملف
    # الصح في مكان تاني، الإحالة الغلط بتعدّي. سياق الفقرة بيستخدم بس لما
    # مفيش ملف جانب الاسم، وبيتسمّى في الرسالة عشان يبان إنه استنتاج.
    def is_test_file(kind, token, exists):
        if kind == "path":
            return token.startswith("tests/") and token.endswith(".py")
        if kind == "module":
            return exists and ("tests/" + token) in modules
        return False

    lines = {}
    for number, kind, token, exists in block:
        lines.setdefault(number, []).append((kind, token, exists))
    # الملفات اللي داخلة في زوج مكتوب بتاعة الزوج، ومش بيتحمّل عليها اسم
    # تاني في نفس السطر: الزوج بيتقيّم لوحده، والاسم اللي براه بيدور على
    # مسار مكتوب معاه هو، وإلا مكانش على حد.
    pair_paths = {path for _number, path, _name in pairs}
    named = [token for number in sorted(lines)
             for kind, token, ok in lines[number]
             if is_test_file(kind, token, ok) and token not in pair_paths]
    if named:
        preceding = None
        for number in sorted(lines):
            here = [token for kind, token, ok in lines[number]
                    if is_test_file(kind, token, ok) and token not in pair_paths]
            for kind, token, exists in lines[number]:
                if kind != "test" or not exists or token in modules:
                    continue
                if token in paired:
                    # اتفحص كزوج مكتوب، والزوج هو الأدق
                    continue
                candidates = here or ([preceding] if preceding else named)
                if not candidates:
                    # مفيش ملف مكتوب مع الاسم ولا ملف تاني في الفقرة: مفيش
                    # ادعاء ننسبه، وممنوع نحمّله على ملف الزوج.
                    continue
                holders = {candidate: definitions(os.path.join(root, candidate))
                           for candidate in candidates}
                if any(token in names for names in holders.values()):
                    continue
                where = _owner(token, root)
                found.append((number, token,
                              "test name %s is attributed to %s but is not "
                              "defined there%s" % (
                                  token, " or ".join(candidates),
                                  (" (it is in %s)" % ", ".join(where))
                                  if where else "")))
            if here:
                preceding = here[-1]
    return found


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
            pairs = []
            for number, line in block:
                if in_allowlist and not REASON_LINE.match(line):
                    continue
                if reason is None:
                    reason = marker_of(line, path)
                for kind, token, exists in references(line, root, methods, modules):
                    found.append((number, kind, token, exists))
                for match in PAIR_RE.finditer(line):
                    pairs.append((number, match.group(1), match.group(2)))
            if not found:
                continue
            checked += len(found)
            problems = block_problems(relative, found, root, methods, modules,
                                      pairs)
            flat = [(kind, token, exists) for _number, kind, token, exists in found]
            if reason is not None:
                tokens, why = reason
                label = "%s | %s" % (", ".join(tokens), why or "(no reason)")
                if not why:
                    dead.append((relative, block[0][0],
                                 "the not-in-tree marker has no reason after the "
                                 "'|'"))
                mentioned = {token for _kind, token, _exists in flat}
                for token in tokens:
                    if token not in mentioned:
                        dead.append((relative, block[0][0],
                                     "the not-in-tree marker names %s, which this "
                                     "paragraph does not mention" % token))
                exempt.append((relative, block[0][0], flat, label))
                # أي إحالة معطوبة مش مستثناة بالاسم بتفضل تفشل
                for number, token, what in problems:
                    if token in tokens:
                        continue
                    dead.append((relative, number, what))
                # العلامة قديمة لو أي اسم فيها رجع للشجرة، مش بس لو كلهم
                # رجعوا: علامة بتسمّي أكتر من إحالة لازم تتشال كلها مع بعض.
                returned = [token for _kind, token, exists in flat
                            if token in tokens and exists]
                if returned:
                    stale.append((relative, block[0][0], flat, label))
                continue
            for number, _token, what in problems:
                dead.append((relative, number, what))
    return dead, exempt, stale, files, checked


def report(root=".", stream=None):
    stream = stream or sys.stdout
    dead, exempt, stale, files, checked = scan(root)
    print("docs references: %d file(s), %d reference(s) checked"
          % (len(files), checked), file=stream)
    # شجرة مفيش فيها ولا إحالة مش شجرة سليمة: دي شجرة البوّابة ما شافتهاش.
    # من غير السطر ده، "every reference resolves" بتتطبع على شجرة صفر
    # إحالات، فالفرق بين "مفيش حاجة تتفحص" و"كل حاجة اتفحصت وسليمة" بيضيع.
    if not checked:
        print("  NOTHING CHECKED: %d file(s) were read and not one reference in "
              "them was readable as a test path or a test name, so this run "
              "proves nothing" % len(files), file=stream)
        return 1
    for path, number, what in dead:
        if " is attributed to " in what or what.startswith("the not-in-tree marker"):
            print("  DEAD %s:%d  %s" % (path, number, what), file=stream)
        else:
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
        nonlocal failures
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
               "`tests/test_gone.py` was deleted <!-- not-in-tree: "
               "tests/test_gone.py | removed in the page-suite retirement -->\n")

    def add_marked_without_reason(scratch):
        _write(scratch, "docs/guide.md",
               "`tests/test_gone.py` was deleted <!-- not-in-tree: "
               "tests/test_gone.py -->\n")

    def add_marker_that_exempts_only_one(scratch):
        # العلامة بتستثني الاسم اللي فيها بس؛ الإحالة التانية في نفس الفقرة بتفشل
        _write(scratch, "docs/guide.md",
               "`tests/test_gone.py` and `tests/test_also_gone.py` went "
               "<!-- not-in-tree: tests/test_gone.py | removed with the page "
               "suite -->\n")

    def add_wrong_pair(scratch):
        # الزوج المكتوب صريح هو اللي بيتفحص: الاسم في ملف تاني مذكور في نفس
        # الفقرة مش بيصلّح الزوج الغلط.
        _write(scratch, "tests/test_other.py", "def test_moved():\n    pass\n")
        _write(scratch, "docs/guide.md",
               "`tests/test_live.py::test_moved` used to live in "
               "`tests/test_other.py`\n")

    def add_right_pair(scratch):
        _write(scratch, "tests/test_other.py", "def test_moved():\n    pass\n")
        _write(scratch, "docs/guide.md",
               "`tests/test_other.py::test_moved` is the test, and "
               "`tests/test_live.py` is another file\n")

    def add_pair_plus_foreign_name(scratch):
        # زوج صح، وبعده اسم اختبار موجود في ملف تاني: الاسم ده مش على الزوج
        _write(scratch, "tests/test_other.py", "def test_other_name():\n    pass\n")
        _write(scratch, "docs/guide.md",
               "`tests/test_live.py::test_a_method` is the test, and "
               "`test_other_name` is another one\n")

    def add_lookalike_base(scratch):
        # أب عادي اسمه OrdinaryTestCase: اسمه بيوحي، مش وراثة
        _write(scratch, "tests/test_lookalike.py",
               "class OrdinaryTestCase:\n    pass\n\n\n"
               "class T(OrdinaryTestCase):\n    def test_ghost(self):\n        pass\n")
        _write(scratch, "docs/guide.md", "see `test_ghost`\n")

    def add_submodule_import_base(scratch):
        # import unittest.case من غير as ثم unittest.case.TestCase
        _write(scratch, "tests/test_submodule.py",
               "import unittest.case\n\n\n"
               "class T(unittest.case.TestCase):\n    def test_submodule(self):\n        pass\n")
        _write(scratch, "docs/guide.md", "see `test_submodule`\n")

    def add_module_alias_base(scratch):
        # import unittest as ut ثم ut.TestCase
        _write(scratch, "tests/test_module_alias.py",
               "import unittest as ut\n\n\n"
               "class T(ut.TestCase):\n    def test_aliased(self):\n        pass\n")
        _write(scratch, "docs/guide.md", "see `test_aliased`\n")

    def add_dotted_base(scratch):
        # unittest.case.TestCase بالنقطة: وراثة حقيقية
        _write(scratch, "tests/test_dotted.py",
               "import unittest\n\n\n"
               "class T(unittest.case.TestCase):\n    def test_dotted(self):\n        pass\n")
        _write(scratch, "docs/guide.md", "see `test_dotted`\n")

    def add_renamed_base(scratch):
        # TestCase مستورد باسم Case: وراثة حقيقية
        _write(scratch, "tests/test_renamed.py",
               "from unittest import TestCase as Case\n\n\n"
               "class T(Case):\n    def test_renamed(self):\n        pass\n")
        _write(scratch, "docs/guide.md", "see `test_renamed`\n")

    def add_pair_to_helper(scratch):
        # زوج صريح لملف helper برّه tests
        _write(scratch, "subflow_qt/helpers.py",
               "def test_helper():\n    pass\n")
        _write(scratch, "docs/guide.md",
               "see `subflow_qt/helpers.py::test_helper`\n")

    def add_plain_class_test(scratch):
        # class عادي مش TestCase: الـrunner بيرفض طرقه
        _write(scratch, "tests/test_plain_class.py",
               "class T:\n    def test_ghost(self):\n        pass\n")
        _write(scratch, "docs/guide.md", "see `test_ghost`\n")

    def add_helper_outside_tests(scratch):
        # دالة helper اسمها test_* برّه مجلد الاختبارات
        _write(scratch, "subflow_qt/helpers.py",
               "def test_looks_like_one():\n    pass\n")
        _write(scratch, "docs/guide.md", "see `test_looks_like_one`\n")

    def add_async_class_test(scratch):
        # طريقة async جوه class: الـrunner بيرفضها، فالإحالة عليها ميتة
        _write(scratch, "tests/test_async_class.py",
               "import unittest\n\n\nclass T(unittest.TestCase):\n"
               "    async def test_ghost(self):\n        pass\n")
        _write(scratch, "docs/guide.md", "see `test_ghost`\n")

    def add_docstring_test(scratch):
        # تعريف شكلي جوه نص توثيقي: الـrunner مش بيجمعه، فالإحالة عليه ميتة
        _write(scratch, "tests/test_documented.py",
               '"""Example:\n\ndef test_ghost():\n    pass\n"""\n')
        _write(scratch, "docs/guide.md", "see `test_ghost`\n")

    def add_stale_marker(scratch):
        _write(scratch, "docs/guide.md",
               "`tests/test_live.py` exists <!-- not-in-tree: tests/test_live.py "
               "| no reason at all -->\n")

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
               "# not-in-tree: tests/test_gone.py | this reason is about the "
               "deletion itself\n")

    def add_wrong_attribution(scratch):
        # الاسم موجود في الشجرة، بس مش في الملف اللي الفقرة سمّته
        _write(scratch, "tests/test_other.py",
               "import unittest\n\n\nclass T(unittest.TestCase):\n"
               "    def test_somewhere_else(self):\n        pass\n")
        _write(scratch, "docs/guide.md",
               "see `tests/test_live.py` and `test_somewhere_else`\n")

    cases_setup = [
        ("a dead file path", add_dead_path, 1),
        ("a test attributed to the wrong file", add_wrong_attribution, 1),
        ("a dead test name", add_dead_name, 1),
        ("a test name that exists only inside a docstring", add_docstring_test, 1),
        ("a test name that is an async class method", add_async_class_test, 1),
        ("a test name that is a method of a plain class", add_plain_class_test, 1),
        ("a class whose base only looks like TestCase", add_lookalike_base, 1),
        ("TestCase imported under another name", add_renamed_base, 0),
        ("unittest.case.TestCase written in full", add_dotted_base, 0),
        ("unittest imported under another module name", add_module_alias_base, 0),
        ("unittest.case imported without an alias", add_submodule_import_base, 0),
        ("a written pair pointing at a helper outside tests", add_pair_to_helper, 1),
        ("a test_* helper outside the tests tree", add_helper_outside_tests, 1),
        ("a written pair whose file does not hold the name", add_wrong_pair, 1),
        ("a written pair that is right, with another file named", add_right_pair, 0),
        ("a right pair followed by a name that lives elsewhere",
         add_pair_plus_foreign_name, 0),
        ("a dead reference marked as history", add_marked, 0),
        ("a marker on something that exists", add_stale_marker, 1),
        ("a marker with no reason", add_marked_without_reason, 1),
        ("a marker that exempts only the name it carries",
         add_marker_that_exempts_only_one, 1),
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
