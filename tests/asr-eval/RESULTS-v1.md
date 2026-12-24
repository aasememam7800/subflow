# Historical numbers measured at 9beae26, and what still needs a human

Measured on set v1 (`SET.md`), through the app's default transcription path
(`run_main.py`: small model, int8, beam 5, VAD on, word timestamps on, no
denoise, no reading pass, no skip-silence), on main head `9beae26`. This is the
code revision measured, not a claim about the current main head.

**Read the coverage row before the WER row.** It is the number that catches a
pipeline quietly dropping audio, and it is the one that behaved differently
between clean and noisy material here.

## What was measured, and what was not

| slot | clips measured | status |
| --- | --- | --- |
| `egyptian` | 30 of 30 | complete |
| `noise` | 2 of 4 (babble, 10 dB) | partial |
| `msa` | 0 of 40 | not measured yet |
| `english` | 0 of 20 | not measured yet |
| `long` | 0 of 1 | not measured yet |

The machine this was produced on has one CPU core, and the small model runs at
roughly real time there, so the whole set is about half an hour of decoding. The
run was stopped after the Egyptian slot and the first two noise clips. Finishing
the rest is the same command, no arguments changed:

    py -3.11 tests/asr-eval/run_main.py --set SET_DIR --out OUT
    py -3.11 tools/measure.py --set SET_DIR --srt OUT --json results.json

Nothing about the missing slots is a judgement that they matter less: `msa` and
`english` are the two slots that tell you whether an Arabic-side change broke the
other languages, and `long` is the coverage test at 6 minutes instead of 20
seconds. They are unmeasured, not passed.

## The numbers

The timing columns in this section were measured before the reference change described
under "Release gate step 3 records" below, so their bias and MAE figures are historical;
WER and CER are unaffected. Do not compare their timing figures with anything measured
after that change.

| slot | clips | WER | CER | start bias | start MAE | speech coverage |
| --- | --- | --- | --- | --- | --- | --- |
| `egyptian` | 30 | **63.6%** | 34.9% | -65 ms | 315 ms | **99.6%** (839 of 842 s) |
| `noise` (babble 10 dB) | 2 | **86.9%** | 60.2% | -320 ms | 350 ms | **70.9%** (35 of 49 s) |
| all measured | 32 | 64.9% | 36.6% | -87 ms | 318 ms | 98.0% (874 of 892 s) |

What the three numbers say, in order of how much they should worry someone:

1. **Coverage collapses under noise, WER and coverage move together.** Clean
   Egyptian speech keeps 99.6% of its speech in cues; the same two clips with
   babble at 10 dB keep 70.9%. Nearly a third of the speech produced no cue at
   all - and the words that did come out were mostly wrong (86.9% WER). This is
   the case the coverage number exists for: without it, a run that silently
   drops a third of a noisy file looks like "a hard file" instead of "a pipeline
   losing audio".
2. **At measured head `9beae26`, WER on Egyptian with the small default model was 63.6%.** One word error is
   0.04 points here, so that number is stable; it is not a measurement artefact.
   The CER/WER gap (34.9% against 63.6%) says a good part of it is spelling and
   morphology rather than mishearing, which is what dialect Arabic does to a
   word-level metric.
3. **Timing is noisy, not offset.** Start bias is -65 ms while start MAE is
   315 ms. If the app were simply late or early by a constant, the two would be
   close and one subtraction would fix it. They are not: subtracting an offset
   would not help, and the thing to look at is what rebuilds cue boundaries after
   transcription (30 of 97 cues in the first ten clips carried words from more
   than one reference segment).

## Confidence calibration

`tests/asr-eval/calibrate.py`, on 289 cues from the 32 measured clips, labels each
cue by aligning its words with the reference and asks what the marker achieves.

The marker at measured head `9beae26` (`avg_logprob < -1.0`, `no_speech_prob > 0.6`,
`compression_ratio > 2.4`), with "needs a human" defined as a cue whose own word
error rate is above 30% or that contains no reference word at all:

| | value |
| --- | --- |
| bad cues | 251 of 289 |
| bad cues the marker flags | 33 (recall 13.1%) |
| good cues it wrongly flags | 6 of 38 (15.8%) |
| precision | 84.6% |

That is the same failure shape as the Japanese file that flagged one line in
seventy-nine: the marker is precise and nearly blind. On this material it misses
seven bad lines out of eight.

Sweeping the `avg_logprob` threshold does not rescue it. The best F1 on this
bucket is at `-0.20`, which flags **every line** - 100% recall, 100% false flags,
a marker that says nothing. Between those two ends there is no threshold that
separates a line needing a human from one that does not, because on this material
`avg_logprob` is not tracking which lines are wrong.

Two conclusions, both of which are about design rather than tuning:

- **Do not ship a per-line "needs review" marker on Arabic with this signal.**
  At this threshold it marks one bad line in eight; at a threshold that
  catches them it marks everything. A marker that is wrong in both directions is
  worse than no marker, because it teaches the user to ignore it.
- **What is needed is a signal that tracks errors, not decoding confidence**:
  per-word probabilities or a second-pass check against a language model, and a
  label defined on "does this line need rewriting". The calibration script
  supports both label definitions (`--label any`, `--label wer`) so the next
  attempt can be measured the same way.

Nothing in `qc.py` was changed. Retuning a threshold to a value the evidence does
not support would have made this file look better and the product worse.

## Translation samples

`tests/asr-eval/translation/` selects 12 samples from 12 clips (the lines that
carry a number or a Latin word), pre-screens them mechanically, and produces the
worksheet. The generator selects 12 rows and leaves `machine` empty; no sample
JSON is committed, so the checker says "nothing to check" until a run fills it.
It refuses to call an empty line a pass.

What the unit tests verify, not full translation results:

- a changed number fails (`٣٥` rendered as `53`);
- a Latin-letter transliteration of the source fails the prose check
  (`ana raye7 el beit b3d el shoghl`), which is the exact failure the user named:
  Latin letters are not evidence of translation;
- real English passes both;
- an empty output is never a pass.

The human part is not done and cannot be done by me: 12 lines, about ten minutes
on `worksheet.html`, one verdict each. That verdict is what turns a sample into a
pass.

## Release gate step 3 records

This table records only complete, lock-verified slot measurements. Each row names
the target code head and tree, set-v1 lock hash, model weights revision, runtime,
slot, measured clip/word counts and date. MSA is the release blocker; Egyptian
is measured and reported without a pass/fail threshold. The first MSA result is
a baseline, not a passing check or a regression comparison. There is no
previous-release MSA or long-file result in the records above.

The Egyptian 63.6% WER above was measured at `9beae26`, before the `v4.0.0`
tag and the later `qc.py`, `subtitles.py` and `video_clean.py` changes. It is a
historical result, not the current Egyptian figure. The 62.8% in `MODELS.md` has
no measured head/date and is not comparable.

No numeric MSA cutoff is defined here. If the MSA output is judged weak, the
release is held. The choices are to fix the engine and remeasure, or to make an
explicit decision to ship without a quality claim. A first MSA number is quoted
as a number; it is not described as "quality checked" or as a pass.

**Timing columns either side of the reference change are not comparable; accuracy columns are.**
Until 2026-12-24 the reference segments described each clip file from its first sample to its
last, so a clip's own lead-in silence counted as lateness: every cue came out late by that
clip's lead-in (msa slot: mean +454 ms, per clip 0 to +1200 ms, not one negative) and early by
its trailing silence. The reference now describes the speech inside each file, found with
silencedetect at -35 dB over at least 0.2 s, and the audio bytes are untouched. WER and CER
compare words as text and are unaffected, so the accuracy figures in every row stand; the
start bias, start MAE and coverage columns in rows above this change are historical and are
not compared with rows below it. Each row keeps the set lock it was measured under, and the
rebuilt set is frozen under a new lock, so a row's lock says which side of this line it sits
on. A row measured after the change is a new measurement, not a correction of the row above.

<!-- release-gate-results:start -->
| Run/slot/model | Measured at UTC | Target head | Target tree | Set | Lock SHA-256 | Model revision | Runtime | Slot / model | Clips / words | WER / CER / start bias / start MAE / coverage | Merged / dropped / split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 51546410017/1:msa:small | 2026-12-24T08:38:52Z | `ce4bdea707ec88a72a514613d9ce4b0b56952744` | `e2139f7b9c2895d9b2eb8ecca8116c3113910544` | v1 | `8954b218a37a42f4e3063b9c4a8dcdaedc4579378850c0b0480a5f4553c5efd2` | Systran/faster-whisper-small@536b0662742c02347bc0e980a01041f333bce120 | Python 3.11.9; faster-whisper 1.2.1; ctranslate2 4.9.3 | msa / small | 40 / 353 | 24.9% / 8.4% / +451 ms / 451 ms / 100.0% | 0 / 0 / 4 |
| 51572030273/1:msa:large-v3 | 2026-12-24T11:26:34Z | `7b1585b4aefe1344ca9213009ca281c5c35af4fe` | `9bfba0586e7ecf6250982bac19dac3cccf30edc9` | v1 | `8954b218a37a42f4e3063b9c4a8dcdaedc4579378850c0b0480a5f4553c5efd2` | Systran/faster-whisper-large-v3@edaa852ec7e145841d8ffdb056a99866b5f0a478 | Python 3.11.9; faster-whisper 1.2.1; ctranslate2 4.9.3 | msa / large-v3 | 40 / 353 | 9.1% / 2.2% / +454 ms / 454 ms / 100.0% | 0 / 0 / 0 |
<!-- release-gate-results:end -->

## What this branch does not do

- It does not change any product behaviour. The only file outside `tests/` is
  `tools/measure.py`, which is a measurement script.
- It does not add audio, transcripts or anything personal to the repository. The
  set is built into a private folder and frozen by `set-v1.lock.json`, which
  holds hashes only.
- It does not claim the set is a benchmark. It is a tripwire, and `SET.md` lists
  what it does not cover - overlap, real street noise, accents outside Cairo,
  long numbers - so that a good number here is not read as a verdict.
