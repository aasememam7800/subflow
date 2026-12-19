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

وسؤال تالت، وهو اللي بيخلّي «متقاس» رقم مش كلمة: كل معرّف في السطح لازم يكون
وراه فحص بيثبته، مش بس صف بيدّعي إنه بيغطيه.
- مفتاح في `proven` في صف: الفحص الآلي اللي بيثبت المعرّف ده، جنبه.
- سطر `ids:` في مستند الشخص: المعرّفات اللي خطوات الشخص ماشية عليها.
- معرّف في صف ومش في الاتنين: «مفيش فحص خالص»، وخروج 1. الصف بيغطي، لكن
  محدش بيسأل عن النتيجة، وده بالظبط اللي البوابة دي موجودة عشان تمنعه.
- صف `auto` وعنده عضو من غير مفتاح: مفيش خطوات شخص تغطيه، فالمعرّف ده
  بيتبقى من غير فحص. الصف اللي عنده الاتنين يبقى `both` ومستنده بيسمّي الباقي.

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
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MANIFEST = os.path.join(ROOT, "capabilities", "manifest.toml")
CHECK_KINDS = ("auto", "person", "both", "none")
IDS_PREFIX = "ids:"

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
        path = os.path.join(root, target.split(":", 1)[1])
        return "" if os.path.exists(path) else "no such script: %s" % target.split(":", 1)[1]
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


# ---------------------------------------------------------------- مستند الشخص

def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")


def person_sections(root, doc):
    """المعرّفات اللي خطوات الشخص ماشية عليها، لكل قسم في المستند.

    الشكل: عنوان `## export`، وبعده سطر `ids: engine:export_subs, engine:open_folder`.
    السطر ده هو اللي بيخلّي «شخصي» حالة معروفة، مش صندوق أسود: البوابة تقدر
    تقول القدرة دي ورا خطوة شخص، ومين الخطوة.
    """
    name = str(doc or "").split("#", 1)[0]
    if not name:
        return {}
    path = os.path.join(root, name)
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    out = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = _slug(line[3:])
            out.setdefault(current, [])
            continue
        stripped = line.strip()
        if current and stripped.lower().startswith(IDS_PREFIX):
            body = stripped.split(":", 1)[1]
            out[current] = [item for item in re.split(r"[,\s]+", body) if item]
    return out


def person_ids(root, doc):
    """معرّفات المستند: القسم اللي الصف بيشاور عليه، أو كل المستند لو مفيش قسم."""
    sections = person_sections(root, doc)
    anchor = _slug(str(doc or "").split("#", 1)[1]) if "#" in str(doc or "") else ""
    if anchor:
        return list(sections.get(anchor) or [])
    if not sections:
        # مستند من غير عناوين: سطر ids في أوله بيكفي
        name = str(doc or "").split("#", 1)[0]
        path = os.path.join(root, name) if name else ""
        if path and os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    if line.strip().lower().startswith(IDS_PREFIX):
                        return [item for item in re.split(r"[,\s]+", line.split(":", 1)[1]) if item]
        return []
    seen = []
    for items in sections.values():
        seen.extend(items)
    return seen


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
            if str(cap) not in covers:
                problems.append({"row": row_id,
                                 "problem": "proven names %s, which the row does not cover" % cap})
            trouble = resolve_runner(root, str(runner))
            if trouble:
                problems.append({"row": row_id,
                                 "problem": "proven %s: %s" % (cap, trouble)})
        if check in ("auto", "both") and not proven and covers:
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
            else:
                walked = person_ids(root, doc)
                if not walked and covers:
                    problems.append({"row": row_id,
                                     "problem": "the person-check document names no ids: add an "
                                                "'%s' line to %s" % (IDS_PREFIX, doc)})
                for item in walked:
                    if item not in covers:
                        problems.append({"row": row_id,
                                         "problem": "the person steps walk %s, which the row does "
                                                    "not cover" % item})
        if covers:
            walked_here = person_ids(root, str(row.get("person") or "")) \
                if check in ("person", "both") else []
            unasked = [item for item in covers
                       if item not in proven and item not in walked_here]
            if unasked:
                problems.append({"row": row_id,
                                 "problem": "no check at all for %s: no proven runner and no "
                                            "person steps" % ", ".join(unasked[:3])})
        checked.append(row_id)
    return problems, checked


def reconcile(rows, ids, walked_by_row=None):
    """الفرق في الاتجاهين، وعدد اللي بيتقاس فعلًا مش اللي بيتقال عليه بس.

    covered = اللي صف بيغطيه. measured = اللي وراه فحص آلي بيثبت عضو معين منه.
    walked = اللي وراه خطوات شخص بتعدّي عليه. الاتنين فحص؛ اللي مش فيهم
    محدش بيسأل عنه أصلًا.
    """
    walked_by_row = walked_by_row or {}
    covered = set()
    measured = set()
    walked = set()
    for row in rows:
        for cap in row.get("covers") or []:
            covered.add(str(cap))
        for cap in (row.get("proven") or {}):
            measured.add(str(cap))
        for cap in walked_by_row.get(str(row.get("id") or ""), []):
            walked.add(str(cap))
    known = set(ids)
    gaps = sorted(known - covered)
    stale = sorted(covered - known)
    measured = measured & known
    walked = (walked & known) - measured
    return gaps, stale, sorted(measured), sorted(walked)


def run(root=ROOT, manifest=DEFAULT_MANIFEST, ids=None):
    rows = load(manifest)
    problems, checked = check_rows(rows, root)
    surface = surface_ids(root) if ids is None else list(ids)
    walked_by_row = {}
    for row in rows:
        if str(row.get("check") or "") in ("person", "both"):
            walked_by_row[str(row.get("id") or "")] = person_ids(
                root, str(row.get("person") or ""))
    gaps, stale, measured, walked = reconcile(rows, surface, walked_by_row)
    for cap in stale:
        problems.append({"row": cap, "problem": "a row covers a capability the code does not have"})
    known = set(surface)
    for row in rows:
        for cap in walked_by_row.get(str(row.get("id") or ""), []):
            if cap not in known:
                problems.append({"row": str(row.get("id") or "?"),
                                 "problem": "the person steps walk %s, which the code does not "
                                            "have" % cap})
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
        "walked": walked,
        "claimed": len(surface) - len(gaps),
        "problems": problems,
        "exit": code,
    }


def render(report):
    out = []
    out.append("capabilities in the code: %d" % report["surface"])
    out.append("rows in the manifest:      %d" % report["rows"])
    out.append("capabilities with a row:   %d" % report["covered"])
    out.append("with an automatic check:   %d" % len(report["measured"]))
    out.append("with person steps:         %d" % len(report.get("walked") or []))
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
    args = parser.parse_args(argv)
    try:
        report = run(root=args.root, manifest=args.manifest)
    except ManifestError as error:
        print("manifest error: %s" % error, file=sys.stderr)
        return EXIT_PROBLEM
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render(report))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
