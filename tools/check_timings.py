# -*- coding: utf-8 -*-
"""يقارن جدول التوقيت الملتزم بتوقيت التشغيل نفسه، ويفشل لو الفرق كبير.

الجدول ده هو اللي الـshard planner بيوزن بيه الملفات. لما يقدم، ما بيلفتش
النظر: في 2026-12-19 كان بيقول إن `tests/test_qt.py` بيكلف 3.56 ثانية،
وويندوز قاسه 1354.7 - فخطة الـshards حطت ملف ٢٢ دقيقة في shard مع ملفات
تانية، والـshard علّق ٣٤ دقيقة من غير ما يسمّي حاجة.

الاستخدام:
    python tools/check_timings.py timings-shard-1.json timings-shard-2.json ...

كل ملف من اللي بيتقاس بيتاخد منه الـ`files` map (ثواني لكل ملف اختبار)،
وبيتجمع، وبعدين بيتقارن بالملف الملتزم `tools/test_timings.json`.
"""
import json
import os
import sys

COMMITTED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_timings.json")
FACTOR = 1.5          # الفرق المسموح: تشغيل ويندوز بيتفاوت، و380× مش تفاوت
REGENERATE = ("regenerate with: python tools/run_tests.py --timings out.json "
              "on a Windows run, then merge the four shards' `files` maps into "
              "tools/test_timings.json and update its _source line")


def measured(paths):
    out = {}
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception as error:
            print("could not read %s: %s" % (path, error))
            continue
        for name, seconds in (data.get("files") or {}).items():
            out[name] = out.get(name, 0.0) + float(seconds)
    return out


def main(argv):
    if not argv:
        print("usage: python tools/check_timings.py timings-shard-N.json ...")
        return 2
    with open(COMMITTED, "r", encoding="utf-8") as handle:
        committed = (json.load(handle).get("files") or {})
    seen = measured(argv)
    if not seen:
        print("no measured timings were read from %r - the check has nothing to compare" % (argv,))
        return 2
    problems = []
    zeros = []
    for name, seconds in sorted(seen.items()):
        if name not in committed:
            problems.append("%s is measured (%.1f s) but has no committed cost" % (name, seconds))
            continue
        was = float(committed[name] or 0.0)
        if seconds < 0.05:
            continue          # قياس أقرب من الصفر من ضجيج التشغيل، مش تكلفة
        if was <= 0:
            # صفر مش تكلفة، هو جدول مش عارف. بيتقال في سطر لوحده بدل ما يغرق
            # التقرير، لأنه ما بيقدرش يوزّن الملف في الـplanner أصلًا.
            zeros.append(name)
            continue
        ratio = seconds / was
        if ratio > FACTOR or ratio < 1.0 / FACTOR:
            problems.append("%s: committed %.1f s, measured %.1f s (%.1fx)"
                            % (name, was, seconds, ratio))
    missing = [name for name in committed if name not in seen]
    if missing:
        print("not measured in this run (reported, not failed): %s" % ", ".join(sorted(missing)))
    if zeros:
        print("committed as 0 s, so the planner cannot weigh them (%d): %s"
              % (len(zeros), ", ".join(sorted(zeros))))
    if problems:
        print("=== %d file(s) whose committed cost does not match this run ===" % len(problems))
        for line in problems:
            print("- " + line)
        print(REGENERATE)
        return 1
    print("timings table matches this run within %.1fx over %d file(s)" % (FACTOR, len(seen)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
