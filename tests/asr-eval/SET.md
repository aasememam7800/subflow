# Set v1: the fixed set every quality claim is measured on

A transcription or translation change is only an improvement if it is measured on
something that did not move. This is that something. It is versioned, it is
frozen by a lock file of hashes, and it is closed: a new clip, a corrected
reference line or a changed selection rule makes **v2**, not an edit to v1.

The audio and the reference text live in a private folder outside this
repository and are never committed. What is in here is the builder, the lock
format, and the numbers.

## What is in it

| slot | clips | audio | reference words | what it is |
| --- | --- | --- | --- | --- |
| `egyptian` | 30 | 14 min 33 s | 2,293 | real Egyptian colloquial conversation, 13 speakers, 178 English words mixed in, exact turn boundaries. Built by `make_set.py` from ArzEn and reused unchanged. |
| `msa` | 40 | 3 min 52 s | 378 | Modern Standard Arabic read sentences, Mozilla Common Voice 18. Egyptian is not MSA; a set of one dialect says nothing about the other. |
| `english` | 20 | 3 min 10 s | 458 | read English sentences, LibriSpeech test-clean. |
| `noise` | 4 | 1 min 3 s | 201 | the same clips with babble (other speakers from this set) at 10 dB SNR and pink noise at 5 dB SNR, mixed deterministically. |
| `long` | 1 | 6 min 2 s | 893 | the first 12 Egyptian clips by sorted id, joined with 0.30 s of silence, to catch a pipeline that stops partway through a long file. |
| **total** | **95** | **28 min 40 s** | **4,223** | |

Reference lines are the truth for scoring: for `egyptian` they are the corpus's
own turn boundaries, for `msa` and `english` one segment per clip, and for
`noise` the unchanged reference of the clip the noise was added to.

The `egyptian` slot is deliberately the same 30 clips the earlier Arabic
measurement used, so the numbers before and after this set exist stay
comparable.

## How it is frozen

    py -3.11 tests/asr-eval/build_set.py --out DIR --egyptian DIR_TO_ARZEN_OUT
    py -3.11 tests/asr-eval/build_set.py --verify DIR

`build_set.py` writes `set-v1.lock.json`: the SHA-256 of every audio file and
every reference file, the selection rules that produced them, and the totals.
`--verify` re-hashes the folder and names any file that changed, went missing or
appeared. `tools/measure.py --set DIR` refuses to score a folder whose references
do not match the lock (`--allow-moved` overrides, for a deliberate experiment
you do not intend to compare with anything).

Selection is deterministic: sorted source ids, fixed length and word-count
bounds, a fixed seed for the noise mix. Building v1 twice produces the same
hashes. If it ever does not, the set is not reproducible and the numbers are not
comparable, which is worth knowing on its own.

## Where the audio comes from

| slot | source | licence |
| --- | --- | --- |
| `egyptian` | ArzEn Speech Corpus (Hamed, Vu, Abdennadher, LREC 2020), test split, via `marioraafat10/arzen-clean` commit `b0ae14b` | CC BY-SA 4.0, with the caveat in `NOTICE.md` |
| `msa` | Mozilla Common Voice 18 Arabic, test split, via `MohamedRashad/common-voice-18-arabic` | CC0 1.0 |
| `english` | LibriSpeech test-clean subset, via `hf-internal-testing/librispeech_asr_dummy` | CC BY 4.0 |
| `noise` | derived from the clips above plus generated pink noise | follows the source clip |

Standing release invariant: nothing from this set goes into the installer, a
public release, or this repository. It is for internal measurement only.

## What a run has to report

Three numbers, per slot and pooled, from `tools/measure.py`:

- **word error rate** - (substitutions + deletions + insertions) / reference words.
- **start-timing error** - the mean signed error of cue starts, and the mean
  absolute error. Bias and MAE answer different questions: a constant lateness
  is one number to subtract, noisy timing is not.
- **speech coverage** - the share of the reference speech, in seconds, that
  produced at least one cue word. This is the number that catches a pipeline
  quietly dropping audio: a run that loses the second half of a long file can
  still look respectable on WER, and cannot look respectable on coverage.

CER, merged cues, dropped segments and split segments are printed as a
breakdown. They explain a bad WER; they are not extra headline numbers.

How to read a difference: one word error is 0.04 points of WER on the
`egyptian` slot and 0.26 points on `msa`. Compare runs on the same set, the same
model and the same settings, or the comparison means nothing.

The two-point rule is measured, not assumed. The same slot, the same settings,
run twice, gave **63.6% and 62.8% WER, coverage 99.6% and 100.0%, start MAE
315 ms and 299 ms**. Two identical runs differ by 0.8 points of WER and 16 ms of
timing, so a change smaller than the spread of two identical runs is not a
change. A number quoted without its variance invites a decision it cannot
support.

## What this set does not cover

Stated plainly, because a good number here is an indicator and not a verdict:

- **Overlap.** No clip has two people talking at once; SubFlow will meet overlap
  on real material and this set says nothing about it.
- **One voice per clip** in the `egyptian` slot, so a cue spanning a speaker
  change is never tested. `msa` and `english` are read sentences.
- **Real background noise.** The `noise` slot is babble and pink noise, mixed
  deterministically. Street, cafe, music, wind and phone-line noise are not in
  it. Recording 20 clips of 30 seconds in the places the product is actually
  used is the single most useful addition, and it needs a person with a phone.
- **Accents.** Cairo students, one Common Voice speaker pool, LibriSpeech
  readers. No Gulf, Maghreb or Levantine speakers, no children, no elderly
  voices.
- **Long numbers, names and technical vocabulary** are barely present. The
  translation samples cover a few, by hand.
- **Timing truth** for `msa` and `english` is one segment per clip, so their
  timing numbers are a whole-clip check, not a per-cue one. The `egyptian` slot
  carries the real timing truth.
- **Size.** 37 minutes is enough to see a large regression and not enough to
  prove a small improvement.

## Adding material without moving v1

Add a slot or clips, rebuild with the same rules, and call the result v2: bump
`VERSION` in `build_set.py`, keep both locks, and re-measure both so the two can
be reported side by side. A set that changes under a running comparison is worse
than no set at all.
