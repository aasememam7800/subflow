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
import math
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
    """(what the files measured, the files that measured nothing).

    A file that cannot be read, or that parses but carries an empty `files` map,
    is not a shard that matched - it is a shard that measured nothing. It is
    returned separately so the caller can fail on it: counting file names would
    let a valid but empty shard stand in for a real one, which is the same hole
    as a shard that never uploaded, one level down.
    """
    out = {}
    hollow = []
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception as error:
            hollow.append("%s could not be read: %s" % (path, error))
            continue
        files = data.get("files") if isinstance(data, dict) else None
        if not files:
            hollow.append("%s has no entries in its `files` map" % path)
            continue
        for name, seconds in files.items():
            out[name] = out.get(name, 0.0) + float(seconds)
    return out, hollow


SHARD_FILE = re.compile(r"timings-shard-(\d+)\.json$")
WORKFLOW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        ".github", "workflows", "build-windows.yml")
FILE_TIMEOUT = re.compile(r"--file-timeout\s+(\d+)")
CEILING_HEADROOM = 1.5   # السقف لازم يعدّي أغلى ملف متسجّل بمرة ونص
CEILING_STEP = 10        # بيتقرّب لفوق لعشرة، عشان الرقم يبقى مقروء



def workflow_text():
    """نص الـworkflow اللي بيشغّل الـshards، أو "" لو مش موجود."""
    try:
        with open(WORKFLOW, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def shard_number(path):
    """The shard a timing file belongs to, or None if the name says nothing."""
    match = SHARD_FILE.search(os.path.basename(path))
    return int(match.group(1)) if match else None


def derive_ceiling(committed):
    """السقف اللي بيتحسب من الجدول: أغلى ملف × ١.٥، مقرّب لفوق لعشرة.

    السقف مش رقم ثابت: رقم ثابت جانب جدول بيتغيّر هو نفس العيب اللي الملف ده
    موجود عشانه. الرقم بيتحسب من الأغلى، فملف كبر بيحرّك السقف معاه - ولو
    الجدول اتغيّر والسقف المكتوب فيه ما اتحرّكش، الدالة اللي تحت بتقول كده.
    """
    heaviest = max([float(value or 0.0) for value in committed.values()] or [0.0])
    if heaviest <= 0:
        return 0
    needed = heaviest * CEILING_HEADROOM
    return int(math.ceil(needed / CEILING_STEP) * CEILING_STEP)


def ceiling_problems(committed, ceiling, workflow_text):
    """مشاكل السقف: رقم في الجدول فوق السقف، أو سقف مش معدّي أغلى ملف، أو رقمين.

    السقف اللي بيكسر ملف هو `--file-timeout` في الـworkflow. لو الجدول بيسعّر
    ملف فوقه، الملف ده بيتقتل بالاسم كل تشغيل - والاسم في اللوج بيقول «timeout»
    فبيتقري كاختبار متذبذب مش كإعداد غلط. والجدول والسقف لازم يكونوا رقم واحد:
    رقمين لنفس الحاجة هو العيب اللي الملف ده موجود عشانه.
    """
    problems = []
    if ceiling is None or ceiling <= 0:
        problems.append("the committed table names no usable _file_ceiling_seconds "
                        "(%r), so no cost can be checked against the ceiling that "
                        "kills a file" % (ceiling,))
        return problems
    heaviest = max([float(value or 0.0) for value in committed.values()] or [0.0])
    derived = derive_ceiling(committed)
    if derived and int(ceiling) != int(derived):
        problems.append(
            "the table names a %d s ceiling and its own heaviest cost (%.1f s) "
            "gives %d s at %.1fx headroom rounded up; a ceiling that does not move "
            "with the table is the flat number this check exists to replace"
            % (int(ceiling), heaviest, derived, CEILING_HEADROOM))
    over = sorted(name for name, seconds in committed.items()
                  if float(seconds or 0.0) > ceiling)
    if over:
        problems.append(
            "%d committed cost(s) sit above the %d s file ceiling, so the runner "
            "would kill them by name every run: %s"
            % (len(over), ceiling,
               ", ".join("%s (%.1f s)" % (name, float(committed[name]))
                         for name in over[:5])))
    needed = heaviest * CEILING_HEADROOM
    if heaviest and ceiling < needed:
        problems.append(
            "the file ceiling is %d s and the heaviest committed cost is %.1f s, "
            "which leaves less than %.1fx headroom (%.1f s needed); a run a little "
            "slower than the measured one is killed by name"
            % (ceiling, heaviest, CEILING_HEADROOM, needed))
    text = workflow_text or ""
    reads_table = "--print-ceiling" in text and "--file-timeout $" in text
    literals = FILE_TIMEOUT.findall(text)
    if literals:
        problems.append(
            "the workflow passes --file-timeout %s as a literal; a ceiling typed "
            "into the workflow is a second number that goes stale the moment the "
            "table changes. Read it from the table instead: "
            "python tools/check_timings.py --print-ceiling"
            % "/".join(sorted(set(literals))))
    elif not reads_table:
        problems.append(
            "the workflow passes no --file-timeout read from the table, so the "
            "ceiling that kills a file is not the ceiling this check verifies")
    return problems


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
    with open(COMMITTED, "r", encoding="utf-8") as handle:
        table = json.load(handle)
    committed = (table.get("files") or {})
    if "--print-ceiling" in argv:
        # الـworkflow بياخد الرقم من هنا، فالجدول هو المصدر الوحيد للسقف.
        ceiling = table.get("_file_ceiling_seconds") or derive_ceiling(committed)
        print(int(ceiling))
        return 0
    if not argv:
        print("usage: python tools/check_timings.py [--expect N] timings-shard-N.json ...\n"
              "       python tools/check_timings.py --print-ceiling")
        return 2
    seen, hollow = measured(argv)
    if not seen:
        print("no measured timings were read from %r - the check has nothing to compare" % (argv,))
        return 2
    problems = []
    arrivals = ["%s; a shard file with no measurements must not be read as a "
                "shard that matched" % line for line in hollow]
    if expect:
        arrived = sorted(number for number in
                         (shard_number(path) for path in argv)
                         if number is not None)
        missing = [number for number in range(1, expect + 1)
                   if number not in arrived]
        if missing:
            arrivals.append(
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
    if arrivals:
        print("=== %d shard file(s) that did not measure anything ===" % len(arrivals))
        for line in arrivals:
            print("- " + line)
    if problems:
        print("=== %d file(s) priced cheap and measured expensive ===" % len(problems))
        for line in problems:
            print("- " + line)
        print(REGENERATE)
    ceiling_notes = ceiling_problems(committed, table.get("_file_ceiling_seconds"),
                                     workflow_text())
    if ceiling_notes:
        print("=== %d problem(s) with the file ceiling the table is priced against ==="
              % len(ceiling_notes))
        for line in ceiling_notes:
            print("- " + line)
        print(REGENERATE)
    if arrivals or problems or ceiling_notes:
        return 1
    print("no file is priced cheap and measured over %.0f s at more than %.0fx: "
          "%d file(s) compared" % (EXPENSIVE_SECONDS, EXPENSIVE_FACTOR, len(seen)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
