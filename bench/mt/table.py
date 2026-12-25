# -*- coding: utf-8 -*-
"""Build the local-engine tables from measured JSON, so no number is typed by hand.

    python table.py --results results --out results/table.md

Table 1 ranks the engines on quality, speed, size and licence.
Table 2 is the integrity table: copied-through lines and wrong-language output,
which BLEU hides and a user notices.
Table 3 carries the two pairs Argos cannot do directly (en->ja, en->ko), where
the baselines are older than the scores beside them and the table says so.

Every quality number comes from metrics.json (sacrebleu, written by score.py),
every speed number from speed.json, every flag from copycheck.json and
langcheck.json. The licence, size and coverage columns are facts about the
artefact, recorded here with the page each was read from, because they are not
measured.
"""
import argparse
import json
import os
import re

MODELS = {
    "argos": {
        "label": "Argos Translate (ships today as the default)",
        "licence": "CC0 per the maintainer's audit; no licence file inside the packages",
        "licence_url": "https://community.libretranslate.com/t/model-licenses-for-argos-translate/2442",
        "ship": "yes, attribution recommended",
        "download_mb": "78 + 84",
        "coverage": "only the pairs in translate.PACKAGES (ar/en/ko/ja), pivoting through English",
    },
    "hymt3": {
        "label": "Hy-MT3-1.8B (GGUF Q4_K_M, llama.cpp)",
        "licence": "Apache-2.0",
        "licence_url": "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF",
        "ship": "yes, with the Apache-2.0 notice",
        "download_mb": "1348",
        "coverage": "102 languages per the model card; addressed by full language name",
    },
    "qwen": {
        "label": "Qwen3-1.7B-Instruct (GGUF Q4_K_M, llama.cpp)",
        "licence": "Apache-2.0",
        "licence_url": "https://huggingface.co/Qwen/Qwen3-1.7B",
        "ship": "yes, with the Apache-2.0 notice",
        "download_mb": "1107",
        "coverage": "instruction-following, not a translation model; language set is whatever the prompt names",
    },
    "opus": {
        "label": "OPUS-MT (Marian, CTranslate2 int8)",
        "licence": "Apache-2.0 for ar-en/en-ar/en-jap; CC-BY-4.0 for tc-big-en-ko",
        "licence_url": "https://huggingface.co/Helsinki-NLP/opus-mt-ar-en",
        "ship": "yes, with attribution",
        "download_mb": "77 per direction",
        "coverage": "one model per direction; no direct ar<->ko or ar<->ja",
    },
    "nllb": {
        "label": "NLLB-200-distilled-600M (CTranslate2 int8)",
        "licence": "CC-BY-NC-4.0",
        "licence_url": "https://huggingface.co/facebook/nllb-200-distilled-600M",
        "ship": "no: NC covers reproducing and sharing the weights (and adapted weights) for non-commercial purposes only",
        "download_mb": "622",
        "coverage": "200 languages, any direction",
    },
    "m2m100": {
        "label": "M2M100-418M (CTranslate2)",
        "licence": "MIT",
        "licence_url": "https://huggingface.co/facebook/m2m100_418M",
        "ship": "yes",
        "download_mb": "1900",
        "coverage": "100 languages, any direction",
    },
}

ORDER = ["argos", "hymt3", "qwen", "opus", "nllb", "m2m100"]


def load(path):
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return {}


def score(entry, target):
    if not entry or not entry.get("bleu"):
        return "unmeasured"
    metric = "chrF2++ %.1f" % entry["chrf"]
    if target in ("ar", "en"):
        metric = "BLEU %.1f / %s" % (entry["bleu"], metric)
    return "%s (%d lines)" % (metric, entry["lines"])


def method_line(metrics):
    """One line saying how the scores below were produced.

    The machine, the scorer and the thread count belong with the number: a BLEU
    whose thread count is unstated depends on the machine that ran it, which is
    the same defect as a BLEU without its tokenizer.
    """
    recorded = sorted({entry["threads"] for entry in metrics.values()
                       if isinstance(entry, dict) and entry.get("threads") is not None})
    missing = sorted(name for name, entry in metrics.items()
                     if not (isinstance(entry, dict) and entry.get("threads") is not None))
    head = ("Method: FLORES-200 devtest, sacrebleu 2.6.0, BLEU with the 13a tokenizer "
            "and chrF2++ with word_order=2 (`sacrebleu.metrics.CHRF(word_order=2)`), "
            "CPU only (CTranslate2 int8 for Argos and OPUS-MT, llama.cpp for the GGUF "
            "engines). Each row states its own line count: 1012 for ar<->en, 300 for "
            "en->ja and en->ko.")
    if not recorded:
        return (head + " These scores do not record their intra-op thread count; a "
                "re-run has to state one (`quality.py --threads N`) before its number "
                "can be compared with them.")
    threads = ", ".join(str(value) if value else "library default" for value in recorded)
    line = head + " Intra-op threads: %s." % threads
    if missing:
        line += (" %d score(s) below predate the record and do not state one: %s."
                 % (len(missing), ", ".join(missing)))
    return line


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="results")
    parser.add_argument("--out", default="results/table.md")
    parser.add_argument("--readme", default="",
                        help="replace the <!-- TABLE --> marker in this file")
    args = parser.parse_args()

    metrics = load(os.path.join(args.results, "metrics.json"))
    speed = load(os.path.join(args.results, "speed.json"))
    copy = load(os.path.join(args.results, "copycheck.json"))
    lang = load(os.path.join(args.results, "langcheck.json"))
    cues = load(os.path.join(args.results, "copycheck-cues.json"))

    out = []
    out.append("### Table 1 - ranking\n")
    out.append(method_line(metrics))
    out.append("")
    out.append("| engine | ar->en | en->ar | s/cue | 25-min video | download | coverage | licence | ships? |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for engine in ORDER:
        info = MODELS[engine]
        fast = speed.get("%s.ar-en" % engine, {}).get("cues", {})
        out.append("| %s | %s | %s | %s | %s | %s MB | %s | %s | %s |" % (
            info["label"],
            score(metrics.get("%s.ar-en" % engine), "en"),
            score(metrics.get("%s.en-ar" % engine), "ar"),
            ("%.3f" % fast["seconds_per_line"]) if fast else "unmeasured",
            ("%.0f min" % fast["minutes_for_25_min_video"]) if fast else "unmeasured",
            info["download_mb"], info["coverage"], info["licence"], info["ship"]))

    out.append("\n### Table 2 - integrity (what BLEU hides)\n")
    out.append("| engine | pair | lines | copied through | exempt (names/numbers/links) "
               "| flagged | wrong language | false positives in sample |")
    out.append("|---|---|---|---|---|---|---|---|")
    for name in sorted(copy):
        entry = copy[name]
        if name == "fixture" or not entry.get("lines"):
            continue
        cue = cues.get("%s.%s" % (entry["engine"], entry["pair"]), {})
        sample = entry.get("samples") or []
        out.append("| %s | %s | %d | %d (%.1f%%)%s | %d | %d | %d | %s |" % (
            entry["engine"], entry["pair"], entry["lines"], entry["copied"],
            100.0 * entry["copied"] / entry["lines"],
            (" / %d cues" % cue["flagged"]) if cue else "",
            entry["copied_exempt"], entry["flagged"], entry["wrong_language"],
            entry.get("false_positive_sample", "see notes")))

    out.append("\nWrong-language check, per engine and pair (py3langid, 6 FLORES cues each):\n")
    for name in sorted(lang):
        entry = lang[name]
        if "ok" not in entry:
            continue
        out.append("- %s: %s (%d wrong of %d)" % (
            name, "pass" if entry["ok"] else "FAIL",
            entry["wrong"], entry["lines"]))

    # The ja/ko pairs, kept apart from Table 1 for a reason a reader has to see:
    # the Hy-MT3 rows are a new run and the Argos rows beside them are not.
    out.append("\n### Table 3 - the pairs Argos does not do directly (en->ja, en->ko)\n")
    out.append("| engine | en->ja | en->ko |")
    out.append("|---|---|---|")
    for engine in ORDER:
        info = MODELS[engine]
        out.append("| %s | %s | %s |" % (
            info["label"],
            score(metrics.get("%s.en-ja" % engine), "ja"),
            score(metrics.get("%s.en-ko" % engine), "ko")))
    out.append("")
    out.append("The Argos rows here are the earlier 300-line run and were not "
               "re-measured on this machine, so a delta against them is not a "
               "same-machine delta. BLEU for en->ja and en->ko is in "
               "`results/metrics.json` and is not shown here: the tokenizer behind "
               "the Hy-MT3 ja/ko scores was not supplied with its run, and a 13a "
               "number cannot be read against a char number.")

    text = "\n".join(out) + "\n"
    open(args.out, "w", encoding="utf-8").write(text)
    if args.readme and os.path.exists(args.readme):
        body = open(args.readme, encoding="utf-8").read()
        pattern = re.compile(r"### Table 1.*?(?=## Online engines)", re.S)
        if "<!-- TABLE -->" in body:
            body = body.replace("<!-- TABLE -->", text)
        elif pattern.search(body):
            body = pattern.sub(text + "\n", body)
        open(args.readme, "w", encoding="utf-8").write(body)
        print("readme updated:", args.readme)
    print(text)


if __name__ == "__main__":
    main()
