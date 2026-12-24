# Measuring Arabic transcription accuracy

**Internal measurement only. The audio and the reference transcripts are held
privately outside this repository and are not in it.** They are cleared for research
and evaluation use and nothing else. They must never go into the SubFlow installer, a
public release, or this repository. That is a standing release invariant, not a note
about this one set. The reason,
and the in-house alternative if a shipped set is ever needed, is in `NOTICE.md`. The
scoring script and the procedure are ours and carry no such limit.

**Set v1 is the closed set every quality claim is measured on**, and it is wider
than the Egyptian clips described below: modern standard Arabic, English,
background noise and one long file, as well as the Egyptian slot. Its definition,
its sources, its freeze rule and what it does not cover are in `SET.md`. The
numbers measured on main at `9beae26` are in `RESULTS-v1.md`.

Three numbers per run, and only three: **word error rate**, **start-timing
error** (bias and MAE) and **speech coverage** - the share of the reference
speech, in seconds, that produced at least one cue. Coverage is what catches a
pipeline quietly dropping audio; the rest of the table explains those three.

    py -3.11 tests/asr-eval/build_set.py --out SET_DIR --egyptian ARZEN_OUT
    py -3.11 tests/asr-eval/run_main.py --set SET_DIR --out OUT
    py -3.11 tools/measure.py --set SET_DIR --srt OUT --json results.json

`measure.py --set` checks the set against `set-v1.lock.json` before it scores
anything, and refuses to report numbers from a set that moved.

This folder also holds the procedure that turns one SubFlow transcription run into numbers,
for a small reference set of real Egyptian Arabic speech with verbatim transcripts. The
clips, the reference transcripts and `manifest.json` are held in a private folder
outside this repository and are not committed here.
Use it before a release, and again after any change to the model, the decoding
settings, the cue timing or the audio pre-processing.

You do not need to install anything. The scoring script is `tools/measure.py` and it
uses the Python that comes with the build.

## What is in the set

| | |
| --- | --- |
| clips | 30 |
| total audio | 14 min 33 s |
| clip length | 13.3 s to 37.6 s |
| speakers | 13, one interview each |
| reference segments | 133 (the cues a correct transcription should produce) |
| reference words | 2,293 |
| clips with no English | 13 |
| clips with some English | 17 (1 to 27 English words each) |

The speech is spontaneous conversation from informal interviews recorded at the
German University in Cairo: people talking about their studies, work, travel and
family. It is Egyptian dialect, not Modern Standard Arabic, and it includes the usual
disfluencies, restarts, filler words, numbers and names.

Each clip is one speaker's turns from one interview, kept in their original order and
joined with 0.30 s of silence. The reference times are the boundaries of those turns,
so they are exact rather than hand-marked.

## Run it in three steps

### 1. Transcribe the clips

1. Open SubFlow and go to the transcribe screen.
2. Add all 30 files from the private `audio` folder. You can select them all at once
   in the file picker, or drop the folder on the window.
3. Set the language to Arabic.
4. Leave these off: translation, burn, auto flow, denoise, clean video, audio only,
   and the reading pass. The clips are already clean 16 kHz mono audio, so denoising
   only adds a step, and the reading pass rewrites cue boundaries, which would show up
   as merged and split cues the model never produced.
5. Leave word timings on. Set the timing mode to the one you ship as the default, and
   write down which one you used (fast or precise) and the model size, because the
   numbers are only comparable between runs with the same settings.
6. Start the queue. On a machine with a GPU this is faster than real time; on CPU only
   expect several times longer than the audio.
7. The SRT files land in `%LOCALAPPDATA%\SubFlow\output`, named after each clip
   (`eg-01-S04.srt` and so on). If you run the same clip twice, the second file is
   `eg-01-S04_2.srt`; the script uses the newest one and tells you when it did.

Do not edit the SRT files. What you measure is what the app produced.

### 2. Score it

From the repo folder, in a normal command prompt. `%SUBFLOW_ASR_EVAL%` stands for the
private folder that holds `audio`, `refs` and `manifest.json`:

    py -3.11 tools\measure.py --check --refs "%SUBFLOW_ASR_EVAL%\refs"

That only validates the reference files and prints a line per clip. Then:

    py -3.11 tools\measure.py --refs "%SUBFLOW_ASR_EVAL%\refs" --srt "%LOCALAPPDATA%\SubFlow\output" --manifest "%SUBFLOW_ASR_EVAL%\manifest.json"

Add `--json results.json` to keep the numbers for a release note or a comparison with
an earlier run. Add `--help` for every option.

If some clips are missing from the output folder, the script says so at the end and
leaves them out of the numbers. Clips it could not find are not failures, they are
missing data, so transcribe them before you quote a total.

### 3. Read the numbers

The per-clip table has one row per clip. The block at the end pools every clip: errors
are added up and divided by the total, not averaged over clips, so long clips count
more than short ones.

    WER        word error rate: (substitutions + deletions + insertions) / reference words
    CER        character error rate on the same text with spaces removed
    sub/del/ins how many words were wrong, missing, or added
    start      cue start bias in ms: the mean signed error, positive means cues start late
    s|MAE      cue start mean absolute error in ms
    e|MAE      cue end mean absolute error in ms
    mrg        cues that carry words from more than one reference segment
    drop       reference segments no cue covered at all
    splt       reference segments spread over more than one cue

How to use them:

- **WER is the headline, CER is the fairer one for Arabic.** Dialect spelling varies
  (يعني / يعنى, إن / ان), and normalization already folds the common variants, but
  some differences survive. When WER is much worse than CER, the transcription is
  probably right and spelled differently. When both are bad, it is mishearing.
- **Bias and MAE are two different problems.** If the start bias is close to the start
  MAE (say bias +180 ms, MAE 190 ms), the app is simply late by a constant, and the
  number to act on is the bias itself: subtract it from the cue starts by hand for now.
  A global timing offset setting is planned and is not in the build yet. If the MAE is
  much larger than the bias, the timing is noisy and subtracting an offset will not
  help.
- **Merged and dropped segments are what a viewer notices.** A merged cue shows two
  turns on screen at once; a dropped segment is a line that never appeared. They also
  cost words in WER, but read them separately.
- **One word error is 0.04 points of WER on this set.** With about 2,300 reference
  words, a difference smaller than roughly 2 points of WER is inside the noise of a
  set this size. Compare runs on the same clips and the same settings; do not compare
  a number from this set with a number from a different one.
- The `arabic` and `code-switched` lines split the pool. Egyptian speech mixes English
  constantly, so a worse number on the code-switched clips is normal, but it should
  not be dramatically worse: that would mean the app loses the Arabic around the
  English words.

## When the numbers are bad

Read the group lines first, they say where the problem is.

- WER up on the code-switched clips while the arabic group holds: the model still hears
  the Arabic, and it is losing the English words around it. Open one of those SRTs before
  changing anything.
- WER up on both groups: the model, the model size or the decoding changed. Nothing
  about dialect handling is implicated.
- CER close to WER on both: words are being missed, not spelled differently. CER much
  lower than WER means the transcription is mostly right and spelled its own way, which
  is a normalization question, not a hearing one.
- Start bias close to start MAE (say +250 ms bias, 260 ms MAE) is a systematic offset:
  every cue is late by about the same amount. Until there is a global offset setting,
  the fix is to subtract the bias from the cue starts by hand and re-export; a global
  timing offset is planned, not shipped. If the MAE is far larger than the bias, the
  error is random and subtracting an offset will not help; look at what is rebuilding
  cue boundaries after transcription.

## How the app's cues are matched to the reference

The script does not try to line cues up by position. It flattens the reference and the
SRT into two word sequences and aligns them with the usual edit-distance alignment,
after normalizing both sides. That gives, for every reference word, the SRT word it
corresponds to (or nothing, if it was deleted) and, through the SRT word, the cue it
landed in. From there:

- a reference segment whose words land in one cue is measured for timing: start error
  and end error against the reference segment;
- a segment whose words are spread over several cues counts as split and is left out
  of the timing numbers, because no single cue has a timing to compare;
- a cue holding words from two or more segments counts as merged, and the segments
  involved are left out of the timing numbers for the same reason;
- a segment with no aligned word at all counts as dropped.

Insertions (words the app produced that are not in the reference) raise WER but do not
affect timing.

## Normalization

Both sides go through the same function before anything is counted, so the numbers
measure hearing and not spelling. It folds:

- diacritics (tashkeel) and tatweel are removed;
- أ إ آ ٱ become ا, ى and ئ become ي, ة becomes ه, ؤ becomes و, a standalone ء is dropped;
- Arabic-Indic digits ٠-٩ and ۰-۹ become 0-9;
- punctuation, symbols and bidi control marks are removed and become spaces;
- Latin letters are lowercased;
- runs of spaces collapse.

This matches `tm.normalize` in the repo, so the app and the measurement agree on what
counts as the same word. If you change one, change the other, or the numbers stop
comparing.

## What this set covers, and what it does not

Covers: real Egyptian dialect, spontaneous speech with disfluencies, 13 speakers,
13 interviews, mixed gender, a realistic amount of English code-switching, a few
numbers and names, clean 16 kHz recordings.

Does not cover, and this is why a good score here is an indicator and not a verdict:

- **Overlap.** The source corpus cut each speaker's turn separately, so no clip has two
  people talking at once. SubFlow will meet overlap on real material and this set says
  nothing about it.
- **One voice per clip.** Each clip is a single speaker, so a cue that spans a speaker
  change is never tested.
- **Register.** These are interviews, close to a microphone, not vlogs, phone calls,
  street noise, music, shouting or whispering. There is no far-field or noisy audio.
- **Speakers.** 13 people, all students or staff at one Cairo university, mostly in
  their twenties. No children, no elderly voices, no regional accents from outside
  Cairo.
- **Content.** A few hundred words of vocabulary in total. Technical, religious,
  medical or legal vocabulary, and long numbers, are barely present.
- **Timing truth.** The reference boundaries are the corpus's own turn boundaries, so
  they are the moment a turn starts and ends. A subtitler might legitimately place a
  cue a little earlier; the bias number will show that as a constant offset.
- **Length.** 14 minutes is enough to see a big regression and not enough to prove a
  small improvement.

Treat it as a tripwire: if the numbers move a lot, something changed. It is not a
benchmark to publish and not a comparison against other apps.

## Adding clips, or using a different set

The script only needs two things: a folder of reference files and a folder of SRTs
with matching names.

A reference file is one line per segment, UTF-8, tab separated:

    start_ms<TAB>end_ms<TAB>text

    <start_ms><TAB><end_ms><TAB><private reference text omitted>
    <start_ms><TAB><end_ms><TAB><private reference text omitted>

`refs\eg-01-S04.txt` in the private folder is scored against `eg-01-S04.srt`,
`eg-01-S04_2.srt` and so on.
Any set in this format works, including one recorded in-house, which is the best way
to cover overlap, noise and the accents you actually sell into. Record with the phone
or a camera, keep it 16 kHz mono or better, and write the text by hand. 20 clips of
30 seconds is a useful addition; more is better.

`make_set.py` in this folder rebuilds the set from the source corpus, so the selection
and the splicing are reproducible rather than mysterious. It expects a local path: it
writes its `audio`, `refs` and `manifest.json` into the `out` folder next to the script,
so run it from a copy outside this repository and keep its output out of the tree. It
needs network access and ffmpeg; you do not need to run it to use the set.

## Licence and attribution

The audio comes from the ArzEn speech corpus (Hamed, Vu and Abdennadher, LREC 2020),
test split, via the repackaged copy at
`https://huggingface.co/datasets/marioraafat10/arzen-clean` (commit `b0ae14b`), which
states CC BY-SA 4.0. Read `NOTICE.md` before you ship this folder anywhere: the terms
of the original corpus are not stated as clearly as the repackaging suggests, so keep
this folder out of the installer and out of any public repository unless that is
confirmed. The scoring script and the procedure are ours and are not affected.

## Release-gate slot runs

The manual workflow `.github/workflows/asr-eval-models.yml` takes a full
`target_sha` and a comma-separated slot selection (`egyptian`, `msa`, `long`).
It checks out that exact commit, uses the pinned small-model revision for all
three gate slots, and retains the medium/large Egyptian model comparison.
Each slot runs independently and can be selected again without rerunning the
other slots.

Every slot builds the prescribed set, compares its generated lock with the
checked-in `set-v1.lock.json`, and runs `build_set.py --verify` before transcription.
It refuses to score a slot unless every expected SRT exists, exactly one per clip,
named `<clip>.srt`: a suffixed sibling left by an earlier attempt is not this
run's output, and two files for one clip would be resolved by the scorer picking
the newest, which the gate cannot see. An SRT that carries no cues is refused too:
the file is there and the name is right, and it still is not a transcript.
`write-metadata`
rechecks both the lock and complete SRT set in its own invocation before it can
mark a row complete or verified. Only complete metric JSON, run metadata and
timing JSON are uploaded; the result table is also kept as a seven-day artifact
as a fallback if the evaluation branch refuses the row commit. Audio, reference
text and SRTs stay on the ephemeral runner. A verified slot's row is recorded in
`RESULTS-v1.md` even if another selected slot fails. Before its first measured
dispatch, the evaluation branch can be run once with `push_probe=true`; that skips
measurement and asks the results job to push an empty test commit using its
workflow token.

The MSA result is a baseline, not a pass label. No previous-release MSA or long
result is recorded. A weak MSA result holds release; the decision is to fix and
remeasure, or explicitly ship without a quality claim. The workflow reports
measurements and does not define a numeric MSA cutoff.

The workflow pins ffmpeg to one exact version (`FFMPEG_VERSION`) and uses that
same binary for the build and for the verify step. `set-v1.lock.json` names the
build that made it, in an `ffmpeg` field holding the version string and the
SHA-256 of the binary, because a lock over audio bytes only means something
against one decoder. `verify-set` compares the runner's build with the lock's
before it compares a single file, and fails as an environment problem naming both
builds when they differ, so a different decoder is never reported as content
drift. To rebuild the lock, dispatch with `build_lock=true` from the evaluation
branch: the run builds the set with the pinned build, stamps the lock, and
uploads `set-v1.lock.json` with the version line and binary hash beside it.
Commit that artifact as the lock.
