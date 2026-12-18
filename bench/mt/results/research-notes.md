# Research notes (benchmark + tables), gathered 2026-12-17

Everything here was read from the vendor or model owner's own page today unless
marked otherwise. Prices and limits change; re-check before shipping.

## Local model licences (source: Hugging Face model API cardData, read 2026-12-17)

| model | licence | gated | can it ship in a paid installer? |
|---|---|---|---|
| tencent/Hy-MT3-1.8B-GGUF | apache-2.0 | no | yes, with Apache-2.0 notice |
| Qwen/Qwen3-1.7B | apache-2.0 | no | yes |
| Qwen/Qwen3-4B | apache-2.0 | no | yes |
| google/gemma-3-1b-it | "gemma" (Gemma Terms of Use) | manual | no for this purpose: gated download, Google's own terms, not an OSI licence, and redistribution carries use restrictions |
| facebook/m2m100_418M | mit | no | yes |
| facebook/nllb-200-distilled-600M | cc-by-nc-4.0 | no | **no** - NonCommercial, so it cannot ship in a product we sell |
| Helsinki-NLP/opus-mt-ar-en | apache-2.0 | no | yes |
| Helsinki-NLP/opus-mt-en-ar | apache-2.0 | no | yes |
| Helsinki-NLP/opus-mt-en-jap | apache-2.0 | no | yes |
| Helsinki-NLP/opus-mt-tc-big-en-ko | cc-by-4.0 | no | yes, attribution required |
| IndexTeam/Index-Translate-2B-GGUF | apache-2.0 | no | yes |

Argos packages: THIRD_PARTY_LICENSES.md records CC0 for the maintainer's
packaging work, with the community thread
https://community.libretranslate.com/t/model-licenses-for-argos-translate/2442
as the only licence statement, and no licence file inside the packages. That is
weaker evidence than a licence field; treat as "attribution recommended,
re-verify per package before redistributing".

## Hy-MT3 prompt contract (model card, read 2026-12-17)

https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF

> Note: In the following examples, both source_lang and target_lang should use
> the full language names. Chinese names should be used in Chinese prompts, and
> English names should be used in English prompts.

Default English template:
"Translate the following text into `{target_lang}`. Note that you should only
output the translated result without any additional explanation: `{source_text}`"

SubFlow sends bare ISO codes ("from en to ar") in a template the card does not
document. See the defect report.

## Online engine prices and free tiers (all read 2026-12-17)

### DeepL
- https://support.deepl.com/hc/en-us/articles/360021200939-DeepL-API-plans
  "The DeepL API Developer plan allows developers to try out DeepL's API for
  free, with a total translation limit of 1,000,000 characters. Once this limit
  has been reached, it will not reset" - one-time, not monthly.
- https://www.deepl.com/en/pro-api (subscription plans, not API): Individual
  EUR 7.49/month billed annually = 300,000 characters/month; Team EUR 24.99 per
  user/month = 1,000,000 characters per user/month; Business EUR 49.99.
- The old recurring "API Free 500,000 chars/month" is not on DeepL's own pages
  today; third-party pages say it can no longer be purchased. Vendor wins: quote
  the 1,000,000 one-time Developer plan, not a monthly free allowance.

### Google Cloud Translation
- https://cloud.google.com/translate/pricing
- NMT text translation: first 500,000 characters per month free (applied as a
  $10 monthly credit), then $20.00 per million characters.
- LLM-based TextTranslation: $10.00 per million input characters and $10.00 per
  million output characters.
- Needs a billing-enabled Cloud project; the free monthly credit does not roll
  over.

### Azure Translator
- https://azure.microsoft.com/en-us/pricing/details/cognitive-services/translator/
- F0 free tier: "2 million characters of any combination of standard
  translation and custom translation training free per month".
- S1 per-million prices are rendered client-side on that page and came back as
  "$-" in the fetched text, so no S1 number is quoted here. Re-read on a browser
  before quoting a paid rate.

### Amazon Translate
- https://aws.amazon.com/translate/pricing/
- $15.00 per million characters.
- Free tier: 2 million characters per month for 12 months from the first
  translation request, does not roll over. Needs an AWS account with a card.

### OpenAI
- https://platform.openai.com/docs/pricing (prices per 1M tokens)
- gpt-6-luna: $0.10 input / $0.50 output
- gpt-6.1-terra: $1.00 / $5.00
- gpt-6.2-sol: $2.00 / $10.00
- Token pricing, not characters: a character count has to be estimated from
  tokens (roughly 3-4 characters per token for Latin script, fewer for Arabic).

### Gemini
- https://ai.google.dev/gemini-api/docs/pricing
- gemini-3.5-flash-lite: free tier "Free of charge" input and output; paid
  $0.30 input / $2.50 output per 1M tokens.
- gemini-2.5-flash-lite: free tier free; paid $0.10 input / $0.40 output.
- Free tier rows also say "Used to improve our products: Yes" - subtitle text
  sent on the free tier is training data. That matters more than the price.
- Rate limits: https://ai.google.dev/gemini-api/docs/rate-limits (RPD/RPM tables
  are rendered client-side; the page states limits are per project and RPD
  resets at midnight Pacific).

### LibreTranslate
- Self-hosted: free, open source, `pip install libretranslate`, docs at
  https://docs.libretranslate.com/
- Hosted: https://portal.libretranslate.com/ shows **$58 / month** (the roundup
  figure of $29 is not what the vendor shows today), and their FAQ says they do
  not give free low-volume keys.

### MyMemory
- https://mymemory.translated.net/doc/usagelimits.php
- "Free, anonymous usage is limited to 5000 chars/day."
- Keyless, no signup. Already wired in translate.py as an online engine.
