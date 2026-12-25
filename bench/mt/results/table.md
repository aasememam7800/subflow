### Table 1 - ranking

Method: FLORES-200 devtest, 1012 sentences per pair, sacrebleu 2.6.0, CPU-only CTranslate2 int8. These scores do not record their intra-op thread count; a re-run has to state one (`quality.py --threads N`) before its number can be compared with them.

| engine | ar->en | en->ar | s/cue | 25-min video | download | coverage | licence | ships? |
|---|---|---|---|---|---|---|---|---|
| Argos Translate (ships today as the default) | BLEU 29.4 / chrF 55.5 (1012 lines) | BLEU 17.2 / chrF 41.9 (1012 lines) | unmeasured | unmeasured | 78 + 84 MB | only the pairs in translate.PACKAGES (ar/en/ko/ja), pivoting through English | CC0 per the maintainer's audit; no licence file inside the packages | yes, attribution recommended |
| Hy-MT3-1.8B (GGUF Q4_K_M, llama.cpp) | unmeasured | unmeasured | unmeasured | unmeasured | 1348 MB | 102 languages per the model card; addressed by full language name | Apache-2.0 | yes, with the Apache-2.0 notice |
| Qwen3-1.7B-Instruct (GGUF Q4_K_M, llama.cpp) | unmeasured | unmeasured | unmeasured | unmeasured | 1107 MB | instruction-following, not a translation model; language set is whatever the prompt names | Apache-2.0 | yes, with the Apache-2.0 notice |
| OPUS-MT (Marian, CTranslate2 int8) | BLEU 7.1 / chrF 40.3 (300 lines) | BLEU 12.0 / chrF 44.3 (300 lines) | unmeasured | unmeasured | 77 per direction MB | one model per direction; no direct ar<->ko or ar<->ja | Apache-2.0 for ar-en/en-ar/en-jap; CC-BY-4.0 for tc-big-en-ko | yes, with attribution |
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

