# -*- coding: utf-8 -*-
"""Regenerates THIRD-PARTY-NOTICES.md from a built payload.

    python tools/gen_third_party_notices.py path\\to\\dist\\SubFlow4\\_internal

It walks the dist-info metadata and the binaries that carry none, and writes the
notices file plus licenses/MIT-and-BSD-notices.txt. Long licence texts are kept in
licenses/ and are not overwritten.
"""

import glob
import sys
import hashlib
import io
import json
import os
import re
import shutil
import datetime

PAYLOAD = sys.argv[1] if len(sys.argv) > 1 else ""
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LICDIR = os.path.join(REPO, "licenses")
TEXTS = os.path.join(REPO, "licenses")
STAMP = datetime.date.today().isoformat()

if not PAYLOAD or not os.path.isdir(PAYLOAD):
    raise SystemExit("pass the built _internal folder as the first argument")

os.makedirs(LICDIR, exist_ok=True)

# ---------------------------------------------------------------- inventory

def metadata(path):
    info = {}
    with io.open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.startswith("Name: ") and "name" not in info:
                info["name"] = line[6:].strip()
            elif line.startswith("Version: ") and "version" not in info:
                info["version"] = line[9:].strip()
            elif line.startswith("License-Expression: ") and "licence" not in info:
                info["licence"] = line[18:].strip()
            elif line.startswith("License: ") and "licence" not in info:
                value = line[9:].strip()
                if value and value.upper() != "UNKNOWN":
                    info["licence"] = value
            elif line.startswith("Classifier: License") and "licence" not in info:
                info["licence"] = line.split("::")[-1].strip()
    return info


def licence_files(dist_info):
    found = []
    for pattern in ("licenses/*", "LICENSE*", "COPYING*"):
        found.extend(glob.glob(os.path.join(dist_info, pattern)))
    return sorted(set(path for path in found if os.path.isfile(path)))


def classify(text):
    upper = text.upper()
    if "GNU LESSER GENERAL PUBLIC LICENSE" in upper:
        return "LGPL-3.0"
    if "GNU GENERAL PUBLIC LICENSE" in upper and "LESSER" not in upper:
        return "GPL-3.0"
    if "APACHE LICENSE" in upper and "2.0" in upper:
        return "Apache-2.0"
    if "MOZILLA PUBLIC LICENSE" in upper:
        return "MPL-2.0"
    if "PERMISSION IS HEREBY GRANTED, FREE OF CHARGE" in upper:
        return "MIT"
    if "REDISTRIBUTION AND USE IN SOURCE AND BINARY FORMS" in upper:
        return "BSD-3-Clause"
    return ""


ALIASES = {
    "mit license": "MIT",
    "mit": "MIT",
    "apache software license": "Apache-2.0",
    "bsd license": "BSD-3-Clause",
    "gnu library or lesser general public license (lgpl)": "LGPL-3.0",
    "gnu lesser general public license v3 (lgplv3)": "LGPL-3.0",
}


def clean_licence(value):
    text = str(value or "").strip().lstrip(":").strip()
    return ALIASES.get(text.lower(), text)


def copyright_lines(text):
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("copyright") or "copyright (c)" in stripped.lower():
            if stripped not in lines and len(stripped) < 200:
                lines.append(stripped)
    return lines[:4]


components = []
for dist in sorted(glob.glob(os.path.join(PAYLOAD, "*.dist-info"))):
    info = metadata(os.path.join(dist, "METADATA"))
    if not info.get("name"):
        continue
    files = licence_files(dist)
    texts = []
    for path in files:
        try:
            texts.append(io.open(path, encoding="utf-8", errors="replace").read())
        except Exception:
            pass
    guess = classify("\n".join(texts)) if texts else ""
    components.append({
        "name": info.get("name"),
        "version": info.get("version", ""),
        "licence": clean_licence(info.get("licence", "") or guess or "see licence file"),
        "texts": texts,
        "source": os.path.basename(dist),
    })

# Components the payload carries without dist-info metadata.
MANUAL = [
    ("PySide6 (Qt 6.12.1)", "6.12.1", "LGPL-3.0-only (or GPL-2.0/3.0)",
     "PySide6/ and Qt6*.dll; no licence file shipped inside the package", ""),
    ("shiboken6", "6.12.1", "LGPL-3.0-only (or GPL-2.0/3.0)",
     "shiboken6/; no licence file shipped inside the package", ""),
    ("Pillow", "not recorded in the payload", "MIT-CMU",
     "PIL/; licence per the project's PyPI metadata, version not in the build", ""),
    ("PyYAML", "not recorded in the payload", "MIT",
     "yaml/ (compiled only); licence per the project's PyPI metadata", ""),
    ("CPython", "3.11.9", "PSF-2.0", "python311.dll, python3.dll, base_library.zip", ""),
    ("Tcl/Tk", "8.6", "Tcl/Tk licence (BSD-style)",
     "tcl86t.dll, tk86t.dll, _tcl_data/, _tk_data/", ""),
    ("OpenSSL", "3.x", "Apache-2.0", "libcrypto-3*.dll, libssl-3*.dll", ""),
    ("SQLite", "3.x", "Public domain", "sqlite3.dll, _sqlite3.pyd", ""),
    ("FFmpeg and ffprobe", "9.1-essentials_build (gyan.dev)", "GPL-3.0",
     "tools/ffmpeg.exe, tools/ffprobe.exe", ""),
    ("Microsoft Visual C++ runtime and UCRT", "14.x", "Microsoft redistributable terms",
     "vcruntime140*.dll, msvcp140.dll, api-ms-win-*.dll, ucrtbase.dll", ""),
]

# ---------------------------------------------------------------- licence texts

LONG_TEXTS = [
    ("GPL-3.0", "gpl-3.0.txt", "GNU General Public License, version 3"),
    ("LGPL-3.0", "lgpl-3.0.txt", "GNU Lesser General Public License, version 3"),
    ("Apache-2.0", "apache-2.0.txt", "Apache License, version 2.0"),
    ("MPL-2.0", "mpl-2.0.txt", "Mozilla Public License, version 2.0"),
    ("PSF-2.0", "psf-2.0.txt", "Python Software Foundation License, version 2"),
]
# النصوص الطويلة بتتقرا من licenses/ نفسها، فالسكربت بيشتغل من غير مسارات خارجية.
for name, source, _title in LONG_TEXTS:
    path = os.path.join(TEXTS, source)
    if os.path.exists(path) and os.path.abspath(path) != os.path.abspath(os.path.join(LICDIR, source)):
        shutil.copyfile(path, os.path.join(LICDIR, source))

# Per-component short notices (MIT / BSD) with their own copyright lines.
short = {}
for comp in components:
    joined = "\n".join(comp["texts"])
    kind = classify(joined) if joined else ""
    if kind in ("MIT", "BSD-3-Clause") and comp["name"] not in short:
        lines = copyright_lines(joined)
        if lines:
            short[comp["name"]] = (kind, lines)

notice_lines = ["Short notices for components under MIT and BSD-style licences.", ""]
for name in sorted(short):
    kind, lines = short[name]
    notice_lines.append("%s (%s)" % (name, kind))
    for line in lines:
        notice_lines.append("    " + line)
    notice_lines.append("")
io.open(os.path.join(LICDIR, "MIT-and-BSD-notices.txt"), "w", encoding="utf-8",
        newline="\n").write("\n".join(notice_lines))

# ---------------------------------------------------------------- the document

def cell(value):
    return str(value).replace("|", "\\|")


out = []
add = out.append
add("# Third-party notices for SubFlow 4")
add("")
add("This file lists every third-party component that is distributed inside the Windows")
add("build, with its version and licence, and the notices those licences require. It was")
add("generated on " + STAMP + " from the shipped payload itself (`app/_internal` in the")
add("installer), not from the requirements files, so it also covers transitive packages")
add("that nobody named on purpose.")
add("")
add("Full licence texts are in `licenses/`. They ship next to the application.")
add("")
add("## The build this describes")
add("")
add("- Windows 10/11 64-bit, Python 3.11.9, packaged with PyInstaller in one-folder mode.")
add("- ffmpeg and ffprobe: `FFmpeg version 9.1-essentials_build-www.gyan.dev`, configured with")
add("  `--enable-gpl --enable-version3 --enable-libx264 --enable-libx265` and the rest of the")
add("  gyan.dev essentials build. That build is **GPLv3**; see the written offer below.")
add("- Qt 6.12.1 through PySide6 6.12.1, **LGPL-3.0**; see the written offer below.")
add("")
add("## Components")
add("")
add("| Component | Version | Licence | Where it is |")
add("| --- | --- | --- | --- |")
for comp in components:
    add("| %s | %s | %s | `%s` |" % (cell(comp["name"]), cell(comp["version"] or "?"),
                                     cell(comp["licence"]), cell(comp["source"])))
for name, version, licence, where, _ in MANUAL:
    add("| %s | %s | %s | %s |" % (cell(name), cell(version), cell(licence), cell(where)))
add("")
add("## Written offers")
add("")
add("### FFmpeg (GPLv3)")
add("")
add("The bundled `ffmpeg.exe` and `ffprobe.exe` are a GPLv3 build. Their corresponding")
add("source is available from two places, and we will send a copy on request:")
add("")
add("- Upstream FFmpeg 9.1 source: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz")
add("- The build scripts and configuration used for this exact binary:")
add("  https://github.com/GyanD/codexffmpeg")
add("- The binary package and its published sha256:")
add("  https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip")
add("  (sha256 b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd)")
add("")
add("The exact configure line is recorded inside the binary and is reproduced here:")
add("")
add("```")
add("--enable-gpl --enable-version3 --enable-static --disable-w32threads --disable-autodetect")
add("--enable-cairo --enable-fontconfig --enable-iconv --enable-gnutls --enable-libxml2")
add("--enable-gmp --enable-bzlib --enable-lzma --enable-zlib --enable-libcurl --enable-libsrt")
add("--enable-libssh --enable-libzmq --enable-avisynth --enable-sdl2 --enable-vapoursynth")
add("--enable-libwebp --enable-libx264 --enable-libx265 --enable-libxvid --enable-libaom")
add("--enable-libopenjpeg --enable-libvpx --enable-mediafoundation --enable-libass")
add("--enable-libfreetype --enable-libfribidi --enable-libharfbuzz --enable-libvidstab")
add("--enable-libvmaf --enable-libzimg --enable-amf --enable-cuda-llvm --enable-cuvid")
add("--enable-dxva2 --enable-d3d11va --enable-d3d12va --enable-ffnvcodec --enable-libvpl")
add("--enable-nvdec --enable-nvenc --enable-vaapi --enable-openal --enable-libgme")
add("--enable-libopenmpt --enable-libopencore-amrwb --enable-libmp3lame --enable-libtheora")
add("--enable-libvo-amrwbenc --enable-libgsm --enable-libopencore-amrnb --enable-libopus")
add("--enable-libspeex --enable-libvorbis --enable-librubberband")
add("```")
add("")
add("FFmpeg is invoked as a separate executable over a pipe. No FFmpeg code is linked into")
add("SubFlow's own modules.")
add("")
add("### PySide6 and Qt (LGPL-3.0)")
add("")
add("Qt 6.12.1 is used through PySide6 6.12.1 under LGPL-3.0. The licence text is in")
add("`licenses/lgpl-3.0.txt`. The corresponding source of PySide6 and Qt is available from")
add("https://download.qt.io/ and https://pypi.org/project/PySide6/, and we will send a copy")
add("on request. The Qt libraries are shipped as separate DLLs in the application folder, so")
add("they can be replaced with a modified build of the same version.")
add("")
add("### Components without a licence file in the payload")
add("")
add("PySide6, shiboken6, Pillow, PyYAML, CPython, Tcl/Tk, OpenSSL, SQLite and the Microsoft")
add("runtime carry no licence file inside the package. Their licences above are taken from")
add("the projects' published metadata; the full texts of the ones that require them are in")
add("`licenses/`. Pillow and PyYAML do not record their version anywhere in the build, so")
add("their versions are listed as not recorded rather than guessed.")
add("")
add("## Licence texts")
add("")
add("| Licence | File | Components |")
add("| --- | --- | --- |")
for name, source, title in LONG_TEXTS:
    def uses(comp, name=name):
        upper = comp["licence"].upper()
        if name == "LGPL-3.0":
            return "LGPL" in upper
        if name == "GPL-3.0":
            return "GPL" in upper and "LGPL" not in upper
        if name == "PSF-2.0":
            return "PSF" in upper
        return name.split("-")[0].upper() in upper
    users = sorted(comp["name"] for comp in components if uses(comp))
    if name == "GPL-3.0":
        users.append("FFmpeg")
    if name == "LGPL-3.0":
        users.extend(["PySide6", "shiboken6", "Qt"])
    if name == "PSF-2.0":
        users.append("CPython")
    add("| %s | `licenses/%s` | %s |" % (title, source, ", ".join(sorted(set(users))) or "-"))
add("| MIT and BSD notices | `licenses/MIT-and-BSD-notices.txt` | every component listed there |")
add("| Tcl/Tk licence | https://www.tcl.tk/software/tcltk/license.html | Tcl/Tk (text not bundled in the payload) |")
add("| Microsoft redistributable terms | https://visualstudio.microsoft.com/license-terms/ | MSVC runtime and UCRT |")
add("")
add("## What is not covered here")
add("")
add("Whisper model weights, Argos translation packs and the optional demucs pack are not in")
add("the installer. They are downloaded at run time by the user, under their own licences,")
add("and the application does not redistribute them.")
add("")

io.open(os.path.join(REPO, "THIRD-PARTY-NOTICES.md"), "w", encoding="utf-8",
        newline="\n").write("\n".join(out))

print("components from dist-info:", len(components))
print("manual components:", len(MANUAL))
print("licence files written:", sorted(os.listdir(LICDIR)))
print("notices size:", os.path.getsize(os.path.join(REPO, "THIRD-PARTY-NOTICES.md")), "bytes")
