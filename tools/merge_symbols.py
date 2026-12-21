# -*- coding: utf-8 -*-
"""بوّابة الرموز بعد الدمج: كل اسم عام في أي أب لازم يكون موجود في النتيجة.

الحكاية اللي الراجل ده اتعمل عشانها: دمج نزّل ملف من main كان فيه القارئ
(`KEY_STATE` و`engine_blocker`)، وضيّع الكاتب (`set_key_state`) اللي كان في
الفرع التاني. الاختبارات اللي مش بتنادي الكاتب عدّت، وبوّابة القدرات شافت
الشاشة سليمة، والنتيجة إن «المفتاح المخزّن ما اتقراش» بقت تتقري «مفيش مفتاح»
من غير أي خطأ. مفيش حاجة في المسار كانت هتقول.

القاعدة هنا: لكل ملف لمسه الدمج في الناحيتين، الأسماء العامة (دوال، أصناف،
ثوابت على مستوى الوحدة، مش اللي بادئة بـ_) اللي كانت في أي أب لازم تكون في
النتيجة، أو الغياب مكتوب في `tools/merge_symbols_allowlist.txt` بسبب.

    python tools/merge_symbols.py --repo . --base origin/main --head HEAD

بيخرج 0 لو مفيش غياب مش مكتوب، و1 لو فيه.

**النطاق:** الدمجات اللي الفرع عملها، يعني `--base..--head`. نقطة البداية
المسجّلة (`--since` أو الملف) بتحجب الدمجات اللي قبلها، ومش بتحل محل
`--base`: لما كانت بتحل محله كان تاريخ main اللي بعد النقطة بيتحسب دمجات
فرع، وفي #143 طلّع ٣٠ غياب منهم ٢٩ من دمجات main نفسها.

**الغياب الموروث:** اسم كان موجود في نقطة تفرّع الناحيتين والناحية اللي جاية
من main شالته قبل الدمج — الدمج نزّل غياب main، ما ضيّعش حاجة. الاسم اللي
الفرع ضافه بعد التفرّع بيتقال دايمًا.

**الحد اللي البوّابة دي مش بتقيسه، مكتوب هنا عشان محدش يفترض إنها بتقيسه:**
البوّابة بتقارن أسماء عامة. مش بتشوف نداء على خاصية في صنف اتمسح. مثال من
الشغل نفسه: main شال `DropZone`، والفرع لسه بينادي عليه، فالنتيجة ظهرت
AttributeError وقت التشغيل — مش اسم ضاع في الدمج. الاسم اللي اختفى هو الصنف،
والنداء على `self.zone.something` مش اسم عام في أي أب.

تشوفها؟ نظريًا محتاجة معلومة أنواع: تعرف إن `self.zone` كان `DropZone` وإن
الصنف ده مابقاش موجود. النسخة اللي مش محتاجة أنواع بتزنّ على كل خاصية ديناميكية
في المشروع كله، وده بيخلي البوّابة تُتجاهل. فالحد ده مسجّل، مش مخفي، ومراجعة
الدمج لسه لازم تسأل السؤال التاني: مش «الاسم موجود؟» لكن «اللي بينادي عليه
لسه موجود؟».
"""
import argparse
import ast
import os
import subprocess
import sys

DEFAULT_ALLOWLIST = "tools/merge_symbols_allowlist.txt"
DEFAULT_SINCE = "tools/merge_symbols_since.txt"


def git(repo, *args, check=True):
    # Windows: النص الافتراضي cp1252، وأي حرف عربي في المصدر بيقع في فك
    # الترميز ويرجّع None. المصدر UTF-8، والقراءة لازم تقوله.
    out = subprocess.run(["git", "-C", repo] + list(args), capture_output=True,
                         text=True, encoding="utf-8", errors="replace")
    if check and out.returncode != 0:
        raise SystemExit("git %s failed: %s" % (" ".join(args), out.stderr.strip()))
    return out.stdout


def public_names(source):
    """الأسماء العامة اللي الوحدة بتعرّفها: دوال، أصناف، وثوابت."""
    if not (source or "").strip():
        return set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return {name for name in names if not name.startswith("_")}


def blob(repo, sha, path):
    out = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (sha, path)],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    return out.stdout if out.returncode == 0 else ""


def changed_paths(repo, sha, parent):
    out = git(repo, "diff", "--name-only", parent, sha)
    return [line.strip() for line in out.splitlines() if line.strip()]


def merge_base(repo, first, second):
    out = subprocess.run(["git", "-C", repo, "merge-base", first, second],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    return out.stdout.strip()


def is_ancestor(repo, sha, ref):
    """هل الكوميت ده جزء من تاريخ `ref`؟ (يعني ناحية الـbase)"""
    if not (sha and ref):
        return False
    return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor",
                           sha, ref], capture_output=True).returncode == 0


def merge_commits(repo, base, head, since=""):
    """الدمجات اللي الفرع عملها، مش اللي في تاريخ main.

    `base..head` بيستثني كل حاجة main وصلها، فدمجات main نفسها ما بتدخلش.
    `since` بتحجب اللي قبلها، مش بتحل محل `base`.
    """
    out = git(repo, "rev-list", "--merges", "%s..%s" % (base, head))
    merges = [line.strip() for line in out.splitlines() if line.strip()]
    if not since:
        return merges
    return [sha for sha in merges if not is_ancestor(repo, sha, since)]


def unattributable(repo, base, head, since=""):
    """الدمجات اللي مفيش أب فيها من ناحية base: مش عارفين مين main فيها.

    الحكم على غياب اسم في دمج بيحتاج نعرف أي أب جاي من main، وده بيتعرف من
    `--base`. لو مفيش أب في تاريخ الـbase، البوّابة ما تقدرش تقول إذا كان
    الغياب جاي من main ولا الفرع ضيّعه - فبتقول كده وتقف، بدل ما تعدّ الغياب
    الموروث ضياع بسكوت.
    """
    blind = []
    for sha in merge_commits(repo, base, head, since):
        parents = git(repo, "rev-list", "--parents", "-n", "1", sha).split()[1:]
        if len(parents) < 2:
            continue
        first, second = parents[0], parents[1]
        if not (is_ancestor(repo, first, base) or is_ancestor(repo, second, base)):
            blind.append((sha, first, second))
    return blind


def find_losses(repo, base, head, since=""):
    """(module, name, merge sha) لكل اسم عام ضاع في دمج ولسه ضايع في النهاية.

    الاسم اللي ضاع في دمج ورجع بعدين مش غياب: البوّابة بتسأل عن اللي لسه
    ناقص على رأس الفرع، مش عن تاريخ الجروح.

    والاسم اللي كان في نقطة التفرّع والناحية اللي جاية من main شالته قبل
    الدمج مش ضياع: الدمج نزّل غياب main. الاسم اللي الفرع ضافه بعد التفرّع
    مش في نقطة التفرّع، فبيفضل يتقال.
    """
    losses = []
    head_blobs = {}
    for sha in merge_commits(repo, base, head, since):
        parents = git(repo, "rev-list", "--parents", "-n", "1", sha).split()[1:]
        if len(parents) < 2:
            continue
        first, second = parents[0], parents[1]
        fork = merge_base(repo, first, second)
        # ناحية main في الدمج ده: الأب اللي base وصله. في دمج على الفرع
        # الأب التاني هو اللي base وصله، وفي إعادة رصف على main العكس.
        base_sides = [parent for parent in (first, second)
                      if is_ancestor(repo, parent, base)]
        touched = set(changed_paths(repo, sha, first)) | set(changed_paths(repo, sha, second))
        for path in sorted(touched):
            if not path.endswith(".py"):
                continue
            mine = public_names(blob(repo, first, path))
            theirs = public_names(blob(repo, second, path))
            result = public_names(blob(repo, sha, path))
            if not (mine or theirs):
                continue  # الملف نفسه مش موجود في الناحيتين
            lost = (mine | theirs) - result
            if not lost:
                continue
            before = public_names(blob(repo, fork, path))
            on_base = set()
            for parent, names in ((first, mine), (second, theirs)):
                if parent in base_sides:
                    on_base |= names
            for name in sorted(lost):
                if path not in head_blobs:
                    head_blobs[path] = public_names(blob(repo, head, path))
                if name in head_blobs[path]:
                    continue  # اتشال في الدمج ده ورجع بعدين: مش غياب دلوقتي
                if base_sides and name in before and name not in on_base:
                    continue  # main شاله قبل الدمج: الغياب ده جاي من main
                losses.append((path, name, sha))
    return losses


def parse_allowlist(path):
    if not os.path.exists(path):
        return []
    entries, block = [], {}
    for raw in open(path, encoding="utf-8"):
        line = raw.rstrip("\n")
        if not line.strip():
            if block:
                entries.append(block)
                block = {}
            continue
        if line.lstrip().startswith("#"):
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            block[key.strip()] = value.strip()
    if block:
        entries.append(block)
    return entries


def allowed(entries, module, name):
    """الغياب المتسجل: صف بالاسم، أو صف للوحدة كلها لما الملف نفسه اتشال.

    الصف من غير `name:` معناه «الوحدة دي اتشالت»: كل اسم فيها ليه نفس السبب،
    وكتابة سبب واحد لكل اسم في ملف محذوف بتعمل مية سطر ماحدش بيقراها.
    """
    for entry in entries:
        if entry.get("module") != module:
            continue
        if entry.get("name") in (None, "", name):
            return entry
    return None


def since_commit(repo, path):
    """آخر نقطة بدأنا منها: الدمجات اللي قبلها اتقالت قبل كده."""
    if not os.path.exists(path):
        return ""
    for raw in open(path, encoding="utf-8"):
        line = raw.split("#", 1)[0].strip()
        if line:
            return line
    return ""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--allowlist", default=None)
    parser.add_argument("--since", default=None,
                        help="check merges after this commit only (default: the file below)")
    parser.add_argument("--since-file", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    allowlist = args.allowlist or os.path.join(args.repo, DEFAULT_ALLOWLIST)
    entries = parse_allowlist(allowlist)
    since = args.since or since_commit(args.repo, args.since_file or
                                       os.path.join(args.repo, DEFAULT_SINCE))
    if since and subprocess.run(["git", "-C", args.repo, "cat-file", "-e", since],
                                capture_output=True).returncode != 0:
        # مفيش نقطة بداية في المستودع ده: استنساخ سطحي، مثلًا. السكوت هنا
        # معناه إن البوّابة بتعدّي لأن معاها صفر دمجات، وده أسوأ من الفشل.
        print("result: FAIL - the watermark commit %s is not in this clone, so there are "
              "no merges to check. Fetch the history (fetch-depth: 0) rather than "
              "letting the gate pass on an empty range." % since)
        return 1
    # `--base` هو النطاق، ونقطة البداية بتحجب اللي قبلها بس. لو الـbase
    # نفسه مش في تاريخ نقطة البداية، النطاق اللي كان زمان بيتحسب كان مختلف،
    # وده يتقال بصوت عالي بدل ما يعدي.
    if since and not is_ancestor(args.repo, since, args.base):
        print("warning: the watermark %s is not in the history of --base %s; "
              "the scope is still %s..%s, so nothing on main's side is counted "
              "as a branch merge" % (since[:7], args.base, args.base, args.head))
    blind = unattributable(args.repo, args.base, args.head, since)
    if blind:
        # مش بنحكم على دمج ما نعرفش فيه مين main: الغياب الموروث كان هيتحسب
        # ضياع، والرقم اللي بيطلع من كده مش رقم.
        if not args.json:
            for sha, first, second in blind:
                print("blind %s  (parents %s and %s, neither in the history of --base %s)"
                      % (sha[:7], first[:7], second[:7], args.base))
            print("result: FAIL - %d merge(s) in the range have no parent in the history of "
                  "--base, so the gate cannot tell which side is main's and will not judge "
                  "them. Name the main-side parent as --base, or narrow the range."
                  % len(blind))
        else:
            import json
            print(json.dumps({"blind": [{"merge": sha, "parents": [first, second]}
                                        for sha, first, second in blind],
                              "ok": False}, ensure_ascii=False))
        return 1
    checked = merge_commits(args.repo, args.base, args.head, since)
    in_range = merge_commits(args.repo, args.base, args.head)
    losses = find_losses(args.repo, args.base, args.head, since)

    unnamed, named = [], []
    for module, name, sha in losses:
        entry = allowed(entries, module, name)
        if entry is None:
            unnamed.append({"module": module, "name": name, "merge": sha})
        else:
            named.append({"module": module, "name": name, "merge": sha,
                          "reason": entry.get("reason", "")})

    if args.json:
        import json
        print(json.dumps({"unnamed": unnamed, "named": named,
                          "ok": not unnamed, "merges": checked,
                          "merges_before_watermark": [sha for sha in in_range
                                                      if sha not in checked]},
                         ensure_ascii=False))
    else:
        if since:
            print("scope: %d of %d merge(s) in %s..%s; %d at or before the watermark %s "
                  "not checked" % (len(checked), len(in_range), args.base, args.head,
                                   len(in_range) - len(checked), since[:7]))
        else:
            print("scope: %d merge(s) in %s..%s"
                  % (len(checked), args.base, args.head))
        for item in unnamed:
            print("LOST  %s:%s  (merge %s)" % (item["module"], item["name"], item["merge"][:7]))
        for item in named:
            print("named %s:%s  - %s" % (item["module"], item["name"], item["reason"]))
        if unnamed:
            symbols = sorted({(item["module"], item["name"]) for item in unnamed})
            merges_lost = sorted({item["merge"] for item in unnamed})
            print("result: FAIL - %d symbol(s) lost across %d merge(s), %d occurrence(s), "
                  "nothing says why:" % (len(symbols), len(merges_lost), len(unnamed)))
            for module, name in symbols:
                print("  %s:%s" % (module, name))
        else:
            print("result: OK - every public name a merge parent defined is still there, "
                  "or its absence is written down with a reason")
    return 0 if not unnamed else 1


if __name__ == "__main__":
    sys.exit(main())
