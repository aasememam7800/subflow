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

على push: الحدث مالوش طرفين، فالكوميت بيتعاد بناؤه من أبويه هو. ده يثبت إن
الدمج حتمي، ومش يثبت إن الشجرة دي هي اللي اشتغلت عليها الفحوص — وده ادعاء
مختلف، فالبوّابة مش بتاخد شجرة متوقعة من الـrun نفسه (ده هيكون دايري: الشجرة
اللي على القرص بتتقارن بنفسها). اللي بيقارن الشجرة المفحوصة على المسار ده هو
شهادة run الـPR: --tested-identity، ومن غيرها البوّابة بتفشل — كوميت دمج كان
أو كوميت واحد. الحتمية لوحدها وضع أضيق بيتطلب بالاسم (--determinism-only)،
واللوج بيقول ساعتها إن ده كل اللي بيثبته. --allow-single-parent لسه مقبول عشان
النداءات القديمة ما تتكسرش، ومش بيحكم حاجة.

على pull_request المقارنة بالشجرة المفحوصة بتتعمل من الحدث نفسه: --base
و--head و--expect-tree، والشجرة المتوقعة هي اللي الـrun قاسها. على merge_group
الحدث مش بيسمّي طرف مستقل: head_sha هو الدمج اللي بيتفحص، فالمسار ده بيطلب
--determinism-only بالاسم وبيقول إنه مش بيقارن الشجرة المفحوصة.

الاستخدام:
    python tools/merge_tree_gate.py                      # HEAD
    python tools/merge_tree_gate.py --commit <sha> --tested-identity <files>
    python tools/merge_tree_gate.py --commit <sha> --determinism-only
    python tools/merge_tree_gate.py --base <sha> --head <sha> --expect-tree <tree>
    python tools/merge_tree_gate.py --self-test
"""
import argparse
import contextlib
import io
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


def read_tested_identity(paths):
    """شهادات من run تاني (الـPR): الـcommit والشجرة اللي اشتغل عليهم فعلًا.

    بتاخد أكتر من ملف، والملف نفسه ممكن يكون سجل واحد أو لستة سجلات. مش
    بنختار واحد منهم هنا: الاختيار حكم، ومكانه choose_identity.
    """
    import json as _json
    if isinstance(paths, str):
        paths = [paths]
    records = []
    for path in paths:
        try:
            with open(path, encoding="utf-8") as handle:
                loaded = _json.load(handle)
        except Exception as error:
            raise SystemExit("cannot read the tested identity %s: %s" % (path, error))
        if isinstance(loaded, list):
            records.extend(loaded)
        else:
            records.append(loaded)
    for record in records:
        for key in ("commit", "tree"):
            if not record.get(key):
                raise SystemExit("the tested identity %s has no %s" % (paths, key))
    return records


def identity_base(record):
    """القاعدة اللي الشهادة اتولدت عليها: أول أب للكوميت اللي اتفحص."""
    parents = record.get("parents") or []
    return parents[0] if parents else ""


def identity_head(record):
    """الرأس اللي الشهادة بتتكلم عنه: تاني أب لدمج، أو الكوميت نفسه."""
    parents = record.get("parents") or []
    return parents[1] if len(parents) > 1 else record.get("commit", "")


def choose_identity(records, landed_parent):
    """شهادة واحدة تتحكم: التكرار أو أكتر من قاعدة للرأس نفسه فشل، مش اختيار.

    الاختيار بين شهادتين حكم من غير دليل: الشهادتين بيقولوا حاجات مختلفة،
    والبوّابة مش عارفة أنهي واحدة اللي الـPR اشتغل عليها. الفشل هنا أوضح من
    اختيار صامت — و`head -1` في الـworkflow كان بالظبط الاختيار الصامت ده.
    """
    if not records:
        return None, ""
    by_head = {}
    for record in records:
        by_head.setdefault(identity_head(record), []).append(record)
    if len(by_head) > 1:
        return None, ("the tested identities name %d different heads (%s), so the "
                      "landing cannot be mapped to one candidate"
                      % (len(by_head), ", ".join(sorted(h or "(none)" for h in by_head))))
    head, group = next(iter(by_head.items()))
    bases = {}
    for record in group:
        bases.setdefault(identity_base(record), []).append(record)
    if len(bases) > 1:
        return None, ("head %s has %d candidate bases (%s): the conflict is the "
                      "identity, not the landing"
                      % (head, len(bases),
                         ", ".join(sorted(b or "(none)" for b in bases))))
    if len(group) > 1:
        return None, ("head %s on base %s appears %d times: duplicate records are "
                      "a conflict, not agreement"
                      % (head, next(iter(bases)) or "(none)", len(group)))
    record = group[0]
    base = identity_base(record)
    if not base:
        return None, ("the tested identity for head %s carries no base, so it "
                      "cannot be mapped to a known candidate" % head)
    if landed_parent and base != landed_parent:
        return None, ("the landing sits on %s, the tested identity was produced on "
                      "%s: a tree that happens to match does not make them the same "
                      "landing" % (landed_parent, base))
    return record, ""


_OUTCOME = ["refused"]


def check_commit(root, rev, allow_single_parent=False, tested_identity=None,
                 determinism_only=False):
    """يبني الحكم على مسار مالوش طرفين من الحدث (push وworkflow_dispatch).

    الادعاء هنا محدود باللي الدليل بيحمله: الكوميت بيتعاد بناؤه من أبويه هو،
    فالثابت إن الدمج حتمي. مفيش طرفين من الحدث، فمفيش حاجة تثبت إن الشجرة دي
    هي اللي اشتغلت عليها الفحوص. البوّابة بتقول ده صريح بدل ما تدّعيه، وبتاخد
    الشجرة المتوقعة من بره الـrun فقط (--expect-tree مع --base/--head).
    """
    landed = require_rev(root, "%s^{commit}" % rev)
    landed_tree = tree_of(root, landed)
    parents = parents_of(root, landed)
    print("=" * 68)
    print("merge tree identity (push, dispatch or merge group: no independent "
          "second side)")
    print("  commit : %s" % landed)
    print("  tree   : %s" % landed_tree)
    print("  parents: %s" % (" ".join(parents) or "(none)"))
    if tested_identity:
        print("  CLAIM  : the tested tree is compared against the identity the PR's "
              "own run recorded, not against this commit's own tree")
    elif determinism_only:
        print("  CLAIM  : determinism only, and only because --determinism-only says "
              "so out loud. This run shows the landing is the merge of its own "
              "parents; it does not show this tree is the tree the checks ran on, "
              "because no tested identity was supplied")
    else:
        print("  CLAIM  : none yet. A landing is accepted here only against a tested "
              "identity recorded outside this run; without one this gate has nothing "
              "to compare and will fail")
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
            if not tested_identity:
                if determinism_only:
                    print("  MODE   : determinism only (--determinism-only). No tested "
                          "identity was supplied, so the tested tree is NOT compared; "
                          "that is the whole claim, and it is narrower on purpose")
                    _OUTCOME[0] = "determinism-only"
                    print("  MATCH: the landing is exactly the merge of its two parents")
                    print("=" * 68)
                    return 0
                print("  MISMATCH: the landing is the merge of its two parents, and "
                      "that is all this run can show. No tested identity was "
                      "supplied, so the tested tree was not compared — a merge "
                      "landing does not get to pass on determinism alone. Pass the "
                      "PR run's identity, or --determinism-only to accept the "
                      "narrower claim on the record")
                print("=" * 68)
                return 1
            if tested_identity:
                record, conflict = choose_identity(tested_identity, parents[0])
                if conflict:
                    print("  tested : %s" % conflict)
                    print("  MISMATCH: the tested identity does not describe this "
                          "landing")
                    print("=" * 68)
                    return 1
                if identity_head(record) != parents[1]:
                    print("  tested : head %s (commit %s)"
                          % (identity_head(record) or "(none)",
                             record.get("commit", "?")))
                    print("  landing: second parent %s" % parents[1])
                    print("  MISMATCH: the identity was recorded for another head. An "
                          "equal base and an equal tree do not identify the head: two "
                          "different heads can produce the same tree")
                    print("=" * 68)
                    return 1
                if record["tree"] != landed_tree:
                    print("  tested : %s (from %s)"
                          % (record["tree"], record.get("commit", "?")))
                    print("  landing: %s" % landed_tree)
                    print("  MISMATCH: the landing is not the tree the PR's run tested")
                    for row in diff_names(root, record["tree"], landed_tree):
                        print("    %s" % row)
                    print("=" * 68)
                    return 1
                _OUTCOME[0] = "tested-tree-compared-saved-identity"
                print("  tested : %s (commit %s) — MATCH"
                      % (record["tree"], record["commit"]))
            print("  MATCH: the landing is exactly the merge of its two parents")
            print("=" * 68)
            return 0
        print("  MISMATCH: the landing is not the merge of its two parents")
        for row in diff_names(root, rebuilt, landed_tree):
            print("    %s" % row)
        print("=" * 68)
        return 1
    if len(parents) == 1:
        note = ("single-parent commit: a squash or rebase landing has no merge "
                "to rebuild; the tree is this commit's own")
        print("  " + note)
        # الرفض الافتراضي: كوميت واحد مالوش دمج يتعاد، فمفيش حاجة تتقارن —
        # وبوّابة بتعدّي من غير مقارنة هي بوّابة بتقول إنها فحصت وهي مافحصتش.
        # المقارنة ممكنة بس لو الشجرة المفحوصة جاية من شهادة run تاني.
        if not tested_identity:
            print("  MISMATCH: no merge to rebuild and no tested tree to compare "
                  "against, so this run would pass without comparing anything")
            print("=" * 68)
            return 1
        # --allow-single-parent لسه مقبول عشان الـworkflow والنداءات القديمة
        # ما تتكسرش، ومش بيحكم حاجة: كان بيطلب من اللي بيشغّل البوّابة يقول
        # إن الشكل ده متوقع، والشهادة أصلاً بتقول أي شكل ده.
        record, conflict = choose_identity(tested_identity, parents[0])
        if conflict:
            print("  tested : %s" % conflict)
            print("  MISMATCH: the tested identity does not describe this landing")
            print("=" * 68)
            return 1
        if record["tree"] != landed_tree:
            print("  tested : %s (from %s at %s)"
                  % (record["tree"], record.get("commit", "?"),
                     record.get("github_ref", "?")))
            print("  landing: %s" % landed_tree)
            print("  MISMATCH: the landing is not the tree the PR's run tested")
            for row in diff_names(root, record["tree"], landed_tree):
                print("    %s" % row)
            print("=" * 68)
            return 1
        _OUTCOME[0] = "tested-tree-compared-saved-identity"
        print("  tested : %s (commit %s)"
              % (record["tree"], record["commit"]))
        print("  MATCH: the landing is the tree the PR's own run recorded")
        print("=" * 68)
        return 0
    print("  MISMATCH: %d parents is not a merge this gate can rebuild"
          % len(parents))
    print("=" * 68)
    return 1


def check_pair(root, base, head, expect_tree, commit=""):
    """فحص صريح لطرفين: إعادة بناء الدمج ومقارنتها بالشجرة اللي الـrun قاسها.

    الطرفان بيتقالوا من الحدث (base وhead بتاع الـPR)، والشجرة المتوقعة من شهادة
    الـrun — فمفيش حاجة هنا متاخدة من الكوميت اللي بيتفحص.
    """
    print("=" * 68)
    print("merge tree identity (explicit pair)")
    print("  base   : %s" % base)
    print("  head   : %s" % head)
    print("  expect : %s" % expect_tree)
    if commit:
        checked = tree_of(root, commit)
        print("  checked: %s" % checked)
        if checked != expect_tree:
            print("  MISMATCH: the checked-out commit is not the tree the run "
                  "measured")
            print("=" * 68)
            return 1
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
        _OUTCOME[0] = "tested-tree-compared-pr-event"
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
    cases.append(("a clean merge commit", clean_merge, False, 0, None))

    # نفس الدمج بس بشجرة اتلمست: الأبوان زي ما هما، والشجرة مش شجرة الدمج.
    # ده بالظبط اللي المقارنة اليدوية كانت بتعديه: "الشجرة المدموجة" بتتقال
    # من غير ما حد يعيد بناءها.
    git(root, "checkout", "-q", clean_merge)
    _commit(root, "tamper the merge tree", "a.txt", "one\ntwo\n")
    git(root, "reset", "--soft", clean_merge)
    git(root, "commit", "--amend", "--no-edit", "--allow-empty")
    edited_merge = require_rev(root, "HEAD")
    cases.append(("a merge commit whose tree was edited", edited_merge, False, 1, None))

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
    cases.append(("a merge with a hand-resolved conflict", resolved_merge, False, 1, None))

    _commit(root, "plain commit", "d.txt", "plain\n")
    plain = require_rev(root, "HEAD")
    cases.append(("a single-parent commit", plain, False, 1, None))
    # كوميت واحد مع --allow-single-parent من غير شجرة مفحوصة: البوّابة كانت
    # بتعدّيه من غير أي مقارنة، وده اللي خلّى الاسم بيدّعي أكتر من الفحص.
    cases.append(("a single-parent commit, allowed but nothing to compare",
                  plain, True, 1, None))
    plain_tree = tree_of(root, plain)
    plain_parent = parents_of(root, plain)[0]
    wrong_base = parents_of(root, clean_merge)[1]
    landing_identity = {"commit": plain, "tree": plain_tree,
                        "parents": [plain_parent, plain],
                        "github_ref": "refs/pull/1/merge"}
    cases.append(("a single-parent commit whose tested tree is the landing",
                  plain, True, 0, [landing_identity]))
    # شهادة بتطابق الرأس والقاعدة والشجرة من غير --allow-single-parent: البوّابة
    # كانت بتفشل هنا، والفلاج ما كانش بيحمل دليل — الشهادة هي اللي بتثبت الشكل.
    cases.append(("a matching identity with no flag at all",
                  plain, False, 0, [landing_identity]))

    # الحالات اللي مراجع محمد طلبها بالاسم: كل واحدة لازم تفشل لو الحارس بتاعها
    # اتشال، وكل واحدة لازم تقول سبب الفشل — الفشل اللي مالوش سبب مش تشخيص.
    guarded = [
        ("1 no tested identity at all",
         plain, True, None, 1, "no merge to rebuild and no tested tree"),
        ("2 the identity was produced on another base",
         plain, True, [dict(landing_identity, parents=[wrong_base, plain])], 1,
         "was produced on"),
        ("3 two candidate bases for one head",
         plain, True,
         [landing_identity, dict(landing_identity, parents=[wrong_base, plain])], 1,
         "candidate bases"),
        ("3b the same record twice",
         plain, True, [landing_identity, dict(landing_identity)], 1, "appears 2 times"),
        ("4 the exact base but another tree",
         plain, True, [dict(landing_identity, tree=tree_of(root, clean_merge))], 1,
         "the landing is not the tree the PR's run tested"),
        ("5 a tested identity with no base",
         plain, True, [{"commit": plain, "tree": plain_tree}], 1, "carries no base"),
    ]
    guarded_results = []
    for name, rev, allow, identity, want, needle in guarded:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = check_commit(root, rev, allow_single_parent=allow,
                                tested_identity=identity)
        printed = buffer.getvalue()
        ok = code == want and needle in printed
        guarded_results.append((name, ok, code, want, needle in printed))

    failures = 0
    print("self-test: the gate must fail where the tree is not the merge")
    for name, rev, allow, want, identity in cases:
        code = check_commit(root, rev, allow_single_parent=allow,
                            tested_identity=identity, determinism_only=True)
        verdict = "PASS" if code == want else "FAIL"
        if code != want:
            failures += 1
        print("SELF-TEST %s: %s -> exit %d (wanted %d)"
              % (verdict, name, code, want))
        print("")

    for name, ok, code, want, needle in guarded_results:
        print("SELF-TEST %s: %s -> exit %d (wanted %d), says why %s"
              % ("PASS" if ok else "FAIL", name, code, want, needle))
        if not ok:
            failures += 1
    print("")

    # كوميت دمج من غير شهادة: كان بيعدّي على الحتمية وحدها. الحتمية مش
    # مقارنة للشجرة المفحوصة، فالفشل هنا هو الافتراضي، والوضع الأضيق بيتقال
    # بالاسم لما حد يطلبه.
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = check_commit(root, clean_merge)
    printed = buffer.getvalue()
    ok = code == 1 and "No tested identity was supplied" in printed
    failures += 0 if ok else 1
    print("SELF-TEST %s: a merge with no tested identity fails closed -> exit %d "
          "(wanted 1), says why %s"
          % ("PASS" if ok else "FAIL", code, "No tested identity" in printed))
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = check_commit(root, clean_merge, determinism_only=True)
    printed = buffer.getvalue()
    ok = code == 0 and "determinism only (--determinism-only)" in printed
    failures += 0 if ok else 1
    print("SELF-TEST %s: --determinism-only accepts and names the narrower claim -> "
          "exit %d (wanted 0), names it %s"
          % ("PASS" if ok else "FAIL", code,
             "determinism only (--determinism-only)" in printed))
    cases.append(("a merge with no identity fails closed", clean_merge, False, 1, None))
    cases.append(("--determinism-only names the narrower claim", clean_merge, False, 0, None))

    # قاعدة مطابقة وشجرة مطابقة ورأس مختلف: الشجرة مش بتعرّف الرأس، لأن
    # رأسين مختلفين ممكن يطلّعوا نفس الشجرة. لازم يفشل ويسمّي الرأسين.
    merge_base = parents_of(root, clean_merge)[0]
    merge_head = parents_of(root, clean_merge)[1]
    other_head = plain if plain != merge_head else resolved_merge
    wrong_head_identity = {"commit": clean_merge,
                           "tree": tree_of(root, clean_merge),
                           "parents": [merge_base, other_head],
                           "github_ref": "refs/pull/1/merge"}
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = check_commit(root, clean_merge,
                            tested_identity=[wrong_head_identity])
    printed = buffer.getvalue()
    ok = (code == 1 and "recorded for another head" in printed
          and merge_head in printed and other_head in printed)
    failures += 0 if ok else 1
    print("SELF-TEST %s: a matching base and tree with another head -> exit %d "
          "(wanted 1), names both heads %s"
          % ("PASS" if ok else "FAIL", code,
             merge_head in printed and other_head in printed))

    # مسار الـpush: مفيش طرفين من الحدث، فالبوّابة لازم تقول إنها مش بتثبت
    # الشجرة المفحوصة، وممنوع تطبع ادعاء المطابقة
    measured = tree_of(root, clean_merge)
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = check_commit(root, clean_merge)
    printed = buffer.getvalue()
    says_none = "CLAIM  : none yet" in printed
    overclaims = ("tested tree is" in printed
                  or "MATCH: the measured tree" in printed)
    ok = code == 1 and says_none and not overclaims
    print("SELF-TEST %s: a push run with no identity claims nothing -> exit %d "
          "(wanted 1), claim line %s, no tested-tree claim %s"
          % ("PASS" if ok else "FAIL", code, says_none, not overclaims))
    if not ok:
        failures += 1
    cases.append(("a push run with no identity claims nothing", clean_merge, False, 1,
                  None))

    # نفس المسار لو حاول ياخد شجرة متوقعة من الـrun نفسه: لازم يترفض
    rejected = False
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            main(["--root", root, "--commit", clean_merge,
                  "--expected-tree", measured])
    except SystemExit as exit_error:
        rejected = exit_error.code not in (0, None)
    print("SELF-TEST %s: a push run given its own measured tree is refused -> %s"
          % ("PASS" if rejected else "FAIL", rejected))
    if not rejected:
        failures += 1
    cases.append(("a circular expected tree is refused", clean_merge, False, 0))

    # دمج نظيف على قاعدة تانية: إعادة البناء بتنجح، والشجرة مش هي اللي اتفحصت
    git(root, "checkout", "-q", "-b", "other-base", clean_merge)
    _commit(root, "another base", "e.txt", "other\n")
    other_base = require_rev(root, "HEAD")
    head_of_merge = parents_of(root, clean_merge)[1]
    code = check_pair(root, other_base, head_of_merge, measured)
    print("SELF-TEST %s: a clean merge on a different base -> exit %d (wanted 1)"
          % ("PASS" if code == 1 else "FAIL", code))
    if code != 1:
        failures += 1
    cases.append(("a clean merge on a different base", other_base, False, 1))

    # الطرفين من الحدث، والكوميت اللي على القرص مش شجرتهم: البوّابة تفشل
    base_of_clean = parents_of(root, clean_merge)[0]
    code = check_pair(root, base_of_clean, head_of_merge, measured,
                      commit=other_base)
    print("SELF-TEST %s: the checked commit is not the tree the event names -> "
          "exit %d (wanted 1)" % ("PASS" if code == 1 else "FAIL", code))
    if code != 1:
        failures += 1
    cases.append(("the checked commit is not the event's tree", other_base, False, 1))

    shutil.rmtree(scratch, ignore_errors=True)
    print("self-test: %d table case(s) + %d guarded case(s) + the standalone "
          "checks above, %d failure(s)"
          % (len(cases), len(guarded_results), failures))
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the checkout to read")
    parser.add_argument("--commit", default="",
                        help="the landed commit (default HEAD); with --base/--head "
                             "it is the commit that must carry the expected tree")
    parser.add_argument("--base", default="", help="explicit base side")
    parser.add_argument("--head", default="", help="explicit head side")
    parser.add_argument("--expect-tree", default="",
                        help="the tree the pair is expected to produce")
    parser.add_argument("--expected-tree", default="",
                        help="a tree measured OUTSIDE this run; refused on the "
                             "commit path, where it would be the commit's own "
                             "tree compared with itself")
    parser.add_argument("--allow-single-parent", action="store_true",
                        help="accepted for compatibility and decides nothing: a "
                             "single-parent landing is accepted when --tested-identity "
                             "supplies a matching tree, flag or no flag")
    parser.add_argument("--determinism-only", action="store_true",
                        help="accept a merge landing on determinism alone when no "
                             "tested identity is available, and say so out loud. "
                             "Without this flag a landing with no identity fails")
    parser.add_argument("--tested-identity", nargs="+", default=[],
                        help="the ci-identity JSON written by the PR's own run: the "
                             "tree the checks actually ran on. Pass every candidate; "
                             "two records that disagree are a conflict, not a choice")
    parser.add_argument("--self-test", action="store_true",
                        help="prove the gate fails on a tree that is not the merge")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.base or args.head or args.expect_tree:
        if not (args.base and args.head and args.expect_tree):
            parser.error("--base, --head and --expect-tree go together")
        code = check_pair(args.root, args.base, args.head, args.expect_tree,
                          commit=args.commit)
        print("  OUTCOME: %s" % _OUTCOME[0])
        return code
    if args.expected_tree:
        parser.error("--expected-tree is circular on this path: the only tree a "
                     "push run has is the one it checked out, so comparing it "
                     "with itself proves nothing. Pass --base and --head from the "
                     "event instead, or drop it and let the gate say what it can "
                     "and cannot claim")
    identity = (read_tested_identity(args.tested_identity)
                if args.tested_identity else None)
    code = check_commit(args.root, args.commit or "HEAD",
                        allow_single_parent=args.allow_single_parent,
                        tested_identity=identity,
                        determinism_only=args.determinism_only)
    # آخر سطر: اللي البوّابة قررته فعلًا، عشان الملخص ما يخمّنش من فرع الحدث.
    print("  OUTCOME: %s" % _OUTCOME[0])
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
