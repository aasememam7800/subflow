# -*- coding: utf-8 -*-
"""Build one long file, 30 minutes or more, out of a set's own clips.

Set v1's `long` slot is six minutes: the first twelve Egyptian clips joined. Six
minutes catches a pipeline that stops after a few clips. It does not answer the
question the field evidence raised, which is whether a long file survives at a
larger model size, where memory grows with the length of the file.

This builds that longer file from audio and references the set already holds, so
the score is a word error rate against real reference text, not an impression.
It adds one clip under a new group (`long30`) and appends it to `manifest.json`.
It does not touch the clips set v1 froze: their reference files keep their
hashes, so `tools/measure.py --set` still verifies v1's lock before scoring.

    python tests/asr-eval/long_slot.py --set set-v1 --min-seconds 1860
"""
import argparse
import array
import json
import os
import sys
import wave

GAP = 0.30
GROUP = "long30"
NAME = "long30"
ORDER = ["egyptian", "msa", "english", "noise"]


def read_wav(path):
    with wave.open(path, "rb") as handle:
        if handle.getsampwidth() != 2 or handle.getnchannels() != 1:
            raise RuntimeError("%s is not 16-bit mono" % path)
        rate = handle.getframerate()
        samples = array.array("h")
        samples.frombytes(handle.readframes(handle.getnframes()))
    return rate, samples


def read_segments(path):
    segments = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 3:
                segments.append((int(parts[0]) / 1000.0, int(parts[1]) / 1000.0, parts[2]))
    return segments


def rank(clip):
    group = clip.get("group", "")
    return (ORDER.index(group) if group in ORDER else len(ORDER), clip["id"])


def main(argv=None):
    parser = argparse.ArgumentParser(description="One long file from a set's clips")
    parser.add_argument("--set", required=True, help="set folder holding manifest.json")
    parser.add_argument("--min-seconds", type=float, default=1860.0,
                        help="minimum length of the joined file, in seconds")
    args = parser.parse_args(argv)

    manifest_path = os.path.join(args.set, "manifest.json")
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    clips = [clip for clip in manifest["clips"] if clip.get("group") not in ("long", GROUP)]
    clips.sort(key=rank)
    if not clips:
        print("No clips in the set to join")
        return 2

    rate = None
    joined = array.array("h")
    segments = []
    cursor = 0.0
    used = []

    def append(clip):
        nonlocal rate, cursor
        clip_rate, samples = read_wav(os.path.join(args.set, clip["audio"]))
        if rate is None:
            rate = clip_rate
        if clip_rate != rate:
            print("  %s has a different sample rate, skipped" % clip["id"])
            return False
        for start, end, text in read_segments(os.path.join(args.set, clip["ref"])):
            segments.append((cursor + start, cursor + end, text))
        joined.extend(samples)
        cursor += len(samples) / float(rate)
        joined.extend(array.array("h", bytes(2 * int(GAP * rate))))
        cursor += GAP
        used.append(clip["id"])
        return True

    for clip in clips:
        append(clip)

    # One pass over the whole set is about 29 minutes; the Egyptian slot is
    # joined again from its start until the file clears the minimum.
    egyptian = sorted([clip for clip in clips if clip.get("group") == "egyptian"],
                      key=lambda clip: clip["id"])
    rounds = 0
    while cursor < args.min_seconds and egyptian and rounds < 3:
        for clip in egyptian:
            if cursor >= args.min_seconds:
                break
            append(clip)
        rounds += 1

    os.makedirs(os.path.join(args.set, "audio"), exist_ok=True)
    os.makedirs(os.path.join(args.set, "refs"), exist_ok=True)
    audio_path = os.path.join(args.set, "audio", NAME + ".wav")
    with wave.open(audio_path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(joined.tobytes())

    ref_path = os.path.join(args.set, "refs", NAME + ".txt")
    with open(ref_path, "w", encoding="utf-8", newline="\n") as handle:
        for start, end, text in segments:
            handle.write("%d\t%d\t%s\n" % (round(start * 1000), round(end * 1000), text))

    seconds = cursor
    words = sum(len(text.split()) for _s, _e, text in segments)
    manifest["clips"] = [clip for clip in manifest["clips"] if clip["id"] != NAME]
    manifest["clips"].append({
        "id": NAME, "audio": "audio/%s.wav" % NAME, "ref": "refs/%s.txt" % NAME,
        "seconds": round(seconds, 2), "words": words, "latin_words": 0,
        "group": GROUP, "subgroup": "set-joined", "language": "ar",
        "speaker": "13",
        "source": "set v1 clips joined with %.2f s of silence, the Egyptian slot "
                  "repeated until the file cleared %.0f s" % (GAP, args.min_seconds),
        "source_id": "set-v1",
    })
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=1)
    print("%s: %.1f s (%.1f min), %d segments, %d words, %d clips joined"
          % (NAME, seconds, seconds / 60.0, len(segments), words, len(used)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
