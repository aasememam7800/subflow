# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Sardoon (Qt UI, EXPERIMENTAL - not tested on Windows yet).
# Build with: pyinstaller --noconfirm subflow_qt.spec
#
# Why onedir and not onefile: onefile unpacks ~hundreds of MB to %TEMP% on every start
# (slow launch, more antivirus false positives). The NSIS installer packs the onedir folder.
import os
import sys
from PyInstaller.utils.hooks import collect_all, copy_metadata

HERE = os.path.abspath(SPECPATH)
TOOLS = os.path.join(HERE, "build", "tools")

# The version resource. An installed exe has to say which build it is, and the
# number comes from APP_VERSION in video_clean.py so it cannot drift from the
# release tag (tools/version_stamp.py refuses a tag that disagrees).
sys.path.insert(0, os.path.join(HERE, "tools"))
import brand
import version_stamp
VERSION_FILE = version_stamp.build(os.path.join(HERE, "build", "version_info_qt.txt"),
                                   exe_name=brand.PRODUCT_NAME,
                                   product_name=brand.PRODUCT_NAME + " 4",
                                   description=brand.PRODUCT_NAME + " 4", root=HERE)

# ffmpeg / ffprobe must ship inside the app (video_clean.tool_path looks in tools/).
for needed in ("ffmpeg.exe", "ffprobe.exe", "LICENSE", "README.txt"):
    if not os.path.exists(os.path.join(TOOLS, needed)):
        raise SystemExit("MISSING build\\tools\\%s - run build_exe.bat (or copy it there)." % needed)

datas = [
    (os.path.join(HERE, "lang.json"), "."),
    # خط الواجهة المرفق (Noto Sans Arabic) مع نص رخصته
    (os.path.join(HERE, "fonts"), "fonts"),
    (os.path.join(HERE, "app.ico"), "."),
    (os.path.join(HERE, "README.txt"), "."),
    (os.path.join(HERE, "THIRD_PARTY_LICENSES.md"), "."),
    (os.path.join(HERE, "hymt3.json"), "."),
    (os.path.join(TOOLS, "ffmpeg.exe"), "tools"),
    (os.path.join(TOOLS, "ffprobe.exe"), "tools"),
    (os.path.join(TOOLS, "LICENSE"), "tools"),
    (os.path.join(TOOLS, "README.txt"), "tools"),
    (os.path.join(HERE, "ffmpeg.json"), "."),
    (os.path.join(HERE, "licenses", "README.md"), "licenses"),
    (os.path.join(HERE, "licenses", "GPL-3.0.txt"), "licenses"),
    (os.path.join(HERE, "licenses", "LGPL-3.0.txt"), "licenses"),
    (os.path.join(HERE, "licenses", "Apache-2.0.txt"), "licenses"),
    (os.path.join(HERE, "licenses", "HarfBuzz.txt"), "licenses"),
]
binaries = []
hiddenimports = ["engine", "childproc", "diag", "events", "video_clean", "explorer_menu", "subflow_qt", "subflow_qt.window", "subflow_qt.pages",
                 "subflow_qt.widgets", "subflow_qt.worker", "subflow_qt.theme", "subflow_qt.strings",
                 "subflow_qt.icons", "subflow_qt.pages_tools", "subflow_qt.pages_editor",
                 "subflow_qt.pages_export", "subflow_qt.pages_music", "subflow_qt.pages_check",
                 "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtSvg",
                 "keyring", "keyring.backends.Windows", "keyring.backends.fail", "tm", "report", "qc", "ui", "i18n", "exports", "subtitles", "translate", "firstrun", "e2e_smoke",
                 "musicpack", "lastrun", "diag", "delivery_qa", "tkinter", "tkinter.ttk", "tkinter.filedialog",
                 "tkinter.messagebox", "tkinter.simpledialog"]

# Packages with native libs / data files that plain import analysis misses.
# "pip" is bundled so Mihbar.exe --pip can install the optional add-ons (run_cli_mode).
for package in ("faster_whisper", "ctranslate2", "tokenizers", "onnxruntime", "av",
                "tkinterdnd2", "sentencepiece", "pysubs2", "fpdf", "arabic_reshaper",
                "bidi", "uharfbuzz", "huggingface_hub", "certifi", "pip"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception as error:
        print("WARNING: could not collect %s: %s" % (package, error))
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden
    if package == "uharfbuzz":
        datas += copy_metadata(package)  # preserves the wheel's Apache-2.0 notice

# Optional add-ons are installed later into %LOCALAPPDATA%\SubFlow\packages, not bundled
# (torch + demucs alone are ~2.5 GB).
excludes = ["torch", "torchaudio", "demucs", "ffsubsync", "matplotlib", "IPython",
            "pytest", "scipy.tests", "numpy.tests"]

a = Analysis(
    [os.path.join(HERE, "subflow_qt_main.py")],
    pathex=[HERE],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=brand.PRODUCT_NAME,
    console=False,            # no black window
    icon=os.path.join(HERE, "app.ico"),
    version=VERSION_FILE,    # FileVersion/ProductVersion inside the exe
    upx=False,                # UPX-packed exes are flagged by antivirus far more often
)
coll = COLLECT(exe, a.binaries, a.datas, name=brand.PRODUCT_NAME, upx=False)
