# Third-party notices for SubFlow 4

This file lists every third-party component that is distributed inside the Windows
build, with its version and licence, and the notices those licences require. It was
generated on 2026-12-16 from the shipped payload itself (`app/_internal` in the
installer), not from the requirements files, so it also covers transitive packages
that nobody named on purpose.

Full licence texts are in `licenses/`. They ship next to the application.

## The build this describes

- Windows 10/11 64-bit, Python 3.11.9, packaged with PyInstaller in one-folder mode.
- ffmpeg and ffprobe: `FFmpeg version 9.1-essentials_build-www.gyan.dev`, configured with
  `--enable-gpl --enable-version3 --enable-libx264 --enable-libx265` and the rest of the
  gyan.dev essentials build. That build is **GPLv3**; see the written offer below.
- Qt 6.12.1 through PySide6 6.12.1, **LGPL-3.0**; see the written offer below.

## Components

| Component | Version | Licence | Where it is |
| --- | --- | --- | --- |
| arabic-reshaper | 3.1.0 | MIT | `arabic_reshaper-3.1.0.dist-info` |
| av | 18.1.1 | BSD-3-Clause | `av-18.1.1.dist-info` |
| click | 8.5.1 | BSD-3-Clause | `click-8.5.1.dist-info` |
| ctranslate2 | 4.9.3 | MIT | `ctranslate2-4.9.3.dist-info` |
| faster-whisper | 1.2.1 | MIT | `faster_whisper-1.2.1.dist-info` |
| fpdf2 | 2.9.0 | LGPL-3.0-only | `fpdf2-2.9.0.dist-info` |
| httpcore2 | 2.18.1 | BSD-3-Clause | `httpcore2-2.18.1.dist-info` |
| httpx2 | 2.18.1 | BSD-3-Clause | `httpx2-2.18.1.dist-info` |
| huggingface_hub | 2.7.0 | Apache-2.0 | `huggingface_hub-2.7.0.dist-info` |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | `numpy-2.4.6.dist-info` |
| onnxruntime | 1.32.0 | MIT | `onnxruntime-1.32.0.dist-info` |
| pip | 26.3.1 | MIT | `pip-26.3.1.dist-info` |
| pysubs2 | 1.8.1 | MIT | `pysubs2-1.8.1.dist-info` |
| python-bidi | 0.6.12 | LGPL-3.0 | `python_bidi-0.6.12.dist-info` |
| sentencepiece | 0.2.3 | Apache-2.0 | `sentencepiece-0.2.3.dist-info` |
| setuptools | 65.5.0 | MIT | `setuptools-65.5.0.dist-info` |
| tkinterdnd2 | 0.7.0 | MIT | `tkinterdnd2-0.7.0.dist-info` |
| tokenizers | 0.23.3 | Apache-2.0 | `tokenizers-0.23.3.dist-info` |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | `tqdm-4.70.1.dist-info` |
| PySide6 (Qt 6.12.1) | 6.12.1 | LGPL-3.0-only (or GPL-2.0/3.0) | PySide6/ and Qt6*.dll; no licence file shipped inside the package |
| shiboken6 | 6.12.1 | LGPL-3.0-only (or GPL-2.0/3.0) | shiboken6/; no licence file shipped inside the package |
| Pillow | not recorded in the payload | MIT-CMU | PIL/; licence per the project's PyPI metadata, version not in the build |
| PyYAML | not recorded in the payload | MIT | yaml/ (compiled only); licence per the project's PyPI metadata |
| CPython | 3.11.9 | PSF-2.0 | python311.dll, python3.dll, base_library.zip |
| Tcl/Tk | 8.6 | Tcl/Tk licence (BSD-style) | tcl86t.dll, tk86t.dll, _tcl_data/, _tk_data/ |
| OpenSSL | 3.x | Apache-2.0 | libcrypto-3*.dll, libssl-3*.dll |
| SQLite | 3.x | Public domain | sqlite3.dll, _sqlite3.pyd |
| FFmpeg and ffprobe | 9.1-essentials_build (gyan.dev) | GPL-3.0 | tools/ffmpeg.exe, tools/ffprobe.exe |
| Microsoft Visual C++ runtime and UCRT | 14.x | Microsoft redistributable terms | vcruntime140*.dll, msvcp140.dll, api-ms-win-*.dll, ucrtbase.dll |

## Written offers

### FFmpeg (GPLv3)

The bundled `ffmpeg.exe` and `ffprobe.exe` are a GPLv3 build. Their corresponding
source is available from two places, and we will send a copy on request:

- Upstream FFmpeg 9.1 source: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz
- The build scripts and configuration used for this exact binary:
  https://github.com/GyanD/codexffmpeg
- The binary package and its published sha256:
  https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip
  (sha256 b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd)

The exact configure line is recorded inside the binary and is reproduced here:

```
--enable-gpl --enable-version3 --enable-static --disable-w32threads --disable-autodetect
--enable-cairo --enable-fontconfig --enable-iconv --enable-gnutls --enable-libxml2
--enable-gmp --enable-bzlib --enable-lzma --enable-zlib --enable-libcurl --enable-libsrt
--enable-libssh --enable-libzmq --enable-avisynth --enable-sdl2 --enable-vapoursynth
--enable-libwebp --enable-libx264 --enable-libx265 --enable-libxvid --enable-libaom
--enable-libopenjpeg --enable-libvpx --enable-mediafoundation --enable-libass
--enable-libfreetype --enable-libfribidi --enable-libharfbuzz --enable-libvidstab
--enable-libvmaf --enable-libzimg --enable-amf --enable-cuda-llvm --enable-cuvid
--enable-dxva2 --enable-d3d11va --enable-d3d12va --enable-ffnvcodec --enable-libvpl
--enable-nvdec --enable-nvenc --enable-vaapi --enable-openal --enable-libgme
--enable-libopenmpt --enable-libopencore-amrwb --enable-libmp3lame --enable-libtheora
--enable-libvo-amrwbenc --enable-libgsm --enable-libopencore-amrnb --enable-libopus
--enable-libspeex --enable-libvorbis --enable-librubberband
```

FFmpeg is invoked as a separate executable over a pipe. No FFmpeg code is linked into
SubFlow's own modules.

### PySide6 and Qt (LGPL-3.0)

Qt 6.12.1 is used through PySide6 6.12.1 under LGPL-3.0. The licence text is in
`licenses/lgpl-3.0.txt`. The corresponding source of PySide6 and Qt is available from
https://download.qt.io/ and https://pypi.org/project/PySide6/, and we will send a copy
on request. The Qt libraries are shipped as separate DLLs in the application folder, so
they can be replaced with a modified build of the same version.

### Components without a licence file in the payload

PySide6, shiboken6, Pillow, PyYAML, CPython, Tcl/Tk, OpenSSL, SQLite and the Microsoft
runtime carry no licence file inside the package. Their licences above are taken from
the projects' published metadata; the full texts of the ones that require them are in
`licenses/`. Pillow and PyYAML do not record their version anywhere in the build, so
their versions are listed as not recorded rather than guessed.

## Licence texts

| Licence | File | Components |
| --- | --- | --- |
| GNU General Public License, version 3 | `licenses/gpl-3.0.txt` | FFmpeg |
| GNU Lesser General Public License, version 3 | `licenses/lgpl-3.0.txt` | PySide6, Qt, fpdf2, python-bidi, shiboken6 |
| Apache License, version 2.0 | `licenses/apache-2.0.txt` | huggingface_hub, sentencepiece, tokenizers |
| Mozilla Public License, version 2.0 | `licenses/mpl-2.0.txt` | tqdm |
| Python Software Foundation License, version 2 | `licenses/psf-2.0.txt` | CPython |
| MIT and BSD notices | `licenses/MIT-and-BSD-notices.txt` | every component listed there |
| Tcl/Tk licence | https://www.tcl.tk/software/tcltk/license.html | Tcl/Tk (text not bundled in the payload) |
| Microsoft redistributable terms | https://visualstudio.microsoft.com/license-terms/ | MSVC runtime and UCRT |

## What is not covered here

Whisper model weights, Argos translation packs and the optional demucs pack are not in
the installer. They are downloaded at run time by the user, under their own licences,
and the application does not redistribute them.


## Downloaded at first use (not shipped in this build)

These are not inside the installer. SubFlow downloads them only when the user picks the
engine that needs them, and verifies the pinned SHA-256 before using the file.

| Component | Version / file | Licence | Source |
| --- | --- | --- | --- |
| Hy-MT3-1.8B (translation model) | `Hy-MT3-1.8B-Q4_K_M.gguf`, 1,348,432,160 bytes, sha256 `bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942` | Apache-2.0 | https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF |
| Index-Translate-2B (translation model) | `Index-Translate-2B.Q4_K_M.gguf`, 1,312,164,352 bytes, sha256 `044b313d29342bd3b2c77cbb64023ca0d209bd9b3247763f9d162767ef2d746a` | Apache-2.0 | https://huggingface.co/IndexTeam/Index-Translate-2B-GGUF |
| llama.cpp (local inference runtime) | `llama-b12723-bin-win-cpu-x64.zip`, 25,227,581 bytes, sha256 `414e0f4e85b80a1b58d26904a2174016c9fdcf5d21b22130088e797673d9062f` | MIT | https://github.com/ggml-org/llama.cpp/releases/tag/b12723 |

Apache-2.0 and MIT both allow commercial redistribution of these files. Because they are
downloaded rather than distributed with SubFlow, their full texts are not in `licenses/`;
the model and runtime keep their own licence files in their repositories, and this table
is the record of what the application can fetch.
