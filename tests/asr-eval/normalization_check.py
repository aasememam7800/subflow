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

    python tests/asr-eval/normalization_check.py --set set-v1 --slots egyptian,msa \\
        --srt out-medium --json norm.json --examples examples.json

The example pairs are printed for a human to read. Both corpora behind the set
are public research corpora (ArzEn, CC BY-SA 4.0; Common Voice 18, CC0), so a
handful of reference/hypothesis pairs are as public as the audio itself. The
repo's metrics-only rule is there to keep a user's private audio out of CI, not
to stop anyone reading a public corpus sample.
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
    parser.add_argument("--slots", default="",
                        help="comma-separated manifest groups, overrides --slot")
    parser.add_argument("--json", default="")
    parser.add_argument("--examples", default="")
    parser.add_argument("--example-count", type=int, default=5)
    args = parser.parse_args(argv)

    slots = [name.strip() for name in (args.slots or args.slot).split(",") if name.strip()]
    with open(os.path.join(args.set, "manifest.json"), encoding="utf-8") as handle:
        all_clips = json.load(handle)["clips"]

    summaries, per_slot = {}, {}
    for slot in slots:
        clips = sorted([clip for clip in all_clips if clip.get("group") == slot],
                       key=lambda clip: clip["id"])
        totals = {name: {"substitutions": 0, "deletions": 0, "insertions": 0,
                         "ref_words": 0} for name in ("raw", "light", "full")}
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
            summary[name]["wer"] = (errors / float(total["ref_words"])
                                    if total["ref_words"] else None)
        print("%s: clips %d of %d" % (slot, len(per_clip), len(clips)))
        for name in ("raw", "light", "full"):
            value = summary[name]
            print("  %-6s WER %5.1f%%  (sub %d, del %d, ins %d, ref words %d)"
                  % (name, (value["wer"] or 0) * 100, value["substitutions"],
                     value["deletions"], value["insertions"], value["ref_words"]))
        for row in per_clip:
            found = row["full"]
            errors = found["substitutions"] + found["deletions"] + found["insertions"]
            row["wer_full"] = errors / float(max(1, found["ref_words"]))
        summaries[slot] = summary
        per_slot[slot] = per_clip

    examples = []

    def clip_pair(slot, clip_id):
        clip = [item for item in all_clips if item["id"] == clip_id][0]
        reference = measure.read_reference(os.path.join(args.set, clip["ref"]))
        path, _found = measure.find_srt(args.srt, clip_id)
        hypothesis = measure.parse_srt(measure.read_text(path))
        return (" ".join(text for _s, _e, text in reference),
                " ".join(text for _s, _e, text in hypothesis))

    def garbled(hypothesis):
        words = hypothesis.split()
        run, previous = 1, None
        for word in words:
            run = run + 1 if word == previous else 1
            previous = word
            if run >= 3:
                return True
        return len(words) < 3

    for slot in slots:
        order = sorted(per_slot.get(slot, []), key=lambda row: row["wer_full"])
        picked, seen = [], set()
        if order:
            for index in (0, len(order) // 4, len(order) // 2,
                          (3 * len(order)) // 4, len(order) - 1):
                row = order[index]
                if row["id"] not in seen:
                    seen.add(row["id"])
                    picked.append(row)
            picked = picked[:args.example_count]
        for row in picked:
            reference, hypothesis = clip_pair(slot, row["id"])
            examples.append({
                "slot": slot, "kind": "spread", "id": row["id"],
                "wer_full": round(row["wer_full"], 4),
                "reference": reference[:400], "hypothesis": hypothesis[:400],
            })

        # One line where the output reads like language but says the wrong thing:
        # high word error, a hypothesis about as long as the reference, and no
        # stutter. A fluent wrong line and a garbled line are different defects.
        fluent = [row for row in order
                  if row["wer_full"] >= 0.4
                  and not garbled(clip_pair(slot, row["id"])[1])
                  and 0.8 <= (len(clip_pair(slot, row["id"])[1].split()) /
                              float(max(1, len(clip_pair(slot, row["id"])[0].split())))) <= 1.3]
        if fluent:
            row = fluent[0]
            reference, hypothesis = clip_pair(slot, row["id"])
            examples.append({
                "slot": slot, "kind": "fluent-but-wrong", "id": row["id"],
                "wer_full": round(row["wer_full"], 4),
                "reference": reference[:400], "hypothesis": hypothesis[:400],
            })

    payload = {"slots": slots, "summary": summaries, "clips": per_slot}
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
    if args.examples:
        with open(args.examples, "w", encoding="utf-8") as handle:
            json.dump(examples, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
