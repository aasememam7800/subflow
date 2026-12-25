# -*- coding: utf-8 -*-
"""Score hypothesis files: BLEU + chrF (sacrebleu) and wrong-language rate.

    python score.py --data DIR --hyps results/hyps --out results/metrics.json

BLEU is sacrebleu's, with the tokenizer named in the output, because a BLEU
without its tokenizer is not a reproducible number. chrF is reported alongside
because Arabic morphology punishes BLEU harder than it punishes chrF, and
because a single number invites over-reading.

The wrong-language rate is separate on purpose: a translation in the wrong
language can score a plausible BLEU against a reference in another script only
by accident, but it is the failure that is invisible to a user who does not read
the target language. py3langid classifies each line; a line counts as wrong when
the classifier is confident and disagrees with the requested target.
"""
import argparse
import glob
import json
import os

import sacrebleu

import runrecord

LANG_FILE = {"ar": "arb_Arab", "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang"}
LANGID_CODE = {"ar": "ar", "en": "en", "ja": "ja", "ko": "ko"}


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle]


def wrong_language(hyps, target, threshold=None):
    """(wrong, checked) using py3langid; low-confidence lines are not counted."""
    try:
        import py3langid
    except ImportError:
        return None, 0
    wanted = LANGID_CODE[target]
    wrong = 0
    checked = 0
    for text in hyps:
        if not text.strip():
            continue
        lang, score = py3langid.classify(text)
        if threshold is None or float(score) > threshold:
            checked += 1
            if lang != wanted:
                wrong += 1
    return wrong, checked


def tokenizer_for(target):
    """13a for space-separated scripts; char for ja/ko, where 13a sees one token."""
    return "char" if target in ("ja", "ko") else "13a"


def score_file(path, references, target, tokenizer=None):
    rows = {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        rows[row["i"]] = row["hyp"]
    if not rows:
        return {"lines": 0, "bleu": None, "chrf": None, "wrong_language": None,
                "wrong_language_checked": 0}
    indexes = sorted(rows)
    hyps = [rows[i] for i in indexes]
    refs = [references[i] for i in indexes]
    tokenizer = tokenizer or tokenizer_for(target)
    bleu = sacrebleu.metrics.BLEU(tokenize=tokenizer)
    chrf = sacrebleu.metrics.CHRF(word_order=2)
    bleu_score = bleu.corpus_score(hyps, [refs])
    chrf_score = chrf.corpus_score(hyps, [refs])
    wrong, checked = wrong_language(hyps, target)
    return {
        "lines": len(hyps),
        "bleu": round(bleu_score.score, 2),
        "bleu_signature": str(bleu_score),
        "chrf": round(chrf_score.score, 2),
        "chrf_signature": str(chrf_score),
        "wrong_language": wrong,
        "wrong_language_checked": checked,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--hyps", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--tokenizer", default="")
    args = parser.parse_args()

    results = {}
    if os.path.exists(args.out):
        results = json.load(open(args.out, encoding="utf-8"))
    for path in sorted(glob.glob(os.path.join(args.hyps, "*.jsonl"))):
        name = os.path.basename(path)[:-6]           # engine.src-dst
        engine, _, pair = name.partition(".")
        src, dst = pair.split("-")
        references = read_lines(os.path.join(args.data, LANG_FILE[dst] + ".devtest"))
        entry = score_file(path, references, dst, args.tokenizer or None)
        if not entry["lines"]:
            print("%-16s %-6s no lines yet" % (engine, pair))
            continue
        entry["engine"] = engine
        entry["pair"] = pair
        settings = runrecord.run_settings(path)
        if "threads" in settings:
            entry["threads"] = settings["threads"]
        results[name] = entry
        print("%-16s %-6s lines %-5d BLEU %6.2f  chrF %6.2f  wrong-lang %s/%s" % (
            engine, pair, entry["lines"], entry["bleu"], entry["chrf"],
            entry["wrong_language"], entry["wrong_language_checked"]))
    json.dump(results, open(args.out, "w", encoding="utf-8"), indent=1,
              ensure_ascii=False)


if __name__ == "__main__":
    main()
