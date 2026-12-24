# -*- coding: utf-8 -*-
"""Release-gate set and result checks for the ASR evaluation workflow.

The audio, references and transcripts stay on the Windows runner. This module
only checks the locked set, complete SRT output and numeric result records.
"""
from __future__ import print_function

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

SET_VERSION = "v1"
SLOT_ORDER = ("egyptian", "msa", "long")
SLOT_EXPECTED = {
    "egyptian": {"clips": 30, "words": 2293},
    "msa": {"clips": 40, "words": 378},
    "long": {"clips": 1, "words": 893},
}
MODEL_REVISIONS = {
    "small": "536b0662742c02347bc0e980a01041f333bce120",
    "medium": "08e178d48790749d25932bbc082711ddcfdfbc4f",
    "large-v3": "edaa852ec7e145841d8ffdb056a99866b5f0a478",
}
MODEL_REPOSITORY = "Systran/faster-whisper-{}"
PINNED_RUNTIME = {"faster_whisper": "1.2.1", "ctranslate2": "4.9.3"}
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
RESULTS_START = "<!-- release-gate-results:start -->"
RESULTS_END = "<!-- release-gate-results:end -->"
STATUS_START = "<!-- release-gate-status:start -->"
STATUS_END = "<!-- release-gate-status:end -->"


class GateError(ValueError):
    """Input is incomplete, moved or not a complete measured slot."""


def read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_slots(value):
    slots = [part.strip() for part in str(value or "").split(",") if part.strip()]
    if not slots:
        raise GateError("select at least one slot: egyptian, msa, long")
    unknown = sorted(set(slots) - set(SLOT_ORDER))
    if unknown:
        raise GateError("unknown slot(s): %s" % ", ".join(unknown))
    if len(slots) != len(set(slots)):
        raise GateError("slot list contains duplicates")
    selected = set(slots)
    return [slot for slot in SLOT_ORDER if slot in selected]


def plan_matrix(slots_value, target_sha, github_ref=""):
    """Build independently runnable jobs; retain the old Egyptian size run."""
    if not FULL_SHA.match(str(target_sha or "")):
        raise GateError("target_sha must be a full 40-character commit SHA")
    if github_ref and (not github_ref.startswith("refs/heads/") or
                       github_ref == "refs/heads/main"):
        raise GateError("results must not be written to main; dispatch from the evaluation branch")
    slots = parse_slots(slots_value)
    jobs = []
    for slot in slots:
        jobs.append({"slot": slot, "model": "small",
                     "revision": MODEL_REVISIONS["small"]})
    if "egyptian" in slots:
        for model in ("medium", "large-v3"):
            jobs.append({"slot": "egyptian", "model": model,
                         "revision": MODEL_REVISIONS[model]})
    return jobs


def _expected_groups(canonical_lock):
    groups = canonical_lock.get("totals", {}).get("groups", {})
    counts = {name: item.get("clips") for name, item in groups.items()}
    wanted = {"egyptian": 30, "msa": 40, "english": 20, "noise": 4, "long": 1}
    if counts != wanted:
        raise GateError("checked-in v1 group counts differ from the fixed set: %r" % counts)
    if canonical_lock.get("set") != SET_VERSION:
        raise GateError("checked-in lock is not set %s" % SET_VERSION)
    if canonical_lock.get("totals", {}).get("clips") != 95:
        raise GateError("checked-in v1 lock does not describe 95 clips")
    return counts


FFMPEG_FIELD = "ffmpeg"


def parse_ffmpeg_version(line):
    """The version token out of the first line of `ffmpeg -version`."""
    parts = str(line or "").strip().split()
    if len(parts) < 3 or parts[0] != "ffmpeg" or parts[1] != "version":
        raise GateError("could not read the ffmpeg version from: %s" % str(line or "")[:200])
    return parts[2]


def read_ffmpeg_provenance(binary):
    """The version and the SHA-256 of the ffmpeg binary that builds the set.

    A byte lock only means something against one decoder, so the build that made
    the lock has to be nameable. This is that name.
    """
    path = os.path.abspath(binary)
    if not os.path.isfile(path):
        raise GateError("ffmpeg binary not found: %s" % binary)
    finished = subprocess.run([path, "-version"], capture_output=True, text=True)
    if finished.returncode != 0:
        raise GateError("ffmpeg did not answer -version: %s" %
                        (finished.stderr or "").strip()[:200])
    first = (finished.stdout or "").splitlines()[:1]
    return {"version": parse_ffmpeg_version(first[0] if first else ""),
            "sha256": sha256_file(path)}


def check_ffmpeg_provenance(canonical_lock, ffmpeg):
    """Fail as an environment problem when the runner's decoder is not the lock's."""
    locked = canonical_lock.get(FFMPEG_FIELD) or {}
    if not locked.get("version") or not locked.get("sha256"):
        raise GateError("the checked-in lock names no ffmpeg build; "
                        "build the lock with the pinned build and commit it")
    if (locked.get("version") != ffmpeg.get("version") or
            locked.get("sha256") != ffmpeg.get("sha256")):
        raise GateError(
            "environment problem, not content drift: the lock was built with ffmpeg %s "
            "(sha256 %s) and this runner has %s (sha256 %s)" %
            (locked.get("version"), locked.get("sha256"),
             ffmpeg.get("version"), ffmpeg.get("sha256")))
    return True


def stamp_lock_provenance(lock_path, ffmpeg):
    """Write the build that made this lock into the lock itself."""
    lock = read_json(lock_path)
    lock[FFMPEG_FIELD] = {"version": ffmpeg["version"], "sha256": ffmpeg["sha256"]}
    write_json(lock_path, lock)
    return lock[FFMPEG_FIELD]


def verify_generated_set(set_dir, canonical_lock_path, ffmpeg=None):
    """Require the generated lock to be byte-data equivalent to checked-in v1.

    The builder writes a lock beside its newly built files. Comparing the full
    lock object to the repository's lock before running build_set.py --verify
    prevents a new source selection or a changed ffmpeg output from silently
    becoming a new set that is still called v1.
    """
    generated_path = os.path.join(set_dir, "set-v1.lock.json")
    generated = read_json(generated_path)
    canonical = read_json(canonical_lock_path)
    if ffmpeg is not None:
        check_ffmpeg_provenance(canonical, ffmpeg)
    _expected_groups(canonical)
    if generated != canonical:
        raise GateError("generated set-v1 lock differs from the checked-in lock")

    manifest_path = os.path.join(set_dir, "manifest.json")
    manifest = read_json(manifest_path)
    if manifest.get("set") != SET_VERSION:
        raise GateError("manifest does not identify set %s" % SET_VERSION)
    clips = manifest.get("clips") or []
    ids = [clip.get("id") for clip in clips]
    if len(ids) != 95 or len(set(ids)) != 95 or any(not item for item in ids):
        raise GateError("manifest must contain 95 unique clip IDs")

    manifest_groups = {}
    manifest_files = set()
    for clip in clips:
        group = clip.get("group")
        manifest_groups[group] = manifest_groups.get(group, 0) + 1
        for key in ("audio", "ref"):
            relative = clip.get(key)
            if not relative:
                raise GateError("manifest clip %s has no %s path" % (clip.get("id"), key))
            manifest_files.add(relative)
    if manifest_groups != _expected_groups(canonical):
        raise GateError("manifest group counts differ from the checked-in lock")
    expected_files = set((canonical.get("files") or {}).keys())
    if manifest_files != expected_files:
        raise GateError("manifest audio/reference paths differ from the checked-in lock")

    for relative, expected in canonical["files"].items():
        path = os.path.join(set_dir, *relative.split("/"))
        if not os.path.isfile(path):
            raise GateError("locked set file is missing: %s" % relative)
        if os.path.getsize(path) != expected.get("bytes"):
            raise GateError("locked set file has a different size: %s" % relative)
        if sha256_file(path) != expected.get("sha256"):
            raise GateError("locked set file hash differs: %s" % relative)

    for kind in ("audio", "refs"):
        root = os.path.join(set_dir, kind)
        actual = set("%s/%s" % (kind, name) for name in os.listdir(root))
        expected = set(path for path in expected_files if path.startswith(kind + "/"))
        if actual != expected:
            raise GateError("%s directory has missing or extra files" % kind)

    return {
        "set_version": SET_VERSION,
        "lock_sha256": sha256_file(canonical_lock_path),
        "total_clips": len(clips),
        "group_counts": manifest_groups,
    }


def srt_candidates(folder, clip_id):
    found = []
    for name in os.listdir(folder):
        stem, extension = os.path.splitext(name)
        if extension.lower() == ".srt" and (stem == clip_id or stem.startswith(clip_id + "_")):
            found.append(name)
    return found


def count_cues(path):
    """How many cue timing lines an SRT carries."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return sum(1 for line in handle if " --> " in line)
    except OSError:
        return 0


def verify_slot_outputs(set_dir, slot, srt_dir):
    if slot not in SLOT_EXPECTED:
        raise GateError("unknown release-gate slot: %s" % slot)
    manifest = read_json(os.path.join(set_dir, "manifest.json"))
    clips = [clip for clip in manifest.get("clips", []) if clip.get("group") == slot]
    expected = SLOT_EXPECTED[slot]
    if len(clips) != expected["clips"]:
        raise GateError("slot %s has %d manifest clips, expected %d" %
                        (slot, len(clips), expected["clips"]))
    total_words = sum(int(clip.get("words", 0)) for clip in clips)
    if total_words != expected["words"]:
        raise GateError("slot %s has %d reference words, expected %d" %
                        (slot, total_words, expected["words"]))
    if not os.path.isdir(srt_dir):
        raise GateError("SRT output directory is missing for slot %s" % slot)
    missing = []
    ambiguous = []
    for clip in clips:
        clip_id = clip["id"]
        candidates = srt_candidates(srt_dir, clip_id)
        if clip_id + ".srt" not in candidates:
            # A suffixed sibling is what an earlier attempt leaves behind. It is
            # not this run's output, so it cannot make the clip complete.
            missing.append(clip_id + (" (only %s)" % ", ".join(sorted(candidates))
                                      if candidates else ""))
            continue
        if len(candidates) > 1:
            # The scorer reads the newest of them by modification time, so the
            # gate cannot say which file the number came from.
            ambiguous.append("%s (%s)" % (clip_id, ", ".join(sorted(candidates))))
    if missing:
        raise GateError("slot %s has no SRT for %d/%d clips: %s" %
                        (slot, len(missing), len(clips), ", ".join(missing)))
    if ambiguous:
        raise GateError("slot %s has more than one SRT for %d clip(s), and the score "
                        "would pick one by time: %s" %
                        (slot, len(ambiguous), "; ".join(ambiguous)))
    empty = [clip["id"] for clip in clips
             if not count_cues(os.path.join(srt_dir, clip["id"] + ".srt"))]
    if empty:
        # The file is there and the name is right, and it still is not a
        # transcript: a failed clip used to leave one of these behind, and the
        # completeness check would pass on it.
        raise GateError("slot %s has %d clip(s) whose SRT carries no cues, so the file "
                        "exists and is not a transcript: %s" %
                        (slot, len(empty), ", ".join(empty)))
    return {"slot": slot, "expected_clips": len(clips), "expected_words": total_words}


def validate_result_record(results, metadata):
    slot = metadata.get("slot")
    if slot not in SLOT_EXPECTED:
        raise GateError("result metadata names an unknown slot")
    if metadata.get("set_verified") is not True or metadata.get("complete") is not True:
        raise GateError("refusing to record an unverified or incomplete slot")
    if metadata.get("set_version") != SET_VERSION:
        raise GateError("result metadata is not for set v1")
    if not FULL_SHA.match(str(metadata.get("target_sha") or "")):
        raise GateError("result metadata has no full target SHA")
    if not FULL_SHA.match(str(metadata.get("target_tree") or "")):
        raise GateError("result metadata has no full target tree")
    if not re.match(r"^[0-9a-f]{64}$", str(metadata.get("set_lock_sha256") or "")):
        raise GateError("result metadata has no full set-lock SHA-256")
    if metadata.get("model_revision") != MODEL_REVISIONS.get(metadata.get("model")):
        raise GateError("result metadata uses an unpinned model revision")
    if results.get("missing"):
        raise GateError("refusing to record a score with missing SRTs")
    expected = SLOT_EXPECTED[slot]
    summary = results.get("summary") or {}
    if summary.get("clips") != expected["clips"]:
        raise GateError("score has %s/%s slot clips" %
                        (summary.get("clips"), expected["clips"]))
    clips = results.get("clips") or []
    if len(clips) != expected["clips"]:
        raise GateError("per-clip score count does not match the slot")
    # Every clip the score claims has to carry the reference words the scorer
    # counted for it, and the summary has to be their sum. The set's own word
    # totals are counted by build_set with a whitespace split; the scorer counts
    # normalised tokens, where a punctuation-only token is not a word and a
    # hyphenated word is two. Comparing the summary to a constant counted the
    # other way refused a real MSA score (353 tokens against the set's 378
    # words) for a reason that was not about the score at all.
    silent = [str(clip.get("id") or "#%d" % position)
              for position, clip in enumerate(clips)
              if not clip.get("ref_words")]
    if silent:
        raise GateError("clip(s) scored no reference words: %s" % ", ".join(silent[:5]))
    accounted = sum(int(clip.get("ref_words") or 0) for clip in clips)
    if summary.get("ref_words") != accounted:
        raise GateError("score summary has %s reference words but its %d clips add "
                        "up to %s" % (summary.get("ref_words"), len(clips), accounted))
    if not metadata.get("run_id") or not metadata.get("measured_at_utc"):
        raise GateError("result metadata must include run ID and UTC measurement date")
    if not all(metadata.get(field) for field in (
            "model_repository", "python_version", "faster_whisper_version",
            "ctranslate2_version")):
        raise GateError("result metadata is missing model/runtime versions")
    if metadata["faster_whisper_version"] != PINNED_RUNTIME["faster_whisper"]:
        raise GateError("faster-whisper runtime differs from the pinned version")
    if metadata["ctranslate2_version"] != PINNED_RUNTIME["ctranslate2"]:
        raise GateError("ctranslate2 runtime differs from the pinned version")
    if not str(metadata["python_version"]).startswith("3.11."):
        raise GateError("Python runtime is not the pinned 3.11 series")
    return True


def _fmt_percent(value):
    return "n/a" if value is None else "%.1f%%" % (float(value) * 100.0)


def _fmt_ms(value, signed=False):
    if value is None:
        return "n/a"
    number = float(value) * 1000.0
    return ("%+.0f" if signed else "%.0f") % number


def render_result_row(results, metadata):
    validate_result_record(results, metadata)
    summary = results["summary"]
    row_key = "%s/%s:%s:%s" % (metadata["run_id"], metadata.get("run_attempt", 1),
                                metadata["slot"], metadata["model"])
    revision = "%s@%s" % (metadata["model_repository"], metadata["model_revision"])
    runtime = "Python %s; faster-whisper %s; ctranslate2 %s" % (
        metadata["python_version"], metadata["faster_whisper_version"],
        metadata["ctranslate2_version"])
    lock_sha = metadata["set_lock_sha256"]
    metrics = "%s / %s / %s ms / %s ms / %s" % (
        _fmt_percent(summary.get("wer")), _fmt_percent(summary.get("cer")),
        _fmt_ms(summary.get("start_bias"), signed=True),
        _fmt_ms(summary.get("start_mae")), _fmt_percent(summary.get("coverage")))
    diagnostics = "%s / %s / %s" % (
        summary.get("merged_cues", "n/a"), summary.get("dropped_segments", "n/a"),
        summary.get("split_segments", "n/a"))
    return "| %s | %s | `%s` | `%s` | %s | `%s` | %s | %s | %s / %s | %s | %s | %s |" % (
        row_key, metadata["measured_at_utc"], metadata["target_sha"],
        metadata["target_tree"], metadata["set_version"], lock_sha, revision, runtime,
        metadata["slot"], metadata["model"],
        "%d / %d" % (summary["clips"], summary["ref_words"]), metrics, diagnostics)


SET_CLIP_COUNTS = {"egyptian": 30, "msa": 40, "english": 20, "noise": 4, "long": 1}


def render_status_table(row_lines):
    """The "what has been measured" table, derived from the rows themselves.

    The table at the top of the results file used to be written by hand, so it
    said "msa | 0 of 40 | not measured yet" for hours after a row proving
    otherwise had been added below it. A reader who trusts the top of that file
    would conclude a slot was never measured. This builds it from the rows, so
    the two cannot disagree.
    """
    measured = {}
    for line in row_lines:
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 10:
            continue
        slot = cells[8].split("/")[0].strip()
        if slot not in SET_CLIP_COUNTS:
            continue
        try:
            clips = int(cells[9].split("/")[0].strip())
        except (IndexError, ValueError):
            continue
        measured[slot] = max(measured.get(slot, 0), clips)
    lines = ["| slot | clips measured | status |", "| --- | --- | --- |"]
    for slot, expected in SET_CLIP_COUNTS.items():
        got = measured.get(slot, 0)
        if got >= expected:
            status = "complete"
        elif got:
            status = "partial"
        else:
            status = "not measured yet"
        lines.append("| `%s` | %d of %d | %s |" % (slot, got, expected, status))
    return "\n".join(lines)


def update_results_file(path, rows):
    """Idempotently add complete rows; preserve existing historical records."""
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    if RESULTS_START not in text or RESULTS_END not in text:
        raise GateError("results file is missing the release-gate row markers")
    before, rest = text.split(RESULTS_START, 1)
    table, after = rest.split(RESULTS_END, 1)
    lines = table.splitlines()
    header_lines = [line for line in lines if line.startswith("|") and
                    ("Run/slot/model" in line or set(line.replace("|", "").strip()) == {"-", " "})]
    existing_rows = [line for line in lines if line.startswith("|") and line not in header_lines]
    by_key = {}
    for line in existing_rows:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells:
            by_key[cells[0]] = line
    for row in rows:
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        if not cells or not cells[0]:
            raise GateError("generated result row has no key")
        by_key[cells[0]] = row
    if not header_lines:
        raise GateError("results marker block is missing its table header")
    new_table = "\n" + "\n".join(header_lines + [by_key[key] for key in sorted(by_key)]) + "\n"
    updated = before + RESULTS_START + new_table + RESULTS_END + after
    # The status table at the top is derived from these rows, so it can never say
    # a slot is unmeasured while a row below proves it was.
    if STATUS_START in updated and STATUS_END in updated:
        head_text, rest_text = updated.split(STATUS_START, 1)
        _old_status, tail_text = rest_text.split(STATUS_END, 1)
        status_rows = [by_key[key] for key in sorted(by_key)]
        updated = (head_text + STATUS_START + "\n" + render_status_table(status_rows)
                   + "\n" + STATUS_END + tail_text)
    fd, temp_path = tempfile.mkstemp(
        prefix=".asr-results-", suffix=".tmp", dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise
    return updated


def write_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Release-gate ASR evaluation checks")
    sub = parser.add_subparsers(dest="command")
    plan = sub.add_parser("plan")
    plan.add_argument("--slots", required=True)
    plan.add_argument("--target-sha", required=True)
    plan.add_argument("--github-ref", default="")
    plan.add_argument("--github-output", required=True)

    verify = sub.add_parser("verify-set")
    verify.add_argument("--set-dir", required=True)
    verify.add_argument("--canonical-lock", required=True)
    verify.add_argument("--ffmpeg-binary", default="")
    verify.add_argument("--json", required=True)

    stamp = sub.add_parser("stamp-lock")
    stamp.add_argument("--lock", required=True)
    stamp.add_argument("--ffmpeg-binary", required=True)

    output = sub.add_parser("verify-output")
    output.add_argument("--set-dir", required=True)
    output.add_argument("--slot", required=True)
    output.add_argument("--srt-dir", required=True)

    metadata = sub.add_parser("write-metadata")
    metadata.add_argument("--results-json", required=True)
    metadata.add_argument("--set-dir", required=True)
    metadata.add_argument("--canonical-lock", required=True)
    metadata.add_argument("--srt-dir", required=True)
    metadata.add_argument("--slot", required=True)
    metadata.add_argument("--model", required=True)
    metadata.add_argument("--ffmpeg-binary", default="")
    metadata.add_argument("--target-sha", required=True)
    metadata.add_argument("--target-tree", required=True)
    metadata.add_argument("--run-id", required=True)
    metadata.add_argument("--run-attempt", required=True)
    metadata.add_argument("--output-json", required=True)

    record = sub.add_parser("record-results")
    record.add_argument("--metrics-root", required=True)
    record.add_argument("--results-file", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            jobs = plan_matrix(args.slots, args.target_sha, args.github_ref)
            with open(args.github_output, "a", encoding="utf-8") as handle:
                handle.write("matrix=%s\n" % json.dumps(jobs, separators=(",", ":")))
            return 0
        if args.command == "verify-set":
            ffmpeg = read_ffmpeg_provenance(args.ffmpeg_binary) if args.ffmpeg_binary else None
            write_json(args.json, verify_generated_set(args.set_dir, args.canonical_lock, ffmpeg))
            return 0
        if args.command == "stamp-lock":
            stamped = stamp_lock_provenance(args.lock, read_ffmpeg_provenance(args.ffmpeg_binary))
            print(json.dumps(stamped, sort_keys=True))
            return 0
        if args.command == "verify-output":
            print(json.dumps(verify_slot_outputs(args.set_dir, args.slot, args.srt_dir),
                             sort_keys=True))
            return 0
        if args.command == "write-metadata":
            results = read_json(args.results_json)
            ffmpeg = read_ffmpeg_provenance(args.ffmpeg_binary) if args.ffmpeg_binary else None
            set_info = verify_generated_set(args.set_dir, args.canonical_lock, ffmpeg)
            output_info = verify_slot_outputs(args.set_dir, args.slot, args.srt_dir)
            if output_info["expected_clips"] != SLOT_EXPECTED[args.slot]["clips"]:
                raise GateError("slot completeness check returned an unexpected clip count")
            target_sha = args.target_sha
            if not FULL_SHA.match(target_sha):
                raise GateError("target SHA must be a full commit SHA")
            try:
                import faster_whisper
                import ctranslate2
            except Exception as error:
                raise GateError("engine versions could not be read: %s" % error)
            runtime = {
                "python_version": sys.version.split()[0],
                "faster_whisper_version": getattr(faster_whisper, "__version__", "unknown"),
                "ctranslate2_version": getattr(ctranslate2, "__version__", "unknown"),
            }
            if runtime["faster_whisper_version"] != PINNED_RUNTIME["faster_whisper"]:
                raise GateError("faster-whisper runtime differs from the pinned version")
            if runtime["ctranslate2_version"] != PINNED_RUNTIME["ctranslate2"]:
                raise GateError("ctranslate2 runtime differs from the pinned version")
            if not runtime["python_version"].startswith("3.11."):
                raise GateError("Python runtime is not the pinned 3.11 series")
            meta = {
                "complete": True,
                "set_verified": True,
                "set_version": set_info["set_version"],
                "set_lock_sha256": set_info["lock_sha256"],
                "slot": args.slot,
                "model": args.model,
                "model_repository": MODEL_REPOSITORY.format(args.model),
                "model_revision": MODEL_REVISIONS[args.model],
                "target_sha": target_sha,
                "target_tree": args.target_tree,
                "run_id": args.run_id,
                "run_attempt": int(args.run_attempt),
                "measured_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(
                    timespec="seconds").replace("+00:00", "Z"),
                **runtime
            }
            validate_result_record(results, meta)
            write_json(args.output_json, meta)
            return 0
        if args.command == "record-results":
            if not os.path.isdir(args.metrics_root):
                print("No verified slot result artifacts; checked-in results unchanged")
                return 0
            rows = []
            for root, _dirs, files in os.walk(args.metrics_root):
                if "results.json" not in files or "run.json" not in files:
                    continue
                result_path = os.path.join(root, "results.json")
                metadata_path = os.path.join(root, "run.json")
                rows.append(render_result_row(read_json(result_path), read_json(metadata_path)))
            if not rows:
                print("No verified slot result artifacts; checked-in results unchanged")
                return 0
            update_results_file(args.results_file, rows)
            print("Recorded %d verified slot result row(s)" % len(rows))
            return 0
        raise GateError("unknown command")
    except (GateError, OSError, ValueError, KeyError, TypeError) as error:
        print("no result: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
