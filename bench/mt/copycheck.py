# -*- coding: utf-8 -*-
"""Copy-through check: how often an engine returns the source line unchanged.

BLEU hides this. A line that comes back as the source is not a bad translation,
it is not a translation, and a user reading the target language sees a foreign
sentence in the middle of their subtitles.

The rule, per cue:
  1. normalise both sides (collapse whitespace, strip trailing punctuation,
     casefold for Latin scripts)
  2. identical after normalisation  -> candidate
  3. exceptions, so proper nouns, numbers and links are not flagged:
       - the cue is only digits/punctuation/a URL/an @handle/a #tag
       - every word is capitalised and none of them is a common English word
         (a name list, "Nova Scotia", "Sara Danius")
       - the cue has no letters at all
  4. a cue that survives 2 and not 3 is a flag
  5. separately, any cue of 12+ characters whose output does not classify as the
     target language is a flag, even if the text changed - changing the text is
     not proof of translating it

    python copycheck.py --hyps results/hyps --out results/copycheck.json
    python copycheck.py --fixture --out results/copycheck-fixture.json

The fixture mode runs the rule over a file built to the reviewer's case: mostly
correct target-language lines, a few copied source lines below any file-level
gate, and names and numbers that must not be flagged.
"""
import argparse
import glob
import json
import os
import re

import py3langid

LANGID = {"ar": "ar", "en": "en", "ja": "ja", "ko": "ko"}
SCRIPT_RANGE = {"ar": (0x0600, 0x06FF), "ko": (0xAC00, 0xD7A3),
                "ja": (0x3040, 0x30FF), "en": None}


def script_share(text, target):
    """Share of letters that are in the target's own script."""
    letters = [ch for ch in str(text) if ch.isalpha()]
    if not letters:
        return 0.0
    if target == "ja":
        hits = sum(1 for ch in letters if 0x3040 <= ord(ch) <= 0x30FF
                   or 0x4E00 <= ord(ch) <= 0x9FFF)
    elif target == "en":
        hits = sum(1 for ch in letters if ord(ch) < 0x250)
    else:
        low, high = SCRIPT_RANGE[target]
        hits = sum(1 for ch in letters if low <= ord(ch) <= high)
    return hits / float(len(letters))
COMMON_EN = set("""the a an and or but of to in on at for with from by as is are was
were be been being this that these those it its he she they we you i not no yes
his her their our your my me him them us who what when where why how if then
than so do does did have has had will would can could should may might must
about after before over under between into out up down more most other some
any all one two three four five six seven eight nine ten new first last also""".split())

URL = re.compile(r"(https?://|www\.)", re.I)
HANDLE = re.compile(r"^[@#]\S+$")
NUMERIC = re.compile(r"^[\d\s.,:;%+\-/()]+$")
TRAILING = re.compile(r"[\s\.\,\!\?\:\;\"'«»\(\)\[\]\-–—]+$")


def normalise(text):
    value = " ".join(str(text or "").split())
    value = TRAILING.sub("", value)
    return value.casefold()


def is_exempt(source, target):
    """A cue that may legitimately come back unchanged."""
    text = " ".join(str(source or "").split())
    if not text:
        return True
    if NUMERIC.match(text) or URL.search(text) or HANDLE.match(text):
        return True
    if not re.search(r"[^\W\d_]", text):          # no letters at all
        return True
    words = [w for w in re.findall(r"[^\W\d_]+", text)]
    if words and all(w[:1].isupper() for w in words):
        if not any(w.casefold() in COMMON_EN for w in words):
            return True
    return False


def flags_for(source, hypothesis, target):
    """(copied, flagged, reason) for one cue."""
    if not str(hypothesis or "").strip():
        return False, True, "empty"
    if normalise(hypothesis) == normalise(source):
        if is_exempt(source, target):
            return True, False, "exempt"
        return True, True, "copied"
    # Changing the text is not proof of translating it. A cue long enough to
    # classify is judged by its own script first: Korean with English film
    # titles in it is still Korean, and flagging it is a false positive that
    # teaches users to ignore the flag.
    if len(str(hypothesis)) >= 12 and script_share(hypothesis, target) < 0.5:
        lang, _score = py3langid.classify(str(hypothesis))
        if lang != LANGID[target]:
            return False, True, "wrong-language"
    return False, False, ""


def check_file(path, target):
    copied = flagged = exempt = wrong_lang = 0
    total = 0
    samples = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        total += 1
        was_copied, is_flagged, reason = flags_for(row["src"], row["hyp"], target)
        copied += 1 if was_copied else 0
        if was_copied and not is_flagged:
            exempt += 1
        if is_flagged:
            flagged += 1
            wrong_lang += 1 if reason == "wrong-language" else 0
            if len(samples) < 12:
                samples.append({"src": row["src"][:90], "hyp": row["hyp"][:90],
                                "reason": reason})
    return {"lines": total, "copied": copied, "copied_exempt": exempt,
            "flagged": flagged, "wrong_language": wrong_lang,
            "samples": samples}


FIXTURE = [
    # mostly correct target language, a few copied source lines below any gate
    ("Good morning, everyone.", "صباح الخير للجميع."),
    ("We are not going anywhere tonight.", "نحن لن نذهب إلى أي مكان الليلة."),
    ("Hold on, let me think about it.", "انتظر، دعني أفكر في الأمر."),
    ("The meeting starts at nine.", "الاجتماع يبدأ في التاسعة."),
    # copied: below a 60% file gate, must be flagged
    ("Ring also settled a lawsuit with competing security company.", 
     "Ring also settled a lawsuit with competing security company."),
    ("One antibody cocktail initially showed promise in the field.",
     "One antibody cocktail initially showed promise in the field."),
    # names, numbers, links: must not be flagged
    ("Nova Scotia", "Nova Scotia"),
    ("Sara Danius", "Sara Danius"),
    ("2016", "2016"),
    ("https://example.com/report", "https://example.com/report"),
    ("@subflow", "@subflow"),
    ("42", "42"),
]


def run_fixture():
    caught = missed = false_positive = correct = 0
    rows = []
    for source, hypothesis in FIXTURE:
        was_copied, is_flagged, reason = flags_for(source, hypothesis, "ar")
        should_flag = source in (
            "Ring also settled a lawsuit with competing security company.",
            "One antibody cocktail initially showed promise in the field.")
        if is_flagged and should_flag:
            caught += 1
        elif is_flagged and not should_flag:
            false_positive += 1
        elif should_flag and not is_flagged:
            missed += 1
        else:
            correct += 1
        rows.append({"src": source, "hyp": hypothesis, "flag": is_flagged,
                     "reason": reason, "should_flag": should_flag})
    return {"caught": caught, "missed": missed, "false_positive": false_positive,
            "clean": correct, "rows": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hyps", default="")
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    results = {}
    if args.fixture:
        results["fixture"] = run_fixture()
        print("fixture: caught %d, missed %d, false positives %d, clean %d" % (
            results["fixture"]["caught"], results["fixture"]["missed"],
            results["fixture"]["false_positive"], results["fixture"]["clean"]))
    if args.hyps:
        for path in sorted(glob.glob(os.path.join(args.hyps, "*.jsonl"))):
            name = os.path.basename(path)[:-6]
            engine, _, pair = name.partition(".")
            src, dst = pair.split("-")
            entry = check_file(path, dst)
            entry["engine"], entry["pair"] = engine, pair
            results[name] = entry
            if entry["lines"]:
                print("%-6s %-6s lines %-5d copied %-4d (%.1f%%) exempt %-3d "
                      "flagged %-4d wrong-lang %-3d" % (
                          engine, pair, entry["lines"], entry["copied"],
                          100.0 * entry["copied"] / entry["lines"],
                          entry["copied_exempt"], entry["flagged"],
                          entry["wrong_language"]))
    if args.out:
        json.dump(results, open(args.out, "w", encoding="utf-8"), indent=1,
                  ensure_ascii=False)


if __name__ == "__main__":
    main()
