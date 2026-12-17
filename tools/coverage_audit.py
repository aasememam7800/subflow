# -*- coding: utf-8 -*-
"""قياس تغطية الترجمة للمدة: فين بالظبط بيتوه من الفيديو.

بياخد ملف ميديا وملف SRT (أو أكتر، واحد لكل مرحلة) وبيطلع أرقام مش أحكام:
مدة الميديا، آخر كيو بيخلص امتى، الثواني اللي مش متغطية، كل فجوة أطول من
حد معيّن، وعدد الكيوهات والحروف في كل مرحلة.

    python tools/coverage_audit.py --media in.mp4 --srt asr.srt translated.srt
"""
import argparse
import json
import os
import re
import subprocess
import sys

CUE = re.compile(
    r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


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
        "uncovered_end": round(max(0.0, duration - last_end), 3),
        "coverage": round((covered / duration * 100.0) if duration else 0.0, 1),
        "gaps": gaps,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--media", required=True)
    parser.add_argument("--srt", action="append", default=[])
    parser.add_argument("--gap", type=float, default=2.0)
    args = parser.parse_args(argv)
    duration = media_duration(args.media)
    report = {"media_duration": round(duration, 3),
              "stages": [measure(path, duration, args.gap) for path in args.srt]}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
