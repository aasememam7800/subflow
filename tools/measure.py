# -*- coding: utf-8 -*-
"""قياس دقة التفريغ العربي: نصوص مرجعية مقابل ملفات srt اللي التطبيق طلعها.

النصوص المرجعية والمانيفست مش في الريبو، بيتمسكوا في نسخة خاصة محليًا،
والأمثلة دي بتستخدم %SUBFLOW_ASR_EVAL% للفولدر الخاص ده.

    py -3.11 tools\\measure.py --refs "%SUBFLOW_ASR_EVAL%\\refs" --srt "%LOCALAPPDATA%\\SubFlow\\output"
    py -3.11 tools\\measure.py --refs "%SUBFLOW_ASR_EVAL%\\refs" --srt OUT --manifest "%SUBFLOW_ASR_EVAL%\\manifest.json" --json results.json
    py -3.11 tools\\measure.py --check --refs "%SUBFLOW_ASR_EVAL%\\refs"

بيطبع لكل مقطع: WER و CER وعدد الاستبدال/الحذف/الإضافة، وتحيز بداية الكارت
(متوسط الخطأ بالإشارة: موجب = الكارت متأخر)، ومتوسط الخطأ المطلق لنهاية
الكارت، وعدد الكروت اللي دمجت أكتر من مقطع، والمقاطع اللي ضاعت.

الطريقة بالكامل في tests/asr-eval/README.md. مكتبات بايثون القياسية بس.
"""

import argparse
import json
import os
import re
import sys
import unicodedata

# ---------- تطبيع النص العربي ----------
# نفس قواعد tm.normalize في المستودع، وزيادة عليها: التشكيل والتطويل والأرقام
# الهندية وعلامات الاتجاه. القاعدة اللي بنقيس بيها لازم تكون واحدة للطرفين،
# وإلا فروق الكتابة (أ/إ، ى/ي، ة/ه، ٢/2) تتحسب أخطاء تفريغ وهي مش أخطاء.

DIACRITICS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
BIDI_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
SPACES = re.compile(r"\s+")

LETTER_FOLD = {
    "\u0623": "\u0627",   # أ
    "\u0625": "\u0627",   # إ
    "\u0622": "\u0627",   # آ
    "\u0671": "\u0627",   # ٱ
    "\u0649": "\u064a",   # ى
    "\u0626": "\u064a",   # ئ
    "\u0629": "\u0647",   # ة
    "\u0624": "\u0648",   # ؤ
    "\u0621": "",         # ء
}

DIGITS = {}
for _index in range(10):
    DIGITS[0x0660 + _index] = str(_index)   # ٠-٩
    DIGITS[0x06f0 + _index] = str(_index)   # ۰-۹


def normalize(text):
    """تطبيع للمقارنة: تشكيل، تطويل، همزات، ترقيم، أرقام هندية، مسافات."""
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = BIDI_MARKS.sub("", value)
    value = value.translate(DIGITS)
    value = DIACRITICS.sub("", value)
    value = value.replace("\u0640", "")      # ـ التطويل
    value = "".join(LETTER_FOLD.get(char, char) for char in value)
    kept = []
    for char in value:
        category = unicodedata.category(char)
        if category[0] in ("P", "S", "C", "Z") or char.isspace():
            kept.append(" ")
        else:
            kept.append(char)
    return SPACES.sub(" ", "".join(kept)).strip().casefold()


def tokens(text):
    return normalize(text).split()


# ---------- محاذاة ----------

def align(ref, hyp):
    """محاذاة ليفنشتاين بين كلمتين. بترجع (ops, mapping).

    ops سطر لكل كلمة في المرجع أو الفرض: ("=", i, j) / ("S", i, j) /
    ("D", i, None) / ("I", None, j). mapping: فهرس كلمة المرجع -> فهرس كلمة
    الفرض (أو None لو الكلمة اتحذفت).
    """
    rows, cols = len(ref), len(hyp)
    cost = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        cost[i][0] = i
    for j in range(1, cols + 1):
        cost[0][j] = j
    for i in range(1, rows + 1):
        row, prev = cost[i], cost[i - 1]
        for j in range(1, cols + 1):
            sub = prev[j - 1] + (0 if ref[i - 1] == hyp[j - 1] else 1)
            row[j] = min(sub, prev[j] + 1, row[j - 1] + 1)
    ops = []
    mapping = [None] * rows
    i, j = rows, cols
    while i > 0 or j > 0:
        if i > 0 and j > 0 and cost[i][j] == cost[i - 1][j - 1] + (
                0 if ref[i - 1] == hyp[j - 1] else 1):
            same = ref[i - 1] == hyp[j - 1]
            ops.append(("=" if same else "S", i - 1, j - 1))
            mapping[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif i > 0 and cost[i][j] == cost[i - 1][j] + 1:
            ops.append(("D", i - 1, None))
            i -= 1
        else:
            ops.append(("I", None, j - 1))
            j -= 1
    ops.reverse()
    return ops, mapping


def char_distance(left, right):
    """مسافة تعديل على الحروف (لـ CER)."""
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for i, lchar in enumerate(left, 1):
        current = [i]
        for j, rchar in enumerate(right, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (0 if lchar == rchar else 1)))
        previous = current
    return previous[-1]


# ---------- قراءة الملفات ----------

def read_text(path):
    for encoding in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as handle:
                return handle.read()
        except Exception:
            continue
    raise RuntimeError("Could not read: " + str(path))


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
        return (int(hours) * 3600 + int(minutes) * 60 + int(seconds)
                + int((millis + "000")[:3]) / 1000.0)
    except Exception:
        return None


def parse_srt(text):
    """كروت srt: كل سطر فيه --> بيفتح كارت. بيستحمل الملفات اللي من غير سطر فاضي."""
    rows, start, end, buf = [], None, None, []

    def flush():
        if start is None or end is None:
            return
        body = " ".join(line for line in buf if line.strip()).strip()
        if body:
            rows.append((start, end, body))

    for raw in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if "-->" in line:
            left, right = line.split("-->", 1)
            found_start, found_end = parse_time(left), parse_time(right)
            if found_start is not None and found_end is not None:
                while buf and buf[-1].strip().isdigit():
                    buf.pop()
                flush()
                start, end, buf = found_start, found_end, []
                continue
        if start is None:
            continue
        buf.append(line)
    while buf and buf[-1].strip().isdigit():
        buf.pop()
    flush()
    return rows


def read_reference(path):
    """ملف المرجع: سطر لكل مقطع «بداية_ms<TAB>نهاية_ms<TAB>النص»."""
    rows = []
    for number, line in enumerate(read_text(path).split("\n"), 1):
        line = line.strip("\r")
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            raise RuntimeError("%s line %d: expected start_ms<TAB>end_ms<TAB>text"
                               % (os.path.basename(path), number))
        rows.append((int(parts[0]) / 1000.0, int(parts[1]) / 1000.0, parts[2]))
    return rows


# ---------- القياس ----------

def measure_clip(reference, hypothesis):
    """يقيس مقطع واحد. المرجع والفرض قوائم (بداية، نهاية، نص)."""
    ref_words, ref_seg_of = [], []
    for index, (_start, _end, text) in enumerate(reference):
        for word in tokens(text):
            ref_words.append(word)
            ref_seg_of.append(index)
    hyp_words, hyp_cue_of = [], []
    for index, (_start, _end, text) in enumerate(hypothesis):
        for word in tokens(text):
            hyp_words.append(word)
            hyp_cue_of.append(index)

    ops, _mapping = align(ref_words, hyp_words)
    subs = sum(1 for op, _i, _j in ops if op == "S")
    dels = sum(1 for op, _i, _j in ops if op == "D")
    ins = sum(1 for op, _i, _j in ops if op == "I")

    seg_cues = {}
    cue_segs = {}
    for op, i, j in ops:
        if op in ("=", "S") and i is not None and j is not None:
            cue = hyp_cue_of[j]
            seg_cues.setdefault(ref_seg_of[i], []).append(cue)
            cue_segs.setdefault(cue, set()).add(ref_seg_of[i])

    merged = sum(1 for cue, segs in cue_segs.items() if len(segs) > 1)
    dropped = 0
    split = 0
    start_errors, end_errors = [], []
    for index, (start, end, _text) in enumerate(reference):
        cues = seg_cues.get(index, [])
        if not cues:
            dropped += 1
            continue
        counts = {}
        for cue in cues:
            counts[cue] = counts.get(cue, 0) + 1
        primary = max(counts, key=lambda cue: (counts[cue], -cue))
        if len(counts) > 1:
            split += 1
            continue
        if len(cue_segs.get(primary, ())) > 1:
            continue          # كارت مشترك بين مقاطعين: توقيته مش بيقيس حاجة
        start_errors.append(hypothesis[primary][0] - start)
        end_errors.append(hypothesis[primary][1] - end)

    ref_chars = len("".join(ref_words))
    hyp_chars = len("".join(hyp_words))
    edits = char_distance("".join(ref_words), "".join(hyp_words))

    result = {
        "ref_words": len(ref_words),
        "ref_chars": ref_chars,
        "hyp_words": len(hyp_words),
        "hyp_chars": hyp_chars,
        "substitutions": subs,
        "deletions": dels,
        "insertions": ins,
        "wer": (subs + dels + ins) / float(len(ref_words)) if ref_words else None,
        "cer": edits / float(ref_chars) if ref_chars else None,
        "ref_segments": len(reference),
        "cues": len(hypothesis),
        "merged_cues": merged,
        "dropped_segments": dropped,
        "split_segments": split,
        "timed_segments": len(start_errors),
        "start_bias": mean(start_errors),
        "start_mae": mean([abs(value) for value in start_errors]),
        "end_bias": mean(end_errors),
        "end_mae": mean([abs(value) for value in end_errors]),
    }
    return result


def mean(values):
    return (sum(values) / float(len(values))) if values else None


def pool(results):
    """يجمع مقاطع في رقم واحد: الأخطاء بتتجمع، مش متوسط متوسطات."""
    words = sum(item["ref_words"] for item in results)
    chars = sum(item["ref_chars"] for item in results)
    errors = sum(item["substitutions"] + item["deletions"] + item["insertions"]
                 for item in results)
    return {
        "clips": len(results),
        "ref_words": words,
        "ref_chars": chars,
        "substitutions": sum(item["substitutions"] for item in results),
        "deletions": sum(item["deletions"] for item in results),
        "insertions": sum(item["insertions"] for item in results),
        "wer": (errors / float(words)) if words else None,
        "cer": (sum(item["cer"] * item["ref_chars"] for item in results if item["cer"] is not None)
                / float(chars)) if chars else None,
        "ref_segments": sum(item["ref_segments"] for item in results),
        "cues": sum(item["cues"] for item in results),
        "merged_cues": sum(item["merged_cues"] for item in results),
        "dropped_segments": sum(item["dropped_segments"] for item in results),
        "split_segments": sum(item["split_segments"] for item in results),
        "timed_segments": sum(item["timed_segments"] for item in results),
        "start_bias": weighted(results, "start_bias", "timed_segments"),
        "start_mae": weighted(results, "start_mae", "timed_segments"),
        "end_bias": weighted(results, "end_bias", "timed_segments"),
        "end_mae": weighted(results, "end_mae", "timed_segments"),
    }


def weighted(results, field, weight_field):
    pairs = [(item[field], item[weight_field]) for item in results
             if item[field] is not None and item[weight_field]]
    if not pairs:
        return None
    total = float(sum(weight for _value, weight in pairs))
    return sum(value * weight for value, weight in pairs) / total


# ---------- تشغيل ----------

def find_srt(folder, clip_id):
    """أحدث ملف للكليب في الفولدر: <id>.srt أو <id>_2.srt لو التشغيل اتكرر."""
    if not os.path.isdir(folder):
        return None, []
    found = []
    for name in os.listdir(folder):
        stem, extension = os.path.splitext(name)
        if extension.lower() != ".srt":
            continue
        if stem == clip_id or stem.startswith(clip_id + "_"):
            found.append(os.path.join(folder, name))
    if not found:
        return None, []
    found.sort(key=lambda path: os.path.getmtime(path))
    return found[-1], found


def percent(value):
    return "  n/a " if value is None else "%5.1f%%" % (value * 100.0)


def ms(value):
    """ثواني -> نص بالميلي ثانية بالإشارة."""
    return "  n/a " if value is None else "%+6.0f" % (value * 1000.0)


def mabs(value):
    return "  n/a " if value is None else "%5.0f" % (value * 1000.0)


def print_table(results):
    head = ("%-14s %4s %4s %7s %7s %4s %4s %4s %8s %6s %6s %4s %4s %4s"
            % ("clip", "segs", "cues", "WER", "CER", "sub", "del", "ins",
               "start", "s|MAE", "e|MAE", "mrg", "drop", "splt"))
    print(head)
    print("-" * len(head))
    for item in results:
        print("%-14s %4d %4d %7s %7s %4d %4d %4d %8s %6s %6s %4d %4d %4d" % (
            item["id"], item["ref_segments"], item["cues"], percent(item["wer"]),
            percent(item["cer"]), item["substitutions"], item["deletions"],
            item["insertions"], ms(item["start_bias"]), mabs(item["start_mae"]),
            mabs(item["end_mae"]), item["merged_cues"], item["dropped_segments"],
            item["split_segments"]))


def summary_line(label, pooled):
    """الأرقام المجمعة، سطر لكل حاجة عشان تتقرا من غير شرح."""
    print("%s: %d clips, %d cues, %d reference words"
          % (label, pooled["clips"], pooled["cues"], pooled["ref_words"]))
    print("  WER %s   CER %s   (substitutions %d, deletions %d, insertions %d)"
          % (percent(pooled["wer"]).strip(), percent(pooled["cer"]).strip(),
             pooled["substitutions"], pooled["deletions"], pooled["insertions"]))
    print("  cue start: bias %s ms, MAE %s ms     cue end: bias %s ms, MAE %s ms"
          % (ms(pooled["start_bias"]).strip(), mabs(pooled["start_mae"]).strip(),
             ms(pooled["end_bias"]).strip(), mabs(pooled["end_mae"]).strip()))
    print("  merged cues %d of %d, dropped segments %d, split segments %d"
          % (pooled["merged_cues"], pooled["cues"], pooled["dropped_segments"],
             pooled["split_segments"]))


def run(args):
    refs_dir = args.refs
    if not os.path.isdir(refs_dir):
        print("No such folder: " + refs_dir)
        return 2
    clip_ids = sorted(os.path.splitext(name)[0] for name in os.listdir(refs_dir)
                      if name.lower().endswith(".txt"))
    if not clip_ids:
        print("No reference .txt files in " + refs_dir)
        return 2

    if args.check:
        problems = 0
        for clip_id in clip_ids:
            segments = read_reference(os.path.join(refs_dir, clip_id + ".txt"))
            if not segments:
                print("  EMPTY  " + clip_id)
                problems += 1
                continue
            for start, end, _text in segments:
                if end <= start:
                    print("  BAD TIME  %s  %.2f -> %.2f" % (clip_id, start, end))
                    problems += 1
            print("  ok  %-14s %2d segments, %3d words, %.1f s"
                  % (clip_id, len(segments),
                     sum(len(tokens(text)) for _s, _e, text in segments),
                     segments[-1][1]))
        print("%d reference files, %d problems" % (len(clip_ids), problems))
        return 0 if not problems else 1

    groups = {}
    if args.manifest:
        try:
            manifest = json.loads(read_text(args.manifest))
            for clip in manifest.get("clips", []):
                groups[clip["id"]] = clip.get("group", "")
        except Exception as error:
            print("Could not read the manifest: %s" % error)
            return 2

    results, missing, duplicates = [], [], []
    for clip_id in clip_ids:
        path, found = find_srt(args.srt, clip_id)
        if not path:
            missing.append(clip_id)
            continue
        if len(found) > 1:
            duplicates.append((clip_id, len(found)))
        reference = read_reference(os.path.join(refs_dir, clip_id + ".txt"))
        hypothesis = parse_srt(read_text(path))
        result = measure_clip(reference, hypothesis)
        result["id"] = clip_id
        result["srt"] = os.path.basename(path)
        if groups:
            result["group"] = groups.get(clip_id, "")
        results.append(result)

    if not results:
        print("No matching .srt files in " + str(args.srt))
        print("Expected names like: " + clip_ids[0] + ".srt")
        return 2

    print_table(results)
    print("")
    summary_line("ALL CLIPS", pool(results))
    if groups:
        for name in sorted({item.get("group", "") for item in results}):
            subset = [item for item in results if item.get("group", "") == name]
            if subset:
                summary_line("  " + (name or "unlabelled"), pool(subset))
    if duplicates:
        print("")
        print("Used the newest srt for: " + ", ".join(
            "%s (%d files)" % item for item in duplicates))
    if missing:
        print("")
        print("No srt found for %d of %d clips: %s" % (len(missing), len(clip_ids),
                                                       ", ".join(missing)))
        print("Those clips are not in the numbers above.")

    if args.json:
        payload = {
            "clips": results,
            "summary": pool(results),
            "missing": missing,
        }
        if groups:
            payload["groups"] = {name or "unlabelled": pool(
                [item for item in results if item.get("group", "") == name])
                for name in sorted({item.get("group", "") for item in results})}
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
        print("Wrote " + args.json)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="WER/CER and cue timing for Arabic transcripts against the app's srt")
    parser.add_argument("--refs", required=True,
                        help="folder of reference files, one <clip>.txt per clip")
    parser.add_argument("--srt", default="",
                        help="folder holding the app's <clip>.srt files")
    parser.add_argument("--manifest", default="",
                        help="optional manifest.json, to break numbers down by group")
    parser.add_argument("--json", default="", help="write the numbers to this json file")
    parser.add_argument("--check", action="store_true",
                        help="only validate the reference files, no srt needed")
    args = parser.parse_args(argv)
    if not args.check and not args.srt:
        parser.error("--srt is required unless you use --check")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
