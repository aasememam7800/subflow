#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوّابة شجرة الدمج: الشجرة اللي اندمجت هي نفس الشجرة اللي اتعمل عليها الفحص.

الحكاية: PR اندمج على شجرة، والدليل إن الشجرة المدموجة هي الشجرة المفحوصة كان
مقارنة عملها وكيل بإيده. مقارنة زي دي مش دليل: مفيش حد يعيدها، ومفيش حاجة
بتفشل لما تتحصل غلط، وقاعدة الدستور 25 بتقول إن الفحص على SHA والـSHA اللي
بيتكلم عنه حد لازم يكون واحد.

الحل إن الدمج بيتعاد بنفسه من الطرفين: أي دمج نظيف لـ(p1, p2) ليه شجرة واحدة
معروفة، وgit بيقدر يطلعها من غير ما يعمل commit. فالبوّابة بتقارن:

    شجرة الـmerge commit اللي على المستودع   <=>   شجرة إعادة بناء الدمج

- متطابقتين: الشجرة اللي في المستودع هي الدمج الحتمي للطرفين، فأي run فحص
  نفس الطرفين فحص نفس الشجرة بالظبط (والبوّابة التانية بتقارن الشهادات بالـSHA).
- مختلفتين: الشجرة فيها حاجة مش من الدمج (تعديل بإيد، حل تعارض، أو دمج على
  base غير اللي اتفحص) — وده بالظبط اللي المقارنة اليدوية كانت بتعديه.

على push: commit اللي مش merge (squash/rebase) مالوش دمج يتعاد، فالبوّابة
بتقول كده صريح وتفشل، إلا لو اتقالها --allow-single-parent: ساعتها بتطبع
الشجرة وتكتب إن الربط بيتعمل من ناحية الـPR بالشهادة، مش بالتخمين.

الاستخدام:
    python tools/merge_tree_gate.py                      # HEAD
    python tools/merge_tree_gate.py --commit <sha>
    python tools/merge_tree_gate.py --commit <sha> --allow-single-parent
    python tools/merge_tree_gate.py --base <sha> --head <sha> --expect-tree <tree>
    python tools/merge_tree_gate.py --self-test
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile


def git(root, *args):
    return subprocess.run(("git",) + args, cwd=str(root), capture_output=True,
                          text=True, check=False)


def require_rev(root, spec):
    result = git(root, "rev-parse", "--verify", spec)
    if result.returncode != 0:
        raise SystemExit("cannot resolve %s in %s: %s"
                         % (spec, root, result.stderr.strip()))
    return result.stdout.strip()


def tree_of(root, rev):
    return require_rev(root, "%s^{tree}" % rev)


def parents_of(root, rev):
    result = git(root, "rev-list", "--parents", "-n", "1", rev)
    if result.returncode != 0:
        raise SystemExit("cannot read the parents of %s: %s"
                         % (rev, result.stderr.strip()))
    return result.stdout.split()[1:]


def diff_names(root, left_tree, right_tree, limit=40):
    """الملفات اللي بتفرق بين شجرتين — الدليل اللي بيتقرا وقت الفشل."""
    result = git(root, "diff-tree", "-r", "--name-status", left_tree, right_tree)
    if result.returncode != 0:
        return []
    rows = [row for row in result.stdout.splitlines() if row.strip()]
    return rows[:limit]


def _merge_tree_write_tree(root, left, right):
    """git 2.38+: الدمج في الشجرة نفسها بلا worktree."""
    result = git(root, "merge-tree", "--write-tree", "--name-only", left, right)
    if result.returncode == 0:
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        if not lines:
            return None, [], "merge-tree printed no tree"
        return lines[0].strip(), [], ""
    if result.returncode == 1:
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        return None, lines[1:], ""
    return None, [], result.stderr.strip() or "merge-tree failed"


def _worktree_merge(root, left, right):
    """الاحتياطي لما git أقدم من 2.38: دمج حقيقي في worktree مؤقت بلا commit."""
    scratch = tempfile.mkdtemp(prefix="merge-tree-")
    added = False
    try:
        add = git(root, "worktree", "add", "--detach", scratch, left)
        if add.returncode != 0:
            return None, [], "cannot create a scratch worktree: %s" % add.stderr.strip()
        added = True
        merge = git(scratch, "merge", "--no-commit", "--no-ff",
                    "-m", "reconstruct the merge", right)
        if merge.returncode != 0:
            conflicted = git(scratch, "diff", "--name-only", "--diff-filter=U")
            names = [name for name in conflicted.stdout.splitlines() if name.strip()]
            return None, names, ""
        written = git(scratch, "write-tree")
        if written.returncode != 0:
            return None, [], "cannot write the merged tree: %s" % written.stderr.strip()
        return written.stdout.strip(), [], ""
    finally:
        if added:
            git(root, "worktree", "remove", "--force", scratch)
            git(root, "worktree", "prune")
        shutil.rmtree(scratch, ignore_errors=True)


def reconstruct(root, left, right):
    """شجرة الدمج الحتمية لطرفين، وقائمة التعارض لو فيه تعارض."""
    tree, conflicts, error = _merge_tree_write_tree(root, left, right)
    if tree or conflicts:
        return tree, conflicts, error
    if "unknown option" in error or "usage:" in error:
        return _worktree_merge(root, left, right)
    return None, [], error


def check_commit(root, rev, allow_single_parent=False):
    """يقارن شجرة الـcommit اللي في المستودع بشجرة إعادة بناء الدمج."""
    landed = require_rev(root, "%s^{commit}" % rev)
    landed_tree = tree_of(root, landed)
    parents = parents_of(root, landed)
    print("=" * 68)
    print("merge tree identity")
    print("  commit : %s" % landed)
    print("  tree   : %s" % landed_tree)
    print("  parents: %s" % (" ".join(parents) or "(none)"))
    if len(parents) == 2:
        left, right = parents
        rebuilt, conflicts, error = reconstruct(root, left, right)
        if conflicts:
            print("  rebuilt: the two parents do not merge cleanly (%d conflict(s))"
                  % len(conflicts))
            for name in conflicts[:40]:
                print("    conflict: %s" % name)
            print("  MISMATCH: this tree carries a conflict resolution no "
                  "reconstruction can reproduce, so no run can be shown to have "
                  "tested it")
            print("=" * 68)
            return 1
        if not rebuilt:
            print("  cannot rebuild the merge: %s" % (error or "unknown error"))
            print("  MISMATCH: a gate that cannot rebuild cannot vouch for the tree")
            print("=" * 68)
            return 1
        print("  rebuilt: %s (merge of %s and %s)" % (rebuilt, left, right))
        if rebuilt == landed_tree:
            print("  MATCH: the landed tree is exactly the merge of its two parents")
            print("=" * 68)
            return 0
        print("  MISMATCH: the landed tree is not the merge of its two parents")
        for row in diff_names(root, rebuilt, landed_tree):
            print("    %s" % row)
        print("=" * 68)
        return 1
    if len(parents) == 1:
        note = ("single-parent commit: a squash or rebase landing has no merge "
                "to rebuild; the tree is this commit's own")
        print("  " + note)
        if allow_single_parent:
            print("  NOT A MERGE: accepted because this event allows a landing "
                  "without a merge; the PR-side identity is what anchors it")
            print("=" * 68)
            return 0
        print("  MISMATCH: no merge to compare against, and this event does not "
              "allow that (pass --allow-single-parent where it does)")
        print("=" * 68)
        return 1
    print("  MISMATCH: %d parents is not a merge this gate can rebuild"
          % len(parents))
    print("=" * 68)
    return 1


def check_pair(root, base, head, expect_tree):
    """فحص صريح لطرفين: إعادة بناء الدمج ومقارنتها بشجرة معروفة."""
    print("=" * 68)
    print("merge tree identity (explicit pair)")
    print("  base   : %s" % base)
    print("  head   : %s" % head)
    print("  expect : %s" % expect_tree)
    rebuilt, conflicts, error = reconstruct(root, base, head)
    if conflicts:
        print("  the two sides do not merge cleanly: %s" % ", ".join(conflicts[:40]))
        print("  MISMATCH")
        print("=" * 68)
        return 1
    if not rebuilt:
        print("  cannot rebuild the merge: %s" % (error or "unknown error"))
        print("  MISMATCH")
        print("=" * 68)
        return 1
    print("  rebuilt: %s" % rebuilt)
    if rebuilt == expect_tree:
        print("  MATCH")
        print("=" * 68)
        return 0
    print("  MISMATCH: the checked tree is not the merge of the two sides")
    for row in diff_names(root, rebuilt, expect_tree):
        print("    %s" % row)
    print("=" * 68)
    return 1


# ---------------------------------------------------------------- self-test

def _commit(root, message, path, text):
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full), exist_ok=True) if os.path.dirname(full) else None
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(text)
    git(root, "add", "-A")
    git(root, "commit", "-m", message)


def self_test():
    """يبني مستودع صغير ويوري إن البوّابة بتفشل على كل حالة مكسورة."""
    cases = []
    scratch = tempfile.mkdtemp(prefix="merge-gate-selftest-")
    root = os.path.join(scratch, "repo")
    os.makedirs(root)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "gate@example.invalid")
    git(root, "config", "user.name", "gate self-test")
    git(root, "config", "commit.gpgsign", "false")
    _commit(root, "base", "a.txt", "one\n")
    git(root, "checkout", "-q", "-b", "feature")
    _commit(root, "feature work", "b.txt", "feature\n")
    git(root, "checkout", "-q", "main")
    _commit(root, "main work", "c.txt", "main\n")
    git(root, "merge", "--no-ff", "-m", "merge feature", "feature")
    clean_merge = require_rev(root, "HEAD")
    cases.append(("a clean merge commit", clean_merge, False, 0))

    # نفس الدمج بس بشجرة اتلمست: الأبوان زي ما هما، والشجرة مش شجرة الدمج.
    # ده بالظبط اللي المقارنة اليدوية كانت بتعديه: "الشجرة المدموجة" بتتقال
    # من غير ما حد يعيد بناءها.
    git(root, "checkout", "-q", clean_merge)
    _commit(root, "tamper the merge tree", "a.txt", "one\ntwo\n")
    git(root, "reset", "--soft", clean_merge)
    git(root, "commit", "--amend", "--no-edit", "--allow-empty")
    edited_merge = require_rev(root, "HEAD")
    cases.append(("a merge commit whose tree was edited", edited_merge, False, 1))

    # تعارض اتحل بإيد: إعادة البناء بتفشل، فالبوّابة لازم تفشل
    git(root, "checkout", "-q", "-b", "conflict-a", "main")
    _commit(root, "a side", "shared.txt", "a\n")
    git(root, "checkout", "-q", "-b", "conflict-b", "main")
    _commit(root, "b side", "shared.txt", "b\n")
    git(root, "checkout", "-q", "conflict-a")
    merge = git(root, "merge", "--no-ff", "conflict-b")
    if merge.returncode != 0:
        with open(os.path.join(root, "shared.txt"), "w", encoding="utf-8") as handle:
            handle.write("resolved\n")
        git(root, "add", "shared.txt")
        git(root, "commit", "-m", "merge with a hand resolution")
    resolved_merge = require_rev(root, "HEAD")
    cases.append(("a merge with a hand-resolved conflict", resolved_merge, False, 1))

    _commit(root, "plain commit", "d.txt", "plain\n")
    plain = require_rev(root, "HEAD")
    cases.append(("a single-parent commit", plain, False, 1))
    cases.append(("a single-parent commit, explicitly allowed", plain, True, 0))

    failures = 0
    print("self-test: the gate must fail where the tree is not the merge")
    for name, rev, allow, want in cases:
        code = check_commit(root, rev, allow_single_parent=allow)
        verdict = "PASS" if code == want else "FAIL"
        if code != want:
            failures += 1
        print("SELF-TEST %s: %s -> exit %d (wanted %d)"
              % (verdict, name, code, want))
        print("")
    shutil.rmtree(scratch, ignore_errors=True)
    print("self-test: %d case(s), %d failure(s)" % (len(cases), failures))
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the checkout to read")
    parser.add_argument("--commit", default="HEAD", help="the landed commit")
    parser.add_argument("--base", default="", help="explicit base side")
    parser.add_argument("--head", default="", help="explicit head side")
    parser.add_argument("--expect-tree", default="",
                        help="the tree the pair is expected to produce")
    parser.add_argument("--allow-single-parent", action="store_true",
                        help="accept a landing that has no merge to rebuild")
    parser.add_argument("--self-test", action="store_true",
                        help="prove the gate fails on a tree that is not the merge")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.base or args.head or args.expect_tree:
        if not (args.base and args.head and args.expect_tree):
            parser.error("--base, --head and --expect-tree go together")
        return check_pair(args.root, args.base, args.head, args.expect_tree)
    return check_commit(args.root, args.commit,
                        allow_single_parent=args.allow_single_parent)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
