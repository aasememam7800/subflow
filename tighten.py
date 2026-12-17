# -*- coding: utf-8 -*-
"""اختياري: أداة لتقصير السطور التي تتجاوز حد سرعة القراءة لنوع المحتوى.

تختار السطور التي تتجاوز الميزانية الزمنية فقط، وتحفظ النص الأصلي مع الناتج
المقبول في التقرير، وتترك السطر كما هو إذا لم يجتز الناتج حواجز القبول.
"""
import subtitles as _subtitles

# أرضية صغيرة ضد السطر المفرّغ: مش حكم على الجودة، والهدف الحقيقي هو budget.
# ٢٥٪ من طول الأصل: أقل من كده يبقى الناتج مش نفس السطر، حتى لو كان أسرع.
MIN_KEEP = 0.25


def budget_for(seconds, limits):
    """أقصى عدد حروف يتقري في الوقت ده من غير ما يعدّي سرعة القراءة."""
    return int(float(limits["cps"]) * max(0.01, float(seconds)))


def targets(rows, limits):
    """السطور اللي فوق حد القراءة، وكل واحد محتاج ينزل كام حرف."""
    found = []
    for index, row in enumerate(rows):
        start, end, text = row[0], row[1], row[2]
        length = _subtitles.text_length(text)
        budget = budget_for(float(end) - float(start), limits)
        if length > budget:
            found.append({"index": index, "length": length, "budget": budget,
                          "excess": length - budget})
    return found


def accept(original, candidate, limits):
    """(مقبول؟, سبب) — النسخة الأقصر بتتقبل بس لو فعلاً أحسن."""
    value = _subtitles.clean_text(candidate)
    before = _subtitles.text_length(original)
    after = _subtitles.text_length(value)
    if not value:
        return False, "empty"
    if after >= before:
        return False, "not shorter"
    if after < max(1, int(before * MIN_KEEP)):
        return False, "too short to be the same line"
    if after > int(limits["max_chars"]) * int(limits["max_lines"]):
        return False, "still over the card limit"
    return True, ""


def shorten(rows, limits, rewriter, log=None):
    """بيقصّر السطور اللي فوق الحد بمحرك بيعيد الصياغة.

    rewriter(items) بيرجّع dict {index: نص أقصر}، و items فيها
    (index, text, budget). بيرجع (الصفوف الجديدة, التقرير).
    """
    found = targets(rows, limits)
    report = {"targets": len(found), "shortened": 0, "unchanged": 0,
              "rejected": {}, "changes": []}
    if not found:
        return [list(row) for row in rows], report
    items = [(item["index"], rows[item["index"]][2], item["budget"]) for item in found]
    answers = dict(rewriter(items) or {})
    result = [list(row) for row in rows]
    for item in found:
        index = item["index"]
        candidate = answers.get(index)
        if candidate is None:
            report["unchanged"] += 1
            report["rejected"]["no answer"] = report["rejected"].get("no answer", 0) + 1
            continue
        original = rows[index][2]
        ok, reason = accept(original, candidate, limits)
        if not ok:
            report["unchanged"] += 1
            report["rejected"][reason] = report["rejected"].get(reason, 0) + 1
            if log:
                log("Line %d was not shortened: %s" % (index + 1, reason))
            continue
        shortened = _subtitles.clean_text(candidate)
        result[index][2] = shortened
        report["shortened"] += 1
        report["changes"].append({"index": index, "original": original,
                                  "shortened": shortened,
                                  "excess_before": item["excess"],
                                  "excess_after": max(0, _subtitles.text_length(shortened)
                                                      - item["budget"])})
    return result, report

