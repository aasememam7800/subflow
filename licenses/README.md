# License notices — read this first

SubFlow ships the third-party components inventoried in
`THIRD_PARTY_LICENSES.md` (installed next to the executable). Full texts in
this folder: `GPL-3.0.txt`, `LGPL-3.0.txt`, `Apache-2.0.txt`.

## FFmpeg / ffprobe — GPL-3.0

The bundled `tools/ffmpeg.exe` and `tools/ffprobe.exe` are the gyan.dev
"release essentials" static build pinned in `ffmpeg.json` (FFmpeg 9.1,
archive SHA-256 verified at build time). That build is licensed under the
GNU General Public License version 3; its own `LICENSE` and `README.txt`
ship in `tools/` beside the binaries. FFmpeg is run as a separate process;
this notice does not relicense SubFlow's own code.

Corresponding source: the FFmpeg 9.1 source is at
https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz and the build scripts at
https://github.com/GyanD/codexffmpeg . Written offer: for at least three
years from the date you received this copy, you may request the complete
corresponding source for the exact bundled FFmpeg build by opening an issue
on the SubFlow repository (https://github.com/aasememam7800/sardoon) titled
"FFmpeg corresponding source request"; it will be provided at no charge via
a network download.

## Qt / PySide6 — LGPL-3.0

The Qt build uses Qt (QtCore, QtGui, QtWidgets, QtSvg) via PySide6 6.12.1
under the GNU Lesser General Public License version 3. Qt libraries ship as
separate, replaceable DLLs in the application folder (onedir, dynamic
linking); you may replace them with an interface-compatible modified Qt.
Full LGPL-3.0 and GPL-3.0 texts are in this folder. Qt source:
https://download.qt.io/archive/qt/ and PySide6 source:
https://code.qt.io/cgit/pyside/pyside-setup.git/ . Written offer: for at
least three years from receipt, request the complete corresponding Qt/PySide6
source for the exact shipped version via a repository issue titled
"Qt corresponding source request"; provided at no charge via network
download.

## Other components

MIT/Apache-2.0/BSD/MPL-2.0 components (faster-whisper, CTranslate2,
tokenizers, onnxruntime, PyAV, huggingface_hub, certifi, pip, sentencepiece,
pysubs2, tkinterdnd2, arabic-reshaper, uharfbuzz, keyring) and LGPL components
(fpdf2, python-bidi) are listed with versions, licenses and official
sources in `THIRD_PARTY_LICENSES.md`; their copyright and license notices
inside the shipped packages must be retained. The uharfbuzz wheel embeds
HarfBuzz; its Old MIT notice is in `HarfBuzz.txt`. Hy-MT3 (downloaded only with
explicit consent, not bundled) is Apache-2.0; see `Apache-2.0.txt`.
