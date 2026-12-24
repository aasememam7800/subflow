#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يقسّم ملفات الاختبار على شظايا CI المتوازية، بتكلفة مقاسة لا بأبجدية.

المشكلة: خطوة الاختبارات كلها كانت 26.6 دقيقة في تشغيل واحد، وملفان
(tests/test_qt_phase2.py وtests/test_theme.py) بيمثلوا 18.2 دقيقة منها.
التقسيم بالعدد أو بالحرف كان هيحط الملفين دول في شريحة واحدة ويسيب
الباقي خفيف، فالتقسيم هنا بيقرا تكلفة كل ملف من tools/test_timings.json
وبيوزّعها بطريقة LPT: الأثقل الأول، وكل ملف بيروح للشريحة الأقل حملًا.

الحراس:
- كل ملف يكتشفه المشغّل لازم يظهر في شريحة واحدة بالظبط.
- ملف جديد مش موجود في جدول القياسات بيتاخد بوزن افتراضي ويتطبع كـunmeasured،
  مش بيتشال.
- --check بيرفض أي نقص أو تكرار أو ملف مش هيتشغّل، وده اللي بيخلي الشظايا
  أسرع من غير ما تفقد تغطية.

الاستخدام:
    python tools/shard_plan.py --shard 2 --of 4            # ملفات الشريحة 2
    python tools/shard_plan.py --shard 2 --of 4 --out f.txt
    python tools/shard_plan.py --check --of 4              # الحارس + الجدول
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = ROOT / "tests"
TIMINGS_PATH = Path(__file__).resolve().parent / "test_timings.json"


def discovered():
    """نفس اكتشاف المشغّل بالظبط: tests/**/test_*.py بلا __pycache__."""
    return sorted(p for p in TESTS_DIR.rglob("test_*.py")
                  if "__pycache__" not in p.parts)


def rel(path):
    return path.relative_to(ROOT).as_posix()


def load_timings():
    try:
        with open(TIMINGS_PATH, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    files = data.get("files") or {}
    default = float(data.get("_default_seconds", 10.0))
    declared = data.get("_unmeasured")
    return files, default, (list(declared) if isinstance(declared, list) else None)


def committed_weight(name, table):
    """الوزن الملتزم لملف، أو None لما الجدول ما يقولش وزنًا صالحًا.

    A 0.0 in `files` is not a cost. `docs/test-harness-notes.md` says it cannot be
    told apart from a file that ran nothing, and the planner used to take it at
    face value: a file priced at zero lands in a shard as if it were free, which
    is the shape that put a 22-minute file in a shard and hung it for 34 minutes.
    A file with no entry and a file with a zero entry are the same thing here:
    no usable weight, so the default, and named as unmeasured so the table gets
    fixed instead of silently under-pricing the file.
    """
    if name not in table:
        return None
    try:
        value = float(table[name])
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def weights(files, table, default):
    out = []
    unmeasured = []
    for path in files:
        name = rel(path)
        weight = committed_weight(name, table)
        if weight is None:
            out.append((path, default))
            unmeasured.append(name)
        else:
            out.append((path, weight))
    return out, unmeasured


def unmeasured_problems(unmeasured, declared, table):
    """قايمة «مش مقاس» في الجدول لازم تطابق الشجرة.

    من غير ده الجدول بيحمل قايمة حد كتبها بإيد مرة، والشجرة بتمشي: ملف جديد
    بيدخل بوزن افتراضي ومحدش بيعرف، وملف قديم بيفضل في القايمة وهو اتقاس.
    """
    if declared is None:
        return ["the timings table has no _unmeasured list, so a file with no "
                "weight cannot be told apart from one nobody listed"]
    problems = []
    measured_now = set(unmeasured)
    listed = set(declared)
    for name in sorted(measured_now - listed):
        problems.append("%s has no weight and is not in _unmeasured" % name)
    for name in sorted(listed - measured_now):
        if committed_weight(name, table) is not None:
            problems.append("%s is in _unmeasured but the table gives it a weight"
                            % name)
        else:
            problems.append("%s is in _unmeasured but is not a file the runner "
                            "discovers" % name)
    return problems


def plan(files, table, default, of):
    """LPT: الأثقل الأول، وكل ملف للشريحة الأقل حملًا. ترتيب ثابت."""
    items, unmeasured = weights(files, table, default)
    items.sort(key=lambda item: (-item[1], rel(item[0])))
    shards = [[] for _ in range(of)]
    load = [0.0] * of
    for path, weight in items:
        index = min(range(of), key=lambda k: (load[k], k))
        shards[index].append(path)
        load[index] += weight
    for shard in shards:
        shard.sort(key=rel)
    return shards, load, unmeasured


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--of", type=int, required=True, help="عدد الشظايا")
    parser.add_argument("--shard", type=int, help="رقم الشريحة (يبدأ من 1)")
    parser.add_argument("--out", default="", help="اكتب أسماء الملفات في هذا الملف")
    parser.add_argument("--check", action="store_true",
                        help="تحقق من التغطية واطبع الجدول بدل ملفات شريحة")
    args = parser.parse_args(argv)

    if args.of < 1:
        print("--of must be at least 1")
        return 2
    if not args.check and (args.shard is None or not 1 <= args.shard <= args.of):
        print("--shard must be between 1 and --of")
        return 2

    files = discovered()
    if not files:
        print("no test files discovered under %s" % TESTS_DIR)
        return 1
    table, default, declared = load_timings()
    shards, load, unmeasured = plan(files, table, default, args.of)

    if args.check:
        assigned = [rel(p) for shard in shards for p in shard]
        duplicates = sorted({name for name in assigned if assigned.count(name) > 1})
        expected = [rel(p) for p in files]
        missing = sorted(set(expected) - set(assigned))
        extra = sorted(set(assigned) - set(expected))
        print("discovered files: %d, shards: %d" % (len(files), args.of))
        for index, (shard, weight) in enumerate(zip(shards, load), start=1):
            print("  shard %d: %2d files, estimated %5.1f s (%.1f min)"
                  % (index, len(shard), weight, weight / 60.0))
        slowest = max(load) if load else 0
        print("  slowest shard: %.1f s (%.1f min), sum of shards: %.1f s"
              % (slowest, slowest / 60.0, sum(load)))
        if unmeasured:
            print("  unmeasured files (default %.1f s each): %s"
                  % (default, ", ".join(unmeasured)))
        problems = []
        problems.extend(unmeasured_problems(unmeasured, declared, table))
        if missing:
            problems.append("never runs: " + ", ".join(missing))
        if duplicates:
            problems.append("runs more than once: " + ", ".join(duplicates))
        if extra:
            problems.append("not a discovered file: " + ", ".join(extra))
        if problems:
            for problem in problems:
                print("  PROBLEM: " + problem)
            return 1
        print("  coverage: every discovered file runs exactly once")
        return 0

    chosen = shards[args.shard - 1]
    names = [rel(p) for p in chosen]
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(names) + ("\n" if names else ""))
    for name in names:
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
