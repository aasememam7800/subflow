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
| FFmpeg + ffprobe (static build, incl. libx264/libx265). Primary: gyan.dev "release essentials" 9.1, pinned by URL + SHA-256. Fallback: BtbN GPL autobuild of the 9.1 branch, pinned separately by URL + SHA-256 | both pinned in `ffmpeg.json` and in `.github/workflows/build-windows.yml`; the build tries the primary then the fallback and fails if neither verifies | GPL-3.0 (build is `--enable-gpl --enable-version3`; FFmpeg core is LGPL-2.1+, GPL parts make this build GPL) | https://www.gyan.dev/ffmpeg/builds/ · https://github.com/FFmpeg-Builds/FFmpeg-Builds · https://ffmpeg.org/legal.html | Ship GPL-3.0 text + notices; provide complete corresponding source or a written offer valid at least 3 years; keep as separate process (aggregation does not relicense SubFlow code). LICENSE + README.txt from the archive ship in `tools/` (a build with no README of its own gets one that records its source and hash); GPL-3.0 text in `licenses/`; source + 3-year written offer in `licenses/README.md`. The two archives are different builds with different hashes — never treat them as one artifact |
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
| sentencepiece | 0.2.3 | Apache-2.0 | https://github.com/google/sentencepiece | Apache notice + license copy (`licenses/Apache-2.0.txt`) |
| pysubs2 | 1.8.1 | MIT | https://github.com/tkarabela/pysubs2 | Copyright + MIT notice in package |
| tkinterdnd2 | 0.7.0 | MIT | https://github.com/pmgagne/tkinterdnd2 | Copyright + MIT notice in package |
| fpdf2 | 2.9.0 | LGPL-3.0 | https://github.com/py-pdf/fpdf2 | LGPL notice + full text (`licenses/LGPL-3.0.txt`); replaceable pure-Python module |
| arabic-reshaper | 3.1.0 | MIT | https://github.com/mpcabd/python-arabic-reshaper | Copyright + MIT notice in package |
| python-bidi | 0.6.12 | LGPL-2.1-or-later | https://github.com/MeirKriheli/python-bidi | LGPL notice; replaceable pure-Python module |
| uharfbuzz (bundles HarfBuzz) | 0.57.0 (HarfBuzz 15.0.0) | Apache-2.0 bindings; Old MIT for HarfBuzz | https://github.com/trufont/uharfbuzz · https://github.com/harfbuzz/harfbuzz/blob/15.0.0/COPYING | Retain wheel license metadata + HarfBuzz notice (`licenses/HarfBuzz.txt`) |
| tokenizers (via faster-whisper) | transitive, resolved at build | Apache-2.0 | https://github.com/huggingface/tokenizers | Apache notice + license copy |
| onnxruntime (via faster-whisper) | transitive, resolved at build | MIT | https://github.com/microsoft/onnxruntime | Copyright + MIT notice in package |
| PyAV `av` (via faster-whisper; wheels embed FFmpeg libraries) | transitive, resolved at build | BSD-3-Clause (PyAV); embedded FFmpeg libraries LGPL-2.1-or-later/GPL per wheel build | https://github.com/PyAV-Org/PyAV | Retain BSD notice and wheel license files; verify exact wheel FFmpeg config before public release — open item |
| huggingface_hub | transitive, resolved at build | Apache-2.0 | https://github.com/huggingface/huggingface_hub | Apache notice + license copy |
| certifi | transitive, resolved at build | MPL-2.0 | https://github.com/certifi/python-certifi | MPL notice; source available upstream |
| pip (bundled for optional add-ons) | resolved at build | MIT | https://github.com/pypa/pip | Copyright + MIT notice in package |
| keyring (Qt build) | transitive, resolved at build | MIT | https://github.com/jaraco/keyring | Copyright + MIT notice in package |
| Fonts | none bundled (system font names only) | — | — | Do not bundle Tahoma/Segoe UI/Arial files |

## Known gaps before a public release

1. FFmpeg: pinned (9.1, SHA-256 in `ffmpeg.json`), with a second, separately
   pinned fallback build and a verified download step in the workflow;
   LICENSE/README shipped, GPL-3.0 text and source/written offer in
   `licenses/`. Remaining: confirm the offer channel is monitored for 3 years
   after each public release.
2. Qt: prominent LGPL notice, full LGPL-3.0/GPL-3.0 texts and source/written
   offer in `licenses/README.md`; DLLs replaceable (onedir). Remaining:
   verify on a clean Windows install that replacing Qt DLLs still launches.
3. Argos model packages carry no in-package license file; reliance is on
   the maintainer's public audit statement. Downloaded on demand and not
   redistributed in the installer, which keeps risk low; re-verify before
   bundling.
4. PyAV wheel embeds FFmpeg libraries: verify the exact resolved wheel's
   FFmpeg configuration/license files at release build time.
5. Transitive versions resolved at build (tokenizers, onnxruntime, av,
   huggingface_hub, certifi, pip, keyring) and Python patch/Inno/NSIS are
   not yet pinned; pin or record resolved versions in the release manifest.

> `.github/workflows/build-windows.yml` verifies the pinned hash and copies the
> LICENSE/README itself, with a second pinned source behind it. `build_exe.bat`
> still verifies only the primary pin.
