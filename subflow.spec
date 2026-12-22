# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Mihbar (onedir). Build with:  pyinstaller --noconfirm subflow.spec
#
# Why onedir and not onefile: onefile unpacks ~hundreds of MB to %TEMP% on every start
# (slow launch, more antivirus false positives). The NSIS installer packs the onedir folder.
import os
from PyInstaller.utils.hooks import collect_all, copy_metadata

HERE = os.path.abspath(SPECPATH)
TOOLS = os.path.join(HERE, "build", "tools")

# ffmpeg / ffprobe must ship inside the app (video_clean.tool_path looks in tools/).
for needed in ("ffmpeg.exe", "ffprobe.exe", "LICENSE", "README.txt"):
    if not os.path.exists(os.path.join(TOOLS, needed)):
        raise SystemExit("MISSING build\\tools\\%s - run build_exe.bat (or copy it there)." % needed)

datas = [
    (os.path.join(HERE, "lang.json"), "."),
    (os.path.join(HERE, "hymt3.json"), "."),
    (os.path.join(HERE, "THIRD_PARTY_LICENSES.md"), "."),
    (os.path.join(HERE, "app.ico"), "."),
    (os.path.join(HERE, "README.txt"), "."),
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
hiddenimports = ["ui", "i18n", "exports", "explorer_menu", "subtitles", "translate", "firstrun",
                 "musicpack", "lastrun", "diag", "qc", "report", "tm", "translation_qa", "delivery_qa", "glossary_tm", "engine_resilience", "hymt3",
                 # ملف المشروع التجريبي: يُستورد كسولًا عند تفعيل العلم فقط
                 "tk_project_adapter", "project_session", "project_writer",
                 "project_controller", "project_store", "job_queue",
                 "tkinter", "tkinter.ttk", "tkinter.filedialog",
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
    [os.path.join(HERE, "video_clean.py")],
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
    name="Mihbar",
    console=False,            # no black window
    icon=os.path.join(HERE, "app.ico"),
    version=os.path.join(HERE, "mihbar_version_info.txt"),    # what Explorer shows
    upx=False,                # UPX-packed exes are flagged by antivirus far more often
)
coll = COLLECT(exe, a.binaries, a.datas, name="Mihbar", upx=False)
