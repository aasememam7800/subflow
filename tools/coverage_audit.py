# -*- coding: utf-8 -*-
"""قياس التغطية: أرقام بتقول اللي اتقاس بس، وكل رقم جنبه اللي مايقولهوش.

المشكلة اللي الأداة دي اتصلحت عشانها: رقم اسمه «coverage» طلع 98.8% لملف ضاع
منه مقطع كامل، لأن الرقم بيقيس المدة اللي الكيوهات بتغطيها مش الكلام اللي
موجود. المستخدم بيقرا 98.8% ويفهم «مفيش حاجة ضاعت».

القاعدة هنا: مفيش نسبة من غير جملة تقول بتقيس إيه وبالظبط إيه اللي مايقولهوش،
والفحوصات اللي بتشكّ في الضياع بتتكتب باسمها، مش متجمّعة في رقم واحد.

    python tools/coverage_audit.py --media in.mp4 --srt asr.srt --srt final.srt
    python tools/coverage_audit.py --media in.mp4 --srt run1.srt --cross-run run2.srt
"""
import argparse
import json
import os
import re
import subprocess
import sys

CUE = re.compile(
    r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")

WINDOW_SECONDS = 30.0
QUIET_RATIO = 0.6          # نافذة تحت 60% من وسيط الملف بتتعلّم
REPEAT_RUN = 3             # 3 توكنز متطابقة ورا بعض
SUSPICION_RATIO = 0.5      # تشابه أقل من كده بين تشغيلين = شك

TIMELINE_NOTE = (
    "Share of the media duration covered by cue timings. It says nothing about "
    "whether the words are present: a passage that was lost and replaced with "
    "fluent text covers the same timeline as an intact one.")
UNCOVERED_NOTE = (
    "Seconds between the last cue end and the end of the media. Silence, music "
    "or credits after the last line produce this number too, so it is not by "
    "itself evidence that anything was lost.")
GAPS_NOTE = (
    "Gaps longer than %(gap)s s between cue timings. A model that fills a hole "
    "with fluent text leaves no gap here, so an empty list is not proof that "
    "nothing was lost.")
CHAR_RATE_NOTE = (
    "Characters per %(window)s s window against this file's own median. Flags a "
    "window that is unusually quiet relative to the rest of the file. It does "
    "not flag a window where the model filled a hole with fluent neighbouring "
    "text, because that text has a normal character rate.")
REPETITION_NOTE = (
    "%(run)s or more identical tokens in a row, and consecutive identical cues. "
    "Fires on the loops a model gets stuck in. It does not fire where text was "
    "lost. It also fires on legitimate content that repeats a token: a heading "
    "whose punctuation is read aloud (\"= = =\" spoken as \"equals equals "
    "equals\"), markup spelled out, or a narrator repeating a phrase. A TTS file or a "
    "narrated one will trip it, so read a hit as a place to look, not a verdict. "
    "No field evidence yet that it catches a real transcription failure.")
CONFIDENCE_NOTE = (
    "Read from the .confidence.json the app already writes next to the SRT: how "
    "many lines the transcriber's own signals mark for review. It is a signal for "
    "the failure modes those signals do catch, not for lost text: on the one "
    "damaged file measured so far, none of the 33 segments around a 20 s loss were "
    "flagged, with avg_logprob -0.47 against a -1.0 threshold and "
    "compression_ratio near 2.0 against 2.4. The model was confident and wrong.")
CROSS_RUN_NOTE = (
    "Two runs over the same audio, compared window by window. This is the only "
    "reference-free check here that catches replacement, because a model does "
    "not substitute the same wrong text twice. Disagreement is suspicion, not "
    "proof, and agreement is not proof either: without a reference this tool "
    "cannot say which run is right.")


def _seconds(hours, minutes, seconds, millis):
    return (int(hours) * 3600 + int(minutes) * 60 + int(seconds)
            + int(millis) / (1000.0 if len(str(millis)) == 3 else 100.0))


def media_duration(path):
    """مدة الميديا من ffprobe بالثواني."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=120)
        return float(out.stdout.strip())
    except Exception:
        return 0.0


def read_cues(path):
    """(بداية، نهاية، نص) لكل كيو في الملف."""
    cues = []
    try:
        with open(path, encoding="utf-8-sig") as handle:
            text = handle.read()
    except OSError:
        return cues
    for match in CUE.finditer(text):
        groups = match.groups()
        start = _seconds(*groups[0:4])
        end = _seconds(*groups[4:8])
        tail = text[match.end():]
        lines = []
        for line in tail.splitlines():
            if not line.strip():
                if lines:
                    break
                continue
            lines.append(line)
        cues.append((start, end, " ".join(lines)))
    return cues


def measure(path, duration, gap_threshold=2.0):
    """أرقام الجدول الزمني، وكل واحد جنبه اللي مايقولهوش."""
    cues = read_cues(path)
    cues.sort()
    covered = 0.0
    gaps = []
    previous_end = None
    for start, end, _text in cues:
        if end > start:
            covered += end - start
        if previous_end is not None and start - previous_end > gap_threshold:
            gaps.append({"at": round(previous_end, 3),
                         "length": round(start - previous_end, 3)})
        previous_end = end if previous_end is None else max(previous_end, end)
    last_end = max([end for _s, end, _t in cues], default=0.0)
    chars = sum(len(text) for _s, _e, text in cues)
    return {
        "file": os.path.basename(path),
        "cues": len(cues),
        "chars": chars,
        "first_start": round(min([s for s, _e, _t in cues], default=0.0), 3),
        "last_end": round(last_end, 3),
        "media": round(duration, 3),
        "timeline_coverage_pct": round(
            (covered / duration * 100.0) if duration else 0.0, 1),
        "timeline_coverage_note": TIMELINE_NOTE,
        "uncovered_end": round(max(0.0, duration - last_end), 3),
        "uncovered_end_note": UNCOVERED_NOTE,
        "gaps": gaps,
        "gaps_note": GAPS_NOTE % {"gap": gap_threshold},
        "_cues": cues,
    }


def _windows(cues, duration, window=WINDOW_SECONDS):
    """نص كل نافذة: الكيو بينسب لنافذة بدايته."""
    count = max(1, int((duration + window - 1) // window) if duration else 1)
    buckets = ["" for _ in range(count)]
    for start, _end, text in cues:
        index = min(count - 1, max(0, int(start // window)))
        buckets[index] += " " + text
    return buckets


def char_rate(cues, duration, window=WINDOW_SECONDS, ratio=QUIET_RATIO):
    """معدل الحروف لكل نافذة مقابل وسيط الملف نفسه."""
    buckets = [len(part.strip()) for part in _windows(cues, duration, window)]
    filled = [value for value in buckets if value > 0]
    if not filled:
        return {"windows": len(buckets), "median_chars": 0, "flagged": [],
                "note": CHAR_RATE_NOTE % {"window": int(window)},
                "measured": False}
    ordered = sorted(filled)
    median = ordered[len(ordered) // 2]
    flagged = [{"at": round(index * window, 3), "chars": value,
                "share_of_median": round(value / median, 2) if median else None}
               for index, value in enumerate(buckets)
               if median and value < median * ratio]
    return {"windows": len(buckets), "median_chars": median,
            "flagged": flagged, "measured": True,
            "note": CHAR_RATE_NOTE % {"window": int(window)}}


def repetition(cues, run=REPEAT_RUN):
    """حلقات: توكنز متطابقة ورا بعض، وكيوهات متطابقة ورا بعض."""
    loops = []
    duplicates = []
    previous_text = None
    for start, _end, text in cues:
        tokens = [token for token in str(text or "").split() if token]
        streak = 1
        for index in range(1, len(tokens)):
            streak = streak + 1 if tokens[index] == tokens[index - 1] else 1
            if streak == run:
                loops.append({"at": round(start, 3), "token": tokens[index]})
        if previous_text is not None and tokens and tokens == previous_text:
            duplicates.append({"at": round(start, 3), "text": " ".join(tokens)[:80]})
        previous_text = tokens
    return {"repeated_tokens": loops, "duplicate_cues": duplicates,
            "note": REPETITION_NOTE % {"run": run}}


def confidence(srt_path):
    """جانب الثقة اللي التطبيق بيكتبه أصلًا: بنقراه، مش بنحسبه."""
    path = os.path.splitext(str(srt_path))[0] + ".confidence.json"
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {"found": False, "path": os.path.basename(path), "note": CONFIDENCE_NOTE}
    segments = data.get("segments") or []
    flagged = [{"index": item.get("index"), "start": item.get("start")}
               for item in segments if item.get("needs_review")][:10]
    return {"found": True, "path": os.path.basename(path),
            "total": data.get("total", len(segments)),
            "needs_review": data.get("needs_review", len(flagged)),
            "needs_review_ratio": data.get("needs_review_ratio"),
            "thresholds": data.get("thresholds"),
            "flagged": flagged,
            "note": CONFIDENCE_NOTE}


def cross_run(cues_a, cues_b, duration, window=WINDOW_SECONDS,
              ratio=SUSPICION_RATIO):
    """تشغيلين على نفس الصوت: نوافذ النص فيهم ما بتتشابهش = شك في الضياع."""
    left = _windows(cues_a, duration, window)
    right = _windows(cues_b, duration, window)
    count = max(len(left), len(right))
    disagreements = []
    compared = 0
    for index in range(count):
        a = (left[index] if index < len(left) else "").split()
        b = (right[index] if index < len(right) else "").split()
        if not a and not b:
            continue
        compared += 1
        common = sum(min(a.count(token), b.count(token)) for token in set(a))
        similarity = common / float(max(len(a), len(b), 1))
        if similarity < ratio:
            disagreements.append({"at": round(index * window, 3),
                                  "similarity": round(similarity, 2),
                                  "run1_chars": sum(len(t) for t in a),
                                  "run2_chars": sum(len(t) for t in b)})
    return {"windows_compared": compared, "disagreements": disagreements,
            "note": CROSS_RUN_NOTE}


def audit(media, srts, gap=2.0, rerun=None):
    duration = media_duration(media)
    stages = []
    for path in srts:
        stage = measure(path, duration, gap)
        cues = stage.pop("_cues")
        stage["diagnostics"] = {"char_rate": char_rate(cues, duration),
                                "repetition": repetition(cues),
                                "confidence": confidence(path)}
        if rerun and srts and path == srts[0]:
            stage["diagnostics"]["cross_run"] = cross_run(
                cues, read_cues(rerun), duration)
        stages.append(stage)
    return {"media_duration": round(duration, 3), "stages": stages}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Timeline coverage and loss diagnostics for subtitle stages. "
                    "Every percentage is printed with the sentence that says what "
                    "it measures and what it cannot see.")
    parser.add_argument("--media", required=True)
    parser.add_argument("--srt", action="append", default=[])
    parser.add_argument("--gap", type=float, default=2.0)
    parser.add_argument("--cross-run", dest="rerun", default=None,
                        help="a second SRT from another run over the same audio. "
                             "Without a reference this tool can only report "
                             "suspicion: it cannot say which run is right.")
    args = parser.parse_args(argv)
    report = audit(args.media, args.srt, args.gap, args.rerun)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
