# -*- coding: utf-8 -*-
"""Wrong-language check, per engine and per pair.

A translation in the wrong language is worse than a wrong word: it is invisible
to anyone who cannot read the target language. This runs a fixed, public set of
sentences through one engine for each pair the app offers, then classifies every
output with a real language identifier (py3langid) and fails the pair when the
top label is not the requested target.

    python langcheck.py --models DIR --data DIR --engine hymt3 --out results/langcheck.json

The cues are the first lines of FLORES-200 devtest in the source language, so
the check is reproducible and nobody has to trust sentences written for the test.

This is the check that would have caught the Hy-MT3 defect: the engine was
addressed with a bare ISO code, and en->ar came back in Persian for every cue.
"""
import argparse
import json
import os
import sys

import engines

LANG_FILE = {"ar": "arb_Arab", "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang"}
PAIRS = [("ar", "en"), ("en", "ar"), ("en", "ja"), ("en", "ko")]
CUES = 6


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle]


def guard_outputs(texts, outputs):
    """(ok, reason): every input answered, with text in it."""
    outputs = list(outputs or [])
    if len(outputs) != len(texts):
        return False, "engine returned %d of %d lines" % (len(outputs), len(texts))
    if any(not str(output or "").strip() for output in outputs):
        return False, "empty output"
    return True, ""


def self_test():
    """The guard must fail on the two cases the reviewer found."""
    cases = [
        ([], "engine returned 0 of 6 lines"),
        ([""], "engine returned 1 of 6 lines"),
        (["x"] + [""] * 5, "empty output"),
    ]
    ok = True
    for outputs, expected in cases:
        passed, reason = guard_outputs(["a"] * 6, outputs)
        if passed or expected.split()[0] not in reason:
            print("self-test FAILED: %r -> %s %s" % (outputs, passed, reason))
            ok = False
    passed, reason = guard_outputs(["a"] * 2, ["نص", "نص"])
    if not passed:
        print("self-test FAILED: complete output rejected:", reason)
        ok = False
    print("self-test:", "ok" if ok else "failed")
    return ok


def classify(text):
    import py3langid
    lang, score = py3langid.classify(text)
    return lang, float(score)


def main():
    if "--self-test" in sys.argv:          # needs no model and no data
        raise SystemExit(0 if self_test() else 1)
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--out", default="")
    parser.add_argument("--pairs", default="")
    parser.add_argument("--self-test", action="store_true",
                        help="prove the guard fails on empty and short output")
    args = parser.parse_args()

    pairs = PAIRS
    if args.pairs:
        pairs = [tuple(item.split("-")) for item in args.pairs.split(",")]

    results = {}
    if args.out and os.path.exists(args.out):
        results = json.load(open(args.out, encoding="utf-8"))

    failures = 0
    for src, dst in pairs:
        texts = read_lines(os.path.join(args.data, LANG_FILE[src] + ".devtest"))[:CUES]
        try:
            kwargs = ({"threads": 1} if args.engine in ("hymt3", "qwen")
                      else {"intra_threads": 1})
            engine = engines.build(args.engine, args.models, src, dst, **kwargs)
            outputs = list(engine.translate(texts))
        except Exception as error:
            results["%s.%s-%s" % (args.engine, src, dst)] = {
                "ok": None, "error": "%s: %s" % (error.__class__.__name__, error)}
            print("%-6s %s->%s  ERROR %s" % (args.engine, src, dst, error))
            failures += 1
            continue
        # A language check that passes on nothing is not a check. Every input
        # must come back, with text in it, before any scoring happens.
        if len(outputs) != len(texts):
            results["%s.%s-%s" % (args.engine, src, dst)] = {
                "ok": False, "wrong": None, "lines": len(texts),
                "error": "engine returned %d of %d lines" % (len(outputs), len(texts))}
            print("%-6s %s->%s  FAIL  engine returned %d of %d lines" % (
                args.engine, src, dst, len(outputs), len(texts)))
            failures += 1
            continue
        empty = sum(1 for output in outputs if not str(output or "").strip())
        if empty:
            results["%s.%s-%s" % (args.engine, src, dst)] = {
                "ok": False, "wrong": empty, "lines": len(texts),
                "error": "%d empty output(s)" % empty}
            print("%-6s %s->%s  FAIL  %d empty output(s)" % (
                args.engine, src, dst, empty))
            failures += 1
            continue
        detected = []
        wrong = 0
        for output in outputs:
            lang, score = classify(output)
            detected.append({"text": output, "lang": lang, "score": round(score, 1)})
            if lang != dst:
                wrong += 1
        ok = wrong == 0
        failures += 0 if ok else 1
        results["%s.%s-%s" % (args.engine, src, dst)] = {
            "ok": ok, "wrong": wrong, "lines": len(outputs), "detected": detected}
        print("%-6s %s->%s  %s  wrong %d/%d  %s" % (
            args.engine, src, dst, "PASS" if ok else "FAIL", wrong, len(outputs),
            ", ".join(sorted(set(item["lang"] for item in detected)))))

    if args.out:
        json.dump(results, open(args.out, "w", encoding="utf-8"), indent=1,
                  ensure_ascii=False)
    raise SystemExit(0 if failures == 0 else 1)


if __name__ == "__main__":
    main()
