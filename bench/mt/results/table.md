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
