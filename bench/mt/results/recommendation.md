# Recommendation (draft - numbers to be finalised from results/table.md)

## The default

Argos is the default today and it should not stay the default, for two reasons
that have nothing to do with taste.

1. It leaves English in Arabic files. On FLORES-200 en->ar it returns the source
   line unchanged on 110 of 1012 sentences (10.9%), and 4 of 150 at the app's
   42-character cue length. The app's copy gate only fires at 60% of lines, so
   every one of those reaches the user as English text in an Arabic file. A
   sampled check of 10 flagged lines found 0 false positives: they are the
   source, verbatim.
2. Its quality ceiling is low in the direction this app is used most. ar->en
   BLEU 29.4 / chrF 55.5 is respectable; en->ar BLEU 17.2 / chrF 41.9 is not,
   and the copy-through is part of why.

The same check on ar->en finds 0 copied lines and 0 wrong-language lines, so
this is an en->ar problem with the Argos en_ar package, not an "Argos is bad at
Arabic" problem, and it is worth saying that precisely: the ar_en package is the
good one.

## What to make the default

Depends on the two LLM numbers still running. The shape of the answer:

- If Hy-MT3 beats Argos on both Arabic directions by a margin that survives the
  speed cost, it becomes the default and Argos becomes the option, which is what
  Aasem asked for.
- If it only ties, it is not worth 1.35 GB plus a llama-server binary on top of a
  750 MB first run, and the honest move is to keep Argos as the default and fix
  the copy-through instead, because that is a defect and a tie is not an
  improvement.

## What the runner-up costs

- Argos as the runner-up: 162 MB, 0.08-0.10 s/cue, and the en->ar copy-through
  stays in the product as an option-level defect.
- Hy-MT3 as the runner-up: 1.35 GB download, plus the user has to have a
  llama-server binary on Windows, plus minutes per 25-minute video instead of
  seconds.

## A pair the default cannot handle

Hy-MT3 takes a language *name* and covers 102 languages per its card, so the
failure mode is not "no model for this pair" but "a language we have no name
for". Argos only knows the six packages in translate.PACKAGES, so ar->ko and
ar->ja pivot through English and anything outside that set has no offline path
at all. Whichever engine is default, the other must remain selectable, and the
UI must say which pairs the current choice cannot do rather than failing at the
end of a run.

## What the 1.35 GB means

A user who already faces a 750 MB first run (ffmpeg + faster-whisper) would face
about 2.1 GB before their first subtitle. On a metered or slow connection that
is the difference between trying the app and not. That argues for the model
being an explicit opt-in with a size shown before download - which is what
hymt3.py already does - and against making it a silent default.
