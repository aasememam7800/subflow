#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تسجيل وزن ملف اختبار جديد في جدول التوقيتات، بأمر واحد.

المشكلة: `tools/shard_plan.py --check` بيفشل أي ملف اختبار جديد ملوش وزن في
`tools/test_timings.json`. ده صح، لكن الطريق الوحيد كان تعديل JSON بإيد، والناس
بتغلط في شكله أو في مكانه. الأمر ده هو الطريق التاني: بيدخل الملف بالوزن
الافتراضي المعلن، وبيقول إنه افتراضي مش قياس، ويرفض يستبدل وزن موجود إلا بـ--force.

القياس على الجهاز مش موثوق: الجدول بيتقاس على شظايا ويندوز بنفس المفسّر اللي
بيشغّل الـCI، والجهاز هنا مش هو. فالأمر بيدخل الوزن الافتراضي ويقول كده،
والقياس الحقيقي ييجي من تشغيل شارد بـ--timings زي ما docs/test-harness-notes.md
بيقول.

    python tools/test_timings.py --add tests/test_new.py
    python tools/test_timings.py --add tests/test_new.py --seconds 12.5
    python tools/test_timings.py --add tests/test_new.py --force
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLE = Path(__file__).resolve().parent / "test_timings.json"


def load(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def save(path, table):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(table, handle, indent=1, ensure_ascii=False)
        handle.write("\n")


def register(table, name, seconds, force=False):
    """(الجدول بعد التسجيل، الرسالة). بيرمي ValueError لو مينفعش."""
    files = table.setdefault("files", {})
    if name in files and not force:
        raise ValueError(
            "%s already has a weight of %s s; pass --force to replace it, or "
            "leave it alone if the number came from a measured shard"
            % (name, files[name]))
    default = float(table.get("_default_seconds", 5.0))
    weight = default if seconds is None else float(seconds)
    files[name] = weight
    table["files"] = dict(sorted(files.items()))
    source = ("the declared default _default_seconds" if seconds is None
              else "the --seconds you gave")
    return table, ("registered %s at %.1f s from %s; a measured cost comes from "
                   "a shard run with --timings, not from this command"
                   % (name, weight, source))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Register a test file's weight in tools/test_timings.json.")
    parser.add_argument("--add", required=True, metavar="tests/test_x.py",
                        help="the test file, as the runner and the planner name it")
    parser.add_argument("--seconds", type=float, default=None,
                        help="a measured cost; omitted means the declared default")
    parser.add_argument("--force", action="store_true",
                        help="replace a weight that is already there")
    parser.add_argument("--table", default=str(TABLE),
                        help="the table to edit (default: tools/test_timings.json)")
    args = parser.parse_args(argv)
    name = args.add.replace("\\", "/")
    while name.startswith("./"):
        name = name[2:]
    if not (ROOT / name).is_file():
        print("%s is not a file in this tree; the planner can only weigh files "
              "the runner discovers" % name, file=sys.stderr)
        return 2
    if not (name.startswith("tests/") and name.endswith(".py")):
        print("%s is not a tests/**/*.py file; the planner only weighs those"
              % name, file=sys.stderr)
        return 2
    table = load(args.table)
    try:
        table, message = register(table, name, args.seconds, args.force)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    save(args.table, table)
    print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
