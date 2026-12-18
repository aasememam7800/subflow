# Model sizes on set v1: what was measured, and what this box could not measure

**The decision: the Arabic default stays small.** It had been recorded as
"moves to a larger model pending measurement". The measurement has now happened,
and it says the quality gain is unmeasured while the memory cost is measured, so
the condition attached to the change was not met. This file records that, the
evidence behind it, and the evidence that would reopen it.

What follows is what was run, what was killed, and what that does and does not
tell us.

Everything below is the app's default decode path (`compare_models.py` ->
`run_main.py`): int8 on the CPU, beam 5, VAD on, word timestamps on, no denoise,
no reading pass, no skip-silence. The only variable is the model size.

## The box

| | |
| --- | --- |
| cores | 1 (Intel Xeon Platinum 8375C) |
| memory | 2.0 GB total, no swap |
| measured ceiling | a process that touches memory is killed between 1,792 and 1,920 MB |

That ceiling is the whole story for two of the three rows below.

## The numbers

| setting | clips | WER | start bias | start MAE | speech coverage | wall clock | peak RSS | model load |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **small, int8, beam 5** (today's default) | 30 of 30 | **62.8%** | -42 ms | 299 ms | **100.0%** (842 of 842 s) | **524 s** for 873 s of audio (RTF 0.60) | **1,350 MB** | 1.3 s |
| **medium, int8, beam 5** | 0 | not measured | - | - | - | - | killed at 1,843 MB | never finished loading |
| **large-v3, int8, beam 5** | 0 | not measured | - | - | - | - | killed at 1,801 MB | never finished loading |

CER for the small row is 32.8%; 285 cues, 22 of them carrying words from more
than one reference segment, 0 reference segments dropped, 80 split.

**There is no WER for medium or large-v3, and none is estimated here.** A
published figure from somewhere else is not a number for this product on this
material, and this is the decision that changes what every Arabic user gets.

## What happened to medium and large-v3

- **medium**: the weights were downloaded to disk first (1.5 GB on disk, verified
  by `du` on the cache), so this is not a network failure. `WhisperModel("medium",
  compute_type="int8")` reaches a peak of **1,843 MB** about 12 seconds in and the
  process is killed (exit 137). The same happens with `cpu_threads=1`, so it is
  not per-thread scratch memory: the weights alone do not fit under the ceiling.
  That makes **1.8 GB a measured floor for loading medium**, before a single
  second of audio, and before the app holds word timings and cue rows.
- **large-v3**: killed at **1,801 MB** within 1.5 seconds, while the weights were
  still being fetched. Its weights are roughly twice medium's, so the floor for
  loading it is above medium's floor by a wide margin; no part of this run reached
  decoding.

For scale: small, the setting that does run, peaks at **1,350 MB** for a 30-clip
run on this box. A machine with 1.5 GB free is already at the edge with the
current default. That is consistent with the earlier report that a 21-minute file
was OOM-killed at 1.5 GB, and it means the memory question is not only about
large-v3.

## The 6-minute long file

Not measured, at any model size, and the reason is worth stating precisely so it
is not mistaken for a result:

- at **large-v3** and **medium** the file never starts, because the model cannot
  load at all (above);
- at **small** the file needs about 3.5 minutes of decoding, and a single run of
  this harness is capped at under 2 minutes, so the clip is killed mid-file. That
  is a limit of this container, not of SubFlow: on any normal machine the same
  file is one ordinary run.

So the long-file question - does a long file survive at a large setting - is
**open**, and it is the one to answer first, because the earlier evidence points
at file length and memory interacting, not at the model alone.

## Run-to-run variance, measured by accident

The Egyptian slot was measured twice with the same settings: 63.6% WER in the
first pass and 62.8% in this one, with coverage 99.6% and 100.0% and start MAE
315 ms and 299 ms. Two runs of the same model on the same audio differ by about
0.8 WER points and 16 ms of timing MAE. Any comparison between settings has to
clear that, which is what the "about two points is noise on this set" rule in
`SET.md` was for.

## How to finish this on a machine that can run it

    py -3.11 tests/asr-eval/compare_models.py --set SET_DIR --slot egyptian --model small   --out OUT-small
    py -3.11 tests/asr-eval/compare_models.py --set SET_DIR --slot egyptian --model medium  --out OUT-medium
    py -3.11 tests/asr-eval/compare_models.py --set SET_DIR --slot egyptian --model large-v3 --out OUT-large
    py -3.11 tools/measure.py --set SET_DIR --srt OUT-medium --json medium.json

Each writes `timing.jsonl` (per clip: audio seconds, wall seconds, peak RSS) and
the srt files that `measure.py` scores. `--budget N` stops after N seconds and
resumes where it stopped, so a slow machine can do it in sittings.

What to record from that run, per setting: WER, start bias and MAE, coverage,
wall clock, peak RSS - the same five columns as the table above - plus whether
the `long` slot survives. Until those exist, the honest state of the decision is
"quality gain unmeasured, memory cost measured and already above this box".

## The decision this measurement settled, and what would reopen it

The default stays small. Not because the question was unanswerable, but because
the evidence that was asked for did not arrive: the larger models produced no
words on our own audio, so there is no gain to weigh, and what was weighed is a
cost that already exceeds the machine.

What would reopen it, concretely:

1. **A WER on set v1 for medium and for large-v3**, from a machine that can load
   them - the workflow in `.github/workflows/asr-eval-models.yml` produces
   exactly that, on `windows-latest`, for all three sizes.
2. **A gain that clears the run-to-run spread.** Two identical runs of the
   current default differ by 0.8 points of WER (63.6% against 62.8%) and 16 ms of
   start MAE. A larger model has to beat that by a margin worth the memory, not
   tie with it.
3. **A measured peak that fits the machine the user has.** The current default
   already peaks at 1,350 MB (see `MEMORY.md`), so "it fits" is a claim that needs
   a number from the same run as the WER, not a vendor figure.
4. **The long file surviving at the candidate size**, because the one piece of
   field evidence points at file length and memory interacting: 40 minutes needed
   about 2.4 GB and 21 minutes was OOM-killed at 1.5 GB.

Until those four exist, the honest state is "no change, and here is the test that
would justify one", which is a decision, not an open question.
