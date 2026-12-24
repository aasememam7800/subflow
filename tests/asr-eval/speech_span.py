# -*- coding: utf-8 -*-
"""Where the speech is inside a clip file, shared by every set builder.

The reference has to describe the speech, not the file. A clip whose own lead-in
silence is inside its reference segment makes every cue look late by that much,
and the number is the clip's silence rather than the model's timing. Two builders
write references - make_set.py for the Egyptian clips and build_set.py for the
other slots - so the rule lives here, once, at one threshold, and both import it.
"""
import re
import subprocess

SILENCE_NOISE = "-35dB"
SILENCE_MIN = 0.2


def speech_span(path, duration):
    """Where the speech starts and stops inside one utterance file.

    silencedetect at the threshold this module records, so the reference and any
    later check agree by construction. Returns (0, duration) when the file has no
    detectable silence at either end, which is also what happens when ffmpeg
    cannot read it - the full span is the old behaviour, and it is the safe
    fallback rather than a guess in the middle.
    """
    try:
        done = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-i", path,
             "-af", "silencedetect=noise=%s:d=%s" % (SILENCE_NOISE, SILENCE_MIN),
             "-f", "null", "-"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except OSError:
        return 0.0, duration
    text = (done.stderr or b"").decode("utf-8", "replace")
    starts = [float(v) for v in re.findall(r"silence_start: (-?[0-9.]+)", text)]
    ends = [float(v) for v in re.findall(r"silence_end: (-?[0-9.]+)", text)]
    # A leading silence starts at the file's beginning; a trailing one ends at the
    # file's end, or has no end at all because the file stops inside it.
    onset = 0.0
    if starts and starts[0] <= 0.001 and ends:
        onset = ends[0]
    tail = duration
    if starts:
        last_start = starts[-1]
        last_end = ends[-1] if len(ends) >= len(starts) else None
        if last_end is None or last_end >= duration - 0.05:
            tail = last_start
    if tail - onset <= 0.2:
        return 0.0, duration
    return onset, tail

