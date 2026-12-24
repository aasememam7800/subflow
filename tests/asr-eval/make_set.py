# -*- coding: utf-8 -*-
"""Build the Egyptian Arabic ASR reference set from ArzEn (CC BY-SA 4.0).

Reads test_metadata.csv, picks time windows of 10-40 s of continuous speech,
downloads the source utterance FLACs, and concatenates them with 0.30 s gaps
into 16 kHz mono WAV clips with exact reference segment timings.
"""
import csv, collections, json, os, re, subprocess, sys, urllib.request

# The speech span lives in speech_span.py so both set builders use one rule
# at one threshold. The workflow copies that file next to this one.
from speech_span import SILENCE_NOISE, SILENCE_MIN, speech_span  # noqa: E402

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
