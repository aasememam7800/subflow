# Third-party licenses

SubFlow bundles or downloads the components below. This file is an
inventory with the obligation that applies when shipping; it is not legal
advice. Verified against official project sources on 2026-12-16.

## Hy-MT3-1.8B (GGUF)

- Model: `Hy-MT3-1.8B-Q4_K_M.gguf` from
  [tencent/Hy-MT3-1.8B-GGUF](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF),
  pinned at revision `02969629feae5b30a9c084179517a5de188f8862`.
- License: Apache License 2.0 (SPDX: `Apache-2.0`).
  Full text: https://www.apache.org/licenses/LICENSE-2.0
- The model is not bundled with SubFlow. It is downloaded only after
  explicit user consent, verified by size and SHA-256
  (`bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942`)
  before activation, as recorded in `hymt3.json`.
- Attribution: Hy-MT3 model by Tencent, via the Hugging Face repository
  above. Redistribution of the model file must retain this notice and
  the Apache-2.0 license terms.

## Inventory

| Component | Version (as pinned/shipped) | License | Official source | Obligation when shipping |
|---|---|---|---|---|
| faster-whisper | 1.2.1 | MIT | https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE | Include copyright + MIT notice |
| Whisper model weights (downloaded on first use, not bundled) | per user choice | MIT | https://github.com/SYSTRAN/faster-whisper | Keep MIT notice if redistributed/bundled |
| CTranslate2 | 4.9.3 | MIT | https://github.com/OpenNMT/CTranslate2 | Include copyright + MIT notice |
| FFmpeg + ffprobe (gyan.dev "release essentials" static build, incl. libx264/libx265) | unpinned moving URL — must pin before release | GPL-3.0 (build is `--enable-gpl --enable-version3`; FFmpeg core is LGPL-2.1+, GPL parts make this build GPL) | https://www.gyan.dev/ffmpeg/builds/ · https://ffmpeg.org/legal.html | Ship GPL-3.0 text + notices; provide complete corresponding source or a written offer valid at least 3 years; keep as separate process (aggregation does not relicense SubFlow code). Currently LICENSE/README from the zip are not shipped — release blocker |
| Argos Translate library | not used (ctranslate2+sentencepiece used directly) | MIT or CC0 | https://github.com/argosopentech/argos-translate/blob/master/LICENSE | None currently |
| Argos `.argosmodel` packages ar_en 1.0, en_ar 1.0, en_ko 1.1, ko_en 1.1, en_ja 1.1, ja_en 1.1 (downloaded on demand, not bundled) | as listed | CC0 for the maintainer's training/packaging work per his audit; no license file inside packages | https://community.libretranslate.com/t/model-licenses-for-argos-translate/2442 | Attribution recommended; re-verify per-package dataset list before bundling/redistributing |
| llama.cpp (`llama-server`, user-supplied, not bundled) | unknown — pin if bundled | MIT | https://github.com/ggml-org/llama.cpp | If bundled: MIT notice + pinned version |
| Index-Translate (Bilibili IndexTeam) | not implemented/shipped | Apache-2.0 | https://huggingface.co/IndexTeam/Index-Translate-2B-GGUF | If adopted: Apache-2.0 notice + license copy, pinned revision |
| PySide6 / Qt (QtCore, QtGui, QtWidgets, QtSvg) | PySide6 6.12.1 | LGPL-3.0 for the modules used | https://doc.qt.io/qtforpython-6/overviews/qtdoc-lgpl.html · https://www.qt.io/development/open-source-lgpl-obligations | Dynamic linking only (onedir DLLs replaceable, no onefile/static); prominent LGPL notice + full LGPL-3.0/GPL-3.0 texts; complete corresponding Qt source or written offer under our own control (linking to qt.io is insufficient); user must be able to relink/replace Qt libs |
| Tcl/Tk (via CPython tkinter) | as bundled with CPython 3.11 | BSD-style Tcl/Tk license | https://www.tcl-lang.org/software/tcltk/license_terms.txt | Retain copyright notices; include license notice verbatim |
| Python (CPython) | 3.11 x64 (patch unpinned in CI) | PSF License Agreement v2 | https://docs.python.org/3.11/license.html | Retain PSF license + copyright notice |
| PyInstaller (build tool; bootloader embedded) | 6.22.3 | GPL-2.0-or-later with Bootloader Exception | https://github.com/pyinstaller/pyinstaller | None for the shipped app under the exception |
| Inno Setup (installer builder, Qt build) | 6.x (unpinned) | Inno Setup License (permissive) | https://jrsoftware.org/files/is/license.txt | Keep copyright/website notices in binary redistributions |
| NSIS (installer builder, local builds) | unpinned | zlib/libpng core; bzip2; CPL-1.0 with linking exception (LZMA) | https://nsis.sourceforge.io/Docs/AppendixI.html | Do not misrepresent origin; LZMA exception permits linking |
| Fonts | none bundled (system font names only) | — | — | Do not bundle Tahoma/Segoe UI/Arial files |

## Known gaps before a public release

1. FFmpeg: pin a specific gyan.dev build, ship its `LICENSE` and
   `README.txt`, and provide corresponding source or a 3-year written
   offer under our control. This is the top license risk.
2. Qt: prominent LGPL notice, full license texts, and corresponding Qt
   source under our control are not yet in place.
3. Argos model packages carry no in-package license file; reliance is on
   the maintainer's public audit statement. Downloaded on demand and not
   redistributed in the installer, which keeps risk low; re-verify before
   bundling.
4. Direct/transitive Python dependencies shipped via `collect_all`
   (sentencepiece, pysubs2, tkinterdnd2, fpdf2, arabic-reshaper,
   python-bidi, tokenizers, onnxruntime, PyAV — whose wheels embed FFmpeg
   libraries — huggingface_hub, certifi, pip) still need their own rows
   verified before release.
5. Unpinned versions (Python patch, Inno Setup, NSIS, FFmpeg) weaken
   corresponding-source reproducibility; pin them in CI.
