# -*- coding: utf-8 -*-
"""Speed on this machine, in the units a user feels: seconds per cue, and how
long a 25-minute video takes.

    python speed.py --models DIR --data DIR --engine argos --pair ar-en \
        --lines 120 --out results/speed.json

Two timing sets, both derived from the same FLORES-200 devtest text:
  sentences  - the devtest sentences as they are (median ~20 words)
  cues       - the same text cut at word boundaries to 42 characters, which is
               the line limit the app itself uses (subtitles.LIMITS)

A 25-minute video is taken as 625 cues: 25,000 characters of dialogue at the
~40 characters per cue this benchmark measures, which is the same figure the
product brief uses (20,000-30,000 characters for a 25-minute video).

Reported per run: seconds per cue, cues per second, minutes for the 25-minute
video, and peak RSS of the process. Run it on an otherwise idle machine - every
number here is wall clock, and a second process on the same core halves it.
"""
import argparse
import json
import os
import resource
import time

import engines

LANG_FILE = {"ar": "arb_Arab", "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang"}
CUES_PER_25_MIN = 625
MAX_CUE_CHARS = 42


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle]


def to_cues(texts):
    """Cut sentences into subtitle-length lines at word boundaries."""
    cues = []
    for text in texts:
        current = ""
        for word in text.split():
            candidate = (current + " " + word).strip()
            if len(candidate) <= MAX_CUE_CHARS:
                current = candidate
            else:
                if current:
                    cues.append(current)
                current = word
        if current:
            cues.append(current)
    return cues


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--pair", required=True)
    parser.add_argument("--lines", type=int, default=120)
    parser.add_argument("--beam", type=int, default=4)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--threads", type=int, default=0)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    src, dst = args.pair.split("-")
    sentences = read_lines(os.path.join(args.data, LANG_FILE[src] + ".devtest"))
    sets = {
        "sentences": sentences[:args.lines],
        "cues": to_cues(sentences[:args.lines * 3])[:args.lines],
    }

    kwargs = {"beam_size": args.beam, "batch_size": args.batch,
              "intra_threads": args.threads}
    if args.engine in ("hymt3", "qwen"):
        kwargs.pop("beam_size", None)
        kwargs.pop("intra_threads", None)
        kwargs["threads"] = args.threads or 1
    engine = engines.build(args.engine, args.models, src, dst, **kwargs)

    results = {"engine": args.engine, "pair": args.pair,
               "machine": "1 vCPU Xeon 8375C, 2 GB RAM, CPU only",
               "beam": args.beam, "batch": args.batch}
    for name, texts in sets.items():
        engine.translate(texts[:2])            # warm up: model load, first batch
        started = time.time()
        engine.translate(texts)
        elapsed = time.time() - started
        per_cue = elapsed / len(texts)
        results[name] = {
            "lines": len(texts),
            "seconds": round(elapsed, 2),
            "seconds_per_line": round(per_cue, 3),
            "lines_per_second": round(1.0 / per_cue, 2),
            "minutes_for_25_min_video": round(per_cue * CUES_PER_25_MIN / 60.0, 1),
            "chars_per_line": round(
                sum(len(t) for t in texts) / float(len(texts)), 1),
        }
        print("%-8s %-6s %-9s %6.3f s/line  %6.2f lines/s  %5.1f min per 25-min video"
              % (args.engine, args.pair, name, per_cue, 1.0 / per_cue,
                 results[name]["minutes_for_25_min_video"]))
    results["peak_rss_mb"] = round(
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    print("peak RSS %.0f MB" % results["peak_rss_mb"])
    if args.out:
        existing = {}
        if os.path.exists(args.out):
            existing = json.load(open(args.out, encoding="utf-8"))
        existing["%s.%s" % (args.engine, args.pair)] = results
        json.dump(existing, open(args.out, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
