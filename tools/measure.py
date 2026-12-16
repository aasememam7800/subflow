# -*- coding: utf-8 -*-
"""قياس حقيقي على ملف ترجمة طويل: أرقام تتكتب زي ما هي.

الملف ده مش جزء من التشغيل: أداة بتتنده من سطر الأوامر أو من اختبار، وبترجّع
dict فيه الأرقام عن ملف srt/ass + خطة اللغة (هدف، نوع محتوى، لهجة).

ليه ملف لوحده: قبل كده أي كلام عن «الجودة» كان انطباع. هنا بنعدّ نفس الحاجات
اللي المشاهد بيحس بيها: سطر أطول من الحد، سرعة قراءة أعلى من الحد، سطر محتاج
علامة اتجاه، ومشاكل الفحص بالأنواع — قبل إعادة الترتيب وبعدها.
"""
import json
import os
import sys

# الأداة دي بره الجذر، فبندوّر على الموديولات من جذر المشروع
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import langs as _langs  # noqa: E402
import subtitles as _subtitles  # noqa: E402


def _lengths(rows):
    """طول الكارت كله (السطرين مع بعض) — ده اللي بيتقاس بيه حد الكارت."""
    return [_subtitles.text_length(row[2]) for row in rows]


def _line_lengths(rows):
    """طول كل سطر فعلي جوّه الكارت — ده اللي بيتقاس بيه حد السطر."""
    lengths = []
    for row in rows:
        for line in str(row[2] or "").split("\n"):
            lengths.append(_subtitles.text_length(line))
    return lengths


def _durations(rows):
    return [max(0.01, float(row[1]) - float(row[0])) for row in rows]


def measure_rows(rows, plan):
    """أرقام صفوف الترجمة بالنسبة لخطة (حدود نوع المحتوى + عائلة اللغة)."""
    limits = plan["limits"]
    family = plan["family"]
    lengths = _lengths(rows)
    line_lengths = _line_lengths(rows)
    durations = _durations(rows)
    speeds = [round(length / duration, 2) for length, duration in zip(lengths, durations)]
    issues = _subtitles.issues(rows, family)
    kinds = {}
    for issue in issues:
        kinds[issue["kind"]] = kinds.get(issue["kind"], 0) + 1
    return {
        "lines": len(rows),
        "characters": sum(lengths),
        "longest_line": max(line_lengths) if line_lengths else 0,
        "mean_line": round(sum(line_lengths) / len(line_lengths), 1) if line_lengths else 0.0,
        "limit_max_chars": limits["max_chars"],
        "over_max_chars": sum(1 for length in line_lengths if length > limits["max_chars"]),
        "over_card_limit": sum(1 for length in lengths
                               if length > limits["max_chars"] * limits["max_lines"]),
        "limit_cps": limits["cps"],
        "over_cps": sum(1 for speed in speeds if speed > limits["cps"]),
        "fastest_cps": max(speeds) if speeds else 0.0,
        "needs_rtl_mark": sum(1 for row in rows if _subtitles.needs_rtl_mark(row[2])),
        "seconds": round(sum(durations), 1),
        "issue_total": len(issues),
        "issues": kinds,
    }


def measure_file(path, source, target, content="", dialect="", reflow=True):
    """قياس ملف: قبل إعادة الترتيب وبعدها، بنفس الخطة."""
    plan = _langs.plan(source, target, content or _langs.DEFAULT_CONTENT, dialect)
    rows = _subtitles.read_subs(path)
    data = {
        "file": os.path.basename(str(path)),
        "plan": {"source": plan["source"], "target": plan["target"],
                 "content": plan["content"], "dialect": plan["dialect"],
                 "family": plan["family"], "rtl": plan["rtl"]},
        "before": measure_rows(rows, plan),
        "after": None,
    }
    if reflow and rows:
        data["after"] = measure_rows(_langs.reflow(rows, plan), plan)
    return data


def report(data):
    """جدول نصي قصير: نفس الأرقام اللي في الdict، بس مقروء."""
    plan = data.get("plan") or {}
    head = "%s  %s->%s  content=%s  dialect=%s" % (
        data.get("file", "?"), plan.get("source", "?"), plan.get("target", "?"),
        plan.get("content", "?"), plan.get("dialect", "?"))
    columns = ("lines", "longest_line", "over_max_chars", "over_card_limit",
               "fastest_cps", "over_cps", "needs_rtl_mark", "issue_total")
    lines = [head, ""]
    lines.append("%-16s" % "measure" + "".join("%14s" % name for name in columns))
    for label in ("before", "after"):
        block = data.get(label)
        if not block:
            continue
        lines.append("%-16s" % label + "".join("%14s" % block[name] for name in columns))
    after = data.get("after") or {}
    if after.get("issues"):
        lines.append("")
        lines.append("issues after: " + ", ".join(
            "%s=%d" % pair for pair in sorted(after["issues"].items())))
    return "\n".join(lines)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print("usage: python measure.py FILE --from en --to ar "
              "[--content subtitle|narration|lecture] [--dialect msa|arz|...] [--json]")
        return 0
    path = args[0]
    options = {"from": "", "to": "", "content": "", "dialect": "", "json": False}
    index = 1
    while index < len(args):
        name = args[index].lstrip("-")
        if name == "json":
            options["json"] = True
            index += 1
            continue
        if name in options and index + 1 < len(args):
            options[name] = args[index + 1]
            index += 2
            continue
        print("unknown option: %s" % args[index])
        return 2
    if not options["from"] or not options["to"]:
        print("need --from and --to")
        return 2
    data = measure_file(path, options["from"], options["to"],
                        options["content"], options["dialect"])
    print(json.dumps(data, ensure_ascii=False, indent=1) if options["json"] else report(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
