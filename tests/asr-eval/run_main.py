# -*- coding: utf-8 -*-
"""Run set v1 through the app's default transcription path, without the GUI.

The numbers in RESULTS-v1.md come from this script, and it is here so anyone can
produce the same numbers again on any machine - a Linux box or CI included -
without opening SubFlow and clicking through 95 files.

It is deliberately not a second implementation of the pipeline. The decoding
settings are the app's defaults (small model, int8 on the CPU, beam 5, VAD on,
word timestamps on, no denoise, no reading pass, no skip-silence), and the cue
building and the confidence report are the app's own functions, imported from
`subtitles.py` and `qc.py`. The only line that is copied rather than imported is
`build_srt`, because `video_clean.py` imports tkinter at module level and cannot
be imported without a display; a test keeps the two byte-identical.

    py -3.11 tests/asr-eval/run_main.py --set D:\\subflow-asr-eval\\set-v1 \\
        --out D:\\subflow-asr-eval\\run-main-small

The audio is extracted the way the app extracts it (44.1 kHz stereo, then
faster-whisper resamples), so the signal the model sees is the same signal it
sees in the app.
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import qc          # noqa: E402
import subtitles   # noqa: E402

# الحجم اللي الموديل بيقوله عن عدد قنوات المِل، والـ80 هو اللي بيتحسب لما الموديل
# ما يقولش حاجة: Systran/faster-whisper-small مش بيبعت preprocessor_config.json
# خالص، فـ80 صح له. large-v3 بيبعته وفيه 128، ولما الاستخراج اتبنى بـ80 على
# موديل عايز 128، الترميز بيرمي ValueError على شكل المدخل - وده اللي وقف تشغيل
# large-v3. القاعدة هنا إن الاستخراج يتبع إعداد الموديل نفسه، لكل موديل، مش
# قايمة أسماء.
DEFAULT_FEATURE_SIZE = 80
PREPROCESSOR_CONFIG = "preprocessor_config.json"


def declared_feature_size(model_dir):
    """عدد قنوات المِل اللي الموديل بيعلنه، أو 80 لما ما يعلنش."""
    path = os.path.join(str(model_dir or ""), PREPROCESSOR_CONFIG)
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle).get("feature_size")
    except (OSError, ValueError):
        return DEFAULT_FEATURE_SIZE
    try:
        size = int(value)
    except (TypeError, ValueError):
        return DEFAULT_FEATURE_SIZE
    return size if size > 0 else DEFAULT_FEATURE_SIZE


def load_model(model_dir, device="cpu", compute_type=None):
    """الموديل، والاستخراج مبني على الحجم اللي الموديل نفسه بيقوله."""
    from faster_whisper import WhisperModel
    from faster_whisper.feature_extractor import FeatureExtractor
    model = WhisperModel(model_dir, device=device,
                         compute_type=compute_type or COMPUTE_TYPE)
    declared = declared_feature_size(model_dir)
    extractor = getattr(model, "feature_extractor", None)
    actual = getattr(extractor, "feature_size", None)
    if actual != declared:
        # faster-whisper 1.2.1 بيقرا الملف بنفسه؛ الحالة دي معناها إنه ما قدرش
        # يقراه أو ما استخدمش القيمة، والاستخراج لازم يتبع الموديل في الحالتين.
        print("feature size: the model declares %d, the extractor was built with %s - "
              "rebuilding the extractor with %d" % (declared, actual, declared), flush=True)
        model.feature_extractor = FeatureExtractor(feature_size=declared)
    return model


QUALITY = "small"          # the app's default (video_clean.load_settings)
COMPUTE_TYPE = "int8"      # timing=fast on the CPU, the app's default
BEAM_SIZE = 5
LANGUAGE_OVERRIDE = {"ar": "ar", "en": "en"}


def srt_time(seconds):
    """Same as video_clean.srt_time."""
    if seconds < 0:
        seconds = 0
    total = int(round(seconds * 1000))
    hours, total = divmod(total, 3600000)
    minutes, total = divmod(total, 60000)
    secs, millis = divmod(total, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def build_srt(rows):
    """Byte-identical to video_clean.build_srt; see tests/test_asr_eval_set.py."""
    blocks = []
    index = 0
    for start, end, text in rows:
        line = " ".join(text.split())
        if not line:
            continue
        index += 1
        blocks.append(str(index))
        blocks.append("%s --> %s" % (srt_time(start), srt_time(end)))
        blocks.append(line)
        blocks.append("")
    return "\n".join(blocks)


def extract_audio(source, target, ffmpeg="ffmpeg"):
    """The app's extraction: -vn -ac 2 -ar 44100 (video_clean.process_one)."""
    subprocess.check_call([ffmpeg, "-nostdin", "-loglevel", "error", "-y",
                           "-i", source, "-vn", "-ac", "2", "-ar", "44100", target])


def transcribe_one(model, wav, language):
    """One file through the app's decode loop; returns rows, signals, info."""
    kwargs = {"beam_size": BEAM_SIZE, "vad_filter": True, "word_timestamps": True}
    if language:
        kwargs["language"] = language
    segments, info = model.transcribe(wav, **kwargs)
    rows, signals = [], []
    dropped = 0
    first = last = None
    for segment in segments:
        row = (segment.start, segment.end, segment.text)
        if first is None or row[0] < first[0]:
            first = row
        if last is None or row[1] > last[1]:
            last = row
        signal = qc.confidence_signal(segment)
        if qc.is_likely_non_speech(signal):
            dropped += 1          # the app's no-speech guard, on by default
            continue
        rows.append(row)
        signals.append(signal)
    decoded = [first, last] if last is not None else []
    return rows, signals, info, dropped, decoded


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run set v1 through the app's default path")
    parser.add_argument("--set", required=True, help="set folder (manifest.json + audio/)")
    parser.add_argument("--out", required=True, help="where the srt and confidence files go")
    parser.add_argument("--budget", type=float, default=0,
                        help="stop after this many seconds of decoding (0 = no limit)")
    parser.add_argument("--only", default="", help="comma-separated clip ids")
    parser.add_argument("--force", action="store_true", help="redo clips already done")
    parser.add_argument("--quality", default=QUALITY, help="model size (default: the app's)")
    parser.add_argument("--language", default="",
                        help="force one language for every clip; default: per clip from the manifest")
    args = parser.parse_args(argv)

    with open(os.path.join(args.set, "manifest.json"), encoding="utf-8") as handle:
        clips = json.load(handle)["clips"]
    wanted = [name.strip() for name in args.only.split(",") if name.strip()]
    if wanted:
        clips = [clip for clip in clips if clip["id"] in wanted]
    os.makedirs(args.out, exist_ok=True)

    from faster_whisper import WhisperModel
    import faster_whisper
    model = load_model(args.quality)
    settings = {
        "quality": args.quality, "compute_type": COMPUTE_TYPE, "beam_size": BEAM_SIZE,
        "vad_filter": True, "word_timestamps": True, "denoise": False,
        "reading_pass": False, "skip_silence": False,
        "faster_whisper": getattr(faster_whisper, "__version__", ""),
        "python": sys.version.split()[0],
    }
    with open(os.path.join(args.out, "run.json"), "w", encoding="utf-8") as handle:
        json.dump(settings, handle, indent=1, sort_keys=True)

    started = time.time()
    done = 0
    for clip in clips:
        srt_path = os.path.join(args.out, clip["id"] + ".srt")
        if os.path.exists(srt_path) and not args.force:
            continue
        if args.budget and time.time() - started > args.budget:
            print("budget reached after %d clip(s)" % done)
            return 0
        language = args.language or LANGUAGE_OVERRIDE.get(clip.get("language", ""), "")
        wav = os.path.join(args.out, "_extract.wav")
        extract_audio(os.path.join(args.set, clip["audio"]), wav)
        rows, signals, info, dropped, decoded = transcribe_one(model, wav, language)
        if not rows:
            print("%-14s no speech kept" % clip["id"])
            open(srt_path, "w", encoding="utf-8").close()
            done += 1
            continue
        detected = language or str(getattr(info, "language", "") or "")
        fixed_rows, sources = subtitles.reflow_with_source(
            subtitles.fix_timings(rows), subtitles.family_for(detected))
        with open(srt_path, "w", encoding="utf-8") as handle:
            handle.write(build_srt(fixed_rows))
        row_signals = [signals[index] if 0 <= index < len(signals)
                       else qc.confidence_signal(None) for index in sources]
        report = qc.confidence_report(fixed_rows, row_signals)
        report["completeness"] = qc.transcription_completeness(
            decoded, getattr(info, "duration", 0) or 0)
        report["detected_language"] = str(getattr(info, "language", "") or "")
        with open(os.path.join(args.out, clip["id"] + ".confidence.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1)
        print("%-14s %5.1fs audio, %3d cues, %2d flagged, %d dropped, detected %s"
              % (clip["id"], clip["seconds"], len(fixed_rows), report["needs_review"],
                 dropped, report.get("detected_language") or "-"), flush=True)
        done += 1
    print("finished %d clip(s) in %.0fs" % (done, time.time() - started))
    return 0


if __name__ == "__main__":
    sys.exit(main())
