# -*- coding: utf-8 -*-
"""Measure one model size over one slot: quality, time and peak memory.

This exists because choosing the model size for Arabic is a decision about a
trade-off, and a trade-off needs all three numbers on the same audio. It runs the
app's default decode path (`run_main.py`) over a slot of set v1, records the wall
clock and the process peak RSS per clip, and leaves the srt files where
`tools/measure.py` can score them.

    py -3.11 tests/asr-eval/compare_models.py --set SET_DIR --slot egyptian \\
        --model medium --out OUT-medium

    py -3.11 tools/measure.py --set SET_DIR --srt OUT-medium --json medium.json

Run it once per model size, into a different --out each time, then compare. A
model that cannot load at all is a result too: the process is killed, `timing.jsonl`
keeps the clips that finished, and the peak memory reached before the kill is in
`--model-note`.

`--budget` stops after that many seconds so a slow machine can do the work in
several sittings; the run resumes where it stopped, and the totals are summed
across sittings.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import run_main  # noqa: E402
import qc        # noqa: E402
import subtitles  # noqa: E402


def peak_rss_mb():
    """Peak resident set size of this process, in MB."""
    try:
        for line in open("/proc/self/status"):
            if line.startswith("VmHWM:"):
                return round(int(line.split()[1]) / 1024.0)
    except OSError:
        pass
    try:
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)
    except Exception:
        return None


def read_timing(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="One model size over one slot")
    parser.add_argument("--set", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default="small",
                        help="model size, or a local folder holding the weights")
    parser.add_argument("--model-label", default="",
                        help="name to record in timing.jsonl when --model is a local folder")
    parser.add_argument("--slot", default="egyptian",
                        help="manifest group to run, or 'all'")
    parser.add_argument("--only", default="", help="comma-separated clip ids")
    parser.add_argument("--budget", type=float, default=0,
                        help="stop after this many seconds of wall clock (0 = no limit)")
    parser.add_argument("--language", default="",
                        help="force one language; default: per clip from the manifest")
    args = parser.parse_args(argv)
    label = args.model_label or args.model

    with open(os.path.join(args.set, "manifest.json"), encoding="utf-8") as handle:
        clips = json.load(handle)["clips"]
    if args.slot != "all":
        clips = [clip for clip in clips if clip["group"] == args.slot]
    wanted = [name.strip() for name in args.only.split(",") if name.strip()]
    if wanted:
        clips = [clip for clip in clips if clip["id"] in wanted]
    if not clips:
        print("No clips match --slot %s" % args.slot)
        return 2

    os.makedirs(args.out, exist_ok=True)
    timing_path = os.path.join(args.out, "timing.jsonl")
    done = {row["clip"] for row in read_timing(timing_path) if row.get("cues")}

    from faster_whisper import WhisperModel
    load_started = time.time()
    model = WhisperModel(args.model, device="cpu", compute_type=run_main.COMPUTE_TYPE)
    load_seconds = time.time() - load_started
    print("loaded %s in %.1f s, peak %s MB" % (args.model, load_seconds, peak_rss_mb()),
          flush=True)

    started = time.time()
    ran = 0
    failed = []
    for clip in clips:
        if clip["id"] in done:
            continue
        if args.budget and time.time() - started > args.budget:
            print("budget reached after %d clip(s) this sitting" % ran)
            break
        language = args.language or run_main.LANGUAGE_OVERRIDE.get(clip.get("language", ""), "")
        wav = os.path.join(args.out, "_extract.wav")
        clip_started = time.time()
        run_main.extract_audio(os.path.join(args.set, clip["audio"]), wav)
        rows, signals, info, dropped, decoded = run_main.transcribe_one(model, wav, language)
        wall = time.time() - clip_started
        srt_path = os.path.join(args.out, clip["id"] + ".srt")
        if not rows:
            # A clip that produced no cues is a failure, and it stays one: an
            # empty SRT would satisfy the completeness check and be scored as if
            # it had been transcribed. Nothing is written, and the clip is not
            # marked done, so the next sitting tries it again.
            failed.append(clip["id"])
        else:
            detected = language or str(getattr(info, "language", "") or "")
            fixed_rows, sources = subtitles.reflow_with_source(
                subtitles.fix_timings(rows), subtitles.family_for(detected))
            with open(srt_path, "w", encoding="utf-8") as handle:
                handle.write(run_main.build_srt(fixed_rows))
            row_signals = [signals[index] if 0 <= index < len(signals)
                           else qc.confidence_signal(None) for index in sources]
            report = qc.confidence_report(fixed_rows, row_signals)
            report["completeness"] = qc.transcription_completeness(
                decoded, getattr(info, "duration", 0) or 0)
            with open(os.path.join(args.out, clip["id"] + ".confidence.json"), "w",
                      encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=1)
        row = {"clip": clip["id"], "model": label, "audio_s": clip["seconds"],
               "wall_s": round(wall, 1), "rtf": round(wall / max(0.1, clip["seconds"]), 3),
               "peak_mb": peak_rss_mb(), "dropped_cues": dropped,
               "cues": len(rows)}
        with open(timing_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        print("%-14s %5.1fs audio  %5.1fs wall  rtf %.2f  peak %s MB"
              % (clip["id"], clip["seconds"], wall, row["rtf"], row["peak_mb"]), flush=True)
        ran += 1

    rows = read_timing(timing_path)
    audio = sum(row["audio_s"] for row in rows)
    wall = sum(row["wall_s"] for row in rows)
    print("")
    print("%s: %d of %d clips, %.1f s audio, %.1f s wall, rtf %.2f, peak %s MB, "
          "load %.1f s" % (label, len(rows), len(clips), audio, wall,
                           (wall / audio) if audio else 0.0,
                           max([row["peak_mb"] or 0 for row in rows] or [0]), load_seconds))
    if failed:
        print("%d clip(s) produced no cues and were not written: %s" %
              (len(failed), ", ".join(failed)), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
