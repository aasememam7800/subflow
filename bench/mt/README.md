# Offline translation engine benchmark

What this is: the measurement behind the choice of SubFlow's default local
translation engine, the numbers behind the runners-up, and the checks that keep
a wrong-language regression out of a release. Everything here runs on the stack
the app already ships (CTranslate2 + sentencepiece, CPU, int8), so a result here
is a result the app can reproduce.

Nothing in this directory is imported by the product.

## What is measured

**Quality** on FLORES-200 devtest, 1012 sentences per language, from Meta's
official distribution (`https://dl.fbaipublicfiles.com/nllb/flores200_dataset.tar.gz`).
Two metrics, both sacrebleu 2.6.0:

- BLEU with the `13a` tokenizer for Arabic and English targets.
- chrF2++ for every target, which is what `score.py` builds:
  `sacrebleu.metrics.CHRF(word_order=2)`. It is not plain chrF2, and the name in
  the table says so.
- For Japanese and Korean, chrF2++ is the only comparable number; the BLEU in
  `results/metrics.json` for those two uses the `char` tokenizer, because `13a`
  sees one token per sentence, and it is marked as such.
- The exact signature string for each score is stored in `results/metrics.json`,
  because a BLEU without its tokenizer is not a reproducible number.

**These scores are reports, not verdicts.** No number here is a pass/fail
threshold, none of it is a release gate, and none of it runs in CI. BLEU and
chrF on one public test set rank engines against each other; they do not predict
how a given engine will handle a given subtitle.

COMET was not used: it needs PyTorch plus a 2.3 GB XLM-R checkpoint and this
benchmark box has 2 GB of RAM. BLEU and chrF are the honest options here; a
machine with more memory can add COMET to `score.py` without changing anything
else.

**Speed** in the units a user feels: seconds per cue on 42-character cues (the
line limit the app itself uses) and minutes for a 25-minute video, taken as 625
cues / 25,000 characters.

**Wrong language** per engine and per pair: every output line is classified with
py3langid and a line that is not in the requested target language fails the pair.
This is a separate check from quality on purpose. A translation in the wrong
language can still score a plausible BLEU, and it is invisible to a user who
cannot read the target language. This check is what caught the Hy-MT3 defect
where `en -> ar` returned Persian for every cue. On the run recorded here it
passed on the engine: all 1,012 `en -> ar` lines came back Arabic - 1,007 `ar`,
4 `ary`, 1 `arz`, none Persian - so that defect is closed against the model and
not only against the code.

**Where the Hy-MT3 numbers came from.** The four `hymt3` entries in
`results/metrics.json` are one run on the benchmark machine, reported
2026-12-25, with the GGUF revision `bench/mt/fetch.py` pins. What that run did
not supply is recorded as missing rather than guessed: `results/hymt3-run.json`
holds its settings, and says that its exact command and its sacrebleu signature
strings were not supplied, so the scores are complete and the reproduction is
not. The copy-through check was not run on that output, which is why
`results/copycheck.json` still says `lines: 0` for the two Hy-MT3 pairs.

## The machine

One vCPU (Xeon 8375C), 2 GB RAM, no GPU, CPU-only CTranslate2 4.9.3 with int8
weights, beam 4, batch 16, **one intra-op thread (`--threads 1`)**. The thread
count is part of the measurement, not a detail: at the library's own default
this same engine scored 29.28 / 55.40 instead of 29.35 / 55.53 on ar->en, which
is 0.07 BLEU of drift from a setting nobody wrote down. Absolute times are therefore pessimistic for a
desktop: a typical 4-8 core laptop at the same settings is faster, but that is
an estimate and it is not in the table.

## Re-running it

```
python fetch.py   --data ../data --models ../models --pairs ar-en   # only what a run needs
python quality.py --models ../models --data ../data/flores200_dataset/devtest \
                  --engine argos --pair ar-en --threads 1 \
                  --out results/hyps/argos.ar-en.jsonl
python score.py   --data ../data/flores200_dataset/devtest --hyps results/hyps \
                  --out results/metrics.json
python speed.py   --models ../models --data ../data/flores200_dataset/devtest \
                  --engine argos --pair ar-en --out results/speed.json
python langcheck.py --models ../models --data ../data/flores200_dataset/devtest \
                  --engine argos --out results/langcheck.json
python table.py   --results results --out results/table.md
```

`quality.py` is resumable: re-running the same command continues where it
stopped, which is how the slow models were measured across several sittings.
It also writes `<out>.run.json` beside the hypotheses, and `score.py` copies the
thread count into `metrics.json`, so `table.md` can state it with the score.

`fetch.py --pairs ar-en` downloads only the packages that run needs: the Argos
packages and the CTranslate2 builds are per pair, and the GGUF builds are whole
models, so a pair-scoped fetch leaves them alone unless `--with-gguf` is passed.
A package that fails is named and the others still land.

## Local engines

Generated by `table.py` from the measured JSON, so no number here is typed by
hand. Licence facts are recorded in `table.py` with the page each was read from.

### Table 1 - ranking

Method: FLORES-200 devtest, sacrebleu 2.6.0, BLEU with the 13a tokenizer and chrF2++ with word_order=2 (`sacrebleu.metrics.CHRF(word_order=2)`), CPU only (CTranslate2 int8 for Argos and OPUS-MT, llama.cpp for the GGUF engines). Each row states its own line count: 1012 for ar<->en, 300 for en->ja and en->ko. Intra-op threads: 1. 8 score(s) below predate the record and do not state one: argos.ar-en, argos.en-ar, argos.en-ja, argos.en-ko, opus.ar-en, opus.en-ar, opus.en-ja, opus.en-ko.

| engine | ar->en | en->ar | s/cue | 25-min video | download | coverage | licence | ships? |
|---|---|---|---|---|---|---|---|---|
| Argos Translate (ships today as the default) | BLEU 29.4 / chrF2++ 55.5 (1012 lines) | BLEU 17.2 / chrF2++ 41.9 (1012 lines) | unmeasured | unmeasured | 78 + 84 MB | only the pairs in translate.PACKAGES (ar/en/ko/ja), pivoting through English | CC0 per the maintainer's audit; no licence file inside the packages | yes, attribution recommended |
| Hy-MT3-1.8B (GGUF Q4_K_M, llama.cpp) | BLEU 35.0 / chrF2++ 61.5 (1012 lines) | BLEU 23.8 / chrF2++ 52.1 (1012 lines) | unmeasured | unmeasured | 1348 MB | 102 languages per the model card; addressed by full language name | Apache-2.0 | yes, with the Apache-2.0 notice |
| Qwen3-1.7B-Instruct (GGUF Q4_K_M, llama.cpp) | unmeasured | unmeasured | unmeasured | unmeasured | 1107 MB | instruction-following, not a translation model; language set is whatever the prompt names | Apache-2.0 | yes, with the Apache-2.0 notice |
| OPUS-MT (Marian, CTranslate2 int8) | BLEU 7.1 / chrF2++ 40.3 (300 lines) | BLEU 12.0 / chrF2++ 44.3 (300 lines) | unmeasured | unmeasured | 77 per direction MB | one model per direction; no direct ar<->ko or ar<->ja | Apache-2.0 for ar-en/en-ar/en-jap; CC-BY-4.0 for tc-big-en-ko | yes, with attribution |
| NLLB-200-distilled-600M (CTranslate2 int8) | unmeasured | unmeasured | unmeasured | unmeasured | 622 MB | 200 languages, any direction | CC-BY-NC-4.0 | no: NC covers reproducing and sharing the weights (and adapted weights) for non-commercial purposes only |
| M2M100-418M (CTranslate2) | unmeasured | unmeasured | unmeasured | unmeasured | 1900 MB | 100 languages, any direction | MIT | yes |

### Table 2 - integrity (what BLEU hides)

| engine | pair | lines | copied through | exempt (names/numbers/links) | flagged | wrong language | false positives in sample |
|---|---|---|---|---|---|---|---|
| argos | ar-en | 1012 | 0 (0.0%) / 0 cues | 0 | 0 | 0 | see notes |
| argos | en-ar | 1012 | 77 (7.6%) / 4 cues | 0 | 110 | 33 | see notes |
| argos | en-ja | 300 | 0 (0.0%) | 0 | 0 | 0 | see notes |
| argos | en-ko | 300 | 0 (0.0%) | 0 | 1 | 1 | see notes |
| opus | ar-en | 300 | 0 (0.0%) | 0 | 0 | 0 | see notes |
| opus | en-ar | 300 | 0 (0.0%) | 0 | 0 | 0 | see notes |
| opus | en-ja | 300 | 0 (0.0%) | 0 | 0 | 0 | see notes |
| opus | en-ko | 16 | 0 (0.0%) | 0 | 3 | 3 | see notes |

Wrong-language check, per engine and pair (py3langid, 6 FLORES cues each):


### Table 3 - the pairs Argos does not do directly (en->ja, en->ko)

| engine | en->ja | en->ko |
|---|---|---|
| Argos Translate (ships today as the default) | chrF2++ 23.4 (300 lines) | chrF2++ 22.2 (300 lines) |
| Hy-MT3-1.8B (GGUF Q4_K_M, llama.cpp) | chrF2++ 31.7 (300 lines) | chrF2++ 34.2 (300 lines) |
| Qwen3-1.7B-Instruct (GGUF Q4_K_M, llama.cpp) | unmeasured | unmeasured |
| OPUS-MT (Marian, CTranslate2 int8) | chrF2++ 4.7 (300 lines) | chrF2++ 1.0 (16 lines) |
| NLLB-200-distilled-600M (CTranslate2 int8) | unmeasured | unmeasured |
| M2M100-418M (CTranslate2) | unmeasured | unmeasured |

The Argos rows here are the earlier 300-line run and were not re-measured on this machine, so a delta against them is not a same-machine delta. BLEU for en->ja and en->ko is in `results/metrics.json` and is not shown here: the tokenizer behind the Hy-MT3 ja/ko scores was not supplied with its run, and a 13a number cannot be read against a char number.

## Online engines

Read from the vendor's own pages on 2026-12-17. Prices and free tiers move; the
date is part of the number. "Videos" assumes 25,000 characters per 25-minute
video, the figure the product brief uses. Card means: does the vendor's own page
say a card is needed to get the free tier.

| engine | free tier (vendor page) | videos/month | paid rate | card | settings field | leaves the machine |
|---|---|---|---|---|---|---|
| DeepL | Developer plan: 1,000,000 characters total, one time, "will not reset". The old API Free plan (500,000/month) "can no longer be purchased" | 40 once | per-character plans on the pricing page | not stated on the page read | key only | every cue |
| Google Cloud Translation | first 500,000 characters/month free, applied as a $10 monthly credit | 20 | $20.00 / million characters (NMT) | yes: "to verify your identity" | key only | every cue |
| Azure Translator | F0: 2 million characters/month free | 80 | S1 rate renders client-side, not quoted | yes: "temporary $1 authorization placed on your card" at signup | key + region for a regional resource | every cue |
| Amazon Translate | 2 million characters/month for 12 months | 80 for a year | $15.00 / million characters | no: "A payment method isn't required to sign up for most new customers" | SigV4: access key + secret + region, not one field | every cue |
| OpenAI | no free tier on the API pricing page | 0 | gpt-6-luna $0.10 in / $0.50 out per 1M tokens | yes, billing required | key only | every cue |
| Gemini | Flash and Flash-Lite: "Free of charge" input and output, rate-limited per project | not character-metered | gemini-3.5-flash-lite $0.30 in / $2.50 out per 1M tokens | no card for the free tier; AI Studio creates a project and key after the terms | key only | every cue, and the free tier says "Used to improve our products: Yes" |
| LibreTranslate | self-hosted: free, your own CPU | unlimited, locally | hosted portal: $58/month | n/a self-hosted | endpoint, plus a key if the host requires one | nothing, self-hosted |
| MyMemory | keyless, 5,000 characters/day | 6 | none published | no | nothing | every cue |

Sources, all read 2026-12-17:

- DeepL: https://support.deepl.com/hc/en-us/articles/360021200939-DeepL-API-plans
- Google: https://cloud.google.com/translate/pricing and, for the card,
  https://cloud.google.com/free/docs/free-cloud-features
- Azure: https://azure.microsoft.com/en-us/pricing/details/cognitive-services/translator/,
  https://learn.microsoft.com/en-us/azure/ai-services/translator/text-translation/reference/v3/translate
  (401/403 behaviour), and https://azure.microsoft.com/en-us/free/ (the $1
  authorization at signup)
- Amazon: https://aws.amazon.com/translate/pricing/ and
  https://aws.amazon.com/free/free-tier-faqs/ (Q4, payment method)
- OpenAI: https://platform.openai.com/docs/pricing
- Gemini: https://ai.google.dev/gemini-api/docs/pricing,
  https://ai.google.dev/gemini-api/docs/rate-limits, https://ai.google.dev/gemini-api/docs/api-key
- LibreTranslate: https://docs.libretranslate.com/ and https://portal.libretranslate.com/
- MyMemory: https://mymemory.translated.net/doc/usagelimits.php

Where the vendor contradicts the roundup, the vendor wins: DeepL's free
allowance is a one-time 1,000,000 characters and not a monthly million; hosted
LibreTranslate lists $58/month and not $29; and Amazon does not require a card
for most new signups, which is the opposite of the usual assumption.

Ranked for "a normal user will spend ten minutes getting a free key": Azure F0
first (80 videos/month, key + region), Gemini second (no card, free tokens, but
the text trains Google's products unless they enable billing), Google third (20
videos/month, card for identity), Amazon fourth (80 videos/month but SigV4
credentials are three fields, not one), MyMemory fifth (6 videos/month, no key
at all), DeepL last (40 videos in total, then it stops).

### First call with a bad key

One code path for all of them, because the vendors disagree on detail but not on
shape: 401 and 403 mean "the key was rejected", 429 means "quota or rate", and
anything else is a network problem. The message the user sees on 401/403 must
name the two things that actually go wrong: a truncated paste, and the wrong
account or region. Azure's own reference documents 401 as "couldn't be
authenticated" and 403 as often meaning the free translations are used up, which
is the second most likely first experience.

## Limits of this benchmark

- FLORES is encyclopaedic and news text, not dialogue. It ranks engines against
  each other; it does not predict how a given engine handles an idiom in a
  subtitle. The 42-character cue set fixes length, not register.
- The LLM-class engines were measured on a 300-line subsample and the table says
  so, because a 1.7B model on one core is minutes per hundred lines.
- One core. Ratios between engines transfer better than absolute times.
- The Hy-MT3 run used settings the app does not use by default - one thread,
  greedy decoding, context 1024, max tokens 160 - and each pair was run once, so
  run-to-run variation on those numbers is unmeasured.
- The `en -> ja` and `en -> ko` Argos baselines were not re-measured beside the
  Hy-MT3 scores; they are the earlier 300-line run. Those two deltas are
  therefore not same-machine deltas, and Table 3 says so.
- BLEU for `en -> ja` and `en -> ko` needs a tokenizer the Hy-MT3 run did not
  record, so only chrF2 is compared on those two pairs.
