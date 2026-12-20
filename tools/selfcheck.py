#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""الفحص الذاتي، النصّي منه: المانيفست ضد الكود، في الاتجاهين.

سؤال واحد بيجاوب عليه: كل قدرة بيوصّلها الكود، مكتوب لها نتيجة متوقعة، ولا لأ؟
- قدرة في السطح وملهاش صف: فراغ. بتتعدّ، وبتتطبع، وخروج 3 (مش متحقّق)، مش 1،
  عشان الفحص ما يبقاش أحمر من أول يوم على بند لسه محدش كتبه.
- صف بيشاور على مسار كود مش موجود، أو على اختبار مش موجود، أو بلا نتيجة
  متوقعة، أو بيدّعي حاجة غلط: خروج 1.
- مفيش فراغ ومفيش مشكلة: خروج 0.

السطح نفسه مش مكتوب بإيد: بيتستخرج من الكود بـcapability_parity.py، فالسؤال
«إيه القدرات اللي عندنا» بيتجاوب من الشجرة، والسؤال «إيه اللي بنقوله عنها»
بيتجاوب من المانيفست. الفرق بينهم هو التقرير.

    python tools/selfcheck.py                 # الفحص النصّي على الشجرة دي
    python tools/selfcheck.py --json          # نفس الحاجة للكود
    python tools/selfcheck.py --manifest X    # مانيفست تاني (للاختبارات)
"""
import argparse
import ast
import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MANIFEST = os.path.join(ROOT, "capabilities", "manifest.toml")
CHECK_KINDS = ("auto", "person", "both", "none")

RUN_TIMEOUT = 300
EXIT_CLEAN = 0
EXIT_PROBLEM = 1
EXIT_UNPROVEN = 3


class ManifestError(Exception):
    """المانيفست نفسه مش مقروء. ده مش مشكلة قدرة، ده مشكلة ملف."""


# ---------------------------------------------------------------- المانيفست

def load(path):
    try:
        import tomllib
    except ImportError:
        raise ManifestError("tomllib is missing: the self-check needs Python 3.11")
    try:
        with open(path, "rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        raise ManifestError("no manifest at %s" % path)
    except tomllib.TOMLDecodeError as error:
        raise ManifestError("%s is not valid TOML: %s" % (path, error))
    rows = data.get("capability")
    if not isinstance(rows, list) or not rows:
        raise ManifestError("%s declares no [[capability]] rows" % path)
    return rows


# ---------------------------------------------------------------- الكود

def _tree(path):
    with open(path, encoding="utf-8") as handle:
        return ast.parse(handle.read(), filename=path)


def resolve_code(root, entry):
    """مسار كود زي file.py:Class.method — لازم الملف والمكان موجودين فعلًا."""
    if ":" not in entry:
        return "names no symbol: %s" % entry
    name, symbol = entry.split(":", 1)
    path = os.path.join(root, name)
    if not os.path.exists(path):
        return "no such file: %s" % name
    try:
        tree = _tree(path)
    except SyntaxError as error:
        return "%s does not parse: %s" % (name, error)
    parts = symbol.split(".")
    body = tree.body
    for index, part in enumerate(parts):
        found = None
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == part:
                found = node
                break
        if found is None:
            return "%s does not define %s" % (name, ".".join(parts[:index + 1]))
        body = getattr(found, "body", [])
    return ""


def resolve_runner(root, target):
    """هدف التشغيل: عقدة اختبار، أو سكربت. الاسم اللي مش موجود فشل صريح."""
    if not target:
        return "no runner named"
    if target.startswith("script:"):
        # سكربت مابيسَمّيش اختبار، فمايقدرش يقول إنه أثبت حاجة بعينها.
        # شكله script:path::marker، والعلامة دي السكربت بيطبعها؛ فالمسار
        # اللي بيتسأل عنه هو اللي قبل ::، مش السطر كله — وإلا سكربت موجود
        # يتقال عليه «مش موجود» لمجرد إنه بيسمّي علامته.
        body = target.split(":", 1)[1]
        script = body.split("::", 1)[0]
        if not os.path.exists(os.path.join(root, script)):
            return "no such script: %s" % script
        return ""
    parts = target.split("::")
    path = os.path.join(root, parts[0])
    if not os.path.exists(path):
        return "no such test file: %s" % parts[0]
    try:
        tree = _tree(path)
    except SyntaxError as error:
        return "%s does not parse: %s" % (parts[0], error)
    body = tree.body
    for part in parts[1:]:
        found = None
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == part:
                found = node
                break
        if found is None:
            return "%s does not define %s" % (parts[0], part)
        body = getattr(found, "body", [])
    return ""


# ---------------------------------------------------------------- السطح

def surface_ids(root):
    """نفس المعرّفات اللي بوابة التكافؤ بتستعملها: عناصر التحكم، والسجلات، والمحرك."""
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    import capability_parity as parity
    surface = parity.Surface(root, parity.DEFAULT_UI_PACKAGE, parity.DEFAULT_ENTRY,
                             parity.DEFAULT_ENGINE)
    ids = []
    for attr in surface.controls():
        ids.append("ui-control:%s" % attr)
    for (attr, key) in surface.registry():
        ids.append("ui-registry:%s[%s]" % (attr, key))
    called = surface.called_attrs() | surface.module_level_calls()
    for name in sorted(surface.engine_declared):
        if name in called:
            ids.append("engine:%s" % name)
    return sorted(set(ids))


# ---------------------------------------------------------------- الفحص

def _slug(title):
    # الحروف العربية بتفضل: من غير كده كل عنوان عربي بيبقى فاضي، وأول عنوان
    # عربي بيطابق أي مرساة عربية - وده أسوأ غلط في مستودع عربي
    return re.sub(r"[^\w]+", "-", title.strip().lower(), flags=re.UNICODE).strip("-")


SUCCESS_WORDS = ("نجاح", "success")
FAILURE_WORDS = ("فشل", "failure", "fail")


def _section(path, anchor):
    """نص القسم اللي المرساة بتشاور عليه، أو None.

    بيتجاهل اللي جوا code fences: عنوان مرسوم في بلوك كود مش قسم.
    """
    wanted = _slug(anchor)
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    inside = False
    started = False
    body = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            inside = not inside
            if started:
                body.append(line)
            continue
        if not inside and line.startswith("#"):
            if started:
                break
            if _slug(line.lstrip("#").strip()) == wanted:
                started = True
            continue
        if started:
            body.append(line)
    if not started:
        return None
    return "\n".join(body)


def _has_anchor(path, anchor):
    """القسم موجود، وفيه مشوار: خطوتين على الأقل ونجاح وفشل مكتوبين."""
    body = _section(path, anchor)
    if body is None:
        return False
    text = body.strip()
    filled = [line for line in text.splitlines() if line.strip()]
    low = text.lower()
    has_success = any(word in low for word in SUCCESS_WORDS)
    has_failure = any(word in low for word in FAILURE_WORDS)
    # سطر واحد مكتوب فيه نجاح وفشل هو مشوار حقيقي؛ سطر TODO مالوش الاتنين
    return bool(filled) and has_success and has_failure


def check_rows(rows, root, today=None):
    """كل صف: مكتمل؟ بيدّعي حاجة موجودة؟ بيرجّع (مشاكل، صفوف مفحوصة)."""
    today = today or datetime.date.today()
    problems = []
    seen = {}
    checked = []
    for row in rows:
        row_id = str(row.get("id") or "").strip()
        if not row_id:
            problems.append({"row": "?", "problem": "a row with no id"})
            continue
        if row_id in seen:
            problems.append({"row": row_id, "problem": "two rows share this id"})
            continue
        seen[row_id] = row
        expected = str(row.get("expected") or "").strip()
        if not expected:
            problems.append({"row": row_id, "problem": "no written expected outcome"})
        check = str(row.get("check") or "").strip()
        if check not in CHECK_KINDS:
            problems.append({"row": row_id, "problem": "check must be one of %s" % ", ".join(CHECK_KINDS)})
            continue
        if check == "none":
            waiver = row.get("waived") or {}
            if not waiver.get("reason") or not waiver.get("by") or not waiver.get("expires"):
                problems.append({"row": row_id,
                                 "problem": "check = none without a reason, a person and an expiry"})
            else:
                try:
                    expires = datetime.date.fromisoformat(str(waiver["expires"]))
                except ValueError:
                    expires = None
                if expires is None:
                    problems.append({"row": row_id, "problem": "waiver expiry is not a date"})
                elif expires < today:
                    problems.append({"row": row_id,
                                     "problem": "waiver expired on %s" % expires.isoformat()})
        for entry in row.get("code") or []:
            trouble = resolve_code(root, str(entry))
            if trouble:
                problems.append({"row": row_id, "problem": trouble})
        if not row.get("code"):
            problems.append({"row": row_id, "problem": "no code path named"})
        proven = row.get("proven") or {}
        if not isinstance(proven, dict):
            problems.append({"row": row_id,
                             "problem": "proven must be a table of capability id to runner"})
            proven = {}
        covers = [str(item) for item in (row.get("covers") or [])]
        if row.get("auto"):
            problems.append({"row": row_id,
                             "problem": "auto is gone: the runner lives beside the id it proves, in proven"})
        for cap, runner in proven.items():
            if str(runner).startswith("script:") and "::" not in str(runner):
                problems.append({"row": row_id,
                                 "problem": "proven %s: a script must name a marker it prints, script:path::marker" % cap})
            if str(cap) not in covers:
                problems.append({"row": row_id,
                                 "problem": "proven names %s, which the row does not cover" % cap})
            trouble = resolve_runner(root, str(runner))
            if trouble:
                problems.append({"row": row_id,
                                 "problem": "proven %s: %s" % (cap, trouble)})
        if check in ("auto", "both") and not proven:
            problems.append({"row": row_id,
                             "problem": "an automatic check with no member it actually proves"})
        if check == "person" and proven:
            problems.append({"row": row_id,
                             "problem": "a person-only row cannot claim an automatically proven member"})
        if check in ("person", "both"):
            doc = str(row.get("person") or "")
            doc_path = doc.split("#", 1)[0]
            if not doc:
                problems.append({"row": row_id, "problem": "person check with no steps written down"})
            elif not os.path.exists(os.path.join(root, doc_path)):
                problems.append({"row": row_id, "problem": "no such person-check document: %s" % doc_path})
            elif "#" not in doc:
                problems.append({"row": row_id,
                                 "problem": "person points at a file, not a section: %s" % doc})
            else:
                anchor = doc.split("#", 1)[1]
                if not _has_anchor(os.path.join(root, doc_path), anchor):
                    problems.append({"row": row_id,
                                     "problem": "no usable section #%s in %s" % (anchor, doc_path)})
        checked.append(row_id)
    return problems, checked


def reconcile(rows, ids):
    """الفرق في الاتجاهين، وعدد اللي بيتقاس فعلًا مش اللي بيتقال عليه بس.

    covered = اللي صف بيغطيه. measured = اللي وراه فحص آلي بيثبت عضو معين منه.
    الفرق بينهم هو الجزء اللي بيتقال عليه «شخصي» لحد ما يبقى له فحص.
    """
    covered = set()
    measured = set()
    for row in rows:
        for cap in row.get("covers") or []:
            covered.add(str(cap))
        for cap in (row.get("proven") or {}):
            measured.add(str(cap))
    known = set(ids)
    gaps = sorted(known - covered)
    stale = sorted(covered - known)
    measured = measured & known
    return gaps, stale, sorted(measured)


def _runner_key(runner):
    """مفتاح الفحص: المسار بعد realpath، واسم الاختبار اللي بيتشال منه."""
    if runner.startswith("script:"):
        # العلامة جزء من الاستشهاد: لو اتشالت، سكربتين مختلفين بيتحسبوا واحد
        body = runner.split(":", 1)[1]
        path, _, marker = body.partition("::")
        return "script:" + os.path.realpath(path) + ("::" + marker if marker else "")
    path, _, name = runner.partition("::")
    return os.path.realpath(path) + ("::" + name if name else "")


MIN_MEASURED = 8          # أرضية: لو الاستشهادات قلت، البوابة بتفشل بدل ما تسكت


def run(root=ROOT, manifest=DEFAULT_MANIFEST, ids=None):
    rows = load(manifest)
    problems, checked = check_rows(rows, root)
    surface = surface_ids(root) if ids is None else list(ids)
    gaps, stale, measured = reconcile(rows, surface)
    # كل معرّف مقاس لازم يكون وراه فحص مختلف: العدد ده اللي بيتقال
    runners = {}
    for row in rows:
        for cap, runner in (row.get("proven") or {}).items():
            # المسار الحقيقي: /tmp/probe/s1.py و./s1.py و//s1.py ملف واحد،
            # فمايصحش يعدّوا تلات فحوص مختلفة
            runners.setdefault(_runner_key(str(runner)), []).append(str(cap))
    for runner, caps in sorted(runners.items()):
        if len(caps) > 1:
            problems.append({"row": ",".join(sorted(caps)),
                             "problem": "one runner cited for %d capabilities" % len(caps)})
    if len(measured) < MIN_MEASURED:
        problems.append({"row": "measured",
                         "problem": "measured fell to %d, below the floor of %d"
                                    % (len(measured), MIN_MEASURED)})
    for cap in stale:
        problems.append({"row": cap, "problem": "a row covers a capability the code does not have"})
    if problems:
        code = EXIT_PROBLEM
    elif gaps:
        code = EXIT_UNPROVEN
    else:
        code = EXIT_CLEAN
    return {
        "manifest": manifest,
        "rows": len(rows),
        "checked": len(checked),
        "surface": len(surface),
        "covered": len(surface) - len(gaps),
        "gaps": gaps,
        "measured": measured,
        "claimed": len(surface) - len(gaps),
        "problems": problems,
        "exit": code,
    }


def _tail(text, lines=6):
    kept = [line for line in str(text or "").splitlines() if line.strip()][-lines:]
    return " / ".join(kept)[:400]


def run_target(root, target, timeout=RUN_TIMEOUT):
    """بيشغّل فحص واحد ويرجّع (الحكم، اللي اتشاف).

    pass: خرج صفر والاختبار المسمّى ظهر في المخرجات.
    fail: خرج مش صفر، أو الهدف ما اشتغلش.
    unknown: اشتغل وخد صفر بس الاختبار المسمّى مش ظاهر — اشتغل بس مش اتقاس.
    """
    if target.startswith("script:"):
        # الشكل script:path::marker: المسار بيتشغّل، والعلامة بتتطبع منه.
        # من غير الفصل ده الملف اللي بيتنفّذ بيبقى "path::marker" نفسه.
        body = target.split(":", 1)[1]
        path, _, name = body.partition("::")
        command = [sys.executable, path]
    else:
        parts = target.split("::")
        path = parts[0]
        name = parts[-1]
        command = [sys.executable, "tools/run_tests.py", path]
    try:
        done = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "unknown", "timed out after %d seconds" % timeout
    except OSError as error:
        return "unknown", "could not start the check: %s" % error
    out = (done.stdout or "") + (done.stderr or "")
    if done.returncode != 0:
        return "fail", _tail(out)
    if name and name not in out:
        return "unknown", "exit 0 but the runner never mentioned %s" % name
    # اختبار اتخطّى بيخرج صفر كمان، فالسطر اللي بيقول skipped معناه إنه ما اتقاسش
    # العلامات اللي tools/run_tests.py بيطبعها فعلًا: "SKIP <file>::<test>" و
    # "TOTAL ... skip=N". كلمة skipped مش موجودة في مخرجه أصلًا
    if re.search(r"^SKIP ", out, re.MULTILINE) or re.search(r"\bskip=([1-9]\d*)", out):
        return "skipped", "the runner skipped it: %s" % _tail(out)
    return "pass", _tail(out)


def where(root):
    """الإصدار اللي اتقاس: SHA كامل لو الشجرة مستودع، وإلا مسارها."""
    try:
        done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root,
                              capture_output=True, text=True, timeout=30)
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unversioned tree at %s" % root


def run_rows(rows, root, ids=None, timeout=RUN_TIMEOUT, only=None, static=None):
    """كل صف: حكم واحد، وبذكره الأدلة الستة. شخصي = unknown، مش pass ومش skip."""
    problems, _ = check_rows(rows, root)
    broken = {item["row"] for item in problems}
    revision = where(root)
    on_what = "%s, %s" % (sys.platform, "frozen build" if getattr(sys, "frozen", False) else "from source")
    cases = []
    for row in rows:
        row_id = str(row.get("id") or "")
        if row_id in broken:
            cases.append({"capability": row_id, "verdict": "manifest fail",
                          "observed": "the row itself is wrong; see the static report",
                          "expected": str(row.get("expected") or "")[:200],
                          "where": revision, "on": on_what,
                          "when": datetime.datetime.now().isoformat(timespec="seconds")})
            continue
        proven = row.get("proven") or {}
        if str(row.get("check")) == "person" or not proven:
            cases.append({"capability": row_id, "verdict": "unknown",
                          "observed": "person-only: no automatic check is named for it",
                          "expected": str(row.get("expected") or "")[:200],
                          "where": revision, "on": on_what,
                          "when": datetime.datetime.now().isoformat(timespec="seconds")})
            continue
        for cap, runner in proven.items():
            if only and str(cap) != only:
                continue
            verdict, observed = run_target(root, str(runner), timeout=timeout)
            cases.append({"capability": str(cap), "row": row_id, "verdict": verdict,
                          "observed": observed, "runner": str(runner),
                          "expected": str(row.get("expected") or "")[:200],
                          "where": revision, "on": on_what,
                          "when": datetime.datetime.now().isoformat(timespec="seconds")})
    counts = {}
    for case in cases:
        counts[case["verdict"]] = counts.get(case["verdict"], 0) + 1
    if counts.get("fail") or counts.get("manifest fail"):
        code = EXIT_PROBLEM
    elif counts.get("unknown") or counts.get("skipped"):
        code = EXIT_UNPROVEN
    else:
        code = EXIT_CLEAN
    # التقرير الساكن هو اللي بيحكم على الصفوف نفسها: فراغ ولا صف بيدّعي حاجة
    # مش موجودة. من غيره، --run كان بيطلع أخضر و198 قدرة من غير سطر
    static_code = int((static or {}).get("exit") or 0)
    if static_code == EXIT_PROBLEM or code == EXIT_PROBLEM:
        code = EXIT_PROBLEM
    elif static_code == EXIT_UNPROVEN or code == EXIT_UNPROVEN:
        code = EXIT_UNPROVEN
    return {"cases": cases, "counts": counts, "exit": code,
            "static": {"exit": static_code,
                       "gaps": len((static or {}).get("gaps") or []),
                       "problems": len((static or {}).get("problems") or []),
                       "measured": len((static or {}).get("measured") or [])}}


def render_verdicts(report):
    out = ["%d cases" % len(report["cases"])]
    for name in ("pass", "fail", "unknown", "skipped", "manifest fail"):
        if report["counts"].get(name):
            out.append("  %-13s %d" % (name, report["counts"][name]))
    for case in report["cases"]:
        if case["verdict"] == "pass":
            continue
        out.append("")
        out.append("%s  %s" % (case["verdict"], case["capability"]))
        out.append("  expected: %s" % case["expected"].splitlines()[0][:120])
        out.append("  observed: %s" % case["observed"][:200])
        out.append("  where:    %s on %s at %s" % (case["where"], case["on"], case["when"]))
    out.append("")
    out.append("exit %d" % report["exit"])
    return "\n".join(out)


def render(report):
    out = []
    out.append("capabilities in the code: %d" % report["surface"])
    out.append("rows in the manifest:      %d" % report["rows"])
    out.append("capabilities with a row:   %d" % report["covered"])
    out.append("with an automatic check:   %d" % len(report["measured"]))
    out.append("not proven (no row):       %d" % len(report["gaps"]))
    if report["gaps"]:
        out.append("")
        out.append("not proven, so not passing (exit 3):")
        for cap in report["gaps"][:40]:
            out.append("  %s" % cap)
        if len(report["gaps"]) > 40:
            out.append("  ... and %d more" % (len(report["gaps"]) - 40))
    if report["problems"]:
        out.append("")
        out.append("the manifest is wrong (exit 1):")
        for item in report["problems"]:
            out.append("  %-24s %s" % (item["row"], item["problem"]))
    out.append("")
    out.append("exit %d" % report["exit"])
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description="check the capability manifest against the code")
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST)
    parser.add_argument("--root", default=ROOT)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--run", action="store_true",
                        help="run the automatic checks and write a verdict per capability")
    parser.add_argument("--out", default="", help="write the verdicts as JSON to this path")
    parser.add_argument("--timeout", type=int, default=RUN_TIMEOUT)
    parser.add_argument("--only", default="", help="run one capability id")
    args = parser.parse_args(argv)
    try:
        report = run(root=args.root, manifest=args.manifest)
    except ManifestError as error:
        print("manifest error: %s" % error, file=sys.stderr)
        return EXIT_PROBLEM
    if args.run:
        rows = load(args.manifest)
        verdicts = run_rows(rows, args.root, timeout=args.timeout, only=args.only or None,
                            static=report)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as handle:
                json.dump(verdicts, handle, ensure_ascii=False, indent=2)
        if args.json:
            print(json.dumps(verdicts, ensure_ascii=False, indent=2))
        else:
            print(render_verdicts(verdicts))
        return verdicts["exit"]
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render(report))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
