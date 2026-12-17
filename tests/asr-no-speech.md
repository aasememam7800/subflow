# Real-audio no-speech regression

This suite runs the production SubFlow transcription path with FFmpeg, faster-whisper 1.2.1 / CTranslate2 4.9.3 and the multilingual Systran Whisper **small** checkpoint on CPU int8. Auto language and word timestamps are enabled. Denoise is on. The empty-result tests run the real Qt worker with automatic Arabic translation enabled and verify it never calls the downstream stage and writes no subtitle or text output. The speech cases inspect the actual generated cues. No media, model downloads or Qt display are needed for the default unit suite.

## How this is split from the rule tests

The pure rule is covered by `tests/test_no_speech_rule.py`. `tests/test_no_speech_pipeline_wiring.py` covers the production transcription and Qt worker wiring with fake raw/processed tracks: original-track overlap, fallback when denoise removes all VAD activity, and skipping Arabic translation when no cue is left. They run on every push with the normal unit suite and do not download Whisper or media.

The acoustic suite deliberately stays outside normal `test_*.py` discovery. GitHub Actions' **Real-audio no-speech regression** runs it weekly and on manual dispatch with real fixtures, in separate jobs with Demucs off and on. A fixture download/setup failure, skipped selected case or zero execution fails the job.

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

Use Python 3.11 with `requirements-qt.txt` installed, and FFmpeg/ffprobe on PATH. From the repository root, set `SUBFLOW_ASR_FIXTURES` to the fixture directory and invoke the script, not default unittest discovery:

```bash
SUBFLOW_ASR_FIXTURES=/path/to/fixtures python tests/asr_no_speech_e2e.py
SUBFLOW_ASR_FIXTURES=/path/to/fixtures SUBFLOW_ASR_DEMUCS=1 python tests/asr_no_speech_e2e.py
```

On Windows, set those environment variables in the shell before running `python tests/asr_no_speech_e2e.py`. A successful run prints the number of cases executed (10 without Demucs, 11 with Demucs; add 6 when the exact acceptance files are included). No cases, missing fixtures, an unknown test name, or an incomplete run exit nonzero. To select one case, append its method name, for example `python tests/asr_no_speech_e2e.py test_credits_skip_automatic_arabic_translation`.

Set `SUBFLOW_ASR_SMALL_MODEL` to the path of a local Systran faster-whisper-small snapshot, or leave it unset to use the installed/cached `small` model (which may download on first use). For full separation runs install Demucs 4.0.1 and cache or permit downloading the default `htdemucs` weights. The non-silence cases fail if separation silently falls back to unseparated audio. On all-zero audio htdemucs itself can fail; the silence test permits the application's normal fallback there and still requires an empty result.

### Exact acceptance sentinels

The scheduled Demucs job additionally fetches the exact six MP4s from [the acceptance run's checkout](https://github.com/aasememam7800/subflow/tree/de2aadcc2070666798894023cb93da55caef30de/tests/acceptance-video/media). Set `SUBFLOW_ASR_SENTINEL_FIXTURES` to a local directory with the same files to run them locally. The suite verifies every SHA-256 before use. Credits (`music_only`, Sintel, CC BY 3.0), crowd (`sports`, AUS v IRE, Hughesdarren, CC BY-SA 4.0), generated `silence`, `applause` (Sandermotions, CC0) and `beat` (Nesnad, CC BY 3.0) must all produce no subtitle or translation call. `noise` is an Arabic market field report (Middle East News Agency, CC BY 3.0), so it must keep speech. See the [pinned acceptance manifest](https://github.com/aasememam7800/subflow/blob/de2aadcc2070666798894023cb93da55caef30de/tests/acceptance-video/manifest.json) for sources and intervals.

A genuine "hello" followed by about 9 seconds of silence is a separate positive control. Sparse early cues plus a long silent tail are not, on their own, evidence of hallucination.

Demucs keeps its default time shift, but SubFlow seeds the separation subprocess so the shift is repeatable on the same software and hardware stack. Cross-machine byte identity is not guaranteed. Individual transcript scores are not the assertions. With denoise on, the credits and the music bed can contain VAD false positives; a positive VAD region or an English language guess is not itself evidence for a subtitle. On a constrained Linux runner, default htdemucs was killed under the system allocator; the same default command completed when run with jemalloc and one CPU thread. This was a test environment workaround, not a product dependency or a change to separation options.
