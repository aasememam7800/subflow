# -*- coding: utf-8 -*-
"""Measure set v1: three numbers per run, and the lock that keeps the set still.

One command produces the numbers a change has to report:

    py -3.11 tools/measure.py --set "%SUBFLOW_ASR_EVAL%\\set-v1" --srt OUT \\
        --lock "%SUBFLOW_ASR_EVAL%\\set-v1\\set-v1.lock.json" --json results.json

The three headline numbers are word error rate, start-timing error and speech
coverage. Coverage is the one that catches a pipeline quietly dropping audio:
it is the share of the reference speech, in seconds, that produced at least one
cue word. A run that loses the second half of a long file still looks fine on
WER alone if the words it did produce were right; coverage does not.

Everything else the script prints is a breakdown of those three. Nothing here
changes the app: it only reads the srt files the app wrote.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata

# ---------- Arabic text normalisation ----------
# Same rules as tm.normalize in the repository, plus diacritics, tatweel,
# Arabic-Indic digits and bidi marks. One rule for both sides, otherwise
# spelling differences (أ/ا, ى/ي, ة/ه, ٢/2) are counted as hearing errors.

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
    """Normalise for comparison: diacritics, tatweel, hamza, punctuation, digits."""
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = BIDI_MARKS.sub("", value)
    value = value.translate(DIGITS)
    value = DIACRITICS.sub("", value)
    value = value.replace("\u0640", "")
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


# ---------- alignment ----------

def align(ref, hyp):
    """Levenshtein alignment as (operation, reference index, hypothesis index) tuples."""
    rows, cols = len(ref), len(hyp)
    cost = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        cost[i][0] = i
    for j in range(1, cols + 1):
        cost[0][j] = j
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            same = ref[i - 1] == hyp[j - 1]
            cost[i][j] = min(cost[i - 1][j] + 1, cost[i][j - 1] + 1,
                             cost[i - 1][j - 1] + (0 if same else 1))
    ops = []
    i, j = rows, cols
    while i > 0 or j > 0:
        if i > 0 and j > 0 and cost[i][j] == cost[i - 1][j - 1] + (
                0 if ref[i - 1] == hyp[j - 1] else 1):
            ops.append(("=" if ref[i - 1] == hyp[j - 1] else "S", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and cost[i][j] == cost[i - 1][j] + 1:
            ops.append(("D", i - 1, None))
            i -= 1
        else:
            ops.append(("I", None, j - 1))
            j -= 1
    ops.reverse()
    return ops


def char_distance(ref, hyp):
    """Levenshtein distance over two strings (for CER)."""
    if not ref:
        return len(hyp)
    previous = list(range(len(hyp) + 1))
    for i, ref_char in enumerate(ref, 1):
        current = [i]
        for j, hyp_char in enumerate(hyp, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (0 if ref_char == hyp_char else 1)))
        previous = current
    return previous[-1]


# ---------- reading files ----------

def read_text(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def starts_a_cue_number(lines, index):
    """A bare integer is a cue number only when a timestamp line follows it."""
    for line in lines[index + 1:]:
        if line.strip():
            return "-->" in line
    return False


def parse_srt(text):
    """Parse SRT cues, including consecutive cues without blank separators."""
    rows = []
    cue = None
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    for index, line in enumerate(lines):
        if "-->" in line:
            if cue is not None:
                rows.append((cue[0], cue[1], " ".join(cue[2])))
            times = line.split("-->")
            if len(times) != 2:
                cue = None
                continue
            cue = [srt_seconds(times[0]), srt_seconds(times[1]), []]
        elif cue is not None and line.strip():
            if line.strip().isdigit() and starts_a_cue_number(lines, index):
                rows.append((cue[0], cue[1], " ".join(cue[2])))
                cue = None
                continue
            cue[2].append(line)
    if cue is not None:
        rows.append((cue[0], cue[1], " ".join(cue[2])))
    return rows


def srt_seconds(value):
    match = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)", value)
    if not match:
        return 0.0
    hours, minutes, seconds, millis = match.groups()
    return (int(hours) * 3600 + int(minutes) * 60 + int(seconds)
            + int(millis.ljust(3, "0")[:3]) / 1000.0)


def read_reference(path):
    """Reference file: one start_ms<TAB>end_ms<TAB>text line per segment."""
    rows = []
    for number, line in enumerate(read_text(path).split("\n"), 1):
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            raise RuntimeError("%s line %d: expected start_ms<TAB>end_ms<TAB>text"
                               % (os.path.basename(path), number))
        rows.append((int(parts[0]) / 1000.0, int(parts[1]) / 1000.0, parts[2]))
    return rows


# ---------- measuring ----------

def measure_clip(reference, hypothesis):
    """Measure one clip. Both sides are lists of (start, end, text)."""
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

    ops = align(ref_words, hyp_words)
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
    speech_seconds = 0.0
    covered_seconds = 0.0
    for index, (start, end, _text) in enumerate(reference):
        cues = seg_cues.get(index, [])
        span = max(0.0, end - start)
        speech_seconds += span
        if cues:
            # A segment that produced at least one aligned word was transcribed.
            # A segment with none was not, whatever the words around it looked like.
            covered_seconds += span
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
            continue          # a cue shared by two segments has no timing of its own
        start_errors.append(hypothesis[primary][0] - start)
        end_errors.append(hypothesis[primary][1] - end)

    ref_chars = len("".join(ref_words))
    hyp_chars = len("".join(hyp_words))
    edits = char_distance("".join(ref_words), "".join(hyp_words))

    return {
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
        "speech_seconds": speech_seconds,
        "covered_seconds": covered_seconds,
        "coverage": (covered_seconds / speech_seconds) if speech_seconds else None,
    }


def mean(values):
    return (sum(values) / float(len(values))) if values else None


def pool(results):
    """Pool clips into one number: errors are added, not averaged over clips."""
    words = sum(item["ref_words"] for item in results)
    chars = sum(item["ref_chars"] for item in results)
    errors = sum(item["substitutions"] + item["deletions"] + item["insertions"]
                 for item in results)
    speech = sum(item["speech_seconds"] for item in results)
    covered = sum(item["covered_seconds"] for item in results)
    return {
        "clips": len(results),
        "ref_words": words,
        "ref_chars": chars,
        "substitutions": sum(item["substitutions"] for item in results),
        "deletions": sum(item["deletions"] for item in results),
        "insertions": sum(item["insertions"] for item in results),
        "wer": (errors / float(words)) if words else None,
        "cer": (sum(item["cer"] * item["ref_chars"] for item in results
                    if item["cer"] is not None) / float(chars)) if chars else None,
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
        "speech_seconds": speech,
        "covered_seconds": covered,
        "coverage": (covered / speech) if speech else None,
    }


def weighted(results, field, weight_field):
    pairs = [(item[field], item[weight_field]) for item in results
             if item[field] is not None and item[weight_field]]
    if not pairs:
        return None
    total = float(sum(weight for _value, weight in pairs))
    return sum(value * weight for value, weight in pairs) / total


# ---------- the lock: the set must not move ----------

def verify_lock(lock_path, refs_dir, manifest_path=""):
    """Check the reference files against the lock. Returns a list of problems."""
    with open(lock_path, encoding="utf-8") as handle:
        lock = json.load(handle)
    problems = []
    expected = lock.get("files") or {}
    for relative, entry in sorted(expected.items()):
        if not relative.startswith("refs/"):
            continue
        path = os.path.join(os.path.dirname(os.path.abspath(lock_path)),
                            os.path.basename(refs_dir), os.path.basename(relative))
        if not os.path.exists(path):
            problems.append("missing " + os.path.basename(relative))
            continue
        with open(path, "rb") as handle:
            actual = hashlib.sha256(handle.read()).hexdigest()
        if actual != entry["sha256"]:
            problems.append("changed " + os.path.basename(relative))
    if manifest_path and os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8") as handle:
            clips = json.load(handle).get("clips", [])
        names = sorted(clip["id"] for clip in clips)
        have = sorted(os.path.splitext(name)[0] for name in os.listdir(refs_dir)
                      if name.endswith(".txt"))
        for name in names:
            if name not in have:
                problems.append("no reference for " + name)
        for name in have:
            if name not in names:
                problems.append("reference not in the set: " + name)
    return problems, lock


# ---------- printing ----------

def percent(value):
    return "  n/a " if value is None else "%5.1f%%" % (value * 100.0)


def ms(value):
    return "  n/a " if value is None else "%+6.0f" % (value * 1000.0)


def mabs(value):
    return "  n/a " if value is None else "%5.0f" % (value * 1000.0)


def print_table(results):
    head = ("%-16s %4s %4s %7s %7s %4s %4s %4s %8s %6s %6s %4s %4s %4s %7s"
            % ("clip", "segs", "cues", "WER", "CER", "sub", "del", "ins",
               "start", "s|MAE", "e|MAE", "mrg", "drop", "splt", "cov"))
    print(head)
    print("-" * len(head))
    for item in results:
        print("%-16s %4d %4d %7s %7s %4d %4d %4d %8s %6s %6s %4d %4d %4d %7s" % (
            item["id"], item["ref_segments"], item["cues"], percent(item["wer"]),
            percent(item["cer"]), item["substitutions"], item["deletions"],
            item["insertions"], ms(item["start_bias"]), mabs(item["start_mae"]),
            mabs(item["end_mae"]), item["merged_cues"], item["dropped_segments"],
            item["split_segments"], percent(item["coverage"])))


def summary_line(label, pooled):
    print("%s: %d clips, %d cues, %d reference words"
          % (label, pooled["clips"], pooled["cues"], pooled["ref_words"]))
    print("  WER %s   CER %s   (substitutions %d, deletions %d, insertions %d)"
          % (percent(pooled["wer"]).strip(), percent(pooled["cer"]).strip(),
             pooled["substitutions"], pooled["deletions"], pooled["insertions"]))
    print("  cue start: bias %s ms, MAE %s ms     cue end: bias %s ms, MAE %s ms"
          % (ms(pooled["start_bias"]).strip(), mabs(pooled["start_mae"]).strip(),
             ms(pooled["end_bias"]).strip(), mabs(pooled["end_mae"]).strip()))
    print("  speech coverage %s (%d of %d s of speech produced a cue)"
          % (percent(pooled["coverage"]).strip(), round(pooled["covered_seconds"]),
             round(pooled["speech_seconds"])))
    print("  merged cues %d of %d, dropped segments %d, split segments %d"
          % (pooled["merged_cues"], pooled["cues"], pooled["dropped_segments"],
             pooled["split_segments"]))


def headline(label, pooled):
    """The three numbers a change has to report, and nothing else."""
    print("")
    print("%s - three numbers" % label)
    print("  word error rate   %s" % percent(pooled["wer"]).strip())
    print("  start timing      bias %s ms, MAE %s ms"
          % (ms(pooled["start_bias"]).strip(), mabs(pooled["start_mae"]).strip()))
    print("  speech coverage   %s" % percent(pooled["coverage"]).strip())


# ---------- running ----------

def find_srt(folder, clip_id):
    """Newest file for the clip: <id>.srt or <id>_2.srt when it ran twice."""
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


def run(args):
    refs_dir = args.refs
    if not os.path.isdir(refs_dir):
        print("No such folder: " + refs_dir)
        return 2

    if args.lock:
        problems, lock = verify_lock(args.lock, refs_dir, args.manifest)
        if problems:
            print("The set does not match its lock (%d problem(s)):" % len(problems))
            for problem in problems[:20]:
                print("  " + problem)
            print("Numbers from a moved set are not comparable with earlier runs. "
                  "Restore it, or build a new version and re-measure.")
            if not args.allow_moved:
                return 3
        else:
            print("Set lock verified: %s (%s)"
                  % (os.path.basename(args.lock), lock.get("set", "")))

    groups = {}
    if args.manifest:
        try:
            manifest = json.loads(read_text(args.manifest))
            for clip in manifest.get("clips", []):
                groups[clip["id"]] = clip.get("group", "")
        except Exception as error:
            print("Could not read the manifest: %s" % error)
            return 2

    clip_ids = sorted(os.path.splitext(name)[0] for name in os.listdir(refs_dir)
                      if name.lower().endswith(".txt"))
    if args.group:
        if not groups:
            print("Cannot select a group without a readable manifest")
            return 2
        clip_ids = [clip_id for clip_id in clip_ids if groups.get(clip_id) == args.group]
        if not clip_ids:
            print("No reference clips in group " + args.group)
            return 2
    if not clip_ids:
        print("No reference .txt files in " + refs_dir)
        return 2

    if args.require_complete:
        missing_before_score = [clip_id for clip_id in clip_ids
                                if not find_srt(args.srt, clip_id)[0]]
        if missing_before_score:
            print("No result: incomplete slot, missing SRT for %d of %d clips: %s" %
                  (len(missing_before_score), len(clip_ids),
                   ", ".join(missing_before_score)))
            return 4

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
            print("  ok  %-16s %2d segments, %3d words, %.1f s" %
                  (clip_id, len(segments),
                   sum(len(tokens(text)) for _s, _e, text in segments),
                   segments[-1][1]))
        print("%d reference files, %d problems" % (len(clip_ids), problems))
        return 0 if not problems else 1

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
    headline("ALL CLIPS", pool(results))
    if groups:
        for name in sorted({item.get("group", "") for item in results}):
            subset = [item for item in results if item.get("group", "") == name]
            if subset:
                print("")
                summary_line("  " + (name or "unlabelled"), pool(subset))
                headline("  " + (name or "unlabelled"), pool(subset))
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
        payload = {"clips": results, "summary": pool(results), "missing": missing}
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
        description="WER, start-timing error and speech coverage against set v1")
    parser.add_argument("--refs", default="", help="folder of reference files")
    parser.add_argument("--set", default="",
                        help="set folder: uses its refs/, manifest.json and set-v1.lock.json")
    parser.add_argument("--srt", default="", help="folder holding the app's <clip>.srt files")
    parser.add_argument("--group", default="",
                        help="score only this manifest group, such as msa, egyptian or long")
    parser.add_argument("--require-complete", action="store_true",
                        help="refuse to print or write a score if any selected clip has no SRT")
    parser.add_argument("--manifest", default="", help="manifest.json, to break numbers down by group")
    parser.add_argument("--lock", default="", help="set-v1.lock.json to verify before scoring")
    parser.add_argument("--allow-moved", action="store_true",
                        help="score even when the set does not match its lock")
    parser.add_argument("--json", default="", help="write the numbers to this json file")
    parser.add_argument("--check", action="store_true",
                        help="only validate the reference files, no srt needed")
    args = parser.parse_args(argv)

    if args.set:
        args.refs = args.refs or os.path.join(args.set, "refs")
        args.manifest = args.manifest or os.path.join(args.set, "manifest.json")
        args.lock = args.lock or os.path.join(args.set, "set-v1.lock.json")
        if not os.path.exists(args.lock):
            args.lock = ""
    if not args.refs:
        parser.error("--refs or --set is required")
    if not args.check and not args.srt:
        parser.error("--srt is required unless you use --check")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
