# -*- coding: utf-8 -*-
"""Score one run three ways, to separate hearing errors from spelling.

`tools/measure.py` already normalises before it counts: diacritics, tatweel,
bidi marks, Arabic-Indic digits, the alef/yeh/teh-marbuta folds, punctuation,
and case. So its WER is a normalised number, not a raw string comparison. This
script shows what that normalisation is worth on the same run, by scoring the
same srt files three times:

    raw    exact words, punctuation and case kept: what a reader would call
           "the characters differ"
    light  diacritics, tatweel, bidi marks and Arabic-Indic digits removed
    full   tools/measure.py's normalisation, which is the number we report

If raw and full are close, the WER is hearing. If raw is far worse than full,
the difference was orthography.

    python tests/asr-eval/normalization_check.py --set set-v1 \\
        --srt out-egyptian-medium --json norm.json --examples examples.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import measure  # noqa: E402


def raw_tokens(text):
    return measure.SPACES.sub(" ", str(text or "")).strip().split()


def light_text(text):
    value = measure.BIDI_MARKS.sub("", str(text or ""))
    value = value.translate(measure.DIGITS)
    value = measure.DIACRITICS.sub("", value)
    value = value.replace("\u0640", "")
    return measure.SPACES.sub(" ", value).strip()


def light_tokens(text):
    return light_text(text).split()


def full_tokens(text):
    return measure.tokens(text)


def counts(reference, hypothesis):
    ops = measure.align(reference, hypothesis)
    sub = sum(1 for op, _r, _h in ops if op == "S")
    dele = sum(1 for op, _r, _h in ops if op == "D")
    ins = sum(1 for op, _r, _h in ops if op == "I")
    return {"substitutions": sub, "deletions": dele, "insertions": ins,
            "ref_words": len(reference)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Raw vs normalised WER on one run")
    parser.add_argument("--set", required=True)
    parser.add_argument("--srt", required=True)
    parser.add_argument("--slot", default="egyptian")
    parser.add_argument("--json", default="")
    parser.add_argument("--examples", default="")
    parser.add_argument("--example-count", type=int, default=5)
    args = parser.parse_args(argv)

    with open(os.path.join(args.set, "manifest.json"), encoding="utf-8") as handle:
        clips = [clip for clip in json.load(handle)["clips"]
                 if clip.get("group") == args.slot]
    clips.sort(key=lambda clip: clip["id"])

    totals = {name: {"substitutions": 0, "deletions": 0, "insertions": 0, "ref_words": 0}
              for name in ("raw", "light", "full")}
    per_clip = []
    for clip in clips:
        path, _found = measure.find_srt(args.srt, clip["id"])
        if not path:
            continue
        reference = measure.read_reference(os.path.join(args.set, clip["ref"]))
        hypothesis = measure.parse_srt(measure.read_text(path))
        ref_text = " ".join(text for _s, _e, text in reference)
        hyp_text = " ".join(text for _s, _e, text in hypothesis)
        row = {"id": clip["id"]}
        for name, splitter in (("raw", raw_tokens), ("light", light_tokens),
                               ("full", full_tokens)):
            found = counts(splitter(ref_text), splitter(hyp_text))
            row[name] = found
            for key in totals[name]:
                totals[name][key] += found[key]
        per_clip.append(row)

    summary = {}
    for name, total in totals.items():
        errors = total["substitutions"] + total["deletions"] + total["insertions"]
        summary[name] = dict(total)
        summary[name]["wer"] = (errors / float(total["ref_words"])) if total["ref_words"] else None

    print("clips: %d of %d" % (len(per_clip), len(clips)))
    for name in ("raw", "light", "full"):
        value = summary[name]
        print("%-6s WER %5.1f%%  (sub %d, del %d, ins %d, ref words %d)"
              % (name, (value["wer"] or 0) * 100, value["substitutions"],
                 value["deletions"], value["insertions"], value["ref_words"]))

    # Examples: clips at the best, worst and middle of the spread, so a reader
    # sees both ends instead of a curated middle.
    for row in per_clip:
        found = row["full"]
        errors = found["substitutions"] + found["deletions"] + found["insertions"]
        row["wer_full"] = errors / float(max(1, found["ref_words"]))
    order = sorted(per_clip, key=lambda row: row["wer_full"])
    picked, seen = [], set()
    if order:
        for index in (0, len(order) // 4, len(order) // 2,
                      (3 * len(order)) // 4, len(order) - 1):
            row = order[index]
            if row["id"] not in seen:
                seen.add(row["id"])
                picked.append(row)
        picked = picked[:args.example_count]

    examples = []
    for row in picked:
        clip = [item for item in clips if item["id"] == row["id"]][0]
        reference = measure.read_reference(os.path.join(args.set, clip["ref"]))
        path, _found = measure.find_srt(args.srt, row["id"])
        hypothesis = measure.parse_srt(measure.read_text(path))
        examples.append({
            "id": row["id"],
            "wer_full": round(row["wer_full"], 4),
            "reference": " ".join(text for _s, _e, text in reference)[:400],
            "hypothesis": " ".join(text for _s, _e, text in hypothesis)[:400],
        })

    payload = {"slot": args.slot, "summary": summary, "clips": per_clip}
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
    if args.examples:
        with open(args.examples, "w", encoding="utf-8") as handle:
            json.dump(examples, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
