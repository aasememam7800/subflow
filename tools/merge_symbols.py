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

**الأب بيتقري بالتعريف وحده، والنتيجة والرأس بالتعريف والاستيراد مع بعض.**
الفرق مقصود: السؤال اللي البوّابة بتسأله هو «الاسم ده لسه متاح في النتيجة؟»،
والاسم اللي النتيجة بتستورده متاح - `from subtitles import SUBTITLE_FORMATS as
SUBTITLE_EXTS` بيعرّف `SUBTITLE_EXTS`، و`import a.b` بيعرّف `a`. لو الآباء
اتقروا بالاستيراد كمان، كل اسم بيتصدّر من غير ما يتعرّف في الملف نفسه يبقى
«اسم عام ضاع» لما الملف يتغيّر. قياسها على الفرع: 241 سطر، 17 اسم مختلف،
منهم 231 سطر في `subflow_qt/window.py` وحده - أصناف الصفحات اللي كانت
بتتصدّر منه (BurnPage وCheckPage وEditorPage وExportPage وLogPage وMusicPage
وSettingsPage وTranscribePage وTranslatePage) وPathPicker، ومعاهم استيرادين
زي `icons` و`label`.

**الحد التاني:** إعادة تصدير بالاستيراد من الأب مش داخلة في البوّابة. لو أب
كان بيعرّف الاسم بنفسه والنتيجة بتستورده من مكان تاني، البوّابة بتقبله كمتاح؛
لو أب كان بيستورده أصلاً، الاسم مش في مجموعة الآباء من الأول، فغيابه في
النتيجة مش محسوب.

    python tools/merge_symbols.py --repo . --base origin/main --head HEAD

بيخرج 0 لو مفيش غياب مش مكتوب، و1 لو فيه.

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


def imported_names(source):
    """الأسماء اللي الوحدة بتستوردها: `import a.b` بيعرّف a، و`from x import y as Z` بيعرّف Z.

    الاستيراد بيعرّف اسم برضه. من غير الجزء ده البوّابة كانت بتقول إن الاسم
    ضاع في دمج وهو متاح - SUBTITLE_EXTS اللي بقى
    `from subtitles import SUBTITLE_FORMATS as SUBTITLE_EXTS` مثلًا.
    """
    if not (source or "").strip():
        return set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in tree.body:
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        for alias in node.names:
            if alias.name == "*":
                continue
            if alias.asname:
                names.add(alias.asname)
            elif isinstance(node, ast.ImportFrom):
                names.add(alias.name)
            else:
                names.add(alias.name.split(".")[0])
    return {name for name in names if not name.startswith("_")}


def available_names(source):
    """كل اسم متاح من الوحدة: اللي بتعرّفه واللي بتستوردها.

    بيتسأل بيه على النتيجة والرأس فقط. الآباء بيتقاسوا بالتعريف وحده، عشان
    استيراد زي `import math` في ملف قديم ما يبقاش «اسم عام ضاع» لما الملف
    يتغيّر - ده كان بيولّد 236 نتيجة كاذبة في تاريخ الفرع.
    """
    return public_names(source) | imported_names(source)


def blob(repo, sha, path):
    out = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (sha, path)],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    return out.stdout if out.returncode == 0 else ""


def changed_paths(repo, sha, parent):
    out = git(repo, "diff", "--name-only", parent, sha)
    return [line.strip() for line in out.splitlines() if line.strip()]


def merge_commits(repo, base, head):
    out = git(repo, "rev-list", "--merges", "%s..%s" % (base, head))
    return [line.strip() for line in out.splitlines() if line.strip()]


def find_losses(repo, base, head):
    """(module, name, merge sha) لكل اسم عام ضاع في دمج ولسه ضايع في النهاية.

    الاسم اللي ضاع في دمج ورجع بعدين مش غياب: البوّابة بتسأل عن اللي لسه
    ناقص على رأس الفرع، مش عن تاريخ الجروح.
    """
    losses = []
    head_blobs = {}
    for sha in merge_commits(repo, base, head):
        parents = git(repo, "rev-list", "--parents", "-n", "1", sha).split()[1:]
        if len(parents) < 2:
            continue
        first, second = parents[0], parents[1]
        touched = set(changed_paths(repo, sha, first)) | set(changed_paths(repo, sha, second))
        for path in sorted(touched):
            if not path.endswith(".py"):
                continue
            mine = public_names(blob(repo, first, path))
            theirs = public_names(blob(repo, second, path))
            result = available_names(blob(repo, sha, path))
            if not (mine or theirs):
                continue  # الملف نفسه مش موجود في الناحيتين
            for name in sorted((mine | theirs) - result):
                if path not in head_blobs:
                    head_blobs[path] = available_names(blob(repo, head, path))
                if name in head_blobs[path]:
                    continue  # اتشال في الدمج ده ورجع بعدين: مش غياب دلوقتي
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
    base = since or args.base
    losses = find_losses(args.repo, base, args.head)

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
                          "ok": not unnamed}, ensure_ascii=False))
    else:
        for item in unnamed:
            print("LOST  %s:%s  (merge %s)" % (item["module"], item["name"], item["merge"][:7]))
        for item in named:
            print("named %s:%s  - %s" % (item["module"], item["name"], item["reason"]))
        if unnamed:
            print("result: FAIL - %d public name(s) a merge parent defined are gone and "
                  "nothing says why" % len(unnamed))
        else:
            print("result: OK - every public name a merge parent defined is still there, "
                  "or its absence is written down with a reason. "
                  "Parents are read definitions-only; the result and the head are read "
                  "definitions plus imports, so a name kept by importing it counts as there.")
    return 0 if not unnamed else 1


if __name__ == "__main__":
    sys.exit(main())
