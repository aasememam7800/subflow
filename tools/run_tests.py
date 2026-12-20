#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مشغّل اختبارات stdlib صادق لSubFlow — بلا اعتماد جديد (لا pytest).

المشكلة: `python -m unittest discover` يجمع TestCase فقط ويفوّت دوال
`test_*` العادية على مستوى الوحدة بصمت، فالأخضر لا يثبت أنها اشتغلت.

شرط القبول (Instinct، 2026-12-17) مطبَّق حرفيًا:
- أي ملف يفشل استيراده فشل صريح، لا تخطٍّ، وباقي الملفات تكمل.
- قائمة التخطي بأسماء صريحة كاملة فقط — لا wildcard ولا أنماط.
- ما ليس في القائمة ينفَّذ أو يفشل صراحة؛ لا منطقة وسطى.
- المخرجات تطبع دائمًا عدد الملفات المكتشفة والمنفَّذة (وعدد
  الاختبارات المكتشفة والمنفَّذة) فأي فرق يظهر في السطر الأخير.

آلية العمل:
1. اكتشاف نصي (AST) قبل أي import: كل دالة `test_*` عادية على مستوى
   الوحدة وكل طريقة `test_*` داخل class في كل `tests/**/test_*.py`.
   تعريف `test_*` متداخل/مشروط، أو مكرر، أو طريقة async داخل
   TestCase (unittest لا ينتظرها فتنجح كذبًا) = مشكلة صريحة.
   ملف `tests/**/*_test.py` لا يُجمع = مشكلة صريحة لا صمت.
2. TestCase عبر unittest، والدوال العادية مباشرة، مع shim صغير
   لfixture ‏`monkeypatch` (setattr/delattr/setenv/delenv + undo) و
   `tmp_path`. أي fixture أخرى = فشل صريح لا تخطٍّ صامت.
3. حارس تنفيذ: المكتشف = المنفَّذ بالضبط (ناجح/فاشل/خطأ/متخطَّى
   معلن/expected-failure) — مفوّت أو مكرر أو غريب يفشل الكل.
   فشل أو خطأ أي TestCase مشكلة صريحة في رمز الخروج، لا طباعة فقط.
4. حارس عدد: خط أساس لكل ملف في `tools/test_baseline.json`
   (plain + methods). أي انحراف يفشل حتى يُحدَّث في نفس الـPR بسبب.
5. تخطٍّ صريح فقط: كل skip فعلي يجب أن يكون اسمه الكامل في
   EXPLICIT_SKIPS بسبب مكتوب. مدخل لم يتخطَّ في هذه البيئة تحذير
   ظاهر لا فشل: الاختبار اشتغل فعلًا (Qt/ffmpeg حاضر في CI وغائب
   محليًا والعكس)، فلا شيء مخفي — لكن التحذير يبقى في المخرجات
   حتى يُراجَع المدخل.

الاستخدام:
    python tools/run_tests.py                 # تشغيل + حراس
    python tools/run_tests.py --write-baseline  # توليد خط الأساس (مراجعة بشرية بعده)
    python tools/run_tests.py tests/test_tm.py  # ملفات محددة (الحراس على المحدد فقط)

رمز الخروج 0 فقط لو: صفر فشل/خطأ، صفر مفوّت، صفر تخطٍّ غير مفسر،
وخط الأساس مطابق. وسيط غير معروف = خروج 2 بلا تشغيل.
"""
import ast
import asyncio
import collections
import importlib.util
import inspect
import json
import os
import sys
import tempfile
import time
import traceback
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = ROOT / "tests"
BASELINE_PATH = Path(__file__).resolve().parent / "test_baseline.json"

# تخطٍّ معلن فقط، بالاسم الكامل حصرًا:
#   "tests/test_x.py::test_name": "سبب"
#   "tests/test_x.py::ClassName.test_name": "سبب"
# لا "ClassName.*" ولا أي نمط: skipUnless على class كاملة تُسجَّل
# طريقةً طريقة. فارغة الآن عمدًا: أول تشغيل على رأس main الحالي
# يكشف أي skip فعلي في CI، فيُضاف اسمه هنا بسبب أو يُصلح الاختبار.
EXPLICIT_SKIPS = {
    # The offscreen platform is a virtual 800x800 screen with no window manager,
    # not a product screen: a window sized for a real screen has no reason to fit
    # that one. The real-display job runs this same file on a real screen, and
    # that is where the window-to-screen fit is checked.
    "tests/test_layout_fit.py::LayoutFitTest.test_the_opening_size_fits_the_screen":
        "the offscreen screen is a virtual 800x800, not a product screen; the fit "
        "is checked on the real-display job, which runs the same file",
    # The Explorer registration writes HKCU on Windows and refuses everywhere
    # else. This test asserts the refusal, so on Windows there is nothing for it
    # to check; the Windows side is covered by the registration tests above it.
    "tests/test_explorer_menu.py::RegisterAndRemove."
    "test_off_windows_nothing_is_written_and_nothing_raises":
        "checks the non-Windows answer; on Windows the refusal cannot happen",
    # The gate needs a main ref to compare against, and it needs that ref to be
    # a different surface: on a push to main origin/main is the commit under
    # test, so the gate compares a tree with itself, nothing can be lost, and no
    # row can be missing from a surface that does not exist. The missing-row rule
    # itself is covered by the unit tests in the same file, which build a
    # synthetic surface and run everywhere.
    "tests/test_capability_mapping.py::TheRealGate."
    "test_the_gate_fails_and_names_the_capability_with_no_row":
        "needs an origin/main that is a different surface; on a push to main it "
        "is the same commit, so the gate compares a tree with itself",
    # The reference-set tests compare run_main's build_srt against the app's own
    # byte for byte, so the test can only run where the app imports. The app
    # needs the Qt stack, so on a platform without it the comparison is not
    # available rather than not needed: the behaviour it protects is the copy
    # drifting from video_clean.build_srt, and that is checked on Windows CI,
    # which is where the copy is used.
    "tests/test_asr_eval_set.py::CopiedFunctionTests."
    "test_build_srt_matches_the_app":
        "compares the copied build_srt against video_clean's own; the app only "
        "imports where Qt is installed, so the behaviour it protects (the copy "
        "drifting from the original) is checked on Windows CI and cannot be "
        "checked where video_clean does not import",
    # The no-speech row test builds a real MainWindow, so it needs the Qt stack.
    # Where that stack is absent the window cannot be built at all: the row it
    # checks is the row the window builds, and the behaviour behind it (an empty
    # srt is no rows) is covered on every platform by test_no_speech_row.py.
    "tests/test_no_speech_window.py::NoSpeechRowBehaviour."
    "test_a_no_speech_file_says_so_on_its_row_and_the_count_does_not_error":
        "builds a real MainWindow; PySide6 is present on Windows CI and absent "
        "where the Qt stack is not installed, and the engine rule behind it is "
        "covered on every platform by test_no_speech_row.py",
    "tests/test_no_speech_window.py::NoSpeechRowBehaviour."
    "test_a_file_with_lines_still_says_done":
        "builds a real MainWindow; PySide6 is present on Windows CI and absent "
        "where the Qt stack is not installed, and it exists to stop the "
        "no-speech case matching any row",
    # The PDF text layer is checked by tests/test_pdf_actual_text.py on every
    # platform. This one entry cross-checks it against poppler's pdftotext,
    # which the Windows runner does not have; where poppler is installed the
    # test runs.
    "tests/test_pdf_actual_text.py::PopplerTests."
    "test_poppler_reads_the_authors_characters":
        "pdftotext (poppler) is not installed on the Windows runner",
}


class MonkeyPatch:
    """أصغر shim متوافق مع استخدامات monkeypatch الحالية في الاختبارات."""

    def __init__(self):
        self._undo = []

    def setattr(self, obj, name, value):
        sentinel = object()
        old = getattr(obj, name, sentinel)
        self._undo.append((obj, name, old, sentinel))
        setattr(obj, name, value)

    def delattr(self, obj, name):
        old = getattr(obj, name)
        self._undo.append((obj, name, old, object()))
        delattr(obj, name)

    def setenv(self, name, value):
        self._undo.append((os.environ, name, os.environ.get(name), None))
        os.environ[name] = value

    def delenv(self, name):
        self._undo.append((os.environ, name, os.environ.get(name), None))
        os.environ.pop(name, None)

    def undo(self):
        for obj, name, old, sentinel in reversed(self._undo):
            if obj is os.environ:
                if old is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = old
            elif old is sentinel:
                try:
                    delattr(obj, name)
                except AttributeError:
                    pass
            else:
                setattr(obj, name, old)
        self._undo.clear()


def discover_ast(path):
    """(plain, methods, issues) من النص فقط، بلا تنفيذ أي كود."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    plain, methods, issues, allowed = [], [], [], set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name.startswith("test_"):
            plain.append(node.name)
            allowed.add(id(node))
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name.startswith("test_"):
                    methods.append("%s.%s" % (node.name, item.name))
                    allowed.add(id(item))
                    if isinstance(item, ast.AsyncFunctionDef):
                        issues.append(
                            "%s.%s is an async method: unittest does not "
                            "await it, so it would pass without running"
                            % (node.name, item.name))
    for names in (plain, methods):
        for name, count in sorted(collections.Counter(names).items()):
            if count > 1:
                issues.append("%s defined %d times (later definition "
                              "shadows the earlier one)" % (name, count))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name.startswith("test_") and id(node) not in allowed:
            issues.append("%s (line %d) is nested or conditional: not a "
                          "module-level function or direct class method, "
                          "so it would never be collected"
                          % (node.name, node.lineno))
    return plain, methods, issues


def load_module(path):
    name = "subflow_test_" + "_".join(path.relative_to(ROOT).parts)[:-3] \
        if path.is_relative_to(ROOT) else "subflow_test_" + path.stem
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # خطأ هنا = فشل import صريح عند المستدعي
    return module


class RecordingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.executed = []          # ids بترتيب التنفيذ
        self.skipped_ids = {}       # id -> سبب
        self.counts = {"pass": 0, "fail": 0, "error": 0, "skip": 0,
                       "expected_failure": 0, "unexpected_success": 0}
        self._subtest_failed = set()
        self.timings = {}           # id -> ثواني
        self._started = {}

    def startTest(self, test):
        self._started[test] = time.monotonic()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        started = self._started.pop(test, None)
        if started is not None:
            self.timings[self._tid(test)] = time.monotonic() - started

    @staticmethod
    def _tid(test):
        parent = getattr(test, "test_case", None)  # _SubTest
        if parent is not None:
            return "%s.%s %s" % (type(parent).__name__,
                                 parent._testMethodName,
                                 test._subDescription())
        method = getattr(test, "_testMethodName", None)
        if method:
            return "%s.%s" % (type(test).__name__, method)
        return test.id()

    def _record(self, test, status):
        # _ErrorHolder (setUpClass/setUpModule): خطأ صريح، لكنه ليس
        # اختبارًا منفَّذًا — الطرق نفسها تظهر في حارس "مفوّت".
        if getattr(test, "_testMethodName", None) is None:
            self.counts[status] += 1
            return
        tid = self._tid(test)
        if tid in self._subtest_failed and status == "fail":
            return  # سُجّلت أصلًا عند فشل subTest
        self.executed.append(tid)
        self.counts[status] += 1

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            tid = self._tid(test)
            if tid not in self._subtest_failed:
                self._subtest_failed.add(tid)
                self.executed.append(tid)
                self.counts["fail"] += 1

    def addSuccess(self, test):
        self._record(test, "pass"); super().addSuccess(test)

    def addFailure(self, test, err):
        self._record(test, "fail"); super().addFailure(test, err)

    def addError(self, test, err):
        self._record(test, "error"); super().addError(test, err)

    def addSkip(self, test, reason):
        self._record(test, "skip")
        self.skipped_ids[self._tid(test)] = reason
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, err):
        self._record(test, "expected_failure")
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self._record(test, "unexpected_success")
        super().addUnexpectedSuccess(test)


def run_plain(module, name):
    """يرجع (status, detail): pass|fail|error|skip."""
    fn = getattr(module, name, None)
    if fn is None or not callable(fn):
        return "error", "discovered by AST but missing after import"
    params = [p for p in inspect.signature(fn).parameters.values()
              if p.default is inspect.Parameter.empty
              and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    kwargs, patch, tmp = {}, None, None
    for p in params:
        if p.name == "monkeypatch":
            patch = MonkeyPatch(); kwargs[p.name] = patch
        elif p.name == "tmp_path":
            tmp = tempfile.TemporaryDirectory(); kwargs[p.name] = Path(tmp.name)
        else:
            return "error", "unsupported fixture %r (add shim or convert test)" % p.name
    try:
        result = fn(**kwargs)
        if inspect.iscoroutine(result):
            asyncio.run(result)
        return "pass", ""
    except unittest.SkipTest as exc:
        return "skip", str(exc)
    except AssertionError:
        return "fail", traceback.format_exc()
    except Exception:
        return "error", traceback.format_exc()
    finally:
        if patch:
            patch.undo()
        if tmp:
            tmp.cleanup()


def validate_explicit_skips():
    problems = []
    for test_id, reason in sorted(EXPLICIT_SKIPS.items()):
        if "*" in test_id or "?" in test_id:
            problems.append("EXPLICIT_SKIPS entry %r is a pattern; only "
                            "exact full test names are allowed" % test_id)
        elif "::" not in test_id or "test_" not in test_id.split("::", 1)[1]:
            problems.append("EXPLICIT_SKIPS entry %r is not a full "
                            "'tests/<file>::<test name>' id" % test_id)
        if not isinstance(reason, str) or not reason.strip():
            problems.append("EXPLICIT_SKIPS entry %r has no reason" % test_id)
    return problems


def build_suite(module, methods):
    """Suite من الطرق المعرفة بـdef في هذا الملف فقط.

    loadTestsFromModule يجمع أيضًا classes مستوردة وطرقًا موروثة
    وwrapper classes تلصق الدوال العادية كـstaticmethod (نمط
    ProjectStoreTests/ProjectControllerTests لخدمة unittest
    discover) — فيُشغَّل الاختبار مرتين ويظهر «منفَّذ غير مكتشف».
    هنا: class معرفة في الوحدة نفسها + طريقة معرفة بـdef فيها فقط؛
    الدوال العادية يشغلها run_plain مرة واحدة. أي class لا تصلح
    مشكلة صريحة، لا تخطٍّ صامت.
    """
    suite = unittest.TestSuite()
    problems = []
    by_class = {}
    for mid in methods:
        cls_name, _, method = mid.rpartition(".")
        by_class.setdefault(cls_name, []).append(method)
    for cls_name in sorted(by_class):
        cls = getattr(module, cls_name, None)
        if cls is None or not inspect.isclass(cls) \
                or not issubclass(cls, unittest.TestCase) \
                or cls.__module__ != module.__name__:
            problems.append(
                "%s is not a TestCase class defined in this module; "
                "its %d AST method(s) cannot run as TestCase tests"
                % (cls_name, len(by_class[cls_name])))
            continue
        for method in by_class[cls_name]:
            suite.addTest(cls(method))
    return suite, problems


REQUIRED_PYTHON = (3, 11)


def python_version_text(version_info=None):
    """The interpreter version as `3.11.8`, without trusting what it returns."""
    info = sys.version_info if version_info is None else version_info
    try:
        return "%d.%d.%d" % tuple(info[:3])
    except Exception:
        return "an unreadable version"


def python_version_problem(version_info=None):
    """None when this interpreter matches the Windows build, else the reason.

    The tests run on 3.11 in Windows CI, so a local run on another minor
    version can pass for reasons CI will never see, and a missing
    TestCase.enterContext on 3.10 shows up as a load error rather than as
    "the interpreter is wrong". Anything unreadable counts as a mismatch:
    a check that cannot be made must not let tests run on an unknown Python.
    """
    info = sys.version_info if version_info is None else version_info
    try:
        major, minor = tuple(info[:2])
    except Exception:
        return "the Python version could not be read"
    if (major, minor) != REQUIRED_PYTHON:
        return ("tests must run on Python %d.%d to match Windows CI, not %s"
                % (REQUIRED_PYTHON[0], REQUIRED_PYTHON[1],
                   python_version_text(info)))
    return None


def main(argv):
    # Windows CI: stdout بترميز charmap ينهار عند طباعة مشكلة فيها
    # عربي (UnicodeEncodeError) فيخفي بقية المشاكل. UTF-8 صريح.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass
    # Validate the same Python minor version as the Windows build. Fails
    # closed: a version that cannot be read is a refusal, not a pass.
    try:
        problem = python_version_problem()
    except Exception:
        problem = "the Python version could not be read"
    if problem:
        try:
            print("SubFlow %s (%s). No tests were run."
                  % (problem, sys.executable), file=sys.stderr)
        except Exception:
            pass
        return 2
    # --marker ياخد مسار، فالمسار نفسه ما يتحسبش خيار مجهول
    # --marker ياخد مسار، والمسار ما يتحسبش خيار مجهول
    marker_path = ""
    if "--marker" in argv:
        index = argv.index("--marker")
        if index + 1 >= len(argv):
            print("--marker needs a path")
            return 2
        marker_path = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    unknown = [a for a in argv if a.startswith("--")
               and a not in ("--write-baseline", "--timings", "--check-baseline")]
    if unknown:
        print("unknown option(s): %s" % ", ".join(unknown))
        print("usage: python tools/run_tests.py [--write-baseline] "
              "[--check-baseline] [--timings out.json] [--marker out.json] "
              "[test files...]")
        return 2
    write_baseline = "--write-baseline" in argv
    check_baseline = "--check-baseline" in argv
    timings_path = ""
    if "--timings" in argv:
        index = argv.index("--timings")
        if index + 1 >= len(argv):
            print("--timings needs a path")
            return 2
        timings_path = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    selected = [a for a in argv if not a.startswith("--")]
    if selected:
        files = [Path(a) if os.path.isabs(a) else ROOT / a for a in selected]
    else:
        files = sorted(p for p in TESTS_DIR.rglob("test_*.py")
                       if "__pycache__" not in p.parts)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    if str(TESTS_DIR) not in sys.path:
        sys.path.insert(0, str(TESTS_DIR))

    problems = validate_explicit_skips()
    baseline = {}
    totals = {"pass": 0, "fail": 0, "error": 0, "skip": 0,
              "expected_failure": 0, "unexpected_success": 0}
    actually_skipped = {}
    files_discovered = len(files)
    files_executed = 0
    files_import_failed = 0
    files_parse_failed = 0
    tests_discovered = 0
    tests_executed = 0
    baseline_complete = True
    test_timings = {}          # "file::Test.method" -> ثواني
    file_seconds = {}          # file -> مجموع ثواني الاختبارات فيه

    if not files:
        problems.append("no test files discovered under %s" % TESTS_DIR)
        baseline_complete = False
    # حارس *_test.py المنسي: في كل الأوضاع، بما فيها التشغيل المختار. التشغيل
    # المختار كان بيتخطّاه، فالشظية ما كانتش هتشوف ملف اتحاد في اسمه.
    if TESTS_DIR.is_dir():
        for stray in sorted(TESTS_DIR.rglob("*_test.py")):
            if "__pycache__" not in stray.parts:
                problems.append("%s matches *_test.py but is never "
                                "collected; rename it to test_*.py or "
                                "extend the runner explicitly"
                                % stray.relative_to(ROOT).as_posix())

    if check_baseline:
        # مقارنة الشجرة كلها من الـAST فقط: بلا استيراد ولا تنفيذ. دي اللي
        # بتشتغل في وظيفة static، واللي بتضمن إن الشظايا — اللي بتقارن ملفاتها
        # المختارة بس — ما بتخفيش ملف اختفى أو طريقة اتشالت من ملف لسه موجود.
        expected = {}
        if not BASELINE_PATH.exists():
            problems.append("baseline missing: run --write-baseline and review it")
        else:
            try:
                expected = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
                if not isinstance(expected, dict):
                    raise ValueError("baseline is not a JSON object")
            except Exception:
                problems.append("baseline unreadable: %s\n%s"
                                % (BASELINE_PATH, traceback.format_exc()))
                expected = {}
        found = {}
        for path in files:
            rel = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) \
                else str(path)
            try:
                plain, methods, issues = discover_ast(path)
            except Exception:
                problems.append("%s: could not be parsed\n%s"
                                % (rel, traceback.format_exc()))
                continue
            for issue in issues:
                problems.append("%s: %s" % (rel, issue))
            found[rel] = {"methods": len(methods), "plain": len(plain)}
        for rel in sorted(set(expected) | set(found)):
            if expected.get(rel) != found.get(rel):
                problems.append("BASELINE MISMATCH %s: expected %s, found %s "
                                "(update baseline in the same PR, with reason)"
                                % (rel, expected.get(rel), found.get(rel)))
        print("baseline check (AST only, no test executed): %d file(s) in the "
              "tree, %d in the baseline" % (len(found), len(expected)))
        if problems:
            print("\n=== %d PROBLEM(S) ===" % len(problems))
            for problem in problems:
                print("-", problem)
            return 1
        print("OK: the tree matches the committed baseline exactly.")
        return 0

    # كل ملف اتحط في الخطة، وكل ملف خلّص. الاتنين بيتقارنوا في الآخر: ملف دخل
    # القايمة وما خرجش منها معناه إن الجولة دي ما غطّتش الشغل اللي قالته،
    # والجولة اللي بتعدّي وهي ناقصة أسوأ من اللي بترجع حمراء.
    intended = []
    finished = set()
    for path in files:
        rel = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) \
            else str(path)
        intended.append(rel)
        # اسم الملف قبل تشغيله، ومفروش فورًا: لو العملية ماتت في نص الملف،
        # آخر سطر في السجل بيقول أنهي ملف، بدل ما السجل يبقى بلوكات OK وخلاص
        print("RUN %s" % rel, flush=True)
        try:
            plain, methods, issues = discover_ast(path)
        except Exception:
            files_parse_failed += 1
            baseline_complete = False
            problems.append("%s: AST parse failed (file NOT executed)\n%s"
                            % (rel, traceback.format_exc()))
            print("FILE NOT EXECUTED %s (parse failed)" % rel)
            continue
        baseline[rel] = {"plain": len(plain), "methods": len(methods)}
        discovered = set(plain) | set(methods)
        tests_discovered += len(plain) + len(methods)
        for issue in issues:
            baseline_complete = False
            problems.append("%s: %s" % (rel, issue))
        executed = []

        try:
            module = load_module(path)
        except Exception:
            files_import_failed += 1
            problems.append(
                "%s: IMPORT FAILED (explicit failure, not a skip); "
                "%d discovered test(s) NOT executed: %s\n%s"
                % (rel, len(discovered), sorted(discovered),
                   traceback.format_exc()))
            totals["error"] += 1
            print("FILE NOT EXECUTED %s (import failed) "
                  "tests discovered=%d executed=0" % (rel, len(discovered)))
            continue
        files_executed += 1

        # TestCase عبر unittest (يحترم setUp/tearDown وskip decorators)،
        # بالطرق المعرفة في هذا الملف فقط حتى لا تتكرر الدوال العادية
        # عبر wrapper classes ولا تُجمع classes مستوردة/موروثة.
        try:
            suite, suite_problems = build_suite(module, methods)
            for problem in suite_problems:
                problems.append("%s: %s" % (rel, problem))
            runner = unittest.TextTestRunner(verbosity=1,
                                             resultclass=RecordingResult)
            result = runner.run(suite)
        except Exception:
            problems.append("%s: TestCase suite failed to run\n%s"
                            % (rel, traceback.format_exc()))
            totals["error"] += 1
            result = None
        if result is not None:
            executed += result.executed
            for tid, seconds in result.timings.items():
                test_timings["%s::%s" % (rel, tid)] = seconds
                file_seconds[rel] = file_seconds.get(rel, 0.0) + seconds
            for status, count in result.counts.items():
                totals[status] += count
            for test, detail in result.failures:
                problems.append("%s::%s FAIL\n%s"
                                % (rel, RecordingResult._tid(test), detail))
            for test, detail in result.errors:
                problems.append("%s::%s ERROR\n%s"
                                % (rel, RecordingResult._tid(test), detail))
            for test in result.unexpectedSuccesses:
                problems.append("%s::%s UNEXPECTED SUCCESS (expectedFailure "
                                "that now passes is a failure, not a pass)"
                                % (rel, RecordingResult._tid(test)))
            for mid, reason in result.skipped_ids.items():
                actually_skipped["%s::%s" % (rel, mid)] = reason

        # الدوال العادية مباشرة
        for name in plain:
            plain_started = time.monotonic()
            status, detail = run_plain(module, name)
            plain_seconds = time.monotonic() - plain_started
            test_timings["%s::%s" % (rel, name)] = plain_seconds
            file_seconds[rel] = file_seconds.get(rel, 0.0) + plain_seconds
            executed.append(name)
            totals[status] += 1
            if status == "skip":
                actually_skipped["%s::%s" % (rel, name)] = detail
            elif status in ("fail", "error"):
                problems.append("%s::%s %s\n%s" % (rel, name, status.upper(), detail))
            print("%s %s::%s" % (status.upper(), rel, name))

        # حارس التنفيذ: لا مفوّت، لا مكرر، لا غريب.
        # ملحوظة: طرق class غير TestCase تظهر في AST ولا يجمعها unittest؛
        # تُبلَّغ كمفوّتة عمدًا لتُحوَّل أو تُسمّى من جديد، لا لتُخفى.
        tests_executed += len(executed)
        missing = discovered - set(executed)
        extra = set(executed) - discovered
        dupes = {x for x in executed if executed.count(x) > 1}
        if missing:
            problems.append("%s: %d discovered but NOT executed: %s"
                            % (rel, len(missing), sorted(missing)))
        if extra:
            problems.append("%s: executed but not in AST (inherited, "
                            "imported, or dynamic?): %s" % (rel, sorted(extra)))
        if dupes:
            problems.append("%s: executed more than once: %s" % (rel, sorted(dupes)))
        finished.add(rel)
        print("%s: tests discovered=%d executed=%d (plain=%d methods=%d)"
              % (rel, len(plain) + len(methods), len(executed),
                 len(plain), len(methods)))

    # حارس التخطي الصريح: الاسم الكامل فقط، لا أنماط.
    for test_id, reason in sorted(actually_skipped.items()):
        if test_id not in EXPLICIT_SKIPS:
            problems.append("UNEXPLAINED SKIP %s (%s) — add its exact name "
                            "to EXPLICIT_SKIPS with a reason or fix the test"
                            % (test_id, reason))
    for test_id in sorted(EXPLICIT_SKIPS):
        if not selected and test_id not in actually_skipped:
            # تحذير ظاهر لا فشل: مدخل بيئي (Qt/ffmpeg غائب محليًا وحاضر
            # في CI) يظهر غير متخطٍّ في البيئة الأخرى، والاختبار اشتغل
            # فعلًا هناك فلا شيء مخفي — لكن يبقى مرئيًا للمراجعة.
            print("WARNING EXPLICIT_SKIPS entry %s did not skip here "
                  "(test ran; review whether the entry is still needed)"
                  % test_id)

    # حارس خط الأساس
    if write_baseline:
        if not baseline_complete:
            problems.append("baseline NOT written: discovery was incomplete "
                            "(parse failure, duplicate, nested, or async "
                            "test definition above)")
        else:
            BASELINE_PATH.write_text(
                json.dumps(baseline, indent=1, sort_keys=True) + "\n",
                encoding="utf-8")
            print("baseline written to %s — review the diff before committing"
                  % BASELINE_PATH)
    else:
        if not BASELINE_PATH.exists():
            problems.append("baseline missing: run --write-baseline and review it")
        else:
            try:
                expected = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
                if not isinstance(expected, dict):
                    raise ValueError("baseline is not a JSON object")
            except Exception:
                problems.append("baseline unreadable: %s\n%s"
                                % (BASELINE_PATH, traceback.format_exc()))
                expected = None
            if expected is not None:
                # نفس الحارس في التشغيل الكامل وفي التشغيل المختار. الشظية
                # بتقارن الملفات اللي شغلتها بس؛ اللي مش في نطاقها بيتغطى
                # بـ--check-baseline في وظيفة static على الشجرة كلها.
                scope = (sorted(baseline) if selected
                         else sorted(set(expected) | set(baseline)))
                for rel in scope:
                    if expected.get(rel) != baseline.get(rel):
                        problems.append(
                            "BASELINE MISMATCH %s: expected %s, found %s "
                            "(update baseline in the same PR, with reason)"
                            % (rel, expected.get(rel), baseline.get(rel)))

    unaccounted = [rel for rel in intended if rel not in finished]
    if unaccounted:
        problems.append(
            "scheduled but never finished, so this run did not cover what it "
            "said it would: %s" % ", ".join(unaccounted))
    print("FILES discovered=%d executed=%d import_failed=%d parse_failed=%d"
          % (files_discovered, files_executed,
             files_import_failed, files_parse_failed))
    print("TESTS discovered=%d executed=%d" % (tests_discovered, tests_executed))
    if timings_path:
        # أرقام حقيقية بدل التخمين: كل اختبار بوقته، وكل ملف بمجموعه.
        # دي اللي بتغذي تقسيم الشظايا وأي تحقيق في بطء خطوة الاختبارات.
        try:
            with open(timings_path, "w", encoding="utf-8") as handle:
                json.dump({"files": dict(sorted(file_seconds.items())),
                           "tests": dict(sorted(test_timings.items()))},
                          handle, indent=1, sort_keys=False)
            print("timings written: %s" % timings_path)
        except OSError as error:
            problems.append("could not write timings: %s" % error)
        slowest = sorted(test_timings.items(), key=lambda item: -item[1])[:15]
        print("slowest tests:")
        for name, seconds in slowest:
            print("  %7.2fs %s" % (seconds, name))
        slow_files = sorted(file_seconds.items(), key=lambda item: -item[1])[:10]
        print("slowest files:")
        for name, seconds in slow_files:
            print("  %7.2fs %s" % (seconds, name))
    print("TOTAL pass=%(pass)d fail=%(fail)d error=%(error)d skip=%(skip)d "
          "expected_failure=%(expected_failure)d "
          "unexpected_success=%(unexpected_success)d" % totals)
    if problems:
        print("\n=== %d PROBLEM(S) ===" % len(problems))
        for p in problems:
            print("-", p)
        return 1
    # آخر حاجة بيعملها الrunner: علامة إن الجولة دي وصلت لآخرها وعدّت. الملف
    # بيتكتب بعد كل الفحوصات، فغيابه معناه إن العملية ماتت في النص - وساعتها
    # كود خروج 0 ما ينفعش يعدّي، لأن الشغل اللي قال إنه عمله ما اتعملش.
    if marker_path:
        try:
            with open(marker_path, "w", encoding="utf-8") as out:
                json.dump({"scheduled": len(intended),
                           "finished": len(finished),
                           "files": intended}, out, ensure_ascii=False, indent=1)
        except Exception as error:
            print("could not write the completion marker: %s" % error)
            return 1
    print("OK: every discovered file and test executed; no unexplained "
          "skip; baseline matches.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
