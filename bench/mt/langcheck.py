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

import engines

LANG_FILE = {"ar": "arb_Arab", "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang"}
PAIRS = [("ar", "en"), ("en", "ar"), ("en", "ja"), ("en", "ko")]
CUES = 6


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle]


def classify(text):
    import py3langid
    lang, score = py3langid.classify(text)
    return lang, float(score)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True)
    parser.add_argument("--data", required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--out", default="")
    parser.add_argument("--pairs", default="")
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
            outputs = engine.translate(texts)
        except Exception as error:
            results["%s.%s-%s" % (args.engine, src, dst)] = {
                "ok": None, "error": "%s: %s" % (error.__class__.__name__, error)}
            print("%-6s %s->%s  ERROR %s" % (args.engine, src, dst, error))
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
