# -*- coding: utf-8 -*-
"""Translate one side of FLORES-200 devtest with one engine, resumably.

    python quality.py --models DIR --data DIR --engine argos --pair ar-en \
        --out results/hyps/argos.ar-en.jsonl [--limit N] [--time-budget SECONDS]

Writes one JSON object per line: {"i": <index>, "src": ..., "hyp": ...}.
Re-running the same command continues where it stopped, so a slow model can be
spread over several short runs without losing work.
"""
import argparse
import json
import os
import sys
import time

import engines
import runrecord

LANG_FILE = {"ar": "arb_Arab", "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang"}


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle]


def done_indexes(path):
    seen = {}
    if not os.path.exists(path):
        return seen
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue  # a half-written last line from a killed run
            seen[row["i"]] = row
    return seen


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--pair", required=True, help="e.g. ar-en")
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--beam", type=int, default=4)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--threads", type=int, default=0)
    parser.add_argument("--time-budget", type=float, default=0)
    parser.add_argument("--model-name", default="")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8081")
    args = parser.parse_args()

    src, dst = args.pair.split("-")
    sources = read_lines(os.path.join(args.data, LANG_FILE[src] + ".devtest"))
    if args.limit:
        sources = sources[:args.limit]

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    done = done_indexes(args.out)
    todo = [i for i in range(len(sources)) if i not in done]
    if not todo:
        print("already complete: %d lines" % len(sources))
        return

    kwargs = {"beam_size": args.beam, "batch_size": args.batch,
              "intra_threads": args.threads}
    if args.model_name:
        kwargs["model_name"] = args.model_name
    if args.engine in ("hymt3", "qwen"):
        kwargs.pop("beam_size", None)
        kwargs.pop("intra_threads", None)
        kwargs["threads"] = args.threads or 1
    engine = engines.build(args.engine, args.models, src, dst, **kwargs)

    # What this run was, written beside the hypotheses. A score whose thread
    # count nobody wrote down is not reproducible: the same engine on a machine
    # with more cores measured 29.28 / 55.40 against 29.35 / 55.54 here, and
    # that reads as "the engine got worse" when it is the same engine.
    runrecord.write_run_settings(args.out, {
        "engine": args.engine, "pair": args.pair, "threads": args.threads,
        "beam": args.beam, "batch": args.batch, "model_name": args.model_name,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    print("%s %s: threads %s" % (args.engine, args.pair,
                                 args.threads or "library default (unstated)"))

    started = time.time()
    written = 0
    with open(args.out, "a", encoding="utf-8") as handle:
        for start in range(0, len(todo), args.batch):
            if args.time_budget and time.time() - started > args.time_budget:
                print("time budget reached after %d lines" % written)
                break
            chunk = todo[start:start + args.batch]
            texts = [sources[i] for i in chunk]
            outputs = engine.translate(texts)
            for index, text, output in zip(chunk, texts, outputs):
                handle.write(json.dumps({"i": index, "src": text, "hyp": output},
                                        ensure_ascii=False) + "\n")
            handle.flush()
            written += len(chunk)
            rate = written / max(1e-6, time.time() - started)
            print("%s %s: %d/%d done, %.2f lines/s" % (
                args.engine, args.pair, len(done) + written, len(sources), rate),
                flush=True)
    elapsed = time.time() - started
    print("run: %d lines in %.1fs (%.3f s/line)" % (
        written, elapsed, elapsed / max(1, written)))


if __name__ == "__main__":
    main()
