# Translation samples: what a machine cannot check, and how to check it in ten minutes

A translation can be wrong in ways no script catches. "The output is in Latin
letters" is not evidence of anything: transliterated Arabic, half-migrated lines
and confident nonsense all pass that test. The question that matters is whether
the line is a correct rendering of what was said, and only a reader can answer
it. What this folder does is make that reading ten minutes of work instead of an
afternoon, and put the mechanical part - numbers, names, terms - under a check
that runs on every future change.

Four small pieces:

| file | what it does |
| --- | --- |
| `make_samples.py` | picks the lines worth reviewing from set v1: the ones carrying a number or a Latin word, one per clip, and records where each came from |
| `translate_samples.py` | fills `machine` by running the app's own offline engine on the sample text |
| `check_translation.py` | the mechanical pre-screen: numbers that did not survive, protected names and terms that vanished, output in the wrong language, and Latin-letter soup that reads as prose but is not |
| `make_worksheet.py` | one self-contained page (plus a CSV) where a person marks each line and saves the verdict |

## The ten minutes

    py -3.11 tests/asr-eval/translation/make_samples.py --set SET_DIR --out samples.json
    py -3.11 tests/asr-eval/translation/translate_samples.py samples.json --models MODELS_DIR
    py -3.11 tests/asr-eval/translation/check_translation.py samples.json --json checks.json
    py -3.11 tests/asr-eval/translation/make_worksheet.py samples.json --checks checks.json

Then open `worksheet.html`, and for each row read the source, read the machine
output, and click one of five verdicts: correct, number wrong, name or term
wrong, meaning wrong, not intelligible. Press Save and you get `review.json`.
Put it next to `samples.json`; `check_translation.py` will then show the human
verdict beside every automatic one, and the two disagreeing is the interesting
case.

`translate_samples.py` uses the app's own engine (`translate.translate_rows`), so
what is reviewed is what the product would produce on a machine with the same
offline models installed. With Hy-MT3 not installed, that is the Argos fallback,
which is the path a fresh install takes.

## What is automatic, and what is not

Automatic, on every run:

- **numbers survive** - every number in the source appears in the output. This is
  the check the user asked for and it is exact: a changed number is a defect.
- **names and terms survive** - each protected token (a Latin word, a number, a
  name added by hand) appears in the output.
- **target language** - the output is in the script of the target language.
- **reads as prose** - triage for Latin-letter soup: mostly-Latin output with no
  English function word in it, or tokens with no vowel. This flags a line for a
  human; it never passes one.
- **keeps the reference content** - when a reference translation exists, the
  output has to share a reasonable share of its words. A rendering that drops
  half the sentence is not a rendering.

Not automatic, ever:

- whether the line **means** what was said. That is the human verdict, and it is
  the only thing that turns a sample into a pass.

The distinction is deliberate: an automatic check that says "contains Latin
letters, therefore fine" is the exact failure this folder exists to prevent. The
scripts here only ever move a line from "unexamined" to "needs a reader" or
"mechanically broken". They never move it to "correct".

## Keeping it honest

- The source text is the set's reference line, not a transcription, so a bad
  transcription cannot make a translation look better or worse than it is.
- `origin` carries the clip and the time range, so a reviewer who wants the audio
  can open that clip in SubFlow and hear the exact seconds. The audio itself
  stays in the private set folder and is never copied here.
- The review JSON records who reviewed and when. A sample with no human verdict
  is reported as un-reviewed, not as a pass.
