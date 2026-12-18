# -*- coding: utf-8 -*-
"""Calibrate the "needs review" threshold against set v1, per language.

The marker shipped today uses one fixed set of thresholds for every language:
avg_logprob < -1.0, or no_speech_prob > 0.6, or compression_ratio > 2.4
(`qc.CONFIDENCE_THRESHOLDS`). It was never checked against speech with known
transcripts, and it fails in both directions: on a Japanese file it flagged one
line of seventy-nine while the transcript was visibly wrong, and on a Korean
file it flagged every line.

This script turns that into numbers. For every cue it has three things:

  the signal   avg_logprob / no_speech_prob / compression_ratio, from the
               .confidence.json the app already writes next to the srt;
  a label      bad or good, decided by aligning the cue's words with the
               reference text of the same set - a cue is bad when any of its
               words differs from the reference or is not in the reference at
               all, good when every word matches;
  a language   from the manifest.

Then it sweeps the threshold and reports, per language: how many bad lines a
threshold catches (recall) and how many good lines it wrongly flags (false-flag
rate). The number that matters is the pair, not either one alone: a threshold
that flags everything catches every bad line and is useless.

    py -3.11 tests/asr-eval/calibrate.py --set "%SUBFLOW_ASR_EVAL%\\set-v1" \\
        --srt OUT --out calibrated.json

Nothing here changes the app. The values it prints are what `qc.py` would be
set to, and the app keeps its current thresholds until someone changes them on
purpose, with these numbers attached.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for path in (ROOT, os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import measure  # noqa: E402  (normalisation and alignment, so labels match the numbers)

# the shipped thresholds, for the "what does today's marker achieve" line
CURRENT = {"avg_logprob": -1.0, "no_speech_prob": 0.6, "compression_ratio": 2.4}
GRID = [round(-2.0 + 0.05 * step, 2) for step in range(37)]   # -2.00 .. -0.20


def cue_labels(reference, hypothesis, wer_threshold=None):
    """Label every cue good or bad by aligning its words with the reference.

    Two labels, because they answer different questions:

    - default (`wer_threshold=None`): bad when any word in the cue differs from
      the reference. This is "is the line perfect", and on a set where the model
      gets 64% of words wrong almost every line is bad, so a marker cannot
      separate anything and the calibration degenerates. Useful to know, not
      useful to ship.
    - `wer_threshold=0.3`: bad when the cue's own word error rate is above the
      threshold, or when none of its words appear in the reference at all (a
      hallucinated line). This is "does a human have to rewrite this line", which
      is what a review marker is for.

    Returns a list of booleans, one per cue, in cue order; None for a cue with no
    words at all.
    """
    ref_words, hyp_words, hyp_cue_of = [], [], []
    for index, (_start, _end, text) in enumerate(hypothesis):
        for word in measure.tokens(text):
            hyp_words.append(word)
            hyp_cue_of.append(index)
    for _start, _end, text in reference:
        ref_words.extend(measure.tokens(text))
    ops = measure.align(ref_words, hyp_words)
    errors = [0] * len(hypothesis)
    counted = [0] * len(hypothesis)
    matched = [False] * len(hypothesis)
    for op, _i, j in ops:
        if j is None:
            continue
        cue = hyp_cue_of[j]
        matched[cue] = True
        counted[cue] += 1
        if op in ("S", "I"):
            errors[cue] += 1
    labels = []
    for index in range(len(hypothesis)):
        if not counted[index]:
            labels.append(None)
            continue
        if wer_threshold is None:
            labels.append(errors[index] > 0)
        else:
            labels.append((errors[index] / float(counted[index])) > wer_threshold)
    return labels


def load_clip(clip, set_dir, srt_dir, wer_threshold=None):
    """(labels, signals) for one clip, or (None, reason) when it cannot be used."""
    ref_path = os.path.join(set_dir, clip["ref"])
    srt_path = os.path.join(srt_dir, clip["id"] + ".srt")
    signal_path = os.path.join(srt_dir, clip["id"] + ".confidence.json")
    for path in (ref_path, srt_path):
        if not os.path.exists(path):
            return None, "no " + os.path.basename(path)
    if not os.path.exists(signal_path):
        return None, "no confidence report"
    reference = measure.read_reference(ref_path)
    hypothesis = measure.parse_srt(measure.read_text(srt_path))
    labels = cue_labels(reference, hypothesis, wer_threshold)
    with open(signal_path, encoding="utf-8") as handle:
        report = json.load(handle)
    signals = report.get("segments") or []
    if len(signals) != len(hypothesis):
        # the report and the srt disagree: that is itself a defect, and the
        # cue-level labels cannot be trusted for this clip
        return None, "report has %d lines, srt has %d" % (len(signals), len(hypothesis))
    return (labels, signals), ""


def flagged(signal, avg_threshold, no_speech=None, compression=None):
    """The app's rule, with the avg_logprob threshold passed in."""
    avg = signal.get("avg_logprob")
    if avg is not None and avg < avg_threshold:
        return True
    no_speech_limit = CURRENT["no_speech_prob"] if no_speech is None else no_speech
    value = signal.get("no_speech_prob")
    if value is not None and value > no_speech_limit:
        return True
    compression_limit = CURRENT["compression_ratio"] if compression is None else compression
    value = signal.get("compression_ratio")
    if value is not None and value > compression_limit:
        return True
    return False


def score(rows, threshold):
    """(caught, bad, wrongly flagged, good) at one avg_logprob threshold."""
    caught = bad = wrong = good = 0
    for label, signal in rows:
        review = flagged(signal, threshold)
        if label:
            bad += 1
            caught += 1 if review else 0
        else:
            good += 1
            wrong += 1 if review else 0
    return caught, bad, wrong, good


def rates(counts):
    caught, bad, wrong, good = counts
    recall = (caught / float(bad)) if bad else None
    false_rate = (wrong / float(good)) if good else None
    precision = (caught / float(caught + wrong)) if (caught + wrong) else None
    if recall is None or precision is None:
        f1 = None
    else:
        f1 = (2 * recall * precision / (recall + precision)) if (recall + precision) else 0.0
    return {"caught": caught, "bad": bad, "wrong": wrong, "good": good,
            "recall": recall, "false_flag_rate": false_rate,
            "precision": precision, "f1": f1}


def best_threshold(rows, min_false=0.15):
    """Lowest threshold (fewest false flags) that still catches min_false-aware recall.

    Picked by F1, with ties broken towards the higher threshold, because a
    marker that flags half the file is not usable even if it catches everything.
    """
    best = None
    for threshold in GRID:
        counts = score(rows, threshold)
        summary = rates(counts)
        if summary["f1"] is None:
            continue
        key = (round(summary["f1"], 6), threshold)
        if best is None or key > best[0]:
            best = (key, threshold, summary)
    return (best[1], best[2]) if best else (None, None)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Calibrate the needs-review threshold")
    parser.add_argument("--set", required=True, help="set folder with manifest.json")
    parser.add_argument("--srt", required=True, help="folder with the srt and confidence files")
    parser.add_argument("--out", default="", help="write the calibration to this json")
    parser.add_argument("--label", default="any", choices=["any", "wer"],
                        help="any: a cue is bad if any word differs (default); "
                             "wer: bad only above --wer-threshold")
    parser.add_argument("--wer-threshold", type=float, default=0.3,
                        help="cue word error rate that makes a line need a human")
    parser.add_argument("--by", default="language",
                        choices=["language", "group", "none"],
                        help="split the calibration by language (default) or by group")
    args = parser.parse_args(argv)

    with open(os.path.join(args.set, "manifest.json"), encoding="utf-8") as handle:
        clips = json.load(handle)["clips"]

    buckets = {}
    skipped = []
    for clip in clips:
        loaded, reason = load_clip(clip, args.set, args.srt,
                                   None if args.label == "any" else args.wer_threshold)
        if loaded is None:
            skipped.append((clip["id"], reason))
            continue
        labels, signals = loaded
        pairs = [(label, signal) for label, signal in zip(labels, signals)
                 if label is not None]
        if not pairs:
            skipped.append((clip["id"], "no labelled cues"))
            continue
        key = {"language": clip.get("language", ""), "group": clip["group"],
               "none": "all"}[args.by] or "unknown"
        buckets.setdefault(key, []).extend(pairs)

    if not buckets:
        print("No clip could be scored. Missing srt or confidence files?")
        for clip_id, reason in skipped[:10]:
            print("  %-16s %s" % (clip_id, reason))
        return 2

    print("Calibrating on %d cues from %d clips (%d skipped)"
          % (sum(len(rows) for rows in buckets.values()),
             len(clips) - len(skipped), len(skipped)))
    print("")
    head = ("%-10s %6s %6s %6s %9s %9s %9s %9s" %
            ("bucket", "cues", "bad", "good", "recall", "false", "precision", "f1"))
    print("Today's marker (avg_logprob < %.2f, no_speech > %.2f, compression > %.2f)"
          % (CURRENT["avg_logprob"], CURRENT["no_speech_prob"], CURRENT["compression_ratio"]))
    print(head)
    print("-" * len(head))
    today = {}
    for key in sorted(buckets):
        summary = rates(score(buckets[key], CURRENT["avg_logprob"]))
        today[key] = summary
        print("%-10s %6d %6d %6d %9s %9s %9s %9s" % (
            key, summary["caught"] + 0, summary["bad"], summary["good"],
            pct(summary["recall"]), pct(summary["false_flag_rate"]),
            pct(summary["precision"]), pct(summary["f1"])))

    print("")
    print("Calibrated per bucket (chosen by F1, avg_logprob only)")
    print(head)
    print("-" * len(head))
    calibrated = {}
    for key in sorted(buckets):
        threshold, summary = best_threshold(buckets[key])
        calibrated[key] = {"avg_logprob": threshold, "achieved": summary}
        if threshold is None:
            print("%-10s   no threshold separates bad from good on this bucket" % key)
            continue
        print("%-10s %6d %6d %6d %9s %9s %9s %9s  at avg_logprob < %.2f" % (
            key, summary["caught"] + summary["wrong"] and summary["bad"], summary["bad"],
            summary["good"], pct(summary["recall"]), pct(summary["false_flag_rate"]),
            pct(summary["precision"]), pct(summary["f1"]), threshold))

    pooled_threshold, pooled = best_threshold(
        [pair for rows in buckets.values() for pair in rows])
    print("")
    print("One threshold for every language: avg_logprob < %.2f, recall %s, "
          "false flags %s" % (pooled_threshold, pct(pooled["recall"]),
                              pct(pooled["false_flag_rate"])))

    if args.out:
        payload = {"current": CURRENT, "today": today,
                   "calibrated": calibrated, "pooled": {"avg_logprob": pooled_threshold,
                                                        "achieved": pooled},
                   "cues": sum(len(rows) for rows in buckets.values()),
                   "skipped": skipped}
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
        print("Wrote " + args.out)
    return 0


def pct(value):
    return "  n/a " if value is None else "%6.1f%%" % (value * 100.0)


if __name__ == "__main__":
    sys.exit(main())
