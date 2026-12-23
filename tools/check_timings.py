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
import re
import sys

COMMITTED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_timings.json")
# الاتجاه اللي بيهم: ملف متسجّل رخيص وطلع غالي. ده اللي حط ملف ٤٩ دقيقة في
# shard متحسب مجاني. العكس - متسجّل غالي وطلع رخيص - بيضيّع توازن بس ومش
# بيأذي حد، فبيتطبع ومش بيفشّل. القياس نفسه بيتفاوت لحد ٢٤× بين تشغيلين على
# نفس نوع الـrunner، فالتسامح المتماثل كان هيكون واسع بلا فايدة.
EXPENSIVE_FACTOR = 5.0   # ضعف المتسجّل
EXPENSIVE_SECONDS = 300  # وكمان غالي بالabsolute، مش ٣ ثواني بقت ١٥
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


SHARD_FILE = re.compile(r"timings-shard-(\d+)\.json$")


def shard_number(path):
    """The shard a timing file belongs to, or None if the name says nothing."""
    match = SHARD_FILE.search(os.path.basename(path))
    return int(match.group(1)) if match else None


def main(argv):
    expect = 0
    if "--expect" in argv:
        index = argv.index("--expect")
        try:
            expect = int(argv[index + 1])
        except (IndexError, ValueError):
            print("--expect needs a number, got %r" % (argv[index + 1:index + 2],))
            return 2
        argv = argv[:index] + argv[index + 2:]
    if not argv:
        print("usage: python tools/check_timings.py [--expect N] timings-shard-N.json ...")
        return 2
    with open(COMMITTED, "r", encoding="utf-8") as handle:
        committed = (json.load(handle).get("files") or {})
    seen = measured(argv)
    if not seen:
        print("no measured timings were read from %r - the check has nothing to compare" % (argv,))
        return 2
    problems = []
    if expect:
        arrived = sorted(number for number in
                         (shard_number(path) for path in argv)
                         if number is not None)
        missing = [number for number in range(1, expect + 1)
                   if number not in arrived]
        if missing:
            problems.append(
                "only %d of %d shard timing files arrived (shards %s); a shard "
                "that uploads nothing must not be read as a shard that matched"
                % (len(arrived), expect,
                   ", ".join(str(number) for number in missing)))
    zeros = []
    spread = []
    unweighed = []
    for name, seconds in sorted(seen.items()):
        if name not in committed:
            if seconds > EXPENSIVE_SECONDS:
                problems.append("%s is measured (%.1f s) and has no committed cost at all"
                                % (name, seconds))
            else:
                unweighed.append("%s (%.1f s)" % (name, seconds))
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
        if ratio > EXPENSIVE_FACTOR and seconds > EXPENSIVE_SECONDS:
            problems.append("%s: committed %.1f s, measured %.1f s (%.1fx)"
                            % (name, was, seconds, ratio))
        else:
            spread.append("%s: committed %.1f s, measured %.1f s (%.1fx)"
                          % (name, was, seconds, ratio))
    missing = [name for name in committed if name not in seen]
    if missing:
        print("not measured in this run (reported, not failed): %s" % ", ".join(sorted(missing)))
    if zeros:
        print("committed as 0 s, so the planner cannot weigh them (%d): %s"
              % (len(zeros), ", ".join(sorted(zeros))))
    if spread:
        print("=== %d file(s) whose cost differs but not in the direction that hurts ==="
              % len(spread))
        for line in spread:
            print("- " + line)
    if unweighed:
        print("measured but too cheap to matter, no committed cost (%d): %s"
              % (len(unweighed), ", ".join(sorted(unweighed))))
    if problems:
        print("=== %d file(s) priced cheap and measured expensive ===" % len(problems))
        for line in problems:
            print("- " + line)
        print(REGENERATE)
        return 1
    print("no file is priced cheap and measured over %.0f s at more than %.0fx: "
          "%d file(s) compared" % (EXPENSIVE_SECONDS, EXPENSIVE_FACTOR, len(seen)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
