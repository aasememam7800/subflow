# -*- coding: utf-8 -*-
"""Build set v1 of the measurement set: five slots, one closed set.

The set is the thing every quality claim is measured on, so it is built by this
script and then frozen by a lock file of SHA-256 hashes. Changing a clip, a
reference line or the selection rules makes a different set: bump the version,
do not edit v1 in place. `--verify` re-hashes an existing folder against its lock
and says which file moved.

Slots, and why each one is here:

    egyptian   real Egyptian colloquial speech with English code-switching,
               30 clips, 13 speakers, exact turn boundaries. Built by make_set.py
               from ArzEn; this script only copies it in, so that set is reused
               and not rebuilt.
    msa        Modern Standard Arabic read news sentences, one speaker, from the
               Arabic Speech Corpus. Egyptian is not MSA and a set of one dialect
               says nothing about the other.
    english    read English sentences from LibriSpeech test-clean.
    noise      the same clips with background noise added at a fixed SNR: babble
               (other speakers from this set) and pink noise. Synthetic and
               deterministic, so it is reproducible; real street/cafe noise is
               still missing and is listed as a gap in SET.md.
    long       one six-minute file made from the first 12 Egyptian clips in
               sorted id order, to catch a pipeline that quietly stops partway through.

The audio and the reference text are written to --out and never belong in this
repository. Only this script, the lock format and the numbers go in.

    py -3.11 tests/asr-eval/build_set.py --out D:\\subflow-asr-eval\\set-v1 \\
        --egyptian D:\\subflow-asr-eval\\arzen\\out

    py -3.11 tests/asr-eval/build_set.py --verify D:\\subflow-asr-eval\\set-v1

Needs network access (two public corpora) and ffmpeg.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import wave

VERSION = "v1"
GAP = 0.30                       # silence between clips inside the long file

MSA_PARQUET = ("https://huggingface.co/datasets/MohamedRashad/"
               "common-voice-18-arabic/resolve/main/data/test-00000-of-00001.parquet")
EN_PARQUET = ("https://huggingface.co/datasets/hf-internal-testing/"
              "librispeech_asr_dummy/resolve/main/clean/validation-00000-of-00001.parquet")

LONG_CLIPS = 12                 # clips joined into the long file (~6 minutes)
MSA_CLIPS = 40
EN_CLIPS = 20
MSA_MIN_SECONDS, MSA_MAX_SECONDS, MSA_MIN_WORDS = 4.0, 20.0, 8
EN_MIN_SECONDS, EN_MIN_WORDS = 3.0, 5

# noise conditions: (id, kind, snr_db). Babble is a mix of other speakers from
# this set, so it is the noise a real room of people makes; pink noise is the
# steady hiss of a room or a fan.
NOISE_PLAN = [
    ("noise-babble-01", "babble", 10.0, "egyptian"),
    ("noise-babble-02", "babble", 10.0, "egyptian"),
    ("noise-pink-01", "pink", 5.0, "egyptian"),
    ("noise-pink-02", "pink", 5.0, "english"),
]

# ---------- helpers ----------

def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _exe(name):
    from shutil import which
    return which(name) or which(name + ".exe") or name


def ffmpeg_exe():
    return _exe("ffmpeg")


def to_wav(source_path, target_path):
    """Any audio -> 16 kHz mono PCM, which is what the set is stored as."""
    subprocess.check_call([ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-y",
                           "-i", source_path, "-ac", "1", "-ar", "16000",
                           "-c:a", "pcm_s16le", target_path])


def seconds_of(path):
    out = subprocess.check_output([_exe("ffprobe"),
                                   "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", path])
    return float(out.decode().strip())


def words(text):
    return len(str(text or "").split())


def latin_words(text):
    return sum(1 for word in str(text or "").split()
               if any("a" <= char.lower() <= "z" for char in word))


from speech_span import SILENCE_NOISE, SILENCE_MIN, speech_span  # noqa: E402


def write_reference(path, segments, audio=None):
    """start_ms<TAB>end_ms<TAB>text, the format tools/measure.py reads.

    When the clip file is given, the segments are cut to the speech inside it. A
    reference that starts at the file's first sample scores the clip's own lead-in
    silence as lateness - +454 ms on the msa slot before this - and a reference that
    stops at the last sample scores the trailing silence as an early cue. The audio
    bytes are never touched; only where the reference says the speech is.
    """
    if audio:
        onset, tail = speech_span(audio, seconds_of(audio))
        trimmed = []
        for start, end, text in segments:
            start, end = max(start, onset), min(end, tail)
            if end - start > 0.01:
                trimmed.append((start, end, text))
        # When the clip was given, the trimmed list is the answer even when it is
        # empty: a segment that lies entirely in silence has no words in it, and
        # writing it unchanged would put the reference where nobody spoke. The
        # caller counts words from the manifest, so an empty reference shows up
        # there rather than passing as a clip with speech.
        segments = trimmed
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for start, end, text in segments:
            handle.write("%d\t%d\t%s\n" % (round(start * 1000), round(end * 1000), text))


def read_wav(path):
    with wave.open(path, "rb") as handle:
        if handle.getsampwidth() != 2 or handle.getnchannels() != 1:
            raise RuntimeError("%s is not 16-bit mono" % path)
        rate = handle.getframerate()
        import array
        samples = array.array("h")
        samples.frombytes(handle.readframes(handle.getnframes()))
    return rate, samples


def write_wav(path, rate, samples):
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(samples.tobytes())


# ---------- slots ----------

def slot_egyptian(source_dir, out_dir, manifest):
    """Copy the private ArzEn set in unchanged; it is already measured and known."""
    if not source_dir or not os.path.isdir(source_dir):
        print("  egyptian: no --egyptian folder, slot skipped")
        return
    source_manifest = os.path.join(source_dir, "manifest.json")
    groups = {}
    if os.path.exists(source_manifest):
        with open(source_manifest, encoding="utf-8") as handle:
            for clip in json.load(handle).get("clips", []):
                groups[clip["id"]] = clip.get("group", "")
    names = sorted(name[:-4] for name in os.listdir(os.path.join(source_dir, "refs"))
                   if name.endswith(".txt"))
    for name in names:
        audio = os.path.join(source_dir, "audio", name + ".wav")
        ref = os.path.join(source_dir, "refs", name + ".txt")
        if not (os.path.exists(audio) and os.path.exists(ref)):
            print("  egyptian: %s is incomplete, skipped" % name)
            continue
        target_audio = os.path.join(out_dir, "audio", name + ".wav")
        to_wav(audio, target_audio)
        with open(ref, encoding="utf-8") as handle:
            segments = handle.read()
        with open(os.path.join(out_dir, "refs", name + ".txt"), "w",
                  encoding="utf-8", newline="\n") as handle:
            handle.write(segments)
        words_in_ref = sum(words(line.split("\t")[2]) for line in segments.splitlines()
                           if line.count("\t") >= 2)
        manifest.append({
            "id": name, "audio": "audio/%s.wav" % name, "ref": "refs/%s.txt" % name,
            "seconds": round(seconds_of(target_audio), 2), "words": words_in_ref,
            "latin_words": sum(latin_words(line.split("\t")[2])
                               for line in segments.splitlines() if line.count("\t") >= 2),
            "group": "egyptian",
            "subgroup": groups.get(name, ""),
            "language": "ar",
            "speaker": name.split("-")[-1],
            "source": "ArzEn Speech Corpus v1.0 (Hamed et al., LREC 2020), "
                      "via marioraafat10/arzen-clean b0ae14b, CC BY-SA 4.0",
            "source_id": name,
        })
    print("  egyptian: %d clips" % len([c for c in manifest if c["group"] == "egyptian"]))


def _read_parquet_rows(url, cache_dir):
    """Download a parquet once, return its rows as dicts."""
    import urllib.request
    import pyarrow.parquet as parquet
    name = url.rsplit("/", 1)[-1]
    local = os.path.join(cache_dir, name)
    if not os.path.exists(local):
        print("  downloading %s" % name)
        urllib.request.urlretrieve(url, local)
    table = parquet.read_table(local)
    return table.to_pylist()


def _clip_from_bytes(payload, target_audio, cache_dir):
    """Audio bytes (wav or flac) -> 16 kHz mono wav."""
    handle = tempfile.NamedTemporaryFile(delete=False, dir=cache_dir, suffix=".bin")
    try:
        handle.write(payload)
        handle.close()
        to_wav(handle.name, target_audio)
    finally:
        os.unlink(handle.name)


def _download(url, cache_dir):
    """Fetch a file once, into the cache; returns the local path."""
    import urllib.request
    name = url.rsplit("/", 1)[-1]
    local = os.path.join(cache_dir, name)
    if not os.path.exists(local):
        print("  downloading %s" % name)
        urllib.request.urlretrieve(url, local)
    return local


def _rows(url, cache_dir, batch=8):
    """Yield parquet rows in small batches, so a 300 MB file never has to fit in RAM."""
    import pyarrow.parquet as parquet
    path = _download(url, cache_dir)
    reader = parquet.ParquetFile(path)
    for batch_rows in reader.iter_batches(batch_size=batch):
        for row in batch_rows.to_pylist():
            yield row


def slot_msa(cache_dir, out_dir, manifest):
    """Modern Standard Arabic read sentences, one segment per clip.

    The text comes from Common Voice, which is written in Arabic script by
    native readers, so the reference is the sentence as written and no
    transliteration has to be undone. Rows voted down are skipped: a wrong
    reference line is worse than one clip fewer.
    """
    taken = 0
    for row in _rows(MSA_PARQUET, cache_dir):
        if taken >= MSA_CLIPS:
            break
        audio = row.get("audio") or {}
        payload = audio.get("bytes")
        text = " ".join(str(row.get("sentence") or "").split())
        if not payload or words(text) < MSA_MIN_WORDS:
            continue
        if int(row.get("down_votes") or 0) > 0 or int(row.get("up_votes") or 0) < 1:
            continue
        name = "msa-%02d" % (taken + 1)
        target_audio = os.path.join(out_dir, "audio", name + ".wav")
        _clip_from_bytes(payload, target_audio, cache_dir)
        length = seconds_of(target_audio)
        if not (MSA_MIN_SECONDS <= length <= MSA_MAX_SECONDS):
            os.unlink(target_audio)
            continue
        write_reference(os.path.join(out_dir, "refs", name + ".txt"),
                        [(0.0, length, text)], audio=target_audio)
        manifest.append({
            "id": name, "audio": "audio/%s.wav" % name, "ref": "refs/%s.txt" % name,
            "seconds": round(length, 2), "words": words(text), "latin_words": latin_words(text),
            "group": "msa", "subgroup": "read-sentence", "language": "ar",
            "speaker": str(row.get("client_id") or "")[:8],
            "source": "Mozilla Common Voice 18 Arabic (test split) via "
                      "MohamedRashad/common-voice-18-arabic, CC0 1.0",
            "source_id": str(row.get("path") or ""),
        })
        taken += 1
    print("  msa: %d clips" % taken)


def slot_english(cache_dir, out_dir, manifest):
    """Read English sentences; one segment per clip."""
    rows = _read_parquet_rows(EN_PARQUET, cache_dir)
    rows.sort(key=lambda row: str(row.get("id") or ""))
    taken = 0
    for row in rows:
        if taken >= EN_CLIPS:
            break
        audio = row.get("audio") or {}
        payload = audio.get("bytes")
        text = " ".join(str(row.get("text") or "").split())
        if not payload or words(text) < EN_MIN_WORDS:
            continue
        name = "en-%02d" % (taken + 1)
        target_audio = os.path.join(out_dir, "audio", name + ".wav")
        _clip_from_bytes(payload, target_audio, cache_dir)
        length = seconds_of(target_audio)
        if length < EN_MIN_SECONDS:
            os.unlink(target_audio)
            continue
        write_reference(os.path.join(out_dir, "refs", name + ".txt"),
                        [(0.0, length, text)], audio=target_audio)
        manifest.append({
            "id": name, "audio": "audio/%s.wav" % name, "ref": "refs/%s.txt" % name,
            "seconds": round(length, 2), "words": words(text), "latin_words": latin_words(text),
            "group": "english", "subgroup": "read", "language": "en",
            "speaker": str(row.get("speaker_id") or ""),
            "source": "LibriSpeech test-clean subset "
                      "(hf-internal-testing/librispeech_asr_dummy), CC BY 4.0",
            "source_id": str(row.get("id") or ""),
        })
        taken += 1
    print("  english: %d clips" % taken)


def _rms(samples):
    total = 0.0
    for value in samples:
        total += float(value) * float(value)
    return (total / max(1, len(samples))) ** 0.5


def _scale(samples, factor):
    import array
    out = array.array("h", bytes(2 * len(samples)))
    for index, value in enumerate(samples):
        scaled = int(round(value * factor))
        out[index] = 32767 if scaled > 32767 else (-32768 if scaled < -32768 else scaled)
    return out


def _mix(a, b):
    """Add two equally long sample arrays, clipping at the ends."""
    import array
    length = min(len(a), len(b))
    out = array.array("h", bytes(2 * length))
    for index in range(length):
        value = a[index] + b[index]
        out[index] = 32767 if value > 32767 else (-32768 if value < -32768 else value)
    return out


def _pink_noise(rate, length, seed=20261218):
    """Deterministic pink-ish noise: a sum of octave-spaced sines with random phases.

    Not a physical noise model. It is steady, broadband-ish, and identical on
    every machine, which is what a reference condition needs.
    """
    import array
    import math
    import random
    generator = random.Random(seed)
    partials = []
    octave = 40.0
    while octave < rate / 2.0:
        partials.append((octave, generator.uniform(0.0, 2.0 * math.pi), 1.0 / (octave ** 0.5)))
        octave *= 2.0
    out = array.array("h", bytes(2 * length))
    scale = 3000.0 / max(1e-9, sum(weight for _f, _p, weight in partials)) * 8.0
    for index in range(length):
        moment = index / float(rate)
        value = 0.0
        for frequency, phase, weight in partials:
            value += weight * math.sin(2.0 * math.pi * frequency * moment + phase)
        out[index] = max(-32768, min(32767, int(value * scale)))
    return out


def slot_noise(out_dir, manifest, seed=20261218):
    """Add babble or pink noise to a clip at a fixed SNR, keeping its reference."""
    by_group = {}
    for clip in manifest:
        by_group.setdefault(clip["group"], []).append(clip)
    rate = None
    for index, (name, kind, snr_db, group) in enumerate(NOISE_PLAN):
        sources = [clip for clip in by_group.get(group, []) if clip["id"] != name]
        if len(sources) < 2:
            print("  noise: no %s clips to build %s from" % (group, name))
            continue
        base = sources[index % len(sources)]
        rate, clean = read_wav(os.path.join(out_dir, base["audio"]))
        if kind == "babble":
            parts = [read_wav(os.path.join(out_dir, clip["audio"]))[1]
                     for clip in sources[1:4]]
            noise = parts[0]
            for part in parts[1:]:
                noise = _mix(noise, part)
        else:
            noise = _pink_noise(rate, len(clean), seed)
        clean_rms = _rms(clean)
        noise_rms = _rms(noise[:len(clean)]) or 1.0
        wanted = clean_rms / (10.0 ** (snr_db / 20.0))
        mixed = _mix(clean, _scale(noise[:len(clean)], wanted / noise_rms))
        target_audio = os.path.join(out_dir, "audio", name + ".wav")
        write_wav(target_audio, rate, mixed)
        # the reference does not change: the speech is in the same place
        with open(os.path.join(out_dir, base["ref"]), encoding="utf-8") as handle:
            segments = handle.read()
        with open(os.path.join(out_dir, "refs", name + ".txt"), "w",
                  encoding="utf-8", newline="\n") as handle:
            handle.write(segments)
        manifest.append({
            "id": name, "audio": "audio/%s.wav" % name, "ref": "refs/%s.txt" % name,
            "seconds": round(seconds_of(target_audio), 2), "words": base["words"],
            "latin_words": base["latin_words"], "group": "noise",
            "language": base.get("language", "ar"),
            "subgroup": "%s-%ddb" % (kind, int(snr_db)),
            "speaker": base["speaker"],
            "source": "derived from %s plus %s at %d dB SNR"
                      % (base["source"], kind, int(snr_db)),
            "source_id": base["id"],
        })
        print("  noise: %s from %s (%s, %d dB)" % (name, base["id"], kind, int(snr_db)))


def slot_long(out_dir, manifest):
    """One long file made from the first 12 Egyptian clips in sorted id order."""
    egyptian = [clip for clip in manifest if clip["group"] == "egyptian"]
    if not egyptian:
        print("  long: no egyptian clips, slot skipped")
        return
    egyptian.sort(key=lambda clip: clip["id"])
    egyptian = egyptian[:LONG_CLIPS]
    import array
    rate = None
    joined = None
    segments = []
    cursor = 0.0
    for clip in egyptian:
        clip_rate, samples = read_wav(os.path.join(out_dir, clip["audio"]))
        if rate is None:
            rate = clip_rate
            joined = array.array("h", bytes(0))
        if clip_rate != rate:
            print("  long: %s has a different sample rate, skipped" % clip["id"])
            continue
        with open(os.path.join(out_dir, clip["ref"]), encoding="utf-8") as handle:
            for line in handle:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 3:
                    segments.append((cursor + int(parts[0]) / 1000.0,
                                     cursor + int(parts[1]) / 1000.0, parts[2]))
        joined.extend(samples)
        cursor += len(samples) / float(rate)
        joined.extend(array.array("h", bytes(2 * int(GAP * rate))))
        cursor += GAP
    target_audio = os.path.join(out_dir, "audio", "long-01.wav")
    write_wav(target_audio, rate, joined)
    write_reference(os.path.join(out_dir, "refs", "long-01.txt"), segments)
    manifest.append({
        "id": "long-01", "audio": "audio/long-01.wav", "ref": "refs/long-01.txt",
        "seconds": round(seconds_of(target_audio), 2),
        "words": sum(words(text) for _s, _e, text in segments),
        "latin_words": sum(latin_words(text) for _s, _e, text in segments),
        "group": "long", "subgroup": "egyptian-concatenated", "language": "ar",
        "speaker": "13",
        "source": "the Egyptian slot joined with %.2f s of silence" % GAP,
        "source_id": "egyptian",
    })
    print("  long: 1 file, %.1f s, %d segments" % (seconds_of(target_audio), len(segments)))


# ---------- lock ----------

def ffmpeg_provenance():
    """The pinned decoder's identity, read from the binary that made these bytes.

    The lock carries it for the same reason the checked-in lock does: a set is a
    decode, and a byte hash means nothing without the decoder that produced it.
    It is read here rather than stamped on afterwards so that a lock the builder
    writes and the lock committed in the repository have the same shape by
    construction - the gate compares the two objects, and a field that only one
    side has would make every slot refuse for a reason that is not content.
    """
    import release_gate
    return release_gate.read_ffmpeg_provenance(ffmpeg_exe())


def write_lock(out_dir, manifest, path, provenance=None):
    """Freeze the set: a hash per file, the rules that made it, and the decoder."""
    if provenance is None:
        provenance = ffmpeg_provenance()
    files = {}
    for clip in manifest:
        for key in ("audio", "ref"):
            relative = clip[key]
            files[relative] = {"sha256": sha256_file(os.path.join(out_dir, relative)),
                               "bytes": os.path.getsize(os.path.join(out_dir, relative))}
    by_group = {}
    for clip in manifest:
        group = by_group.setdefault(clip["group"], {"clips": 0, "seconds": 0.0, "words": 0})
        group["clips"] += 1
        group["seconds"] = round(group["seconds"] + clip["seconds"], 1)
        group["words"] += clip["words"]
    lock = {
        "set": VERSION,
        "ffmpeg": {"version": provenance["version"],
                   "sha256": provenance["sha256"]},
        "rules": {
            "msa_clips": MSA_CLIPS, "english_clips": EN_CLIPS,
            "msa_seconds": [MSA_MIN_SECONDS, MSA_MAX_SECONDS],
            "msa_min_words": MSA_MIN_WORDS, "english_min_seconds": EN_MIN_SECONDS,
            "english_min_words": EN_MIN_WORDS,
            "noise_plan": [[name, kind, snr, group] for name, kind, snr, group in NOISE_PLAN],
            "long_gap_seconds": GAP, "long_clips": LONG_CLIPS,
            "sources": {"msa": MSA_PARQUET, "english": EN_PARQUET},
        },
        "totals": {"clips": len(manifest),
                   "seconds": round(sum(clip["seconds"] for clip in manifest), 1),
                   "words": sum(clip["words"] for clip in manifest),
                   "groups": by_group},
        "files": files,
    }
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(lock, handle, ensure_ascii=False, indent=1, sort_keys=True)
    print("wrote %s (%d files, %d clips, %.1f s)"
          % (path, len(files), lock["totals"]["clips"], lock["totals"]["seconds"]))
    return lock


def verify(folder):
    """Re-hash a set folder against its lock. Non-zero exit means it moved."""
    lock_path = os.path.join(folder, "set-%s.lock.json" % VERSION)
    if not os.path.exists(lock_path):
        print("No lock at " + lock_path)
        return 2
    with open(lock_path, encoding="utf-8") as handle:
        lock = json.load(handle)
    problems = 0
    for relative, expected in sorted(lock["files"].items()):
        path = os.path.join(folder, relative)
        if not os.path.exists(path):
            print("  MISSING  " + relative)
            problems += 1
            continue
        actual = sha256_file(path)
        if actual != expected["sha256"]:
            print("  CHANGED  %s (lock %s, now %s)"
                  % (relative, expected["sha256"][:12], actual[:12]))
            problems += 1
    extra = []
    for kind in ("audio", "refs"):
        root = os.path.join(folder, kind)
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            relative = "%s/%s" % (kind, name)
            if relative not in lock["files"]:
                extra.append(relative)
    for relative in extra:
        print("  EXTRA    " + relative)
    print("%d files checked, %d changed or missing, %d extra"
          % (len(lock["files"]), problems, len(extra)))
    return 0 if not problems and not extra else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build or verify set %s" % VERSION)
    parser.add_argument("--out", default="", help="folder to build the set in")
    parser.add_argument("--egyptian", default="",
                        help="folder holding make_set.py's out/ (audio, refs, manifest.json)")
    parser.add_argument("--cache", default="", help="download cache folder")
    parser.add_argument("--verify", default="", help="verify an existing set folder")
    parser.add_argument("--slots", default="egyptian,msa,english,noise,long")
    args = parser.parse_args(argv)

    if args.verify:
        return verify(args.verify)
    if not args.out:
        parser.error("--out is required to build, or --verify to check")

    out_dir = os.path.abspath(args.out)
    cache_dir = os.path.abspath(args.cache or os.path.join(out_dir, "..", "src"))
    os.makedirs(os.path.join(out_dir, "audio"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "refs"), exist_ok=True)
    os.makedirs(cache_dir, exist_ok=True)
    wanted = [name.strip() for name in str(args.slots).split(",") if name.strip()]

    manifest = []
    if "egyptian" in wanted:
        slot_egyptian(args.egyptian, out_dir, manifest)
    if "msa" in wanted:
        slot_msa(cache_dir, out_dir, manifest)
    if "english" in wanted:
        slot_english(cache_dir, out_dir, manifest)
    if "noise" in wanted:
        slot_noise(out_dir, manifest)
    if "long" in wanted:
        slot_long(out_dir, manifest)

    if not manifest:
        print("Nothing was built. Check --egyptian and the network.")
        return 2
    manifest.sort(key=lambda clip: (clip["group"], clip["id"]))
    payload = {"set": VERSION, "clips": manifest}
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8",
              newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
    write_lock(out_dir, manifest, os.path.join(out_dir, "set-%s.lock.json" % VERSION))
    return 0


if __name__ == "__main__":
    sys.exit(main())
