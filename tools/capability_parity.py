#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوّابة تكافؤ القدرات: كل حاجة main كان بيوصّلها، والفرع مش واصّلها.

المشكلة اللي البوّابة دي بتحلّها: الشل الجديد (نافذة واحدة) بدّل النافذة
القديمة، وثلاث أزرار شغّالة اختفت من غير ما أي اختبار يفشل — لأن الاختبارات
كانت بتسوق النافذة القديمة، فلما النافذة اتغيّرت الاختبارات مشيت معاها.
الاختبارات مش بتشهد على اللي اتشال، لأن اللي اتشال مش مكتوب فيها.

الحل: سطح القدرات بيتستخرج من main نفسه (مش من قائمة مكتوبة بإيد)، من
الكود اللي التطبيق فعلاً بيبنيه: عناصر التحكم اللي المستخدم بيشتغّلها
(أزرار، تشيك بوكس، قوائم، خانات) واللي متضافة فعلاً في الشاشة، ونقاط
دخول المحرك اللي الفئات المبنيّة بتناديها والاختبارات بتسوقها. الفرع
بيتقارن بـ main مثبّت، وأي قدرة main كان بيوصّلها والفرع مش واصّلها
بتفشّل البناء.

الاستخدام:
    python tools/capability_parity.py                        # الفرع الحالي ضد origin/main
    python tools/capability_parity.py --target /path/worktree
    python tools/capability_parity.py --target-ref feat/one-workspace-on-main
    python tools/capability_parity.py --markdown             # التقرير بصيغة markdown
    python tools/capability_parity.py --summary "$GITHUB_STEP_SUMMARY"

رموز الخروج: 0 = كل قدرة main كان بيوصّلها الفرع بيوصّلها (أو مكتوبة في
allowlist بقرار مكتوب)؛ 1 = فيه قدرة ضايعة أو allowlist مش مظبوط؛ 2 = الأداة
نفسها مش قادرة تقارن (ref غلط، مفيش ملفات، إلخ) — وده فشل صريح كمان، لأن
فحص مش قادر يقول قارن إيه هو نفس العطل اللي بنصلحه.
"""
import argparse
import ast
import hashlib
import collections
import datetime
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

DEFAULT_TESTS = "tests"
DEFAULT_UI_PACKAGE = "subflow_qt"
DEFAULT_ENTRY = "subflow_qt_main.py"
DEFAULT_ENGINE = "engine.py"
DEFAULT_ALLOWLIST = "tools/capability_parity_allowlist.txt"
DEFAULT_MAPPING = "docs/parity-mapping.md"

SURFACES = ("ui-control", "ui-registry", "engine")
DECISIONS = ("restore", "hold", "replaced")
NEEDS_EXPIRY = ("restore", "hold")

QT_MODULES = ("QtWidgets", "QtGui", "QtCore", "Qt")
KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")

# نوع عنصر التحكم من اسم كلاس Qt
KIND_BY_QT = {
    "QPushButton": "button", "QToolButton": "button", "QCommandLinkButton": "button",
    "QCheckBox": "check", "QRadioButton": "radio", "QComboBox": "combo",
    "QLineEdit": "input", "QSpinBox": "spin", "QDoubleSpinBox": "spin",
    "QSlider": "slider", "QDial": "slider", "QAction": "action",
    "QTabWidget": "tabs", "QTabBar": "tabs", "QMenu": "menu",
    "QListWidget": "list", "QTableWidget": "table", "QTreeWidget": "tree",
    "QTextEdit": "input", "QPlainTextEdit": "input", "QKeySequenceEdit": "input",
    "QProgressBar": "progress", "QLabel": "text", "QFrame": "container",
    "QWidget": "container", "QDialog": "container", "QMainWindow": "container",
    "QGroupBox": "container", "QScrollArea": "container", "QStackedWidget": "container",
    "QSplitter": "container", "QTextBrowser": "text",
}
# اللي المستخدم بيشتغّله فعلًا (الباقي عرض/حاوية)
OPERABLE = {"button", "check", "radio", "combo", "input", "spin", "slider",
            "action", "tabs", "menu", "list", "table", "tree"}
# نداءات بتحط العنصر في الشاشة فعلًا
LABEL_METHODS = {"setText", "setToolTip", "setPlaceholderText", "setWindowTitle",
                 "setTitle", "setIconText", "addItem", "setSuffix", "setPrefix"}
ADD_METHODS = {"addWidget", "insertWidget", "setWidget", "setCentralWidget",
               "addButton", "addAction", "setCellWidget", "addTab",
               "addToolButton", "addPermanentWidget", "addMenu", "setMenu"}

LIMITS = """\
what this check can see:
  - operable controls (buttons, checkboxes, combos, inputs, spins, sliders,
    tabs, menus, lists, tables) that main's shipped window actually builds:
    the class must be instantiated by the app (import closure from the entry
    module, then class instantiation), and the widget must be handed to a
    layout/container, so a widget built and thrown away is not counted;
  - keyed registries of such controls, one capability per key (the export
    format buttons, the editor's operation buttons, the sidebar rows);
  - engine entry points that a built class calls and main's tests drive;
  - a capability rebuilt under a new name when it keeps its translated label
    (i18n key) or its keyed row label.
what it cannot see:
  - behaviour: a control that exists but is disabled, hidden, unwired, or wired
    to something else counts as reached. "Tidy with its confirmation" is one
    capability here: the button is visible, the confirmation dialog is not;
  - text on screen that is not a control: the preservation report, a status
    line, an error message;
  - controls no shipped class builds, and controls a class builds but never
    puts on screen;
  - a capability rebuilt with a new name AND a new label: it reads as a loss
    until someone restores the old name/label or writes it into the allowlist
    with a written decision;
  - the legacy Tk window (video_clean.py / ui.py): this compares the shipped
    PySide6 window only;
  - anything at runtime: it reads source, it never launches the app."""


MAPPING_HEADING = "## The mapping the gate reads"


def parse_mapping(path):
    """Rows of the mapping table: {capability id: {status, where, test}}.

    The table is the gate's source of truth for a capability the name comparison
    cannot settle. One row per capability, four cells:

        | `ui-control:save_btn` | reached | subflow_qt/lines.py:save_btn | tests/test_editor_rows.py::test_saving_writes_the_lines |
        | `ui-control:slider`   | gap     | - | - |

    `reached` means someone named the control that carries the capability and
    the test that guards it, and both are checked. `gap` means someone decided
    there is nothing yet: that is a decision, not a failure, and the gate leaves
    it open without complaining.
    """
    problems = []
    if not os.path.exists(path):
        # A repository without a mapping table is not using one: the gate falls
        # back to the allowlist alone. Deleting the table to hide its rows is
        # covered where it can be seen - tests/test_capability_mapping.py asserts
        # the real tree has one, so its absence is a red test, not a quiet pass.
        return {}, []
    lines = open(path, encoding="utf-8").read().splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip().startswith(MAPPING_HEADING):
            start = index
            break
    if start is None:
        return {}, ["mapping table has no '%s' section" % MAPPING_HEADING]
    rows = {}
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 4:
            continue
        capability = cells[0].strip("`").strip()
        if not capability or capability == "capability" or set(capability) <= set("-: "):
            continue
        status = cells[1].lower()
        if status not in ("reached", "gap"):
            problems.append("row %s has status %r; use reached or gap"
                            % (capability, cells[1]))
            continue
        if capability in rows:
            problems.append("row %s appears more than once" % capability)
        if status == "gap" and _blank_reason(cells[3]):
            problems.append(
                "row %s is a gap with no reason written in it; a gap is a decision, "
                "and a decision nobody wrote down is the loss this gate exists to "
                "catch" % capability)
        rows[capability] = {"status": status, "where": cells[2], "test": cells[3]}
    return rows, problems


GAP_PLACEHOLDERS = {"", "-", "?", "n/a", "na", "none", "todo", "tbd", "..."}


def _blank_reason(cell):
    """A gap row's reason is a sentence, not a dash. Under four words is a placeholder."""
    text = str(cell or "").strip().strip("`").strip()
    if text.lower() in GAP_PLACEHOLDERS:
        return True
    return len(text.split()) < 4


def check_mapping(rows, lost_capabilities, root):
    """Problems the mapping table has for the capabilities the branch lost.

    One failure, and only one here: a capability derived from main that the
    branch lost and that has no row at all, because nobody has looked at it.
    What a row itself claims is validated for every row by validate_rows, which
    runs whether or not the two sides are byte-identical: a row that says
    reached is checked against the shell and the test it names, and that check
    is a real comparison even when the trees match.

    A row that says gap is never a failure.

    A row for a capability the current main never had is not one of the three.
    That row describes a surface main no longer has - the table was written
    against an older main - and it is reported as stale by stale_mapping_rows
    rather than failing the build. Failing it would mean a table written for the
    old surface blocks every pull request the moment the surface changes, which
    is not a defect in the branch under test.
    """
    problems = []
    for capability in lost_capabilities:
        if rows.get(capability["id"]) is None:
            problems.append("%s has no row in the mapping table" % capability["id"])
    return problems


def validate_rows(rows, root):
    """Every row's own claim, checked against the tree it is read in.

    A row that says reached names a control as path:symbol and a test as
    file::name, and both have to be true: the control has to appear in the file
    it names, and the test has to exist and mention the control. This runs over
    every row of the table, not only the rows of capabilities the branch lost,
    so the table is validated on its own and a run cannot report that it
    compared nothing while the table sits unchecked.

    A row that says gap is never a failure.
    """
    problems = []
    for capability_id in sorted(rows):
        row = rows[capability_id]
        if row["status"] == "gap":
            continue
        where = row["where"].strip()
        if ":" not in where:
            problems.append("%s says reached but names no control as path:symbol" % capability_id)
            continue
        path, symbol = where.rsplit(":", 1)
        source = os.path.join(root, path)
        if not os.path.exists(source):
            problems.append("%s says reached but %s does not exist" % (capability_id, path))
            continue
        if symbol not in open(source, encoding="utf-8", errors="replace").read():
            problems.append("%s says reached but %s does not appear in %s"
                            % (capability_id, symbol, path))
            continue
        test = row["test"].strip()
        if not test or test == "-":
            problems.append("%s says reached but names no test" % capability_id)
            continue
        test_file, _, test_name = test.partition("::")
        test_path = os.path.join(root, test_file)
        if not os.path.exists(test_path):
            problems.append("%s names %s, which does not exist" % (capability_id, test_file))
            continue
        body = open(test_path, encoding="utf-8", errors="replace").read()
        if test_name and ("def %s(" % test_name) not in body:
            problems.append("%s names %s, which is not defined in %s"
                            % (capability_id, test_name, test_file))
            continue
        if symbol not in body:
            problems.append("%s names %s as its guard, and that test does not mention %s"
                            % (capability_id, test_name or test_file, symbol))
            continue
    return problems


class ToolError(Exception):
    pass


# ---------------------------------------------------------------- git side


def git(repo, *args, check=True):
    out = subprocess.run(["git", "-C", repo] + list(args),
                         capture_output=True, text=True)
    if out.returncode != 0:
        if check:
            raise ToolError("git %s failed: %s" % (" ".join(args), out.stderr.strip()))
        return None
    return out.stdout


def resolve_commit(repo, ref):
    sha = git(repo, "rev-parse", "--verify", ref + "^{commit}", check=False)
    if not sha:
        raise ToolError("cannot resolve %r in %s" % (ref, repo))
    return sha.strip()


def extract_ref(repo, sha, dest):
    """Check a commit out into dest without touching any worktree."""
    data = subprocess.run(["git", "-C", repo, "archive", "--format=tar", sha],
                          capture_output=True)
    if data.returncode != 0:
        raise ToolError("git archive %s failed: %s"
                        % (sha, data.stderr.decode("utf-8", "replace").strip()))
    with tarfile.open(fileobj=io.BytesIO(data.stdout)) as tar:
        try:
            tar.extractall(dest, filter="data")
        except TypeError:               # Python < 3.12 has no filter=
            tar.extractall(dest)
    return dest


# ---------------------------------------------------------------- literals


class _Missing(object):
    def __repr__(self):
        return "<missing>"


class _SelfAttr(object):
    """`self.<attr>` inside a table of widgets (the rows of a loop)."""

    def __init__(self, attr):
        self.attr = attr

    def __repr__(self):
        return "self.%s" % self.attr


MISSING = _Missing()


def literal(node, scope=None):
    """Evaluate a constant expression, including `tr("key")` and enumerate()."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List)):
        values = [literal(item, scope) for item in node.elts]
        if any(v is MISSING for v in values):
            return MISSING
        return tuple(values) if isinstance(node, ast.Tuple) else values
    if isinstance(node, ast.Dict):
        out = {}
        for key_node, value_node in zip(node.keys, node.values):
            key = literal(key_node, scope)
            value = literal(value_node, scope)
            if key is MISSING or value is MISSING:
                return MISSING
            out[key] = value
        return out
    if isinstance(node, ast.Name):
        if scope and node.id in scope:
            return scope[node.id]
        return MISSING
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        if scope:
            return scope.get("self." + node.attr, MISSING)
        return MISSING
    if isinstance(node, ast.Call):
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if name == "tr" and node.args:
            return literal(node.args[0], scope)
        if name == "enumerate" and node.args:
            return literal(node.args[0], scope)
        if name == "items" and isinstance(node.func, ast.Attribute):
            table = literal(node.func.value, scope)
            if isinstance(table, dict):
                return tuple(table.items())
        if name == "keys" and isinstance(node.func, ast.Attribute):
            table = literal(node.func.value, scope)
            if isinstance(table, dict):
                return tuple(table.keys())
        if name == "values" and isinstance(node.func, ast.Attribute):
            table = literal(node.func.value, scope)
            if isinstance(table, dict):
                return tuple(table.values())
    if isinstance(node, ast.Subscript):
        table = literal(node.value, scope)
        index = literal(node.slice, scope)
        if isinstance(table, (tuple, list)) and isinstance(index, int):
            try:
                return table[index]
            except IndexError:
                return MISSING
        if isinstance(table, dict) and index is not MISSING:
            return table.get(index, MISSING)
    return MISSING


def shape(node, scope=None):
    """Evaluate a table, keeping its shape: leaves are values, MISSING or self.<attr>.

    `literal()` gives up on a table that holds a widget (`(("tidy", self.tidy), ...)`);
    the row loop still knows which row is which, and that is what we need to
    follow the widgets those rows build.
    """
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        if scope and ("self." + node.attr) in scope:
            return scope["self." + node.attr]
        return _SelfAttr(node.attr)
    if isinstance(node, (ast.Tuple, ast.List)):
        values = [shape(item, scope) for item in node.elts]
        return tuple(values) if isinstance(node, ast.Tuple) else values
    if isinstance(node, ast.Dict):
        out = {}
        for key_node, value_node in zip(node.keys, node.values):
            key = shape(key_node, scope)
            if isinstance(key, (_SelfAttr, _Missing)):
                return MISSING
            out[key] = shape(value_node, scope)
        return out
    if isinstance(node, ast.Call):
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if name == "enumerate" and node.args:
            table = shape(node.args[0], scope)
            if isinstance(table, (list, tuple)):
                return tuple((index, item) for index, item in enumerate(table))
            return MISSING
        if name == "tr" and node.args:
            return literal(node.args[0], scope)
        if name == "items" and isinstance(node.func, ast.Attribute):
            table = shape(node.func.value, scope)
            if isinstance(table, dict):
                return tuple(table.items())
        if name in ("keys", "values") and isinstance(node.func, ast.Attribute):
            table = shape(node.func.value, scope)
            if isinstance(table, dict):
                return tuple(table.keys()) if name == "keys" else tuple(table.values())
    if isinstance(node, ast.Subscript):
        table = shape(node.value, scope)
        if isinstance(node.slice, ast.Slice):
            if isinstance(table, (tuple, list)):
                lower = literal(node.slice.lower, scope) if node.slice.lower else None
                upper = literal(node.slice.upper, scope) if node.slice.upper else None
                lower = 0 if lower is MISSING or lower is None else lower
                upper = len(table) if upper is MISSING or upper is None else upper
                sliced = table[lower:upper]
                return tuple(sliced) if isinstance(table, tuple) else sliced
            return MISSING
        index = literal(node.slice, scope)
        if isinstance(table, (tuple, list)) and isinstance(index, int):
            try:
                return table[index]
            except IndexError:
                return MISSING
        if isinstance(table, dict) and index is not MISSING:
            return table.get(index, MISSING)
        return MISSING
    return literal(node, scope)


def bind_target(target, value):
    """Bind a loop target (possibly nested tuples) to one row."""
    if isinstance(target, ast.Name):
        return {target.id: value}
    if isinstance(target, (ast.Tuple, ast.List)):
        if not isinstance(value, (tuple, list)) or len(target.elts) != len(value):
            return None
        out = {}
        for item, item_value in zip(target.elts, value):
            sub = bind_target(item, item_value)
            if sub is None:
                return None
            out.update(sub)
        return out
    return None


def tokens_of(node, bindings):
    """Translated keys and widget label literals mentioned by one statement."""
    tokens = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == "tr":
            if sub.args:
                value = literal(sub.args[0], bindings)
                if isinstance(value, str):
                    tokens.add(value)
        if isinstance(sub, ast.Call):
            fname = sub.func.attr if isinstance(sub.func, ast.Attribute) else getattr(sub.func, "id", "")
            if fname in ("button", "label", "setText", "addItem", "setToolTip",
                         "setPlaceholderText", "setWindowTitle", "setTitle") and sub.args:
                value = literal(sub.args[0], bindings)
                if isinstance(value, str) and value.strip():
                    tokens.add(value)
        if isinstance(sub, ast.Name) and bindings:
            value = bindings.get(sub.id, None)
            if isinstance(value, str) and KEY_RE.match(value):
                tokens.add(value)
    return tokens


# ---------------------------------------------------------------- parsing


class ClassInfo(object):
    def __init__(self, module, name):
        self.module = module
        self.name = name
        self.key = "%s.%s" % (module, name)
        self.methods = set()
        self.controls = {}                                  # attr -> {"kind", "labels"}
        self.registry = collections.defaultdict(dict)       # attr -> key -> {"kind", "labels"}
        self.pages = {}                                     # attr -> class name
        self.names_used = set()
        self.called = set()
        self.refs_by_method = collections.defaultdict(set)   # method -> self.<attr> it uses
        self.inst_by_method = collections.defaultdict(set)   # method -> class names it builds
        self.calls_by_method = collections.defaultdict(set)  # method -> attribute names it calls
        self.calls_on_attr = collections.defaultdict(set)    # method -> (self.attr, called name)
        self.wired = set()                                  # attr names put on screen
        self.wired_registry = set()                         # (attr, key) put on screen
        self.label_rows = {}                                # token -> kind (loop-built controls)

    def __repr__(self):
        return "<%s>" % self.key


class ModuleInfo(object):
    def __init__(self, name, path, tree, is_package):
        self.name = name
        self.path = path
        self.tree = tree
        self.is_package = is_package
        self.imports = {}         # local -> (abs module, original name)
        self.submodules = {}      # local -> abs module
        self.consts = {}          # module level constants (and self.X class constants)
        self.classes = []
        self.module_calls = set()


def abs_module(mod, level, target):
    parts = mod.name.split(".")
    pkg = parts if mod.is_package else parts[:-1]
    if level > 1:
        pkg = pkg[:max(0, len(pkg) - (level - 1))]
    if target:
        return ".".join(pkg + target.split("."))
    return ".".join(pkg)


def widget_kind(node, factories, widget_classes, local_kinds):
    """Which kind of widget this expression builds, if any."""
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in QT_MODULES:
            return KIND_BY_QT.get(func.attr, "container")
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name in factories:
            return factories[name]
        if name in widget_classes:
            return "container"
    if isinstance(node, ast.Name) and node.id in local_kinds:
        return local_kinds[node.id]
    return None


def collect_factories(root, ui_package):
    """Widget factories and widget classes of the package (from widgets.py)."""
    factories = {"button": "button", "label": "text", "checkbox": "check"}
    widget_classes = set()
    path = os.path.join(root, ui_package.replace(".", os.sep), "widgets.py")
    if os.path.exists(path):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                if node.name in ("card",):
                    factories[node.name] = "container"
                elif node.name in ("label",):
                    factories[node.name] = "text"
                elif node.name in ("button",):
                    factories[node.name] = "button"
            if isinstance(node, ast.ClassDef):
                bases = " ".join(ast.unparse(base) for base in node.bases)
                if "QtWidgets" in bases or "QWidget" in bases or "QLabel" in bases or "QFrame" in bases:
                    widget_classes.add(node.name)
    return factories, widget_classes


def analyse_class(info, node, consts, factories, widget_classes):
    local_kinds = {}
    self_consts = dict(consts)
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info.methods.add(item.name)
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            info.names_used.add(sub.id)
        if isinstance(sub, ast.Call):
            func = sub.func
            if isinstance(func, ast.Attribute):
                info.called.add(func.attr)
            elif isinstance(func, ast.Name):
                info.called.add(func.id)
        if isinstance(sub, ast.Assign) and len(sub.targets) == 1:
            target = sub.targets[0]
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self":
                value = shape(sub.value, self_consts)
                if value is not MISSING:
                    self_consts["self." + target.attr] = value
    for item in node.body:
        # a table declared on the class (NAV, KINDS, ...) is reachable as self.NAME
        if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
            value = shape(item.value, self_consts)
            if value is not MISSING:
                self_consts[item.targets[0].id] = value
                self_consts["self." + item.targets[0].id] = value
    # مرورين: الأول يلاقي عناصر التحكم، والتاني يلزق النصوص عليها — النص
    # بيتحدد في retranslate بعد الإنشاء، فمينفعش نلزقه في نفس المرور.
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _method_shape(info, item)
    for _pass in range(2):
        local_kinds = {}
        scope = dict(self_consts)
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _scan(item.body, dict(scope), {}, info, factories, widget_classes, local_kinds)
    _row_list_controls(node, info, factories, widget_classes)


def _row_list_controls(node, info, factories, widget_classes):
    """صندوق بيمشي جواه صفوف متكررة قايمة، مش حاوية.

    الطابور في الشاشة الواحدة QScrollArea جواه QVBoxLayout بيضيف صف لكل ملف
    في حلقة، مش QListWidget. البوّابة كانت بتشوف النوع ده «حاوية» فالقايمة
    تبان ضايعة وهي موجودة. القاعدة هنا ضيّقة عن قصد: لازم الحاوية تكون
    QScrollArea، ولازم يكون في نفس الصنف حلقة بتضيف عنصر واجهة على layout،
    وساعتها بس بنرقّي الحاوية لقايمة.
    """
    scrolls = set()
    repeated = False
    for sub in ast.walk(node):
        if isinstance(sub, ast.Assign) and len(sub.targets) == 1 \
                and isinstance(sub.targets[0], ast.Attribute) \
                and isinstance(sub.targets[0].value, ast.Name) \
                and sub.targets[0].value.id == "self" \
                and isinstance(sub.value, ast.Call) \
                and isinstance(sub.value.func, ast.Attribute) \
                and isinstance(sub.value.func.value, ast.Name) \
                and sub.value.func.value.id in QT_MODULES \
                and sub.value.func.attr == "QScrollArea":
            scrolls.add(sub.targets[0].attr)
    if not scrolls:
        return
    for loop in [item for item in ast.walk(node) if isinstance(item, ast.For)]:
        # الصف بيتعمل في متغير جوه الحلقة وبعدين بيتضاف؛ فالاسم ده صف
        row_names = set()
        for sub in ast.walk(loop):
            if isinstance(sub, ast.Assign) and len(sub.targets) == 1 \
                    and isinstance(sub.targets[0], ast.Name) \
                    and isinstance(sub.value, ast.Call):
                # الصف بيتعمل في الحلقة كمتغير، والصنف بتاعه مش لازم يكون
                # معروف للبوّابة: الشكل هو اللي بيهم، مش اسم الصنف
                row_names.add(sub.targets[0].id)
        for sub in ast.walk(loop):
            if not isinstance(sub, ast.Call) or not isinstance(sub.func, ast.Attribute):
                continue
            if sub.func.attr not in ("addWidget", "insertWidget") or not sub.args:
                continue
            added = sub.args[-1] if sub.func.attr == "insertWidget" else sub.args[0]
            if widget_kind(added, factories, widget_classes, {}) is not None \
                    or (isinstance(added, ast.Name) and added.id in row_names):
                repeated = True
                break
        if repeated:
            break
    if not repeated:
        return
    for attr in scrolls:
        _control(info, attr, "list", set())


def _method_shape(info, node):
    """What one method uses, builds and calls — the edges of the liveness walk."""
    stores = set()
    for sub in ast.walk(node):
        targets = []
        if isinstance(sub, ast.Assign):
            targets = sub.targets
        elif isinstance(sub, (ast.AugAssign, ast.AnnAssign)):
            targets = [sub.target]
        for target in targets:
            for inner in ast.walk(target):
                if isinstance(inner, ast.Attribute) and isinstance(inner.value, ast.Name) \
                        and inner.value.id == "self":
                    stores.add(id(inner))
    for sub in ast.walk(node):
        if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) \
                and sub.value.id == "self" and id(sub) not in stores:
            info.refs_by_method[node.name].add(sub.attr)
        if isinstance(sub, ast.Call):
            func = sub.func
            if isinstance(func, ast.Attribute):
                info.calls_by_method[node.name].add(func.attr)
                holder = func.value
                if isinstance(holder, ast.Attribute) and isinstance(holder.value, ast.Name) \
                        and holder.value.id == "self":
                    info.calls_on_attr[node.name].add((holder.attr, func.attr))
            elif isinstance(func, ast.Name):
                info.calls_by_method[node.name].add(func.id)
                info.inst_by_method[node.name].add(func.id)


def _scan(stmts, scope, bindings, info, factories, widget_classes, local_kinds):
    for stmt in stmts:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            value = stmt.value
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for target in targets:
                if isinstance(target, ast.Name) and value is not None:
                    kind = widget_kind(value, factories, widget_classes, local_kinds)
                    if kind:
                        local_kinds[target.id] = kind
                    resolved = shape(value, scope)
                    if resolved is not MISSING:
                        scope[target.id] = resolved
                elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List)):
                    for sub_target, sub_value in zip(target.elts, value.elts):
                        kind = widget_kind(sub_value, factories, widget_classes, local_kinds)
                        if isinstance(sub_target, ast.Attribute) and kind:
                            _control(info, sub_target.attr, kind, tokens_of(stmt, bindings))
        if isinstance(stmt, ast.For):
            rows = shape(stmt.iter, scope)
            if rows is MISSING or not isinstance(rows, (list, tuple)):
                rows = None
            if isinstance(rows, (list, tuple)):
                made = set()
                for row in rows:
                    bound = bind_target(stmt.target, row)
                    if bound is None:
                        continue
                    merged = dict(bindings)
                    merged.update(bound)
                    before = set(local_kinds) | set(info.controls) | set(info.registry)
                    _scan(stmt.body, scope, merged, info, factories, widget_classes, local_kinds)
                    after = set(local_kinds) | set(info.controls) | set(info.registry)
                    made |= (after - before)
                    row_values = row if isinstance(row, (list, tuple)) else (row,)
                    for value in row_values:
                        if isinstance(value, str) and KEY_RE.match(value):
                            registered = any(key == value for keys in info.registry.values() for key in keys)
                            if not registered and (after - before):
                                info.label_rows.setdefault(value, _row_kind(stmt, factories, widget_classes))
            else:
                _scan(stmt.body, scope, dict(bindings), info, factories, widget_classes, local_kinds)
            continue
        if isinstance(stmt, (ast.If, ast.While, ast.Try, ast.With)):
            for field in ("body", "orelse", "finalbody"):
                _scan(getattr(stmt, field, []) or [], scope, dict(bindings), info,
                      factories, widget_classes, local_kinds)
            for handler in getattr(stmt, "handlers", []) or []:
                _scan(handler.body, scope, dict(bindings), info, factories, widget_classes, local_kinds)
            continue
        _scan_stmt(stmt, scope, bindings, info, factories, widget_classes, local_kinds)


def _row_kind(stmt, factories, widget_classes):
    for sub in ast.walk(stmt):
        if isinstance(sub, ast.Call):
            kind = widget_kind(sub, factories, widget_classes, {})
            if kind in OPERABLE:
                return kind
    return "control"


def _scan_stmt(stmt, scope, bindings, info, factories, widget_classes, local_kinds):
    tokens = tokens_of(stmt, bindings)
    if tokens:
        merged_scope = dict(scope)
        merged_scope.update(bindings)
        _attach_labels(info, stmt, merged_scope, tokens)
    for node in ast.walk(stmt):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            kind = widget_kind(node.value, factories, widget_classes, local_kinds)
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self":
                if kind:
                    _control(info, target.attr, kind, tokens)
            elif (isinstance(target, ast.Subscript)
                    and isinstance(target.value, ast.Attribute)
                    and isinstance(target.value.value, ast.Name)
                    and target.value.value.id == "self"):
                key = literal(target.slice, dict(scope, **bindings))
                if kind and isinstance(key, str):
                    row = info.registry[target.value.attr].setdefault(key, {"kind": kind, "labels": set()})
                    row["labels"] |= tokens
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            method = node.func.attr
            holder = node.func.value
            if method == "append" and isinstance(holder, ast.Attribute) and isinstance(holder.value, ast.Name) \
                    and holder.value.id == "self" and node.args:
                _append_row(info, holder.attr, node.args[0], scope, bindings,
                            factories, widget_classes, tokens, local_kinds)
            if method in ADD_METHODS:
                for arg in node.args:
                    if isinstance(arg, ast.Name) and isinstance(bindings.get(arg.id), _SelfAttr):
                        info.wired.add(bindings[arg.id].attr)
                    elif isinstance(arg, ast.Name) and arg.id in local_kinds:
                        info.wired.add("<local>")
                    elif isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name) and arg.value.id == "self":
                        info.wired.add(arg.attr)
                    elif (isinstance(arg, ast.Subscript)
                          and isinstance(arg.value, ast.Attribute)
                          and isinstance(arg.value.value, ast.Name)
                          and arg.value.value.id == "self"):
                        key = literal(arg.slice, dict(scope, **bindings))
                        if isinstance(key, str):
                            info.wired_registry.add((arg.value.attr, key))


def _attach_labels(info, stmt, scope, tokens):
    """A statement that sets a label labels the controls it mentions."""
    if not _sets_label(stmt):
        return
    for sub in ast.walk(stmt):
        if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) and sub.value.id == "self":
            entry = info.controls.get(sub.attr)
            if entry and entry["kind"] in OPERABLE:
                entry["labels"] |= tokens
        if (isinstance(sub, ast.Subscript)
                and isinstance(sub.value, ast.Attribute)
                and isinstance(sub.value.value, ast.Name)
                and sub.value.value.id == "self"):
            key = literal(sub.slice, scope)
            if isinstance(key, str):
                row = info.registry.get(sub.value.attr, {}).get(key)
                if row and row["kind"] in OPERABLE:
                    row["labels"] |= tokens


def _sets_label(stmt):
    for sub in ast.walk(stmt):
        if isinstance(sub, ast.Call):
            fname = sub.func.attr if isinstance(sub.func, ast.Attribute) else getattr(sub.func, "id", "")
            if fname in LABEL_METHODS or fname in ("button", "label", "checkbox"):
                return True
    return False


def _append_row(info, attr, expr, scope, bindings, factories, widget_classes, tokens, local_kinds):
    """self.X.append((btn, key)) -> one registry row per key."""
    merged = dict(scope)
    merged.update(bindings)
    value = literal(expr, merged)
    kind = None
    key = None
    if isinstance(expr, (ast.Tuple, ast.List)):
        for element in expr.elts:
            element_kind = widget_kind(element, factories, widget_classes, local_kinds)
            if element_kind:
                kind = element_kind
            element_value = literal(element, merged)
            if isinstance(element_value, str):
                key = element_value
    if kind and key:
        row = info.registry[attr].setdefault(key, {"kind": kind, "labels": set()})
        row["labels"] |= tokens | {key}


def _control(info, attr, kind, tokens):
    entry = info.controls.setdefault(attr, {"kind": kind, "labels": set()})
    if entry["kind"] not in OPERABLE and kind in OPERABLE:
        entry["kind"] = kind
    entry["labels"] |= tokens


def analyse_module(path, name, factories, widget_classes):
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    mod = ModuleInfo(name, path, tree, os.path.basename(path) == "__init__.py")
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            base = abs_module(mod, node.level, node.module)
            for alias in node.names:
                local = alias.asname or alias.name
                if node.module:
                    mod.imports[local] = (base, alias.name)
                else:
                    mod.submodules[local] = "%s.%s" % (base, alias.name) if base else alias.name
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            value = literal(stmt.value)
            if value is not MISSING:
                mod.consts[stmt.targets[0].id] = value
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            info = ClassInfo(name, node.name)
            analyse_class(info, node, mod.consts, factories, widget_classes)
            mod.classes.append(info)
        elif isinstance(node, (ast.Expr, ast.Assign, ast.If, ast.Try, ast.With, ast.For)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                    mod.module_calls.add(sub.func.attr)
    return mod


class Surface(object):
    """What one tree ships, and which of it the app actually builds."""

    def __init__(self, root, ui_package, entry, engine_module):
        self.root = root
        self.ui_package = ui_package
        self.modules = {}
        self.classes = {}
        self.by_name = collections.defaultdict(list)
        self.reachable = set()
        self.live = set()
        self.engine_declared = set()
        self.entry = entry
        self.engine_module = engine_module
        self.factories, self.widget_classes = collect_factories(root, ui_package)
        self._load()
        self._reach()

    def _load(self):
        pkg_dir = os.path.join(self.root, self.ui_package.replace(".", os.sep))
        if not os.path.isdir(pkg_dir):
            raise ToolError("no %s package in %s" % (self.ui_package, self.root))
        for dirpath, dirnames, filenames in os.walk(pkg_dir):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
            for filename in sorted(filenames):
                if not filename.endswith(".py"):
                    continue
                path = os.path.join(dirpath, filename)
                rel = os.path.relpath(path, pkg_dir)[:-3]
                name = self.ui_package if rel == "__init__" else self.ui_package + "." + rel.replace(os.sep, ".")
                mod = analyse_module(path, name, self.factories, self.widget_classes)
                self.modules[name] = mod
                for info in mod.classes:
                    self.classes[info.key] = info
                    self.by_name[info.name].append(info)
        entry_path = os.path.join(self.root, self.entry)
        if not os.path.exists(entry_path):
            raise ToolError("no entry module %s in %s" % (self.entry, self.root))
        self.entry_tree = ast.parse(open(entry_path, encoding="utf-8").read(), filename=entry_path)
        self.entry_imports = {}
        for node in ast.walk(self.entry_tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    self.entry_imports[alias.asname or alias.name] = (node.module, alias.name)
        engine_path = os.path.join(self.root, self.engine_module)
        if not os.path.exists(engine_path):
            raise ToolError("no engine module %s in %s" % (self.engine_module, self.root))
        for node in ast.parse(open(engine_path, encoding="utf-8").read()).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.engine_declared.add(node.name)
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.engine_declared.add(item.name)

    def resolve(self, module_name, name):
        mod = self.modules.get(module_name)
        if mod is None:
            return None
        target = mod.imports.get(name)
        if target:
            abs_mod, original = target
            for info in self.by_name.get(original, []):
                if info.module == abs_mod:
                    return info
            combined = "%s.%s" % (abs_mod, original) if abs_mod else original
            for info in self.by_name.get(original, []):
                if info.module == combined:
                    return info
        if name in mod.submodules:
            for info in self.by_name.get(name, []):
                if info.module == mod.submodules[name]:
                    return info
        for info in self.by_name.get(name, []):
            if info.module == module_name:
                return info
        return None

    def _reach(self):
        """Which classes, and which of their methods, the shipped app actually runs.

        A class counts only when something the app runs builds it: a method that
        is never called or connected never builds anything, so a page that only a
        dead method opens is not a page the user can reach.
        """
        roots = []
        for node in ast.walk(self.entry_tree):
            if isinstance(node, ast.Name):
                target = self.entry_imports.get(node.id)
                if target:
                    info = self.resolve(target[0], target[1])
                    if info:
                        roots.append(info)
        if not roots:
            raise ToolError("could not find the window class that %s imports" % self.entry)
        frontier = [(info, "__init__") for info in roots]
        while frontier:
            info, method = frontier.pop()
            if (info.key, method) in self.live:
                continue
            self.live.add((info.key, method))
            self.reachable.add(info.key)
            for attr in info.refs_by_method.get(method, ()):
                if attr in info.methods and (info.key, attr) not in self.live:
                    frontier.append((info, attr))
            for attr, called in info.calls_on_attr.get(method, ()):
                page = info.pages.get(attr)
                if not page:
                    continue
                target = self.resolve(info.module, page)
                if target and called in target.methods and (target.key, called) not in self.live:
                    frontier.append((target, called))
            for name in info.inst_by_method.get(method, ()):
                target = self.resolve(info.module, name)
                if target and (target.key, "__init__") not in self.live:
                    frontier.append((target, "__init__"))

    def reachable_classes(self):
        return [self.classes[key] for key in sorted(self.reachable)]

    def _wired(self, info, attr):
        return attr in info.wired

    def controls(self):
        """Operable controls the app builds and puts on screen."""
        out = {}
        for info in self.reachable_classes():
            for attr, entry in info.controls.items():
                if entry["kind"] not in OPERABLE:
                    continue
                if not self._wired(info, attr):
                    continue
                out.setdefault(attr, {"kind": entry["kind"], "owners": set(), "labels": set()})
                out[attr]["owners"].add(info.key)
                out[attr]["labels"] |= entry["labels"]
        return out

    def registry(self):
        out = {}
        for info in self.reachable_classes():
            for attr, keys in info.registry.items():
                for key, entry in keys.items():
                    if entry["kind"] not in OPERABLE:
                        continue
                    wired = (attr, key) in info.wired_registry or "<local>" in info.wired
                    if not wired:
                        continue
                    out.setdefault((attr, key), {"kind": entry["kind"], "owners": set(), "labels": set()})
                    out[(attr, key)]["owners"].add(info.key)
                    out[(attr, key)]["labels"] |= entry["labels"] | {key}
        return out

    def label_controls(self):
        """Operable controls built in a row loop, anchored by their label key."""
        out = {}
        for info in self.reachable_classes():
            for token, kind in info.label_rows.items():
                if kind in OPERABLE:
                    out.setdefault(token, set()).add(info.key)
        return out

    def label_tokens(self):
        tokens = set()
        for attr, entry in self.controls().items():
            tokens |= entry["labels"]
        for _key, entry in self.registry().items():
            tokens |= entry["labels"]
        tokens |= set(self.label_controls())
        return tokens

    def methods(self):
        out = {}
        for info in self.reachable_classes():
            for name in info.methods:
                out.setdefault(name, set()).add(info.key)
        return out

    def pages(self):
        out = {}
        for info in self.reachable_classes():
            for attr, cls in info.pages.items():
                out.setdefault(attr, set()).add(cls)
        return out

    def called_attrs(self):
        out = set()
        for info in self.reachable_classes():
            for method, calls in info.calls_by_method.items():
                if (info.key, method) in self.live:
                    out |= calls
        return out

    def module_level_calls(self):
        """Top-level calls of modules the app imports (module code runs on import)."""
        out = set()
        imported = set()
        for info in self.reachable_classes():
            imported.add(info.module)
        for name in list(imported):
            mod = self.modules.get(name)
            if not mod:
                continue
            for local, (abs_mod, _orig) in mod.imports.items():
                if abs_mod in self.modules:
                    imported.add(abs_mod)
            for local, sub in mod.submodules.items():
                if sub in self.modules:
                    imported.add(sub)
        for name in imported:
            out |= self.modules[name].module_calls
        return out

    def capability_ids(self):
        """Capability ids this tree builds and puts on screen (same vocabulary)."""
        ids = set("ui-control:%s" % attr for attr in self.controls())
        ids |= set("ui-registry:%s[%s]" % key for key in self.registry())
        ids |= set("ui-control:%s" % token for token in self.label_controls())
        called = self.called_attrs() | self.module_level_calls()
        for name in self.engine_declared:
            if name in called:
                ids.add("engine:%s" % name)
        return ids

    def counts(self):
        return {
            "ui_modules": len(self.modules),
            "classes": len(self.classes),
            "reachable_classes": len(self.reachable),
            "controls": len(self.controls()),
            "registry_keys": len(self.registry()),
            "label_controls": len(self.label_controls()),
            "pages": len(self.pages()),
            "engine_entries": len(self.engine_declared),
            "live_methods": len(self.live),
            "unreachable_classes": sorted(self.classes[k].name for k in self.classes
                                          if k not in self.reachable),
        }


# ---------------------------------------------------------------- capabilities


def inputs_digest(root, ui_package, entry, engine_module, tests_dir):
    """A digest of the files this comparison actually reads.

    Two commits can differ and still hand the analysis the same bytes; then the
    run has compared nothing, whatever the commit SHAs say. This digest is taken
    over exactly the files the derivation opens, so "identical inputs" is a fact
    about the comparison, not about the commits.
    """
    pkg_dir = os.path.join(root, ui_package.replace(".", os.sep))
    paths = []
    for dirpath, dirnames, filenames in os.walk(pkg_dir):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                paths.append(os.path.join(dirpath, filename))
    for single in (entry, engine_module):
        path = os.path.join(root, single)
        if os.path.exists(path):
            paths.append(path)
    paths.extend(test_files(root, tests_dir))
    digest = hashlib.sha256()
    count = 0
    for path in sorted(set(paths)):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        digest.update(rel.encode("utf-8") + b"\0")
        with open(path, "rb") as handle:
            digest.update(hashlib.sha256(handle.read()).digest())
        count += 1
    return digest.hexdigest(), count


def test_files(root, tests_dir):
    base = os.path.join(root, tests_dir)
    found = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for filename in sorted(filenames):
            if filename.startswith("test_") and filename.endswith(".py"):
                found.append(os.path.join(dirpath, filename))
    return found


def test_observations(root, tests_dir):
    attrs = collections.defaultdict(set)
    registry = collections.defaultdict(set)
    engine_attrs = collections.defaultdict(set)
    files = test_files(root, tests_dir)
    if not files:
        raise ToolError("no test files under %s in %s" % (tests_dir, root))
    for path in files:
        rel = os.path.relpath(path, root)
        tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                attrs[node.attr].add(rel)
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
                key = literal(node.slice)
                if isinstance(key, str):
                    registry[(node.value.attr, key)].add(rel)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr":
                if len(node.args) >= 2:
                    key = literal(node.args[1])
                    if isinstance(key, str):
                        attrs[key].add(rel)
            if isinstance(node, ast.Attribute):
                holder = node.value
                is_engine = ((isinstance(holder, ast.Name) and holder.id == "engine")
                             or (isinstance(holder, ast.Attribute) and holder.attr == "engine"))
                if is_engine:
                    engine_attrs[node.attr].add(rel)
    return files, attrs, registry, engine_attrs


def derive(main, root, tests_dir):
    files, attrs, registry_uses, engine_attrs = test_observations(root, tests_dir)
    controls = main.controls()
    registry = main.registry()
    label_controls = main.label_controls()
    capabilities = {}

    def add(cap_id, surface, evidence, owners, labels, kind):
        capabilities[cap_id] = {
            "id": cap_id,
            "surface": surface,
            "kind": kind,
            "tests": sorted(evidence),
            "main_owners": sorted(owners),
            "labels": sorted(labels),
        }

    for attr, entry in controls.items():
        add("ui-control:%s" % attr, "ui-control", attrs.get(attr, ()), entry["owners"],
            entry["labels"], entry["kind"])
    for (attr, key), entry in registry.items():
        add("ui-registry:%s[%s]" % (attr, key), "ui-registry", registry_uses.get((attr, key), ()),
            entry["owners"], entry["labels"], entry["kind"])
    for token, owners in label_controls.items():
        add("ui-control:%s" % token, "ui-control", attrs.get(token, ()), owners, {token}, "control")
    for name, evidence in engine_attrs.items():
        if name in main.engine_declared:
            called = main.called_attrs() | main.module_level_calls()
            if name in called:
                add("engine:%s" % name, "engine", evidence,
                    {"engine:%s" % main.engine_module}, set(), "engine")
    # حارس ضد البطاقة الفاضية: مقارنة 0 بـ0 لازم تفشل، مستقلة عن الـallowlist.
    # من غير الحارس ده، تغيير في التحليل بيسيب السطح فاضي والفحص بيقول أخضر
    # وهو مش بيقيس حاجة.
    if not capabilities:
        raise ToolError("the derivation found no capabilities at all in %s: refusing to "
                        "pass a comparison of nothing against nothing" % root)
    found = list(capabilities.values())
    controls = [c for c in found if c["surface"] == "ui-control"]
    if not controls:
        raise ToolError("the derivation found no operable controls in %s (test files: %d, "
                        "controls the app builds: %d): that is a broken parse, not a clean "
                        "result, so this run refuses to report"
                        % (root, len(files), len(main.controls())))
    if not [c for c in found if c["surface"] == "engine"]:
        raise ToolError("the derivation found no engine entry points in %s: that is a broken "
                        "parse, not a clean result, so this run refuses to report" % root)
    return sorted(found, key=lambda c: (SURFACES.index(c["surface"]), c["id"])), files


def evaluate(capability, target):
    surface = capability["surface"]
    cap_id = capability["id"]
    if surface == "engine":
        name = cap_id.split(":", 1)[1]
        if name not in target.engine_declared:
            return "lost", "not declared in %s any more" % target.engine_module
        called = target.called_attrs() | target.module_level_calls()
        if name in called:
            return "name", None
        return "lost", "still declared, but nothing the app builds calls it"
    if surface == "ui-control":
        name = cap_id.split(":", 1)[1]
        if name in target.controls() or name in target.label_controls():
            return "name", None
        shared = set(capability["labels"]) & target.label_tokens()
        if shared:
            return "label", sorted(shared)
        return "lost", None
    if surface == "ui-registry":
        body = cap_id.split(":", 1)[1]
        attr, key = body[:-1].split("[", 1)
        if (attr, key) in target.registry():
            return "name", None
        shared = set(capability["labels"]) & target.label_tokens()
        if shared:
            return "label", sorted(shared)
        return "lost", None
    return "lost", "unknown surface"


# ---------------------------------------------------------------- allowlist


def stale_mapping_rows(rows, main_ids):
    """Rows that name a capability the current main never had.

    Not a failure: the table is keyed to the surface it was written against, and
    when main's surface changes those rows describe a main that no longer exists.
    Reported so the table's decay is visible in the log instead of being silently
    tolerated, and so nobody mistakes a green run for a table that still matches.
    """
    return sorted(set(rows) - set(main_ids))


def parse_allowlist(path):
    """Blocks of `key: value`. One written decision can cover several capabilities."""
    entries = []
    problems = []
    if not os.path.exists(path):
        return entries, problems
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    blocks = []
    block = {}
    key_line = {}
    first_line = 0
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            if block:
                blocks.append((first_line, block))
                block, key_line = {}, {}
            continue
        if ":" not in stripped:
            problems.append("%s:%d: expected `key: value`, got %r" % (path, number, stripped))
            continue
        key, value = stripped.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if not block:
            first_line = number
        if key == "capability":
            block.setdefault("capability", []).append(value)
        elif key == "replaced-by":
            block.setdefault("replaced-by", []).append(value)
        elif key in block:
            # One key is written once per block. A second `decision:` or
            # `reason:` means the blank line between two blocks is missing: the
            # second entry's keys land in the first, so one written decision is
            # read under another capability's reason. Reported, and the first
            # value is kept so the rest of the block is still judged.
            problems.append(
                "%s:%d: `%s:` is already set at line %d of the same block; a block "
                "ends at a blank line, so this is a missing blank line between two "
                "entries, and the second entry's keys are read as part of the first"
                % (path, number, key, key_line[key]))
        else:
            block[key] = value
            key_line[key] = number
    if block:
        blocks.append((first_line, block))

    for line_no, block in blocks:
        where = "%s:%d" % (path, line_no)
        caps = block.get("capability") or []
        if not caps:
            problems.append("%s: block has no `capability:` line" % where)
            continue
        decision = (block.get("decision") or "").lower()
        if decision not in DECISIONS:
            problems.append("%s: decision must be one of %s, got %r "
                            "(nothing is retired: a capability that must come back is "
                            "`restore`, one waiting on a person's decision is `hold`)"
                            % (where, ", ".join(DECISIONS), decision or "(none)"))
            continue
        reason = block.get("reason") or ""
        if len(reason.split()) < 5:
            problems.append("%s: needs a written reason (a sentence, not a word)" % where)
        if not block.get("decided-by"):
            problems.append("%s: needs `decided-by:` naming who made the decision" % where)
        replaced_by = block.get("replaced-by") or []
        if decision == "replaced" and not replaced_by:
            problems.append("%s: a `replaced` decision must name the capability that now "
                            "does the job with `replaced-by: <capability id>`" % where)
        if decision != "replaced" and replaced_by:
            problems.append("%s: `replaced-by:` only belongs on a `replaced` decision" % where)
        expires = block.get("expires")
        if decision in NEEDS_EXPIRY and not expires:
            problems.append("%s: a %r decision must carry `expires: YYYY-MM-DD`, "
                            "so it cannot sit here forever" % (where, decision))
        if expires:
            try:
                datetime.date.fromisoformat(expires)
            except ValueError:
                problems.append("%s: expires must be YYYY-MM-DD, got %r" % (where, expires))
        for cap in caps:
            entries.append({
                "capability": cap,
                "decision": decision,
                "reason": reason,
                "decided_by": block.get("decided-by", ""),
                "replaced_by": replaced_by,
                "expires": expires,
                "where": where,
            })
    return entries, problems


# ---------------------------------------------------------------- reporting


def build_report(args, main, target, main_files, capabilities, allowlist, allow_problems,
                 main_sha, target_sha, main_digest="", target_digest="", main_input_count=0):
    allow_by_cap = {}
    for entry in allowlist:
        allow_by_cap.setdefault(entry["capability"], []).append(entry)

    reached = {"name": [], "label": []}
    lost = []
    for capability in capabilities:
        how, detail = evaluate(capability, target)
        if how == "lost":
            lost.append((capability, detail))
        else:
            reached[how].append((capability, detail))

    known = {c["id"] for c in capabilities}
    target_ids = target.capability_ids()
    reached_ids = target_ids | {c["id"] for c, _d in reached["label"]}
    lapsed = []
    applied = {}

    def live_entries(cap_id):
        """Entries that still hold. A `replaced` entry only holds while its
        replacement is a capability the target actually reaches."""
        live = []
        for entry in allow_by_cap.get(cap_id, []):
            if entry["decision"] == "replaced":
                missing = [rep for rep in entry["replaced_by"] if rep not in reached_ids]
                if missing:
                    lapsed.append({"capability": cap_id, "missing": missing,
                                   "where": entry["where"]})
                    continue
            live.append(entry)
        return live

    unknown_entries = [e for e in allowlist if e["capability"] not in known]
    # مدخل «replaced» بيقول إن القدرة بتتعمل دلوقتي بحاجة تانية. لو الحاجة
    # التانية دي مش موجودة في main ولا بيوصّلها الفرع، فالمدخل بيشاور على ولا
    # حاجة: ده اللي بيتحوّل مشكلة. المدخل نفسه اللي بيسمّي قدرة main ما كانش
    # بيوصّلها ما بيفشلش - ده سجل قرار على سطح اتغيّر، والفرق بين السجل
    # والملاحظة البايتة إن السجل بيقدر يفشل بسبب حقيقي.
    dead_replacements = []
    for entry in allowlist:
        if entry["decision"] != "replaced":
            continue
        for target_id in entry["replaced_by"]:
            if target_id not in known and target_id not in reached_ids:
                dead_replacements.append(
                    "%s is replaced by %s, which main does not have and the branch "
                    "does not reach: the entry points at nothing, so remove it or "
                    "name the capability that does the job now"
                    % (entry["capability"], target_id))
    # A `restore`/`hold` entry says "this comes back", so reaching it again means
    # the entry is done and must go. A `replaced` entry is a standing statement
    # about the design: when the capability is still reached, it simply does not
    # apply (that is the normal state on main, where nothing is missing).
    reached_id_set = {c["id"] for c, _d in reached["name"] + reached["label"]}
    stale_entries = sorted(cap for cap, entries in allow_by_cap.items()
                           if cap in reached_id_set
                           and any(e["decision"] in NEEDS_EXPIRY for e in entries))
    inactive = sorted(cap for cap, entries in allow_by_cap.items()
                      if cap in reached_id_set
                      and any(e["decision"] == "replaced" for e in entries))
    today = datetime.date.today()
    expired = []
    for entry in allowlist:
        if entry["expires"]:
            try:
                when = datetime.date.fromisoformat(entry["expires"])
            except ValueError:
                continue
            if when < today:
                expired.append(entry)

    open_losses = []
    for capability, detail in lost:
        applied[capability["id"]] = live_entries(capability["id"])
        if not applied[capability["id"]]:
            open_losses.append((capability, detail))
    mapping_path = getattr(args, "mapping", None) or os.path.join(args.repo, DEFAULT_MAPPING)
    mapping_present = os.path.exists(mapping_path)
    mapping_rows, mapping_problems = parse_mapping(mapping_path)
    mapping_stale = []
    if mapping_present:
        # كل صف بيتحقق من ادعائه، مش صفوف اللي ضاع بس: التحقق ده مقارنة
        # حقيقية بتحصل حتى لو الشجرتين متطابقتين بالبايت.
        mapping_problems = (mapping_problems
                            + check_mapping(mapping_rows, [c for c, _d in open_losses], args.repo)
                            + validate_rows(mapping_rows, args.repo))
        mapping_stale = stale_mapping_rows(mapping_rows, [c["id"] for c in capabilities])
    # A capability with a row is decided, not lost: `gap` is a written decision
    # that there is nothing yet, and `reached` says which control carries it.
    # Only a capability nobody has looked at stays a failure.
    decided_open = [(c, d) for c, d in open_losses if c["id"] in mapping_rows]
    undecided = [(c, d) for c, d in open_losses if c["id"] not in mapping_rows]
    exercised = sum(1 for c in capabilities if c["tests"])
    decisions = collections.Counter(e["decision"] for e in allowlist)
    by_owner = collections.Counter()
    for capability, _detail in lost:
        for owner in capability["main_owners"] or {"(unknown)"}:
            by_owner[owner] += 1

    # التحقق بيتحسب الأول، والنتيجة بتتفرّع بعده: المدخلات المتطابقة مش
    # استثناء بيعفى الجدول والاستثناءات والانتهاء من التحقق، هي حالة بتتسمّى
    # باسمها - «متطابقة ومتحقَّق منها» - لما التحقق يعدّي، وبفشل لما يقع.
    problems_present = bool(undecided or allow_problems or stale_entries
                            or expired or lapsed or mapping_problems
                            or dead_replacements)
    if main_digest == target_digest:
        outcome = "unchanged-validated" if not problems_present else "invalid"
    else:
        outcome = "ok" if not problems_present else "losses"

    report = {
        "main_ref": args.main_ref,
        "main_sha": main_sha,
        "target": args.target,
        "target_ref": args.target_ref,
        "target_sha": target_sha,
        "main": {"test_files": len(main_files), "counts": main.counts()},
        "target_counts": target.counts(),
        "capabilities": {
            "total": len(capabilities),
            "exercised_by_tests": exercised,
            "by_surface": dict(collections.Counter(c["surface"] for c in capabilities)),
            "reached_by_name": len(reached["name"]),
            "reached_by_label": len(reached["label"]),
            "lost": len(lost),
        },
        "rebuilt": [{"id": c["id"], "matched_on": d} for c, d in reached["label"]],
        "lost": [{"id": c["id"], "surface": c["surface"], "kind": c["kind"], "detail": d,
                  "main_owners": c["main_owners"], "labels": c["labels"], "tests": c["tests"],
                  "allowlisted": bool(applied.get(c["id"])),
                  "allow": [{"decision": e["decision"], "replaced_by": e["replaced_by"]}
                            for e in applied.get(c["id"], [])]} for c, d in lost],
        "lost_by_owner": dict(by_owner),
        "allowlist": {
            "path": os.path.relpath(args.allowlist, args.repo) if os.path.exists(args.allowlist)
                    else args.allowlist,
            "entries": len(allowlist),
            "by_decision": dict(decisions),
            "problems": list(allow_problems) + list(dead_replacements),
            "unknown": [e["capability"] for e in unknown_entries],
            "lapsed": lapsed,
            "inactive": inactive,
            "replaced": [{"capability": cap, "replaced_by": entry["replaced_by"]}
                         for cap, entries in applied.items() for entry in entries
                         if entry["decision"] == "replaced"],
            "stale": stale_entries,
            "expired": [{"capability": e["capability"], "expires": e["expires"], "where": e["where"]}
                        for e in expired],
        },
        "open_losses": [c["id"] for c, _d in undecided],
        "decided_open": [{"id": c["id"], "status": mapping_rows[c["id"]]["status"]}
                         for c, _d in decided_open],
        "mapping": {
            "present": mapping_present,
            "path": os.path.relpath(mapping_path, args.repo) if mapping_present
                    else mapping_path,
            "rows": len(mapping_rows),
            "reached": sum(1 for row in mapping_rows.values() if row["status"] == "reached"),
            "gap": sum(1 for row in mapping_rows.values() if row["status"] == "gap"),
            "problems": mapping_problems,
            "stale": mapping_stale,
        },
        "inputs": {
            "main_digest": main_digest,
            "target_digest": target_digest,
            "files": main_input_count,
            "identical": main_digest == target_digest,
        },
        "outcome": outcome,
        # unknown_entries is deliberately not in this list. An allowlist entry
        # for a capability the current main never had describes a surface main no
        # longer has, exactly like a stale mapping row, so it is reported and
        # does not fail. The teeth are untouched: a capability that is lost and
        # has no valid entry is `undecided`, and that still fails.
        "ok": not problems_present,
        "limits": LIMITS,
    }
    return report


def render_text(report, verbose):
    out = []
    main_counts = report["main"]["counts"]
    target_counts = report["target_counts"]
    caps = report["capabilities"]
    allow = report["allowlist"]
    out.append("capability parity: %s -> %s" % (report["main_ref"], report["target"]))
    out.append("  main ref      %s (%s)" % (report["main_ref"], report["main_sha"]))
    target_bits = [report["target"]]
    if report["target_sha"] and report["target_sha"] not in report["target"]:
        target_bits.append(report["target_sha"])
    out.append("  target        %s" % " ".join(target_bits))
    out.append("  main parsed   %d test files, %d ui modules, %d classes, %d built by the app"
               % (report["main"]["test_files"], main_counts["ui_modules"],
                  main_counts["classes"], main_counts["reachable_classes"]))
    out.append("  target parsed %d ui modules, %d classes, %d built by the app"
               % (target_counts["ui_modules"], target_counts["classes"],
                  target_counts["reachable_classes"]))
    out.append("  controls      main %d named + %d keyed + %d row-labelled | "
               "target %d named + %d keyed + %d row-labelled"
               % (main_counts["controls"], main_counts["registry_keys"], main_counts["label_controls"],
                  target_counts["controls"], target_counts["registry_keys"],
                  target_counts["label_controls"]))
    out.append("  capabilities  %d derived from main (%d of them exercised by main's tests): %s"
               % (caps["total"], caps["exercised_by_tests"],
                  ", ".join("%s %d" % (name, caps["by_surface"].get(name, 0)) for name in SURFACES)))
    out.append("  compared      %d reached by name, %d rebuilt under a new name (label), %d not reached"
               % (caps["reached_by_name"], caps["reached_by_label"], caps["lost"]))
    out.append("  allowlist     %d entr%s (%s) from %s"
               % (allow["entries"], "y" if allow["entries"] == 1 else "ies",
                  ", ".join("%s %d" % (k, v) for k, v in sorted(allow["by_decision"].items())) or "empty",
                  allow["path"]))
    if report["rebuilt"]:
        out.append("  rebuilt under a new name (same label, so not a loss): %s"
                   % ", ".join(item["id"] for item in report["rebuilt"]))
    if allow.get("replaced"):
        out.append("  replaced (a written decision with a live replacement):")
        for item in allow["replaced"]:
            out.append("    %-46s -> %s" % (item["capability"], ", ".join(item["replaced_by"])))
    if report["lost_by_owner"]:
        out.append("  losses by the class that had them on main:")
        for owner, count in sorted(report["lost_by_owner"].items(), key=lambda kv: (-kv[1], kv[0])):
            out.append("    %-46s %d" % (owner, count))
    if report["lost"]:
        out.append("")
        out.append("not reached on the target:")
        for item in report["lost"]:
            mark = "allowlisted" if item["allowlisted"] else "OPEN"
            extra = " (%s)" % item["detail"] if item["detail"] else ""
            if item["allowlisted"]:
                extra += " [%s]" % ", ".join(
                    a["decision"] + ("->" + ", ".join(a["replaced_by"]) if a["replaced_by"] else "")
                    for a in item["allow"])
            out.append("  [%s] %-44s %s%s" % (mark, item["id"], item["kind"], extra))
            if item["labels"]:
                out.append("        label(s): %s" % ", ".join(item["labels"]))
            if item["main_owners"]:
                out.append("        main had it in: %s" % ", ".join(item["main_owners"]))
            if verbose and item["tests"]:
                out.append("        exercised by: %s" % ", ".join(item["tests"]))
    for title, key in (("allowlist problems", "problems"),
                       ("allowlist entries for capabilities this main never had "
                        "(stale, not a failure)", "unknown"),
                       ("allowlist entries that are reached again (delete them)", "stale")):
        if allow[key]:
            out.append("")
            out.append("%s:" % title)
            for item in allow[key]:
                out.append("  - %s" % (item if isinstance(item, str) else item))
    if allow.get("inactive"):
        out.append("  replaced decisions that do not apply here (the capability is still "
                   "reached): %s" % ", ".join(allow["inactive"]))
    if allow.get("lapsed"):
        out.append("")
        out.append("allowlist `replaced` entries whose replacement the target does not reach "
                   "(they do not apply, so the loss is open):")
        for item in allow["lapsed"]:
            out.append("  - %s: missing %s (%s)"
                       % (item["capability"], ", ".join(item["missing"]), item["where"]))
    if allow["expired"]:
        out.append("")
        out.append("allowlist entries past their expiry:")
        for item in allow["expired"]:
            out.append("  - %s expired %s (%s)" % (item["capability"], item["expires"], item["where"]))
    out.append("")
    inputs = report.get("inputs") or {}
    out.append("  inputs compared: %d files, sha256 %s (main) vs %s (target)"
               % (inputs.get("files", 0), (inputs.get("main_digest") or "")[:16],
                  (inputs.get("target_digest") or "")[:16]))
    if inputs.get("identical"):
        out.append("")
        if report["outcome"] == "unchanged-validated":
            out.append("result: UNCHANGED AND VALIDATED - the two sides hand the analysis the "
                       "same bytes, so no code difference was compared: main sha256 %s, target "
                       "sha256 %s, %d file(s) on each side. What did run is the check that does "
                       "not depend on a difference - every row of the mapping table against the "
                       "tree it names, the allowlist and its expiry - and it passed. This is a "
                       "validation of the records, not evidence that a capability was compared "
                       "across a change."
                       % (inputs.get("main_digest") or "", inputs.get("target_digest") or "",
                          inputs.get("files", 0)))
        else:
            out.append("result: FAIL - the two sides are the same bytes, so no code difference "
                       "was compared, and the records failed their own validation: main sha256 "
                       "%s, target sha256 %s, %d file(s) on each side. The problems below are in "
                       "the table, the allowlist or their records, and they fail here instead of "
                       "waiting for a code difference to expose them."
                       % (inputs.get("main_digest") or "", inputs.get("target_digest") or "",
                          inputs.get("files", 0)))
    mapping = report.get("mapping") or {}
    if mapping:
        out.append("  mapping       %d row(s) in %s: %d reached, %d gap, %d problem(s)"
                   % (mapping["rows"], mapping["path"], mapping["reached"],
                      mapping["gap"], len(mapping["problems"])))
        for problem in mapping["problems"][:12]:
            out.append("  [MAPPING] %s" % problem)
        if len(mapping["problems"]) > 12:
            out.append("  ... and %d more mapping problem(s)"
                       % (len(mapping["problems"]) - 12))
        stale = mapping.get("stale") or []
        if stale:
            out.append("  stale rows    %d, for capabilities this main never had "
                       "(the table was written against an older surface): %s"
                       % (len(stale), ", ".join(stale[:8])
                          + (" ..." if len(stale) > 8 else "")))
    decided = report.get("decided_open") or []
    if decided:
        out.append("  decided       %d capability(ies) with a row in the mapping: %d reached, "
                   "%d gap (a gap is a decision, not a failure)"
                   % (len(decided), sum(1 for d in decided if d["status"] == "reached"),
                      sum(1 for d in decided if d["status"] == "gap")))
    if report["ok"]:
        out.append("result: OK - every capability main reached is reached again, written into "
                   "the allowlist, or has a row in the mapping table saying reached or gap")
    else:
        count = len(report["open_losses"])
        out.append("result: FAIL - %d capabilit%s main reached %s no longer reachable "
                   "and nothing says why"
                   % (count, "y" if count == 1 else "ies", "is" if count == 1 else "are"))
    out.append("")
    out.append(report["limits"])
    return "\n".join(out)


def render_markdown(report):
    main_counts = report["main"]["counts"]
    target_counts = report["target_counts"]
    caps = report["capabilities"]
    allow = report["allowlist"]
    out = ["## Capability parity vs `%s`" % report["main_ref"], ""]
    out.append("| | main | target |")
    out.append("|---|---|---|")
    out.append("| commit | `%s` | `%s` |" % (report["main_sha"][:12],
                                             (report["target_sha"] or "")[:12] or report["target"]))
    out.append("| test files parsed | %d | — |" % report["main"]["test_files"])
    out.append("| ui modules / classes | %d / %d | %d / %d |"
               % (main_counts["ui_modules"], main_counts["classes"],
                  target_counts["ui_modules"], target_counts["classes"]))
    out.append("| classes the app builds | %d | %d |"
               % (main_counts["reachable_classes"], target_counts["reachable_classes"]))
    out.append("| controls: named / keyed / row-labelled | %d / %d / %d | %d / %d / %d |"
               % (main_counts["controls"], main_counts["registry_keys"], main_counts["label_controls"],
                  target_counts["controls"], target_counts["registry_keys"],
                  target_counts["label_controls"]))
    out.append("")
    out.append("Capabilities derived from main: **%d** (%d exercised by main's tests; %s). "
               "Reached by name: %d. Rebuilt under a new name: %d. Not reached: %d. "
               "Allowlisted decisions: %d (%s)."
               % (caps["total"], caps["exercised_by_tests"],
                  ", ".join("%s %d" % (name, caps["by_surface"].get(name, 0)) for name in SURFACES),
                  caps["reached_by_name"], caps["reached_by_label"], caps["lost"],
                  allow["entries"],
                  ", ".join("%s %d" % (k, v) for k, v in sorted(allow["by_decision"].items())) or "none"))
    if allow.get("replaced"):
        out.append("")
        out.append("Replaced, with a written decision and a replacement the target reaches:")
        for item in allow["replaced"]:
            out.append("- `%s` -> %s" % (item["capability"],
                                         ", ".join("`%s`" % rep for rep in item["replaced_by"])))
    if allow.get("inactive"):
        out.append("  replaced decisions that do not apply here (the capability is still "
                   "reached): %s" % ", ".join(allow["inactive"]))
    if allow.get("lapsed"):
        out.append("")
        out.append("**`replaced` entries whose replacement is not reached (the loss stays open):**")
        for item in allow["lapsed"]:
            out.append("- `%s`: missing %s" % (item["capability"],
                                               ", ".join("`%s`" % rep for rep in item["missing"])))
    if report["rebuilt"]:
        out.append("")
        out.append("Rebuilt under a new name (same label, not a loss): %s."
                   % ", ".join("`%s`" % item["id"] for item in report["rebuilt"]))
    if report["lost"]:
        out.append("")
        out.append("| capability | main had it in | state |")
        out.append("|---|---|---|")
        for item in report["lost"]:
            out.append("| `%s` | %s | %s |"
                       % (item["id"], ", ".join(item["main_owners"]) or "—",
                          "allowlisted" if item["allowlisted"] else "**OPEN**"))
    for title, key in (("Allowlist problems", "problems"),
                       ("Allowlist entries for capabilities this main never had "
                        "(stale, not a failure)", "unknown"),
                       ("Allowlist entries reached again", "stale")):
        if allow[key]:
            out.append("")
            out.append("**%s:**" % title)
            for item in allow[key]:
                out.append("- `%s`" % item if isinstance(item, str) else "- %s" % item)
    if allow["expired"]:
        out.append("")
        out.append("**Allowlist entries past their expiry:**")
        for item in allow["expired"]:
            out.append("- `%s` expired %s" % (item["capability"], item["expires"]))
    out.append("")
    inputs = report.get("inputs") or {}
    if inputs.get("identical") and report["outcome"] == "unchanged-validated":
        out.append("**Result:** UNCHANGED AND VALIDATED. Both sides hand the analysis the same "
                   "bytes - main `%s`, target `%s`, %d file(s) on each side - so no code "
                   "difference was compared. Every mapping row was validated against the tree "
                   "it names, the allowlist and its expiry were checked, and they passed. This "
                   "is a validation of the records, not evidence that a capability survived a "
                   "change."
                   % ((inputs.get("main_digest") or "")[:16],
                      (inputs.get("target_digest") or "")[:16], inputs.get("files", 0)))
    elif inputs.get("identical"):
        out.append("**Result:** FAIL. The two sides are the same bytes - main `%s`, target `%s`, "
                   "%d file(s) on each side - so no code difference was compared, and the "
                   "records failed their own validation. The problems below are in the table, "
                   "the allowlist or their records."
                   % ((inputs.get("main_digest") or "")[:16],
                      (inputs.get("target_digest") or "")[:16], inputs.get("files", 0)))
    else:
        out.append("**Result:** %s" % ("OK" if report["ok"] else "FAIL"))
    out.append("")
    out.append("<details><summary>What this check can and cannot see</summary>")
    out.append("")
    out.append("```")
    out.append(report["limits"])
    out.append("```")
    out.append("</details>")
    return "\n".join(out)


# ---------------------------------------------------------------- main


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Compare the capabilities a branch still reaches against a pinned main ref.")
    parser.add_argument("--repo", default=".", help="repository to read refs from (default: .)")
    parser.add_argument("--main-ref", default="origin/main",
                        help="the pinned ref the surface is derived from (default: origin/main)")
    parser.add_argument("--target", default=None,
                        help="worktree/directory to check (default: the --repo checkout)")
    parser.add_argument("--target-ref", default=None,
                        help="check this ref instead of a worktree (extracted to a temp dir)")
    parser.add_argument("--allowlist", default=None,
                        help="allowlist file (default: %s)" % DEFAULT_ALLOWLIST)
    parser.add_argument("--tests-dir", default=DEFAULT_TESTS)
    parser.add_argument("--ui-package", default=DEFAULT_UI_PACKAGE)
    parser.add_argument("--entry", default=DEFAULT_ENTRY)
    parser.add_argument("--engine-module", default=DEFAULT_ENGINE)
    parser.add_argument("--mapping", default=None,
                        help="mapping table the gate reads (default: docs/parity-mapping.md)")
    parser.add_argument("--markdown", action="store_true", help="print the report as markdown")
    parser.add_argument("--summary", default=None,
                        help="also append the markdown report here (e.g. $GITHUB_STEP_SUMMARY)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="show the test files that exercised each lost capability")
    args = parser.parse_args(argv)

    repo = os.path.abspath(args.repo)
    if not os.path.exists(os.path.join(repo, ".git")):
        raise ToolError("%s is not a git checkout" % repo)
    args.repo = repo
    args.allowlist = args.allowlist or os.path.join(repo, DEFAULT_ALLOWLIST)

    tempdirs = []
    try:
        main_sha = resolve_commit(repo, args.main_ref)
        main_root = tempfile.mkdtemp(prefix="parity-main-")
        tempdirs.append(main_root)
        extract_ref(repo, main_sha, main_root)

        if args.target_ref:
            target_sha = resolve_commit(repo, args.target_ref)
            target_root = tempfile.mkdtemp(prefix="parity-target-")
            tempdirs.append(target_root)
            extract_ref(repo, target_sha, target_root)
            args.target = args.target_ref
        else:
            target_root = os.path.abspath(args.target or repo)
            if not os.path.isdir(target_root):
                raise ToolError("target %s is not a directory" % target_root)
            target_sha = (git(target_root, "rev-parse", "HEAD", check=False) or "").strip()
            branch = (git(target_root, "rev-parse", "--abbrev-ref", "HEAD", check=False) or "").strip()
            args.target = " ".join(bit for bit in (target_root, branch, target_sha) if bit)

        main_surface = Surface(main_root, args.ui_package, args.entry, args.engine_module)
        target_surface = Surface(target_root, args.ui_package, args.entry, args.engine_module)
        # سطح فاضي على أي ناحية استخراج مكسور، مش فرع مالوش حاجة تتقارن: بنرفضه
        # بدل ما نسمّيه «مفيش حاجة تتقارن» ونعدّي.
        target_counts_now = target_surface.counts()
        if not target_counts_now["ui_modules"] or not target_counts_now["controls"]:
            raise ToolError(
                "the derivation found no operable controls in the target %s (ui modules: %d, "
                "controls: %d): an empty surface is a broken extraction, not a branch with "
                "nothing to compare" % (args.target, target_counts_now["ui_modules"],
                                        target_counts_now["controls"]))
        capabilities, main_files = derive(main_surface, main_root, args.tests_dir)
        main_digest, main_input_count = inputs_digest(main_root, args.ui_package, args.entry,
                                                      args.engine_module, args.tests_dir)
        target_digest, _target_count = inputs_digest(target_root, args.ui_package, args.entry,
                                                     args.engine_module, args.tests_dir)
        allowlist, allow_problems = parse_allowlist(args.allowlist)
        report = build_report(args, main_surface, target_surface, main_files, capabilities,
                              allowlist, allow_problems, main_sha, target_sha,
                              main_digest, target_digest, main_input_count)
    finally:
        for path in tempdirs:
            remove_tree(path)

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    elif args.markdown:
        print(render_markdown(report))
    else:
        print(render_text(report, args.verbose))
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as handle:
            handle.write(render_markdown(report) + "\n")
    # مفيش حالة خاصة للمدخلات المتطابقة: التحقق من الجدول والاستثناءات
    # والانتهاء بيحصل في كل الأحوال، والنتيجة بتتفرّع بعده. فالتطابق ما بيعفيش
    # حاجة من التحقق، وما بيعدّيش برضه لو التحقق وقع.
    return 0 if report["ok"] else 1


def remove_tree(path):
    """Remove a temp tree without ever failing the run.

    Git writes its objects read-only, and Windows refuses to delete a read-only
    file, so clear that bit and try the delete again before giving up.
    """
    def _retry(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            func(target)
        except OSError:
            pass

    if not os.path.isdir(path):
        return
    try:
        shutil.rmtree(path, onerror=_retry)
    except TypeError:                      # Python 3.12+ spells it onexc
        try:
            shutil.rmtree(path, onexc=lambda func, target, _exc: _retry(func, target, _exc))
        except Exception:
            pass
    except Exception:
        pass


def use_utf8_output():
    """Make the report printable whatever the console or pipe encoding is.

    The report quotes labels from the UI source, and a Windows console or a
    captured pipe is often cp1252, which cannot encode an Arabic label or an
    arrow. Printing then raised UnicodeEncodeError, so the gate died with exit
    code 1 and no output at all - and a check that dies looks, from the outside,
    exactly like a check that failed for a reason. utf-8 with replacement prints
    the report on every platform and never raises.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


if __name__ == "__main__":
    use_utf8_output()
    try:
        sys.exit(main())
    except ToolError as exc:
        sys.stderr.write("capability parity could not run: %s\n" % exc)
        sys.exit(2)
