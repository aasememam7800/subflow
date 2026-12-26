# -*- coding: utf-8 -*-
"""آخر حكم اتقال على الـhead، مش آخر صف في المصفوفة.

`verdict-on-merge` بينقل حكم الـhead اللي ادمج. الـAPI بيرجّع كل محاولات
الشيك على الـhead، وصف واحد لكل محاولة: فشل ثم نجاح في محاولة تانية، أو
العكس. اللي بيعدّي هو اللي خلص آخر مرة - مش اللي جه آخر في المصفوفة، لأن
ترتيب المصفوفة مش ترتيب الزمن. جملة «آخر واحد» غامضة، والغموض ده هو اللي
خلّى الشيك اللي موجود عشان يمنع حكم قديم يعدّي، يقرا صف قديم بنفسه.
"""
import argparse
import json
import sys


def latest(check_runs, name):
    """(conclusion, id, completed_at) لآخر محاولة خلصت للاسم ده."""
    # صف skipped مش حكم: البوابة القديمة بتسيب صفوف محجوزة على الـcommit اللي
    # على main (تشغيل تعليق، والجوبين بيتخطّوا)، فبقى على الـmerge commit صف
    # نجاح من الوركفلو الجديد وصف محجوز أحدث منه. «آخر صف» بياخد المحجوز،
    # والقراءة الصح بتاخد آخر حكم اتقال فعلًا.
    matching = [run for run in (check_runs or ())
                if run.get("name") == name and run.get("completed_at")
                and run.get("conclusion") not in ("skipped", None)]
    if not matching:
        return "none", None, None
    # completed_at بالترتيب الزمني؛ والـid بيكبر مع الوقت، فبيبقى الفاصل
    # لو محاولتين خلصوا في نفس الثانية.
    newest = max(matching, key=lambda run: (str(run.get("completed_at")), run.get("id") or 0))
    return newest.get("conclusion") or "none", newest.get("id"), newest.get("completed_at")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True, help="the check name to carry")
    parser.add_argument("--payload", help="a JSON file with check_runs; stdin by default")
    args = parser.parse_args(argv)
    if args.payload:
        with open(args.payload, encoding="utf-8") as handle:
            payload = json.load(handle)
    else:
        payload = json.load(sys.stdin)
    conclusion, identifier, completed = latest(payload.get("check_runs") or (), args.name)
    if identifier is None:
        print("none")
        return 0
    print("%s %s %s" % (conclusion, identifier, completed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
