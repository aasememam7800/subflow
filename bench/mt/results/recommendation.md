# Recommendation

Ranked on output quality, which is the instruction as of 2026-12-17. Size and
speed are reported as facts, not as reasons to exclude.

**BLEU and chrF here are reports, not thresholds.** No score in this directory
passes or fails anything: they are comparative measurements on one public test
set, they do not predict subtitle quality in absolute terms, and this benchmark
is not a release gate and does not run in CI. A low number is a reason to look,
not a verdict.

## The ranking

1. **Hy-MT3-1.8B** (Apache-2.0). Quality on ar->en is **unmeasured here**: no
   score for it exists in `results/table.md`, `results/metrics.json` has no entry
   for it, and `results/copycheck.json` records `lines: 0` for both directions.
   The only thing measured is the wrong-language check in `langcheck.py` (6
   FLORES cues per pair), which is correctness and not quality. What it does
   have is the widest language coverage of any engine listed (102 per its model
   card) and context handling. A number, if one is ever recorded, belongs in
   `results/table.md` beside the others, on the same text and with the same
   scorer.
2. **Argos** (ships today as the default). Respectable ar->en, weak en->ar, and
   a disqualifying defect: it returns the English source unchanged on 77 of 1012
   en->ar lines (7.6%), plus 33 more that are edited but still English. Those are
   two different defects - a copy and a half-translation - and together they put
   English text in an Arabic file on 110 of 1012 lines (10.9%). At the app's
   42-character cue length it is 4 of 150.
3. **OPUS-MT** (Apache-2.0 / CC-BY-4.0). Worse than Argos on ar->en by a wide
   margin (BLEU 7.11 against 29.35), and it loops: 56% of ar->en lines come out
   longer than 2.5x the reference, which is both a quality failure and the reason
   it runs at 0.7 lines/s.
4. **NLLB-200-distilled-600M**: not eligible. CC-BY-NC-4.0 grants reproduction
   and sharing of the weights, and of adapted weights, "for NonCommercial
   purposes only"; the plan includes a paid build. Also unmeasured here, because
   every route to a working int8 model on this box failed.
5. **Qwen3-1.7B** (Apache-2.0): the instruction-tuned class, measured last.

## The default

Hy-MT3 becomes the default when its model and server are present, which is what
`translate.AUTO_ORDER` already says; the change the product needs is to make
"present" the normal case rather than an expert setup. Argos stays selectable,
because it is the only engine that works with no download at all beyond its own
162 MB of packages.

## What the runner-up costs

Argos as runner-up: 162 MB, about 0.1 s/cue, and its en->ar copy-through remains
in the product as an option-level defect that the UI should flag rather than
hide. Hy-MT3 as runner-up: a 1.35 GB download plus a llama-server binary the user
must have, and minutes rather than seconds per 25-minute video.

## A pair the default cannot handle

Hy-MT3 is addressed by full language name and covers 102 languages per its model
card, so the failure mode is a language with no name in `translate.LANG_NAMES`,
which now raises instead of sending a code. Argos only knows the six packages in
`translate.PACKAGES`, so ar->ko and ar->ja pivot through English and anything
outside that set has no offline path. Whichever engine is default, the other
stays selectable and the UI must name the pairs the current choice cannot do
before the run, not after it.

## What 1.35 GB means

A user who already faces a 750 MB first run (ffmpeg plus faster-whisper) would
face about 2.1 GB before their first subtitle. That is a fact to show, not a
reason to refuse: the model download is already explicit and opt-in in
`hymt3.py`, and the size belongs next to the button.

## Dense dates, proper nouns and historical names

Measured on a 42-line subset of devtest where the English side has at least three
capitalised tokens and two digit-bearing tokens. Per engine, in
`results/table.md`; no figure from this subset is quoted as a general rate, and
an earlier 12% figure that was quoted for Argos alone is withdrawn as a
comparison between engines until every engine has been measured on it.

## Translation memory

`engine.py:534` writes every translated line into translation memory with no
check. A copied-through line is therefore cached and replayed on every later run,
even if the engine improves, so the first run's English line in an Arabic file
becomes permanent. That is a defect in the product, not in this benchmark, and it
is the reason "flag it and move on" is not a complete fix.
