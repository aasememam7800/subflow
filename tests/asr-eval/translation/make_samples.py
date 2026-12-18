# -*- coding: utf-8 -*-
"""Pick the translation samples that a human has to read, from set v1.

The samples are the lines where a machine can be plausible and wrong in a way
only a reader catches: a number that changed, a name that turned into something
else, a term that quietly became a different term. So the selection rule is
mechanical - a segment that contains a number or a Latin word - and the rest of
the work is reading.

    py -3.11 tests/asr-eval/translation/make_samples.py --set DIR --out samples.json

Writes one JSON file. `machine` is left empty: fill it by running the app on the
clip, or with translate_samples.py. The source text is the set's reference line,
so the sample is exactly what was said, not a transcription of it.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
for path in (ROOT, os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import measure  # noqa: E402

TARGET = "en"
MAX_SAMPLES = 12
ARABIC_DIGITS = {0x0660 + index: str(index) for index in range(10)}
ARABIC_DIGITS.update({0x06f0 + index: str(index) for index in range(10)})


def numbers(text):
    folded = str(text or "").translate(ARABIC_DIGITS)
    return re.findall(r"\d+(?:[.,]\d+)*", folded)


def latin_tokens(text):
    return [token for token in str(text or "").split()
            if re.search(r"[A-Za-z]", token) and len(token.strip(".,!?")) > 1]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the translation review samples")
    parser.add_argument("--set", required=True, help="set folder with manifest.json")
    parser.add_argument("--out", required=True, help="samples.json to write")
    parser.add_argument("--limit", type=int, default=MAX_SAMPLES)
    args = parser.parse_args(argv)

    with open(os.path.join(args.set, "manifest.json"), encoding="utf-8") as handle:
        clips = json.load(handle)["clips"]

    candidates = []
    for clip in clips:
        if clip["group"] not in ("egyptian", "msa"):
            continue
        path = os.path.join(args.set, clip["ref"])
        for index, (start, end, text) in enumerate(measure.read_reference(path)):
            wanted = numbers(text) + latin_tokens(text)
            if not wanted:
                continue
            candidates.append({
                "clip": clip["id"], "segment": index, "start": start, "end": end,
                "source": text, "protected": wanted, "group": clip["group"],
            })

    # spread across clips: at most one sample per clip, longest lines first, so
    # the reviewer sees a number, a name and a term rather than ten numbers
    seen, chosen = set(), []
    for item in sorted(candidates, key=lambda row: (-len(measure.tokens(row["source"])), row["clip"])):
        if item["clip"] in seen:
            continue
        seen.add(item["clip"])
        chosen.append(item)
        if len(chosen) >= args.limit:
            break
    chosen.sort(key=lambda row: (row["group"], row["clip"]))

    samples = []
    for number, item in enumerate(chosen, 1):
        samples.append({
            "id": "tr-%02d" % number,
            "origin": "%s  %.2f-%.2f s" % (item["clip"], item["start"], item["end"]),
            "clip": item["clip"],
            "group": item["group"],
            "source_lang": "ar",
            "target_lang": TARGET,
            "source": item["source"],
            "machine": "",
            "reference": "",
            "protected": item["protected"],
            "review": {"verdict": "", "numbers_ok": None, "names_ok": None,
                       "meaning_ok": None, "note": "", "reviewer": ""},
        })
    payload = {
        "version": 1,
        "set": "v1",
        "note": "machine and reference are filled in by the app run and by the "
                "reviewer; the source line is the set's reference text",
        "samples": samples,
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
    print("wrote %s: %d samples from %d clips" % (args.out, len(samples), len(seen)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
