"""تمريرة جودة القراءة على الترجمة.

بتشتغل بعد التفريغ وبعد الترجمة، ورا مفتاح تشغيل (settings["reading_pass"]).
الافتراضي إنها مقفولة، والسلوك القديم هو اللي بيحصل.

اللي بتعمله:
  - كارت أطول من ٧ ثواني بيتقسّم على كروت، لو النص يقبل التقسيم.
  - كارت أطول من سطرين بيتقسّم عند الترقيم الأول، وإلا عند أقرب مسافة.
  - سرعة قراءة عالية بتتعالج بتمديد وقت الكارت في الفراغ اللي بعده.
  - مفيش تراكب في التوقيتات (subtitles.fix_timings).
  - تقرير CSV لكل كارت: المدة، الحروف، سرعة القراءة، السطور، اللي اتعمل.

الوحدة دي مش بتلمس أي ملف من برّه: بتاخد سطور وبترجّع سطور.
"""

import csv
import math

import subtitles

DEFAULTS = {
    "max_seconds": 7.0,
    "max_lines": 2,
    "min_seconds": None,   # من subtitles.limits_for
    "max_chars": None,     # من subtitles.limits_for
    "cps": None,           # من subtitles.limits_for
}

# الترقيم اللي ينفع بعده قطع، والترقيم اللي مينفعش يبدأ بيه سطر
SPLIT_AFTER = "،؛:.!?؟…,、。，．！？"
NEVER_START = "،؛:.!?؟…,、。，．！？)]}»”\"'"

GAP = 0.04          # أقل فراغ بين كارتين
MIN_CARD = 0.2      # أقل مدة كارت مقبولة


# ---------- الموديل حسب اللغة ----------

# اللغات اللي الـsmall فيها أضعف من إنها تطلّع ترجمة مفهومة، فبنرشّح medium.
MODEL_FOR_LANGUAGE = {"ar": "medium", "he": "medium", "fa": "medium", "ur": "medium",
                      "hi": "medium", "ja": "medium", "ko": "medium", "zh": "medium",
                      "th": "medium", "vi": "medium"}


def model_for_language(language, current="small", cached=None):
    """الموديل المناسب للغة — من غير ما نغيّر اختيار المستخدم الصريح.

    بيرجّع current زي ما هو لو اللغة مش معروفة، أو لو المستخدم مختار موديل غير
    small (اختياره يحترم). الترقية بتحصل بس لو الموديل الأنسب موجود على الجهاز
    (cached)، عشان مفيش تنزيل مفاجئ ولا بطء مفاجئ.
    """
    code = str(language or "").strip().lower()
    if not code or code == "auto":
        return current
    if str(current) != "small":
        return current
    wanted = MODEL_FOR_LANGUAGE.get(code)
    if not wanted:
        return current
    if cached is not None and not cached(wanted):
        return current
    return wanted


def limits(family, overrides=None):
    """حدود القراءة للعائلة اللغوية، مع إمكانية تغييرها من الإعدادات."""
    info = subtitles.limits_for(family)
    out = {
        "max_seconds": float(DEFAULTS["max_seconds"]),
        "max_lines": int(DEFAULTS["max_lines"]),
        "min_seconds": float(info.get("min_seconds") or 0.8),
        "max_chars": int(info.get("max_chars") or 42),
        "cps": float(info.get("cps") or 18.0),
    }
    for key, value in (overrides or {}).items():
        if key in out and value not in (None, ""):
            try:
                out[key] = type(out[key])(value)
            except (TypeError, ValueError):
                pass
    out["max_seconds"] = max(1.0, out["max_seconds"])
    out["max_lines"] = max(1, out["max_lines"])
    out["max_chars"] = max(8, out["max_chars"])
    out["cps"] = max(5.0, out["cps"])
    out["min_seconds"] = max(0.3, out["min_seconds"])
    return out


def _cut_point(text, limit):
    """مكان القطع: بعد ترقيم لو فيه، وإلا عند مسافة، وإلا عند الحد."""
    window = text[:limit + 1]
    for position in range(len(window) - 1, 0, -1):
        if window[position] in SPLIT_AFTER:
            return position + 1
    space = text.rfind(" ", 0, limit + 1)
    if space > 0:
        return space
    return limit


def _split_text(text, limit):
    """بيقسم نص لأجزاء كل واحد ≤ limit حرف، وبيفضّل الترقيم."""
    value = subtitles.clean_text(text)
    limit = max(8, int(limit))
    pieces = []
    while subtitles.text_length(value) > limit:
        cut = _cut_point(value, limit)
        piece = value[:cut].strip()
        value = value[cut:].strip()
        if not piece:
            break
        # مينفعش الجزء يبدأ بترقيم
        while value and value[0] in NEVER_START:
            piece += value[0]
            value = value[1:].strip()
        pieces.append(piece)
    if value:
        pieces.append(value)
    return pieces or ([subtitles.clean_text(text)] if subtitles.clean_text(text) else [])


def _split_more(pieces, count, limit):
    """بيقسّم أكتر لحد ما نوصل لعدد الأجزاء المطلوب (أو مايبقاش فيه مكان للقطع)."""
    pieces = list(pieces)
    guard = 0
    while len(pieces) < count and guard < 20:
        guard += 1
        index = max(range(len(pieces)), key=lambda i: subtitles.text_length(pieces[i]))
        piece = pieces[index]
        if subtitles.text_length(piece) < 2:
            break
        half = max(1, subtitles.text_length(piece) // 2)
        parts = _split_text(piece, half)
        if len(parts) < 2:
            break
        pieces[index:index + 1] = parts
    # أي جزء لسه أطول من الحد بيتقسم تاني
    final = []
    for piece in pieces:
        final.extend(_split_text(piece, limit))
    return final


def _merge_to(pieces, count):
    """بيدمج الأجزاء المتجاورة لحد ما يوصل للعدد المطلوب (وقت مش كفاية للتقسيم)."""
    pieces = list(pieces)
    count = max(1, int(count))
    while len(pieces) > count and len(pieces) > 1:
        # بنلمّ أقصر جزء في اللي جنبه
        shortest = min(range(len(pieces)), key=lambda i: subtitles.text_length(pieces[i]))
        if shortest == 0:
            neighbour = 1
        elif shortest == len(pieces) - 1:
            neighbour = shortest - 1
        else:
            neighbour = shortest - 1 if (subtitles.text_length(pieces[shortest - 1])
                                          <= subtitles.text_length(pieces[shortest + 1])) else shortest + 1
        first, second = sorted((shortest, neighbour))
        joined = (pieces[first] + " " + pieces[second]).strip()
        pieces[first:second + 1] = [joined]
    return pieces


def _allocate(start, end, pieces, info):
    """بيوزّع الوقت على الأجزاء بنسبة الحروف، مع حد أدنى لكل كارت.

    الوقت **ما بيتمدّدش** بره نهاية الكارت الأصلي: التمديد كان بيخلي آخر جزء
    يخلص بعد بداية الكارت اللي بعده، وfix_timings يقصّره، فالكلام يختفي قبل ما
    يتقال. لو الوقت مش كفاية للحد الأدنى، بنوزّع اللي موجود بالتساوي.
    """
    count = max(1, len(pieces))
    minimum = info["min_seconds"]
    available = max(MIN_CARD, float(end) - float(start))
    # كارت واحد قصير: ينفع نمدّ وقته في الفراغ اللي بعده (de facto minimum duration).
    # لكن كارت اتقسّم: التمديد بيخلي آخر جزء يخلص بعد بداية اللي بعده، فيتقصّ
    # ويفضل جزء من الكلام مخفي — فبنقف عند الوقت الأصلي.
    duration = max(available, minimum) if count == 1 else available
    lengths = [max(1, subtitles.text_length(piece)) for piece in pieces]
    total = float(sum(lengths)) or 1.0
    spans = [duration * length / total for length in lengths]
    short = [i for i, span in enumerate(spans) if span < minimum]
    if short:
        others = [i for i in range(count) if i not in short]
        free = max(0.0, duration - minimum * len(short))
        other_total = float(sum(lengths[i] for i in others)) or 1.0
        for i in others:
            spans[i] = max(minimum, free * lengths[i] / other_total)
        for i in short:
            spans[i] = minimum
    spans = [max(MIN_CARD, min(info["max_seconds"], span)) for span in spans]
    total = sum(spans)
    if total > duration:
        # مفيش وقت يكفي الحد الأدنى: بنوزّع الوقت الحقيقي بالتساوي بدل ما نمدّد
        share = duration / float(count)
        spans = [max(MIN_CARD, min(info["max_seconds"], share)) for _ in spans]
    out = []
    cursor = float(start)
    for span in spans:
        out.append((cursor, cursor + span))
        cursor += span
    return out


def _plan(start, end, text, info):
    """بيرجّع ([(بداية, نهاية, نص)], [مشاكل]) لكارت واحد."""
    value = subtitles.clean_text(text)
    if not value:
        return [], ["empty"]
    problems = []
    duration = max(0.0, float(end) - float(start))
    limit = info["max_chars"] * info["max_lines"]
    length = subtitles.text_length(value)
    if duration > info["max_seconds"] + 0.001:
        problems.append("long")
    if duration < info["min_seconds"]:
        problems.append("short")
    if length / max(duration, 0.01) > info["cps"]:
        problems.append("fast")
    if length > limit:
        problems.append("too_long_text")

    pieces = _split_text(value, limit)
    want = int(math.ceil(duration / info["max_seconds"])) if duration > info["max_seconds"] else 1
    # أكتر من كده مفيش وقت يدّي كل جزء الحد الأدنى، فالتقسيم بيبقى ضرر مش فايدة
    room = max(1, int(duration / info["min_seconds"])) if duration >= info["min_seconds"] else 1
    want = max(1, min(want, room))
    if want > len(pieces):
        pieces = _split_more(pieces, want, limit)
    if len(pieces) > room:
        pieces = _merge_to(pieces, room)
    if length / max(duration, 0.01) > info["cps"] and duration >= info["min_seconds"] * 2:
        # سريع: التقسيم بيساعد بس لو فيه وقت كفاية لكل جزء
        pieces = _split_more(pieces, len(pieces) + 1, limit)

    spans = _allocate(start, end, pieces, info)
    out = []
    for (piece_start, piece_end), piece in zip(spans, pieces):
        out.append((piece_start, piece_end, piece))
    return out, problems


def _wrap(piece, family, info):
    wrapped = subtitles.wrap_forced(piece, family, info["max_chars"], info["max_lines"])
    return wrapped or piece


def fix(rows, family="arabic", overrides=None):
    """بيصلّح السطور ويرجّع (السطور الجديدة, التقرير).

    التقرير: قاموس لكل كارت نهائي فيه اللي كان واللي اتعمل.
    """
    info = limits(family, overrides)
    out = []
    report = []
    for index, row in enumerate(rows or []):
        start = max(0.0, float(row[0]))
        end = max(start + MIN_CARD, float(row[1]))
        original = str(row[2] or "")
        pieces, problems = _plan(start, end, original, info)
        if not pieces:
            report.append({"index": index, "start": round(start, 3), "end": round(end, 3),
                           "duration": round(end - start, 3), "chars": 0, "cps": 0.0,
                           "lines": 0, "action": "dropped", "problems": " ".join(problems)})
            continue
        action = "kept"
        if len(pieces) > 1:
            action = "split"
        elif problems:
            action = "kept" if "long" in problems else "fixed"
        for number, (piece_start, piece_end, piece_text) in enumerate(pieces):
            wrapped = _wrap(piece_text, family, info)
            length = subtitles.text_length(wrapped)
            duration = max(0.01, piece_end - piece_start)
            lines = wrapped.count("\n") + 1 if wrapped else 0
            row_action = action if number == 0 else "split"
            if lines > info["max_lines"]:
                problems_note = (problems + ["lines"])
            else:
                problems_note = problems
            report.append({
                "index": index,
                "start": round(piece_start, 3),
                "end": round(piece_end, 3),
                "duration": round(duration, 3),
                "chars": length,
                "cps": round(length / duration, 1),
                "lines": lines,
                "action": row_action,
                "problems": " ".join(sorted(set(problems_note))),
            })
            out.append([round(piece_start, 3), round(piece_end, 3), wrapped])
    out = subtitles.fix_timings(out)
    # التقرير لازم يوصف التوقيتات النهائية بعد منع التراكب، مش اللي قبلها
    final = iter(out)
    for row in report:
        if row.get("action") == "dropped":
            continue
        card = next(final, None)
        if card is None:
            break
        duration = max(0.01, float(card[1]) - float(card[0]))
        row["start"] = round(float(card[0]), 3)
        row["end"] = round(float(card[1]), 3)
        row["duration"] = round(duration, 3)
        row["cps"] = round(row["chars"] / duration, 1)
    return out, report


def check(rows, family="arabic", overrides=None):
    """التقرير بس، من غير ما يغيّر حاجة."""
    return fix(rows, family, overrides)[1]


def stats(report):
    """ملخّص سريع للتقرير: كام كارت، وكام واحد اتغيّر، وكام مشكلة."""
    counts = {"cards": len(report), "split": 0, "fixed": 0, "kept": 0, "dropped": 0,
              "fast": 0, "long": 0, "lines": 0, "too_long_text": 0}
    for row in report or []:
        action = row.get("action") or "kept"
        counts[action] = counts.get(action, 0) + 1
        for problem in str(row.get("problems") or "").split():
            counts[problem] = counts.get(problem, 0) + 1
    counts["changed"] = counts.get("split", 0) + counts.get("fixed", 0) + counts.get("dropped", 0)
    return counts


FIELDS = ["index", "start", "end", "duration", "chars", "cps", "lines", "action", "problems"]


def write_report(path, report):
    """تقرير CSV (UTF-8 مع BOM عشان Excel يفتح العربي صح)."""
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(FIELDS)
        for row in report or []:
            writer.writerow([row.get(field, "") for field in FIELDS])
    return path
