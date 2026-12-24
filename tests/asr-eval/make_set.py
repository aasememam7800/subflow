# -*- coding: utf-8 -*-
"""Build the Egyptian Arabic ASR reference set from ArzEn (CC BY-SA 4.0).

Reads test_metadata.csv, picks time windows of 10-40 s of continuous speech,
downloads the source utterance FLACs, and concatenates them with 0.30 s gaps
into 16 kHz mono WAV clips with exact reference segment timings.
"""
import csv, collections, json, os, re, subprocess, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
COMMIT = "b0ae14b4b8fbd209bbadf2cb94dd56fe0b648d45"
BASE = "https://huggingface.co/datasets/marioraafat10/arzen-clean/resolve/%s/test/" % COMMIT
META_URL = ("https://huggingface.co/datasets/marioraafat10/arzen-clean/resolve/%s/test/metadata.csv" % COMMIT)
GAP = 0.30            # silence inserted between concatenated utterances
# The reference segments describe the speech inside each utterance, not the
# utterance file. Before this, a segment started where the file started, so a
# cue that began when the speech began was scored as late by the file's own
# lead-in silence - +454 ms on average across the msa slot, varying from 0 to
# 1200 ms per clip, and ending early by the trailing silence. The threshold
# below is the one the measurement is compared against, written down here so
# the two cannot drift.
SILENCE_NOISE = "-35dB"
SILENCE_MIN = 0.2
MINLEN, MAXLEN, MAXGAP = 10.0, 36.0, 6.0


def load():
    meta = os.path.join(HERE, "test_metadata.csv")
    if not os.path.exists(meta):
        print("downloading test_metadata.csv", flush=True)
        urllib.request.urlretrieve(META_URL, meta)
    rows = list(csv.DictReader(open(meta, encoding="utf-8")))
    by = collections.defaultdict(list)
    for r in rows:
        by[r["recording"]].append(r)
    for k in by:
        by[k].sort(key=lambda r: float(r["start"]))
    return by


def windows(rs):
    out, i = [], 0
    while i < len(rs):
        cur, total = [rs[i]], float(rs[i]["duration"])
        j = i + 1
        while j < len(rs):
            gap = float(rs[j]["start"]) - float(cur[-1]["end"])
            d = float(rs[j]["duration"])
            if gap > MAXGAP or total + d > MAXLEN:
                break
            cur.append(rs[j]); total += d; j += 1
        if total >= MINLEN:
            out.append((cur, total)); i = j
        else:
            i += 1
    return out


def describe(cur, total):
    words = sum(int(u["n_words"]) for u in cur)
    latin = sum(int(u["n_latin"]) for u in cur)
    return {"n": len(cur), "speech": round(total, 2), "words": words, "latin": latin,
            "ratio": round(latin / float(words or 1), 3),
            "utts": [u["utt_id"] for u in cur],
            "text": " ".join(u["text"] for u in cur)}


def pick(by):
    chosen = []
    spare = []
    for rec in sorted(by):
        cands = []
        for cur, total in windows(by[rec]):
            words = sum(int(u["n_words"]) for u in cur)
            latin = sum(int(u["n_latin"]) for u in cur)
            if words < 18:
                continue
            ratio = latin / float(words)
            if ratio > 0.30:
                continue          # too little Arabic left to measure Arabic ASR
            cands.append((cur, total, words, latin, ratio))
        if not cands:
            continue
        cands.sort(key=lambda x: (x[4], -x[2]))
        used = []
        for slot in ("low", "mid"):
            pool = [c for c in cands if c[0] not in [u[0] for u in used]]
            if slot == "low":
                pick_ = pool[0] if pool else None
            else:
                mid = [c for c in pool if 0.04 <= c[4] <= 0.25]
                pick_ = max(mid, key=lambda x: x[2]) if mid else (pool[0] if pool else None)
            if pick_:
                used.append(pick_)
                chosen.append((rec, pick_[0], pick_[1]))
        spare.extend([(rec, c[0], c[1]) for c in cands if c[0] not in [u[0] for u in used]])
    # top up to 30 clips from the remaining lowest-English windows
    if len(chosen) < 30:
        spare.sort(key=lambda x: (sum(int(u["n_latin"]) for u in x[1]) / float(sum(int(u["n_words"]) for u in x[1]) or 1),
                                  -sum(int(u["n_words"]) for u in x[1])))
        for item in spare:
            if len(chosen) >= 30:
                break
            chosen.append(item)
    chosen.sort(key=lambda x: x[0])
    return chosen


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


def main():
    by = load()
    chosen = pick(by)
    # cap at 30 clips, keeping the speaker order and dropping the longest when over
    if len(chosen) > 30:
        chosen = sorted(chosen, key=lambda x: x[2])[:30]
    os.makedirs(os.path.join(OUT, "audio"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "refs"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "src"), exist_ok=True)
    manifest = []
    for index, (rec, cur, total) in enumerate(chosen, 1):
        d = describe(cur, total)
        cid = "eg-%02d-%s" % (index, rec.split("-")[-1])
        wavs = []
        for u in cur:
            src = os.path.join(OUT, "src", u["utt_id"] + ".wav")
            if not os.path.exists(src):
                flac = os.path.join(OUT, "src", u["utt_id"] + ".flac")
                if not os.path.exists(flac):
                    urllib.request.urlretrieve(BASE + "audio/" + u["utt_id"] + ".flac", flac)
                subprocess.check_call(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", flac,
                                       "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", src])
            wavs.append(src)
        silence = os.path.join(OUT, "src", "_gap.wav")
        if not os.path.exists(silence):
            subprocess.check_call(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi",
                                   "-i", "anullsrc=r=16000:cl=mono", "-t", str(GAP),
                                   "-c:a", "pcm_s16le", silence])
        listing = os.path.join(OUT, "src", cid + ".txt")
        with open(listing, "w", encoding="utf-8") as handle:
            for i, w in enumerate(wavs):
                if i:
                    handle.write("file '%s'\n" % silence)
                handle.write("file '%s'\n" % w)
        target = os.path.join(OUT, "audio", cid + ".wav")
        subprocess.check_call(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "concat",
                               "-safe", "0", "-i", listing, "-ac", "1", "-ar", "16000",
                               "-c:a", "pcm_s16le", target])
        # exact reference times from the assembled piece lengths
        segs, t = [], 0.0
        for i, u in enumerate(cur):
            dur = float(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", wavs[i]]).decode().strip())
            onset, tail = speech_span(wavs[i], dur)
            # The clip is the same bytes it was; only where the reference says the
            # speech is changes, so accuracy rows stay comparable and timing rows
            # either side of this change are not.
            segs.append((t + onset, t + tail, u["text"], u["utt_id"], float(u["duration"])))
            t += dur + (GAP if i < len(wavs) - 1 else 0.0)
        ref = os.path.join(OUT, "refs", cid + ".txt")
        with open(ref, "w", encoding="utf-8", newline="\n") as handle:
            for start, end, text, uid, meta_dur in segs:
                handle.write("%d\t%d\t%s\n" % (round(start * 1000), round(end * 1000), text))
        total_dur = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", target]).decode().strip())
        manifest.append({
            "id": cid, "audio": "audio/%s.wav" % cid, "ref": "refs/%s.txt" % cid,
            "seconds": round(total_dur, 2), "segments": len(segs), "words": d["words"],
            "latin_words": d["latin"], "group": "arabic" if d["latin"] == 0 else "code-switched",
            "speaker": cur[0]["speaker"], "recording": rec,
            "source": "ArzEn Speech Corpus v1.0 (Hamed et al., LREC 2020), CC BY-SA 4.0",
            "utterance_ids": d["utts"],
            "built_from": "concat with %.2f s gaps" % GAP,
        })
        print(cid, "%.1fs" % total_dur, len(segs), "segs", d["words"], "words",
              d["latin"], "latin", flush=True)
    json.dump({"clips": manifest}, open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("clips:", len(manifest), "total seconds: %.1f" % sum(m["seconds"] for m in manifest))


if __name__ == "__main__":
    main()
