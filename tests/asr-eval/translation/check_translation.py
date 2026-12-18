# -*- coding: utf-8 -*-
"""Pre-screen translation samples before a human reads them.

The failure this guards against is specific: text that is unintelligible must
not pass because it happens to contain Latin letters. So the question is never
"does the output contain Latin script", it is "is this a correct rendering of
what was said" - and that last question is answered by a person, on the
worksheet this folder produces.

What a script can do is clear the mechanical part away before the person looks:
numbers that did not survive, names and terms that vanished, output in the
wrong language, and the particular shape of Latin-letter soup that reads as
translated but says nothing. Every verdict here is labelled `auto`, and the
review file is what decides.

    py -3.11 tests/asr-eval/translation/check_translation.py samples.json --json checks.json

Exit code is 1 when any sample fails a mechanical check, so it can gate a
release note; the human review is still required for the rest.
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

import measure  # noqa: E402  (same normalisation the ASR numbers use)

ARABIC_DIGITS = {0x0660 + index: str(index) for index in range(10)}
ARABIC_DIGITS.update({0x06f0 + index: str(index) for index in range(10)})

# English function words: a real English sentence of any length uses at least
# one of them. Transliterated Arabic or a half-migrated line usually does not.
FUNCTION_WORDS = {
    "a", "an", "the", "and", "or", "but", "if", "of", "to", "in", "on", "at",
    "for", "from", "with", "by", "as", "is", "are", "was", "were", "be", "been",
    "am", "it", "its", "this", "that", "these", "those", "he", "she", "they",
    "we", "you", "i", "his", "her", "their", "our", "my", "your", "not", "no",
    "do", "does", "did", "has", "have", "had", "will", "would", "can", "could",
    "there", "here", "who", "what", "when", "where", "how", "than", "then",
    "so", "because", "while", "after", "before", "about", "into", "over",
}


def digits_in(text):
    """Every number in a text, Arabic-Indic digits folded to ASCII."""
    folded = str(text or "").translate(ARABIC_DIGITS)
    return re.findall(r"\d+(?:[.,]\d+)*", folded)


def words_of(text):
    return [word for word in str(text or "").split() if word]


def script_of(text):
    """Share of letters that are Latin, Arabic, or neither."""
    latin = arabic = other = 0
    for char in str(text or ""):
        if not char.isalpha():
            continue
        code = ord(char)
        if 0x0600 <= code <= 0x06ff or 0x0750 <= code <= 0x077f:
            arabic += 1
        elif ("a" <= char.lower() <= "z"):
            latin += 1
        else:
            other += 1
    total = latin + arabic + other
    if not total:
        return {"latin": 0.0, "arabic": 0.0, "other": 0.0}
    return {"latin": latin / float(total), "arabic": arabic / float(total),
            "other": other / float(total)}


def latin_soup(machine, target_lang):
    """Reasons a Latin-script output may be soup rather than English.

    Returns a list of reasons; empty means it looks like prose. This is triage,
    not a verdict: a person still reads the line.
    """
    reasons = []
    if str(target_lang) != "en":
        return reasons
    text = str(machine or "")
    tokens = [token.strip(".,;:!?\"'()[]") for token in words_of(text)]
    tokens = [token for token in tokens if token]
    if not tokens:
        return ["empty output"]
    shape = script_of(text)
    if shape["latin"] < 0.6:
        reasons.append("not mostly Latin script")
        return reasons
    lowered = [token.lower() for token in tokens]
    if not any(token in FUNCTION_WORDS for token in lowered):
        reasons.append("no English function word in %d words" % len(tokens))
    # a token with no vowel at all, longer than three letters, is not English
    odd = [token for token in tokens
           if len(token) > 3 and not re.search(r"[aeiouyAEIOUY]", token)]
    if odd:
        reasons.append("tokens with no vowel: " + ", ".join(odd[:4]))
    letters = "".join(char for char in text if char.isalpha())
    if letters and letters.isupper() and len(letters) > 12:
        reasons.append("shouting case throughout")
    return reasons


def check_sample(sample):
    """All mechanical checks for one sample. `ok` is False on a hard failure."""
    source = sample.get("source", "")
    machine = sample.get("machine", "")
    target = sample.get("target_lang", "en")
    reference = sample.get("reference", "")
    findings = {"id": sample.get("id", ""), "checks": [], "auto": True}

    def add(name, ok, detail=""):
        findings["checks"].append({"check": name, "ok": bool(ok), "detail": detail})

    if not str(machine or "").strip():
        add("has output", False, "nothing to check: run the app on this sample first")
        findings["ok"] = False
        return findings

    wanted = digits_in(source)
    got = digits_in(machine)
    missing = [number for number in wanted if number not in got]
    add("numbers survive", not missing,
        ("missing " + ", ".join(missing)) if missing else "%d number(s) present" % len(wanted))

    protected = sample.get("protected") or []
    lowered_machine = str(machine).lower()
    lost = [term for term in protected if term.lower() not in lowered_machine]
    add("names and terms survive", not lost,
        ("missing " + ", ".join(lost)) if lost else "%d protected token(s) present" % len(protected))

    shape = script_of(machine)
    if str(target) == "en":
        add("target language", shape["latin"] >= 0.6,
            "Latin share %.2f" % shape["latin"])
    elif str(target) == "ar":
        add("target language", shape["arabic"] >= 0.6,
            "Arabic share %.2f" % shape["arabic"])
    else:
        add("target language", True, "no script rule for " + str(target))

    reasons = latin_soup(machine, target)
    add("reads as prose, not soup", not reasons, "; ".join(reasons))

    if reference:
        # coverage of the reference's content words: a rendering that drops half
        # the reference is not a rendering, whatever script it is in
        ref_tokens = set(measure.tokens(reference))
        out_tokens = set(measure.tokens(machine))
        if ref_tokens:
            overlap = len(ref_tokens & out_tokens) / float(len(ref_tokens))
            add("keeps the reference content", overlap >= 0.35,
                "%.2f of reference words appear" % overlap)

    findings["ok"] = all(check["ok"] for check in findings["checks"])
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description="Mechanical pre-screen of translation samples")
    parser.add_argument("samples", help="samples.json")
    parser.add_argument("--json", default="", help="write the findings here")
    args = parser.parse_args(argv)

    with open(args.samples, encoding="utf-8") as handle:
        samples = json.load(handle).get("samples", [])
    if not samples:
        print("No samples in " + args.samples)
        return 2

    findings = [check_sample(sample) for sample in samples]
    failed = [item for item in findings if not item["ok"]]
    for item in findings:
        print("%-10s %s" % (item["id"], "ok" if item["ok"] else "NEEDS A HUMAN"))
        for check in item["checks"]:
            if not check["ok"] or check["check"] in ("numbers survive", "names and terms survive"):
                print("    %-28s %s  %s" % (check["check"], "pass" if check["ok"] else "FAIL",
                                            check["detail"]))
    print("")
    print("%d samples, %d failed a mechanical check, %d need only the human verdict"
          % (len(findings), len(failed), len(findings) - len(failed)))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump({"samples": findings}, handle, ensure_ascii=False, indent=1)
        print("Wrote " + args.json)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
