#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""الشجرة والدستور بيفشلوا الـCI لما يبقوا مش صحيحين.

اللي حصل في 18 ديسمبر: الشجرة اتعدلت بإيد مرتين وفيها حالة CI حيّة، ومحدش وقف
حاجة. الملف بيقول عن نفسه إن السطر الوحيد اللي بيموت فيه هو سطر الـmain اللي
اتقرا عليه، وكل الباقي قدرة وقرار - يعني أي رقم PR أو حالة شارد أو سعر بيتكتب
فيه بيكبر بسرعة أكبر من الملف، ومفيش فحص بيمسك ده.

الفحصين:

    python tools/docs_truth.py --tree docs/FEATURE-TREE.md
    python tools/docs_truth.py --constitution docs/CONSTITUTION.md

الأول: ممنوع في الشجرة رقم PR، أو حالة CI/شارد، أو سعر، وكل SHA مذكور لازم
يكون موجود في المستودع. التاني: كل Rule متذكور موجود، ومفيش رقم متكرر، وصفوف
جدول Article 5 بتطابق اللي اندمج فعلًا - الحالة من المجموعة المعلنة، والـSHA
موجود، ورقم الميرج في الصف بيخص الـSHA اللي قبله وبيمطابق رسالته، والـSHA سلف للـmain.

توليد الشجرة من الدستور مش هنا: ده الإصلاح الأكبر ومش نطاق الفحص ده.
"""
import argparse
import re
import subprocess
import sys

FORBIDDEN_TREE = (
    ("a pull request number", re.compile(r"(?<![\w&])#\d{1,4}\b")),
    ("CI or shard state", re.compile(
        r"\b(shard|check-run|check run|workflow run|run id|checks? green|"
        r"CI state|CI run)\b", re.IGNORECASE)),
    ("a price", re.compile(r"(\$\s?\d|\bUSD\b|\u20ac\s?\d|\bEGP\s?\d)")),
)
SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
RULE_REFERENCE = re.compile(r"\brules?\s+(\d+)(?:\s+and\s+(\d+))?", re.IGNORECASE)
RULE_ENTRY = re.compile(r"^(\d+)\.\s+\*\*", re.MULTILINE)
ARTICLE = re.compile(r"^##\s+Article\s+(\d+)\b.*$", re.MULTILINE)
STATUSES = ("merged", "PR open", "release published")
# كل صيغة بيقول بيها الصف إن حاجة اتمرجت: "(merge #80)"، "merge of #61"،
# "merge #69". الرقم لوحده مش كفاية - لازم يبقى جنب الـSHA اللي عمل الميرج.
MERGE_PR = re.compile(r"merge\s+(?:of\s+)?#(\d+)", re.IGNORECASE)


def read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def commit_exists(sha, root="."):
    done = subprocess.run(["git", "cat-file", "-e", sha + "^{commit}"], cwd=root,
                          capture_output=True)
    return done.returncode == 0


def commit_message(sha, root="."):
    done = subprocess.run(["git", "log", "-1", "--format=%B", sha], cwd=root,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    return done.stdout if done.returncode == 0 else ""


def is_ancestor(sha, of="origin/main", root="."):
    """True/False، أو None لما الإجابة مش موجودة في النسخة دي.

    `git merge-base --is-ancestor` بيرجع 1 للحالتين: «مش سلف» و«مش قادر أعرف»
    (مرجع مش موجود، أو نسخة shallow). الخلط بينهم كان بيقول 25 صف غلط في
    التشغيل اللي ماعندهوش تاريخ، وده اتهام للجدول بدل ما يكون اتهام للنسخة.
    """
    ref = subprocess.run(["git", "rev-parse", "--verify", "--quiet", of],
                         cwd=root, capture_output=True)
    if ref.returncode != 0:
        return None
    done = subprocess.run(["git", "merge-base", "--is-ancestor", sha, of],
                          cwd=root, capture_output=True)
    if done.returncode == 0:
        return True
    if done.returncode == 1:
        # 1 يعني «مش سلف» بس لو الكوميت نفسه موجود عندنا
        present = subprocess.run(["git", "cat-file", "-e", sha + "^{commit}"],
                                 cwd=root, capture_output=True)
        if present.returncode != 0:
            return None
        return False
    return None


def tree_problems(text, root="."):
    """(المشاكل، عدد الـSHAs اللي اتفحصت)."""
    problems = []
    for label, pattern in FORBIDDEN_TREE:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            problems.append("line %d: %s (%r); this file records capability and "
                            "decision, not commit history or state"
                            % (line, label, match.group(0)))
    shas = sorted(set(SHA.findall(text)))
    for sha in shas:
        if not commit_exists(sha, root):
            problems.append("%s is named in the tree and is not a commit in this "
                            "repository" % sha)
    return problems, len(shas)


def article_text(text, number):
    """نص مقال واحد من الدستور، أو "" لو مش موجود."""
    marks = list(ARTICLE.finditer(text))
    for index, mark in enumerate(marks):
        if int(mark.group(1)) == number:
            end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
            return text[mark.end():end]
    return ""


def constitution_rows(text):
    """(الصفوف، عدد الـSHAs) — الجدول اللي في Article 5، من غير أي git."""
    table = article_text(text, 5)
    rows = []
    shas = 0
    for line in table.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or set(stripped) <= set("|- "):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != 4 or cells[1].lower() not in STATUSES:
            continue
        rows.append((stripped, cells))
        shas += len(set(SHA.findall(stripped)))
    return rows, shas


def constitution_problems(text):
    """(المشاكل، {rows, rules}) — النص وحده: مفيش git، مفيش مراجع.

    ده النص اللي أي checkout يقدر يجيبه: القواعد موجودة، والإشارات ليها أرقام
    موجودة، ومفيش رقم متكرر، ومفيش صف بيقول «merge #N» من غير SHA قبله، والجدول
    اتقرا فعلًا. تاريخ الكوميتات مش هنا، وده مقصود: الفرع بيبقى أقدم من merges
    في main، فالسؤال ده بيتسأل في الـjob اللي main هو الـcheckout بتاعه.
    """
    problems = []
    rules_text = article_text(text, 7)
    numbers = [int(value) for value in RULE_ENTRY.findall(rules_text)]
    seen = set()
    for number in numbers:
        if number in seen:
            problems.append("rule %d is numbered twice in Article 7; one of the "
                            "two entries cannot be referenced" % number)
        seen.add(number)
    if not seen:
        problems.append("no numbered rule was found in Article 7, so every "
                        "reference below would pass for measuring nothing")
    for match in RULE_REFERENCE.finditer(text):
        for group in match.groups():
            if group is None:
                continue
            if int(group) not in seen:
                line = text.count("\n", 0, match.start()) + 1
                problems.append("line %d: Rule %s is referenced and Article 7 has "
                                "no rule with that number" % (line, group))
    rows, _shas = constitution_rows(text)
    for stripped, cells in rows:
        for match in MERGE_PR.finditer(stripped):
            if not list(SHA.finditer(stripped[:match.start()])):
                problems.append(
                    "Article 5 row %r says merge #%s and names no SHA before it, "
                    "so nothing in the row says which commit that merge produced"
                    % (cells[0][:40], match.group(1)))
    if not rows:
        problems.append("no Article 5 row was read, so the table check measured "
                        "nothing")
    return problems, {"rows": len(rows), "rules": len(numbers)}


def constitution_history_problems(text, root=".", main_ref="origin/main"):
    """(المشاكل، {rows, shas}) — تاريخ الكوميتات اللي الصفوف بتسمّيها.

    مابيسكتش لما الإجابة مش موجودة: مرجع مش موجود أو كوميت مش في النسخة =
    مشكلة باسمها، مش «مفيش مشاكل». وده الفرق بين فحص بيتحقق وفحص بيسيب نفسه.
    """
    problems = []
    rows, shas = constitution_rows(text)
    for stripped, cells in rows:
        status = cells[1].lower()
        for sha in sorted(set(SHA.findall(stripped))):
            if not commit_exists(sha, root):
                problems.append("Article 5 row %r names %s, which is not a commit "
                                "in this repository" % (cells[0][:40], sha))
                continue
            if status == "merged":
                ancestor = is_ancestor(sha, main_ref, root)
                if ancestor is None:
                    problems.append("Article 5 row %r is marked merged and this "
                                    "checkout cannot tell whether %s is an "
                                    "ancestor of %s: the commit or the ref is not "
                                    "in this clone" % (cells[0][:40], sha, main_ref))
                elif not ancestor:
                    problems.append("Article 5 row %r is marked merged and its SHA "
                                    "%s is not an ancestor of %s"
                                    % (cells[0][:40], sha, main_ref))
        for match in MERGE_PR.finditer(stripped):
            before = list(SHA.finditer(stripped[:match.start()]))
            if not before:
                continue
            nearest = before[-1].group(0)
            if ("#%s" % match.group(1)) not in commit_message(nearest, root):
                problems.append(
                    "Article 5 row %r says merge #%s next to %s, and %s does not "
                    "name that pull request in its commit message"
                    % (cells[0][:40], match.group(1), nearest[:8], nearest[:8]))
    if not rows:
        problems.append("no Article 5 row was read, so the history check measured "
                        "nothing")
    return problems, {"rows": len(rows), "shas": shas}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Fail when the feature tree or the constitution stops being "
                    "true.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--tree", metavar="PATH")
    which.add_argument("--constitution", metavar="PATH",
                       help="the text rules: rules, references, duplicates, rows")
    which.add_argument("--constitution-history", metavar="PATH",
                       help="the history rules: every SHA is a commit, every "
                            "merged row's SHA is an ancestor of the main ref")
    parser.add_argument("--main-ref", default="origin/main",
                        help="the ref a merged row's SHA must be an ancestor of")
    parser.add_argument("--root", default=".",
                        help="the repository to ask git about")
    args = parser.parse_args(argv)
    text = read(args.tree or args.constitution or args.constitution_history)
    if args.tree:
        problems, count = tree_problems(text, args.root)
        print("tree: %d SHA(s) checked against %s" % (count, args.root))
    elif args.constitution:
        problems, counts = constitution_problems(text)
        print("constitution: %d rule(s), %d Article 5 row(s) (text only, no "
              "history)" % (counts["rules"], counts["rows"]))
    else:
        problems, counts = constitution_history_problems(text, args.root,
                                                         args.main_ref)
        print("constitution history: %d Article 5 row(s), %d SHA(s) checked "
              "against %s" % (counts["rows"], counts["shas"], args.main_ref))
    if problems:
        for problem in problems:
            print("- " + problem)
        print("%d problem(s)" % len(problems))
        return 1
    print("no drift")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
