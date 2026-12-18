# Memory: the numbers a warning would quote

Transcription memory is now a product fact. A 21-minute file was OOM-killed on a
machine with about 1.5 GB free, and the current default model peaks at 1,350 MB
on a 30-clip run. So any warning shown to a user has to cover the default, not
only the large models, and every number in it has to be a measured peak with its
conditions attached - a peak without its conditions is a guess wearing a number.

## Measured peaks

| setting | peak resident memory | measured on | audio | conditions |
| --- | --- | --- | --- | --- |
| small, int8, beam 5 (today's default) | **1,350 MB** | Linux container, 1 core, 2.0 GB RAM | 30 clips, 873 s, one process | `compare_models.py --slot egyptian`, `VmHWM` of the whole process, int8, beam 5, VAD on, word timestamps on, no denoise, no reading pass |
| small, single 13 s clip | 780 MB | same | one clip | same settings, one file per process |
| medium, int8, beam 5 | **≥ 1,843 MB, killed** | same | 0 s of audio | weights already on disk (1.5 GB verified with `du`); killed 12 s into model load, exit 137; identical with `cpu_threads=1` |
| large-v3, int8, beam 5 | **≥ 1,801 MB, killed** | same | 0 s of audio | killed 1.5 s in, while the weights were still being fetched |
| ceiling of that container | 1,792-1,920 MB | same | - | a process that touches memory is killed in that band; no swap |

Read the two "≥" rows as floors, not peaks: the process died at that number, so
the real requirement is higher and this box could not find it.

## What a warning can honestly say

- **The default is not free.** Peak 1,350 MB on a 30-clip run. On a machine with
  1.5 GB free that is already at the edge, and a long file on top of it was
  killed at 21 minutes.
- **Medium needs more than 1.8 GB before it transcribes anything.** That is a
  floor measured at load, with the weights already on disk.
- **large-v3 needs more than that.** Measured floor 1.8 GB at 1.5 seconds in; its
  weights are roughly twice medium's.
- **Time is measured only for the default**: 873 s of audio in 524 s of wall
  clock on one core, RTF 0.60. No time figure exists for medium or large-v3
  because neither decoded a single second on the machine available.

## What a warning must not say

- It must not quote a peak for medium or large-v3 as a number. Only floors exist.
- It must not quote a time for medium or large-v3 at all.
- It must not present the 1,350 MB as a Windows figure: it was measured on a
  Linux container. Windows process memory for the same model will be in the same
  range, not identical, and the CI workflow in
  `.github/workflows/asr-eval-models.yml` is what produces the Windows number.

## Where the numbers come from, and how to refresh them

    py -3.11 tests/asr-eval/compare_models.py --set SET_DIR --slot egyptian --model small --out OUT
    py -3.11 tools/measure.py --set SET_DIR --srt OUT --json OUT/results.json

`compare_models.py` records `peak_mb` per clip in `timing.jsonl` (process
`VmHWM`), alongside `audio_s`, `wall_s` and `rtf`. The workflow runs the same
command on `windows-latest` for the three sizes and uploads the metrics, which is
where a Windows peak should come from before any user-facing text quotes one.
