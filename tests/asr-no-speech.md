# Real-audio no-speech regression

This suite runs the production SubFlow transcription path with FFmpeg, faster-whisper 1.2.1 / CTranslate2 4.9.3 and the multilingual Systran Whisper **small** checkpoint on CPU int8. Auto language and word timestamps are enabled. Denoise is on. The empty-result tests run the real Qt worker with automatic Arabic translation enabled and verify it never calls the downstream stage and writes no subtitle or text output. The speech cases inspect the actual generated cues. No media, model downloads or Qt display are needed for the default unit suite.

## How this is split from the rule tests

The rule itself — `qc.is_likely_non_speech` and `qc.needs_original_voice_check` — is covered by `tests/test_no_speech_rule.py`, which needs no model, no audio and no FFmpeg, so it runs in CI on every commit. It pins the thresholds, the missing-evidence behaviour and the difference between "drop this cue" and "corroborate this cue".

This file is the acoustic evidence on top of that. It is **not** discovered by `tools/run_tests.py` (the name does not match `test_*.py`) because every case needs real Whisper fixtures, and a suite whose only proof skips wherever the fixtures are absent is a suite nobody is checking. Run it deliberately:

```bash
SUBFLOW_ASR_FIXTURES=/path/to/fixtures python tests/asr_no_speech_e2e.py
SUBFLOW_ASR_FIXTURES=/path/to/fixtures SUBFLOW_ASR_DEMUCS=1 python tests/asr_no_speech_e2e.py
```

## Prepare local inputs

Download the following into an external directory using the listed names. The regression generates the cuts and mixes with FFmpeg; no fixture media is stored in the repo or included in a release.

| Name | Original and license | Use |
| --- | --- | --- |
| `sintel.webm` | [Sintel by the Blender Foundation](https://commons.wikimedia.org/wiki/File:Sintel_movie_-_Blender_Fondation.ogv), [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/); [240p VP9 source](https://upload.wikimedia.org/wikipedia/commons/transcoded/7/79/Sintel_movie_-_Blender_Fondation.ogv/Sintel_movie_-_Blender_Fondation.ogv.240p.vp9.webm) | Credits `[845,857)`; English dialogue with score `[106,137)`; both re-encoded as H.264/AAC. The line at `[106.55,109.35)` is also used in music mixes and attenuated 24 dB with low-pass and echoes to simulate a distant speaker. |
| `pamgaea.mp3` | [Pamgaea by Kevin MacLeod](https://incompetech.com/music/royalty-free/mp3-royaltyfree/Pamgaea.mp3), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Beat `[26,38)` and as a music bed in mixes. |
| `fluidscape.mp3` | [Fluidscape by Kevin MacLeod](https://incompetech.com/music/royalty-free/mp3-royaltyfree/Fluidscape.mp3), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Ambient bed `[15,27)`. |
| `odyssey.mp3` | [Odyssey by Kevin MacLeod](https://incompetech.com/music/royalty-free/mp3-royaltyfree/Odyssey.mp3), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Cinematic music `[12,24)`. |
| `jfk.wav` | [whisper.cpp fixture](https://raw.githubusercontent.com/ggerganov/whisper.cpp/b0a11594aec50892a02cd8d129eee2dfe93a8bb8/samples/jfk.wav), excerpt of [JFK's public-domain inaugural address](https://www.jfklibrary.org/asset-viewer/archives/jfkwha-001) | `[2.84,11)` mixed under a loud music bed. |
| `whisper.wav` | [Audio File S2](https://journals.plos.org/plosone/article/file?type=supplementary&id=10.1371/journal.pone.0086980.s002), Ruggles, Freyman, and Oxenham, [PLOS ONE 2014](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0086980), Creative Commons Attribution | Human whispered sentence, unmodified input. |
| `hello.ogg` | [Dvortygirl, US-English "hello"](https://commons.wikimedia.org/wiki/File:En-us-hello.ogg), [download](https://upload.wikimedia.org/wikipedia/commons/5/52/En-us-hello.ogg), released into the public domain | One recorded word, padded with silence. |

Music credit and licensing: [Incompetech licensing FAQ](https://incompetech.com/music/royalty-free/faq.html). The silence control is five seconds of black video with FFmpeg `anullsrc` audio.

## Run

Use Python 3.11 with `requirements-qt.txt` and `requirements.txt` installed, and FFmpeg/ffprobe on PATH. Set `SUBFLOW_ASR_FIXTURES` to the directory above and run:

```text
python -m unittest discover -s tests -p test_no_speech_pipeline.py -v
```

Set `SUBFLOW_ASR_SMALL_MODEL` to the path of a local Systran faster-whisper-small snapshot, or leave it unset to use the installed/cached `small` model (which may download on first use). For full separation runs set `SUBFLOW_ASR_DEMUCS=1`, install Demucs 4.0.1 and cache the default `htdemucs` weights. The non-silence cases fail if separation silently falls back to unseparated audio. On all-zero audio htdemucs itself can fail; the silence test permits the application's normal fallback there and still requires an empty result. You can run individual cases from the repository root with `PYTHONPATH=.:tests python -m unittest test_no_speech_pipeline.NoSpeechPipelineTests.test_credits_skip_automatic_arabic_translation` (use the equivalent path syntax on Windows).

Demucs keeps its default time shift, but SubFlow seeds the separation subprocess so the shift is repeatable on the same software and hardware stack. Cross-machine byte identity is not guaranteed. Individual transcript scores are not the assertions. With denoise on, the credits and the music bed can contain VAD false positives; a positive VAD region or an English language guess is not itself evidence for a subtitle. On a constrained Linux runner, default htdemucs was killed under the system allocator; the same default command completed when run with jemalloc and one CPU thread. This was a test environment workaround, not a product dependency or a change to separation options.
