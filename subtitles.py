# -*- coding: utf-8 -*-
"""
قواعد الترجمة على الشاشة: تقسيم السطور، سرعة القراءة، الخط المناسب لكل لغة،
وقراءة/كتابة ملفات srt و ass.

كل لغة ليها عائلة، وكل عائلة ليها حدودها:
- عربي/إنجليزي: بنقسم عند المسافات، 42 حرف في السطر، سطرين في الكارت.
- ياباني: بيتقسم في أي مكان (مفيش مسافات)، 20 حرف، وسرعة قراءة أبطأ.
- كوري: زي الياباني بس الحد 18 حرف.
"""

import math
import unicodedata
import diag  # noqa: E402
import os

try:
    from i18n import t
except Exception:      # بيشتغل من غير واجهة (اختبارات أو سكربتات)
    def t(text):
        return text
import re

FAMILY_OF_LANG = {
    "ar": "arabic",
    "en": "latin", "fr": "latin", "de": "latin", "tr": "latin",
    "ko": "korean",
    "ja": "japanese",
}

LIMITS = {
    "arabic": {"max_chars": 42, "max_lines": 2, "cps": 18.0, "min_seconds": 0.9},
    "latin": {"max_chars": 42, "max_lines": 2, "cps": 20.0, "min_seconds": 0.8},
    "japanese": {"max_chars": 20, "max_lines": 2, "cps": 9.0, "min_seconds": 1.0},
    "korean": {"max_chars": 18, "max_lines": 2, "cps": 12.0, "min_seconds": 1.0},
}

FONT_OF_FAMILY = {
    "arabic": "Arial",
    "latin": "Arial",
    "japanese": "Yu Gothic",
    "korean": "Malgun Gothic",
}

FALLBACK_FONT = {"arabic": "Segoe UI", "latin": "Segoe UI",
                 "japanese": "Noto Sans CJK JP", "korean": "Noto Sans CJK KR"}

# علامات ممنوع السطر يبدأ بيها (بعدها بيبقى شكل السطر غلط)
NO_START = "、。，．,.!?！？:;؛،」』）)]】…"
NO_END = "「『（([【"


def family_from_text(text):
    """يخمّن عائلة اللغة من النص نفسه."""
    text = str(text or "")[:20000]
    korean = sum(1 for char in text if "\uac00" <= char <= "\ud7a3")
    japanese = sum(1 for char in text if "\u3040" <= char <= "\u30ff")
    arabic = sum(1 for char in text if "\u0600" <= char <= "\u06ff")
    if korean > arabic and korean >= japanese:
        return "korean"
    if japanese > arabic and japanese > korean:
        return "japanese"
    return "arabic" if arabic else "latin"


def family_for(lang):
    return FAMILY_OF_LANG.get(str(lang or "").lower(), "latin")


def limits_for(family):
    return dict(LIMITS.get(family, LIMITS["latin"]))


def font_for(family, override=""):
    if override:
        return override
    return FONT_OF_FAMILY.get(family, "Arial")


def is_cjk(family):
    return family in ("japanese", "korean")


def clean_text(text):
    """تنضيف بسيط: مسافات زيادة، وشرطات في الأول والآخر."""
    line = " ".join(str(text or "").split())
    line = line.strip(" -–—\t")
    return line


def clean_lines(text):
    """تنضيف كل سطر لوحده مع الاحتفاظ بفواصل الأسطر الصريحة."""
    parts = [clean_text(part) for part in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    parts = [part for part in parts if part]
    return "\n".join(parts)


def split_lines(text, family, max_chars=None):
    """يقسّم نص كارت واحد لسطور من غير ما يعدي الحد."""
    limit = int(max_chars or limits_for(family)["max_chars"])
    text = clean_text(text)
    if not text:
        return []
    if is_cjk(family):
        return _split_cjk(text, limit)
    return _split_words(text, limit)


def _split_words(text, limit):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        candidate = (current + " " + word).strip()
        if len(candidate) <= limit or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _split_cjk(text, limit):
    lines = []
    current = ""
    for char in text:
        if not current:
            if char in NO_START and lines:
                lines[-1] += char
                continue
            current = char
            continue
        if len(current) >= limit:
            if char in NO_START:
                current += char
                lines.append(current)
                current = ""
                continue
            if current[-1] in NO_END:
                moved = current[-1]
                lines.append(current[:-1])
                current = moved + char
                continue
            lines.append(current)
            current = char
            continue
        current += char
    if current:
        lines.append(current)
    return lines


def join_lines(lines):
    return "\n".join(lines)


def text_length(text):
    return len(" ".join(str(text or "").split()))


def wrap_forced(text, family, limit=None, max_lines=None):
    """يلف النص على سطور، ومش بيرمي أي كلمة، ومش بيعدّي عدد السطور المسموح.

    قبل كده كان بيسيب (max_lines-1) سطر ويقسّم الباقي كله سطور زيادة، فكارت
    واحد كان ممكن يطلع 3-4 سطور وياخد تلت الصورة، والفحص نفسه كان بيقول
    «السطر طويل». دلوقتي لو النص مش داخل في العدد المسموح، بنعيد تقسيمه على
    عدد سطور أقل بحدود أوسع، فالكارت بيفضل سطرين والنص كله موجود.
    """
    info = limits_for(family)
    limit = int(limit or info["max_chars"])
    max_lines = max(1, int(max_lines or info["max_lines"]))
    text = clean_text(text)
    if not text:
        return ""
    lines = split_lines(text, family, limit)
    if len(lines) <= max_lines:
        return join_lines(lines)
    wider = max(limit, int(math.ceil(text_length(text) / float(max_lines))))
    lines = split_lines(text, family, wider)
    if len(lines) <= max_lines:
        return join_lines(lines)
    head = lines[:max_lines - 1]
    tail = " ".join(lines[max_lines - 1:]) if not is_cjk(family) else "".join(lines[max_lines - 1:])
    head.append(tail)
    return join_lines(head)


def reflow(rows, family, max_chars=None, extend=True):
    """بيقسّم الكروت الطويلة لكروت أكتر، بس لو فيه وقت كفاية للقراءة."""
    info = limits_for(family)
    limit = int(max_chars or info["max_chars"])
    per_card = limit * info["max_lines"]
    result = []
    for start, end, text in rows:
        text = clean_text(text)
        if not text:
            continue
        if text_length(text) <= per_card:
            result.append([float(start), float(end), wrap_forced(text, family, limit)])
            continue
        pieces = _chunk_text(text, family, per_card)
        needed = sum(max(1, text_length(piece)) for piece in pieces) / info["cps"]
        available = max(0.1, float(end) - float(start))
        if len(pieces) < 2 or available < needed * 0.95:
            result.append([float(start), float(end), wrap_forced(text, family, limit)])
            continue
        total = sum(max(1, text_length(piece)) for piece in pieces) or 1
        cursor = float(start)
        span = available
        for position, piece in enumerate(pieces):
            share = max(1, text_length(piece)) / float(total)
            if position == len(pieces) - 1:
                piece_end = float(end)
            else:
                piece_end = cursor + span * share
            if piece_end <= cursor + 0.2:
                piece_end = cursor + 0.2
            result.append([round(cursor, 3), round(min(piece_end, float(end)), 3),
                           wrap_forced(piece, family, limit)])
            cursor = piece_end
    if extend:
        result = balance(result, family)
    return result


def balance(rows, family):
    """يوسّع الكروت القصيرة في حدود المساحة الفاضية، ويلم الكروت المتقطعة."""
    info = limits_for(family)
    per_card = info["max_chars"] * info["max_lines"]
    rows = [list(row) for row in rows]
    for index in range(len(rows)):
        start, end, text = rows[index]
        needed = max(info["min_seconds"], text_length(text) / info["cps"])
        limit = rows[index + 1][0] - 0.05 if index + 1 < len(rows) else end
        if end - start < needed and limit > end:
            rows[index][1] = round(min(start + needed, limit), 3)
    merged = []
    for row in rows:
        if merged:
            previous = merged[-1]
            combined = clean_text(previous[2] + " " + row[2])
            short = (row[1] - row[0]) < info["min_seconds"]
            fits = text_length(combined) <= per_card
            # الكارت المدمج لازم يتقرا في الوقت المدمج. قبل كده الشرط كان
            # «النص يدخل في الكارت» بس، فمع توقيت لكل كلمة (سطور أقصر من
            # min_seconds بقت عادية) كان ممكن تمن جمل ورا بعض تبقى كارت واحد
            # فيه تمن سطور في نفس اللحظة.
            span = row[1] - previous[0]
            readable = span >= text_length(combined) / float(info["cps"] or 1)
            if short and fits and readable and span <= 7.0:
                previous[1] = row[1]
                previous[2] = wrap_forced(combined, family)
                continue
        merged.append(list(row))
    return merged


def _chunk_text(text, family, per_card):
    """يقسّم النص الطويل لكروت بحجم مناسب، عند نهاية جملة لو ممكن."""
    if is_cjk(family):
        chunks = []
        current = ""
        for char in text:
            current += char
            if len(current) >= per_card and char in "。．！？、,.!?":
                chunks.append(current)
                current = ""
        if current.strip():
            chunks.append(current)
        if len(chunks) == 1 and text_length(text) > per_card:
            return [text[i:i + per_card] for i in range(0, len(text), per_card)]
        return chunks
    sentences = re.split(r"(?<=[.!?؟])\s+", text)
    chunks = []
    current = ""
    for sentence in sentences:
        candidate = (current + " " + sentence).strip()
        if text_length(candidate) <= per_card or not current:
            current = candidate
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    out = []
    for chunk in chunks:
        if text_length(chunk) <= per_card:
            out.append(chunk)
            continue
        words = chunk.split()
        line = ""
        for word in words:
            candidate = (line + " " + word).strip()
            if text_length(candidate) <= per_card or not line:
                line = candidate
            else:
                out.append(line)
                line = word
        if line:
            out.append(line)
    return out


def fix_timings(rows):
    """يرتب التوقيتات: مفيش تعارض، ومفيش كارت أقصر من اللازم.

    التداخل البسيط (whisper مع VAD بيطلّعه) كان بيتحل بإن الكارت الجديد يبدأ
    بعد نهاية اللي قبله، فالكلام اللي في الثانية 2 كان بيظهر في الثانية 5،
    وكل تداخل بيزحزح اللي بعده. دلوقتي بنقصّر الكارت اللي قبله شوية وبنسيب
    التوقيت الحقيقي للجديد، فمفيش تراكم.
    """
    fixed = []
    for start, end, text in sorted(rows, key=lambda row: float(row[0])):
        start = max(0.0, float(start))
        end = max(start + 0.2, float(end))
        if fixed and start < fixed[-1][1]:
            previous = fixed[-1]
            shortened = max(previous[0] + 0.2, start - 0.01)
            previous[1] = round(min(previous[1], shortened), 3)
            if start < previous[1]:
                start = previous[1]
                end = max(start + 0.2, end)
        fixed.append([round(start, 3), round(end, 3), text])
    return fixed


# ---------- اتجاه النص وقت الحرق ----------

RLM = "\u200f"


def is_arabic_char(char):
    """حرف من نطاق عربي؟ (حروف وعلامات، مش أرقام لاتينية)"""
    point = ord(char)
    return (0x0600 <= point <= 0x06FF or 0x0750 <= point <= 0x077F
            or 0x08A0 <= point <= 0x08FF or 0xFB50 <= point <= 0xFDFF
            or 0xFE70 <= point <= 0xFEFF)


def needs_rtl_mark(text):
    """السطر عربي وبينتهي بحاجة محايدة (رقم أو قوس أو حرف لاتيني)؟

    libass بيلخبط ترتيب الأقواس في الحالة دي: «نسخة 4.0.1 (2026)» بتطلع
    والقوس في آخر السطر بدل ما يقفل على الرقم. علامة RLM في آخر السطر
    بتثبّت الاتجاه (اتأكد بالحرق الفعلي، شوف tests/test_bidi.py).
    """
    value = str(text or "").strip()
    if not value:
        return False
    if not any(is_arabic_char(char) for char in value):
        return False
    for char in reversed(value):
        if char.isspace() or unicodedata.combining(char):
            continue
        return not is_arabic_char(char)
    return False


def mark_rtl(rows):
    """نسخة الحرق بس: بيضيف RLM في آخر السطور اللي محتاجة، مرة واحدة.

    ملف المستخدم ما بيتلمسش: دي نسخة مؤقتة بتتكتب جنب ffmpeg وبتتمسح بعده.
    """
    marked = []
    for row in rows or []:
        text = str(row[2] or "")
        if text and not text.endswith(RLM) and needs_rtl_mark(text):
            text = text + RLM
        marked.append([row[0], row[1], text])
    return marked


# ---------- تنضيف قبل الترجمة ----------

_BRACKET_ONLY = None


def is_sound_description(text):
    """سطر كله وصف صوتي بين أقواس: [موسيقى] أو (تصفيق) أو ♪ ... ♪."""
    global _BRACKET_ONLY
    import re
    if _BRACKET_ONLY is None:
        _BRACKET_ONLY = re.compile(r"^\s*([\[\(\{][^\]\}\)]*[\]\)\}]|♪.*♪)\s*$")
    return bool(_BRACKET_ONLY.match(str(text or "")))


def fix_brackets(text):
    """بيقفل قوس مفتوح في آخر السطر أو بادي بقوس مقفول — نتيجة تقطيع التايم كودات."""
    value = str(text or "").strip()
    for opener, closer in (("[", "]"), ("(", ")"), ("{", "}")):
        if value.count(opener) > value.count(closer) and not value.endswith(closer):
            value = value + closer
        if value.count(closer) > value.count(opener) and value.startswith(closer):
            value = opener + value
    return value


def clean_rows(rows):
    """بينضّف سطور الترجمة قبل الترجمة، وبيرجّع (السطور, خريطة الفهارس, إحصائية).

    خريطة الفهارس هي اللي بتمنع أخطر عطل: أي سطر بيتشال لازم يفضل معروف
    مكانه الأصلي، وإلا التوقيت بيتزحزح والترجمة ترجع على كروت غلط.
    """
    cleaned = []
    mapping = []
    seen_descriptions = set()
    dropped_repeat = 0
    dropped_empty = 0
    fixed = 0
    for index, row in enumerate(rows):
        start, end, text = row[0], row[1], str(row[2] or "")
        value = " ".join(text.split())
        if not value:
            dropped_empty += 1
            continue
        repaired = fix_brackets(value)
        if repaired != value:
            fixed += 1
            value = repaired
        if is_sound_description(value):
            key = value.lower()
            if key in seen_descriptions:
                dropped_repeat += 1
                continue
            seen_descriptions.add(key)
        cleaned.append([start, end, value])
        mapping.append(index)
    stats = {"kept": len(cleaned), "dropped_repeat": dropped_repeat,
             "dropped_empty": dropped_empty, "fixed_brackets": fixed}
    return cleaned, mapping, stats


def issues(rows, family):
    """قايمة مشاكل: سطر طويل، سرعة قراءة عالية، كارت قصير جدًا، تعارض توقيتات."""
    info = limits_for(family)
    found = []
    previous_end = -1.0
    for index, (start, end, text) in enumerate(rows):
        length = text_length(text)
        duration = max(0.01, float(end) - float(start))
        if length > info["max_chars"] * info["max_lines"]:
            found.append({"index": index, "kind": "too_long", "value": length,
                          "limit": info["max_chars"] * info["max_lines"]})
        if length / duration > info["cps"]:
            found.append({"index": index, "kind": "too_fast",
                          "value": round(length / duration, 1), "limit": info["cps"]})
        if duration < info["min_seconds"]:
            found.append({"index": index, "kind": "too_short",
                          "value": round(duration, 2), "limit": info["min_seconds"]})
        if float(end) <= float(start):
            # مدة سالبة أو صفر: كانت بتختفي جوه max(0.01) وتبان كأنها «قصيرة» بس
            found.append({"index": index, "kind": "backwards", "value": round(float(end) - float(start), 2), "limit": 0})
        if float(start) < previous_end - 0.001:
            found.append({"index": index, "kind": "overlap", "value": 0, "limit": 0})
        previous_end = float(end)
    return found


# ---------- فلتر الهلوسة بعد التفريغ ----------

_LOOP_SPLIT = None


def looks_like_loop(text, max_repeat=4):
    """نفس الكلمة مكرّرة ورا بعضها (وشوشة Whisper على الموسيقى)؟"""
    global _LOOP_SPLIT
    if _LOOP_SPLIT is None:
        _LOOP_SPLIT = re.compile(r"\s+")
    words = [word.strip("".join(NO_START) + "".join(NO_END)) for word in _LOOP_SPLIT.split(str(text or ""))]
    words = [word for word in words if word]
    if not words:
        return False
    run = 1
    for index in range(1, len(words)):
        if words[index] == words[index - 1]:
            run += 1
            if run >= max_repeat:
                return True
        else:
            run = 1
    return False


def drop_repetitions(rows, max_identical=2):
    """بيشيل السطور اللي Whisper بيولّدها على الصمت أو الموسيقى.

    نوعين: سطر بيكرّر نفس الكلمة (looks_like_loop)، وسطر متطابق متكرر أكتر من
    max_identical مرة ورا بعضه. بيرجّع (السطور, عدد اللي اتشال).
    """
    kept = []
    dropped = 0
    last_text = None
    repeats = 0
    for row in rows or []:
        text = " ".join(str(row[2] or "").split())
        if not text:
            dropped += 1
            continue
        if looks_like_loop(text):
            dropped += 1
            continue
        if text == last_text:
            repeats += 1
            if repeats >= max_identical:
                dropped += 1
                continue
        else:
            repeats = 0
        last_text = text
        kept.append([row[0], row[1], row[2]])
    return kept, dropped


# ---------- قراءة وكتابة الملفات ----------

def read_subs(path):
    """بيقرا srt أو ass. بيستخدم pysubs2 لو متثبت، وإلا البارسر المدمج."""
    ext = os.path.splitext(str(path))[1].lower()
    try:
        import pysubs2
        subs = pysubs2.load(path, encoding="utf-8-sig")
        rows = []
        for line in subs:
            # \N سطر جديد صريح: بنحتفظ بيه بدل ما نحوّله مسافة، وإلا اللف
            # اللي «رتّب السطور» بيعمله كان بيضيع عند أول كتابة
            text = clean_lines(str(line.text).replace("\\N", "\n"))
            if text:
                rows.append([float(line.start) / 1000.0, float(line.end) / 1000.0, text])
        return rows
    except Exception:
        diag.swallowed()
    if ext in (".srt", ".vtt", ""):
        return parse_srt_text(read_text(path))
    raise RuntimeError(t("Could not read this file: ") + os.path.basename(str(path)))


def read_text(path):
    for encoding in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as handle:
                return handle.read()
        except Exception:
            continue
    raise RuntimeError(t("Could not open the file: ") + os.path.basename(str(path)))


def parse_srt_text(text):
    """بيقرا srt سطر سطر. كل سطر فيه --> بيفتح كارت جديد.

    قبل كده كان بيقسّم على السطر الفاضي بس، فملف من غير سطر فاضي بين الكروت
    (زي اللي بيتحفظ من بعض المحررات) كان بيدمج كروت مع بعض ويكتب وقت الكارت
    التاني جوه النص.
    """
    rows = []
    start = end = None
    buf = []

    def flush():
        if start is None or end is None:
            return
        body = clean_text(" ".join(line for line in buf if line.strip()))
        if body:
            rows.append([start, end, body])

    for raw in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if "-->" in line:
            left, right = line.split("-->", 1)
            found_start = parse_time(left)
            found_end = parse_time(right)
            if found_start is not None and found_end is not None:
                # رقم الكارت اللي بييجي قبل الوقت مش جزء من نص الكارت اللي قبله
                while buf and buf[-1].strip().isdigit() and len(rows) + 2 >= int(buf[-1].strip()):
                    buf.pop()
                flush()
                start, end, buf = found_start, found_end, []
                continue
        if start is None:
            continue
        buf.append(line)
    while buf and buf[-1].strip().isdigit() and len(rows) + 2 >= int(buf[-1].strip()):
        buf.pop()
    flush()
    return rows


def parse_time(value):
    text = str(value).strip().replace(".", ",")
    parts = text.split(":")
    try:
        if len(parts) == 3:
            hours, minutes, rest = parts
        elif len(parts) == 2:
            hours, minutes, rest = "0", parts[0], parts[1]
        else:
            return None
        if "," in rest:
            seconds, millis = rest.split(",")
        else:
            seconds, millis = rest, "0"
        millis = (millis + "000")[:3]
        return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000.0
    except Exception:
        return None


def srt_time(seconds):
    if seconds < 0:
        seconds = 0
    total = int(round(seconds * 1000))
    hours, total = divmod(total, 3600000)
    minutes, total = divmod(total, 60000)
    secs, millis = divmod(total, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def write_srt(path, rows, newline="\r\n"):
    blocks = []
    for index, row in enumerate(rows, 1):
        text = str(row[2]).replace("\r\n", "\n").replace("\r", "\n")
        blocks.append(str(index))
        blocks.append("%s --> %s" % (srt_time(row[0]), srt_time(row[1])))
        blocks.extend(text.split("\n"))
        blocks.append("")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(newline.join(blocks))


def write_ass(path, rows, font="Arial", size=22, color="#FFFFFF",
              outline=2, position="Bottom"):
    """يكتب ملف ass بسيط بنفس شكل الحرق، عشان المعاينة تبقى مطابقة."""
    value = str(color).lstrip("#")
    if len(value) != 6:
        value = "FFFFFF"
    ass_colour = "&H00%s%s%s" % (value[4:6], value[2:4], value[0:2])
    align = 8 if str(position).lower() in ("top",) else 2
    style = ("Style: Default,%s,%d,%s,&H00FFFFFF,&H00000000,&H00000000,"
             "0,0,0,0,100,100,0,0,1,%d,0,%d,30,30,30,1"
             % (font or "Arial", int(size), ass_colour, int(outline), align))
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "WrapStyle: 0",      # 0 = لف ذكي: فواصلنا الصريحة تفضل، والطويل بيتلفّ
        "ScaledBorderAndShadow: yes",
        "PlayResX: 384",
        "PlayResY: 288",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        style,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for start, end, text in rows:
        body = str(text).replace("\r\n", "\n").replace("\n", "\\N")
        lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (
            ass_time(start), ass_time(end), body))
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as handle:
        handle.write("\n".join(lines))


def ass_time(seconds):
    total = int(round(max(0.0, float(seconds)) * 100))
    hours, total = divmod(total, 360000)
    minutes, total = divmod(total, 6000)
    secs, centis = divmod(total, 100)
    return "%d:%02d:%02d.%02d" % (hours, minutes, secs, centis)


if __name__ == "__main__":
    demo = [(0.0, 4.0, "sample line one that is long enough to be split by the rules"),
            (4.0, 8.0, "second sample line")]
    for family in ("arabic", "latin", "japanese", "korean"):
        print("==", family, limits_for(family))
        for start, end, text in reflow(demo, family):
            print("  %6.2f-%6.2f %s" % (start, end, text.replace("\n", " / ")))


# ---------- عمليات السطور (تنفيذ واحد يشترك فيه المحرر والشاشة الواحدة) ----------

def add_row(rows, index, gap=1.0):
    """سطر جديد بعد index، بدايته نهاية السطر اللي قبله ومدة ثانية واحدة."""
    rows = [list(row) for row in rows]
    if not rows:
        return [[0.0, round(float(gap), 3), ""]]
    position = max(0, min(int(index), len(rows) - 1))
    start = float(rows[position][1])
    rows.insert(position + 1, [round(start, 3), round(start + float(gap), 3), ""])
    return rows


def delete_rows(rows, indexes):
    """يشيل السطور المطلوبة. بيرجّع (السطور الجديدة، العدد اللي اتشال)."""
    rows = [list(row) for row in rows]
    wanted = sorted({int(index) for index in indexes if 0 <= int(index) < len(rows)})
    for index in reversed(wanted):
        rows.pop(index)
    return rows, len(wanted)


def merge_with_next(rows, index):
    """يدمج السطر مع اللي بعده: النص بيتلزق والوقت بياخد آخر نهاية."""
    rows = [list(row) for row in rows]
    position = int(index)
    if not (0 <= position < len(rows) - 1):
        return rows, False
    current, following = rows[position], rows[position + 1]
    text = (str(current[2]).strip() + " " + str(following[2]).strip()).strip()
    rows[position] = [current[0], max(float(current[1]), float(following[1])), text]
    rows.pop(position + 1)
    return rows, True


def split_row(rows, index):
    """يقسم السطر نصين عند نص الكلمات. بيرجّع (السطور، نجح؟)."""
    rows = [list(row) for row in rows]
    position = int(index)
    if not (0 <= position < len(rows)):
        return rows, False
    start, end, text = rows[position]
    words = str(text).split()
    if len(words) < 2:
        return rows, False
    cut = len(words) // 2
    middle = round((float(start) + float(end)) / 2.0, 3)
    rows[position] = [start, middle, " ".join(words[:cut])]
    rows.insert(position + 1, [middle, end, " ".join(words[cut:])])
    return rows, True


def set_boundary(rows, index, which, seconds):
    """يحط بداية أو نهاية السطر من علامة (in/out) من غير ما يقلب الترتيب."""
    rows = [list(row) for row in rows]
    position = int(index)
    if not (0 <= position < len(rows)) or which not in ("start", "end"):
        return rows, False
    start, end = float(rows[position][0]), float(rows[position][1])
    value = max(0.0, float(seconds))
    if which == "start":
        rows[position][0] = round(min(value, max(0.0, end - 0.05)), 3)
    else:
        rows[position][1] = round(max(value, start + 0.05), 3)
    return rows, True


def find_row(rows, needle, start=0, match_case=False):
    """أول سطر فيه النص من start ورايح (بيلف على الأول). -1 لو مفيش."""
    needle = str(needle or "")
    if not needle or not rows:
        return -1
    haystack = needle if match_case else needle.lower()
    total = len(rows)
    for step in range(total):
        position = (int(start) + step) % total
        text = str(rows[position][2])
        if not match_case:
            text = text.lower()
        if haystack in text:
            return position
    return -1


def replace_in_rows(rows, before, after, match_case=False):
    """استبدال نص في كل السطور. بيرجّع (السطور، عدد السطور اللي اتغيرت)."""
    rows = [list(row) for row in rows]
    if not before:
        return rows, 0
    changed = 0
    for row in rows:
        text = str(row[2])
        probe = text if match_case else text.lower()
        target = before if match_case else before.lower()
        if target in probe:
            row[2] = _replace_ci(text, before, after) if not match_case else text.replace(before, after)
            changed += 1
    return rows, changed


def _replace_ci(text, before, after):
    """استبدال من غير حساسية لحالة الحروف مع الحفاظ على باقي النص."""
    out, index = [], 0
    lowered, target = text.lower(), before.lower()
    while True:
        found = lowered.find(target, index)
        if found < 0:
            out.append(text[index:])
            return "".join(out)
        out.append(text[index:found])
        out.append(after)
        index = found + len(target)


def shift_rows(rows, delta):
    """إزاحة كل التوقيتات بمقدار واحد.

    الإزاحة أمر واحد على كل السطور: لو سطر واحد هيبدأ قبل الصفر بنرفض الكل
    وما بنغيّرش حاجة، لأن تطبيقها على الباقي بيكسر التزامن. بيرجّع
    (السطور، عدد السطور اللي اتمنعت، أكبر إزاحة سالبة تنفع بالمللي).
    """
    rows = [list(row) for row in rows]
    delta = float(delta)
    if not rows or not delta:
        return rows, 0, 0
    earliest = min(float(row[0]) for row in rows)
    if earliest + delta < 0:
        blocked = sum(1 for row in rows if float(row[0]) + delta < 0)
        return rows, blocked, int(round(-earliest * 1000))
    for row in rows:
        start = float(row[0]) + delta
        row[0] = round(start, 3)
        row[1] = round(max(start + 0.2, float(row[1]) + delta), 3)
    return rows, 0, int(round(-earliest * 1000))
