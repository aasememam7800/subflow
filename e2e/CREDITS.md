# e2e/arabic-sample.mp3

Real Arabic speech, used by the Windows end-to-end job (`.github/workflows/build-windows.yml`)
as the input to transcribe, translate and burn on the installed binary.

## Licence

**Public Domain Mark 1.0** (https://creativecommons.org/publicdomain/mark/1.0/).

The recording is a LibriVox recording. LibriVox releases every recording it
publishes into the public domain, and the Internet Archive item that hosts this
one carries the Public Domain Mark 1.0 as its licence.

## Source

- Item: كليلة ودمنة [Kalila wa dimna] by Abdullah Ibn al-Muqaffaʿ, LibriVox, 22 August 2026
- Item page: https://archive.org/details/kalilawadimna_2608_librivox
- File taken: `kalilawadimna_01_ibnalmuqaffa_64kb.mp3` (section 01, مقدمة صاحب النسخة)
  https://archive.org/download/kalilawadimna_2608_librivox/kalilawadimna_01_ibnalmuqaffa_64kb.mp3
- Read in Arabic by LibriVox volunteers.
- Downloaded on 17 December 2026.

## What was changed

Trimmed with ffmpeg from 1:00 to 1:24 of that file, i.e. the opening of the
text itself rather than the LibriVox announcement that precedes it, and
re-encoded to mono 22.05 kHz 64 kbps MP3. Nothing else was altered: no
denoising, no normalisation, no cutting inside a word.

    ffmpeg -ss 60 -t 24 -i kalilawadimna_01_ibnalmuqaffa_64kb.mp3 \
           -ac 1 -ar 22050 -b:a 64k -map_metadata -1 arabic-sample.mp3

24.0 seconds, 192,698 bytes, sha256
5694572dc00c94bf8f2a5e78341c8064f8b41382295e390bc275ad0e21923fd6

One speaker, no music, no background noise. The job muxes it onto a solid
colour frame with the pinned ffmpeg so the burn step has a video stream to
write subtitles into.
