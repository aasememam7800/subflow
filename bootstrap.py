# -*- coding: utf-8 -*-
"""
SubFlow bootstrap
بيتأكد إن كل الأدوات موجودة، ويثبت الناقص، وبعدين يطبع تقرير.

بيتشغّل من setup.bat بعد نسخ الملفات:  py -3.11 bootstrap.py
لو عايز تشوف الحالة بس من غير تثبيت:  py -3.11 bootstrap.py --check
"""

import importlib.util
import os
import shutil
import subprocess
import sys

DEST = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(DEST, "setup-log.txt")
APP_VERSION = "4.0.0"

PACKAGES = [
    ("faster_whisper", "faster-whisper"),
    ("fpdf", "fpdf2"),
    ("arabic_reshaper", "arabic-reshaper"),
    ("bidi", "python-bidi"),
    ("uharfbuzz", "uharfbuzz"),
    ("tkinterdnd2", "tkinterdnd2"),
    ("pysubs2", "pysubs2"),
    ("ctranslate2", "ctranslate2"),
    ("sentencepiece", "sentencepiece"),
]

OPTIONAL_PACKAGES = {"uharfbuzz"}

# الملف اللي فيه نفس الحزم بإصدارها وبصمتها. مفيش تثبيت من غيره: pip install
# <اسم> الحر هو اللي كان بيجيب نسخة مختلفة كل مرة من غير ما حد يعرف.
PINNED_REQUIREMENTS = "requirements-win-py311.txt"

def out(text=""):
    print(text, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except Exception:
        pass


def run(command, timeout=1800):
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", timeout=timeout,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.returncode, result.stdout or ""
    except Exception as error:
        return 1, str(error)


def have_module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def pinned_requirements():
    """مسار ملف الحزم المثبّتة جانب bootstrap.py، أو "" لو مش موجود."""
    path = os.path.join(DEST, PINNED_REQUIREMENTS)
    return path if os.path.isfile(path) else ""


def have_ffmpeg():
    return shutil.which("ffmpeg") is not None


def have_winget():
    return shutil.which("winget") is not None


def subtitle_edit():
    """The same search the feature uses, so the report cannot disagree with it.

    This used to be its own two paths, and video_clean.find_subtitle_edit searched
    more places than these: a person whose Subtitle Edit lived anywhere else was
    told it was not installed by a report, on the same machine where the app would
    find it and open it a minute later.
    """
    import subtitle_edit_path
    return subtitle_edit_path.find()


def subtitle_edit_line():
    """The line a person reads about Subtitle Edit, in the report.

    A function rather than a format string inline, so a test can read what the
    report says about a machine instead of re-deriving it.
    """
    return "  %s  Subtitle Edit" % ("OK  " if subtitle_edit() else "--  (اختياري، مش متثبت)")


def winget_install(package_id, name):
    out("  بننزّل %s من winget..." % name)
    code, text = run(["winget", "install", "--id", package_id, "-e", "--silent",
                      "--accept-package-agreements", "--accept-source-agreements"])
    if code == 0:
        out("  OK   %s" % name)
        return True
    out("  FAILED  %s (كود %d)" % (name, code))
    for line in (text or "").strip().splitlines()[-3:]:
        out("    " + line)
    return False


def have_python():
    """هل فيه Python 3.11؟ للفحص بس، من غير أي تسطيب."""
    # إحنا شغالين دلوقتي على 3.11؟ يبقى موجود، مهما كانت الطريقة اللي اتشغّل بيها
    if sys.version_info[:2] == (3, 11):
        out("  OK   Python %s" % sys.version.split()[0])
        return True
    if shutil.which("py"):
        code, text = run(["py", "-3.11", "-c", "import sys; print(sys.version.split()[0])"])
        if code == 0:
            out("  OK   Python %s" % text.strip())
            return True
    out("  FAILED  Python 3.11 مش موجود.")
    return False


def install_python():
    # إحنا شغالين على 3.11 دلوقتي؟ يبقى مش محتاجين نثبت حاجة
    if sys.version_info[:2] == (3, 11):
        out("  OK   Python %s" % sys.version.split()[0])
        return True
    if shutil.which("py"):
        code, text = run(["py", "-3.11", "-c", "import sys; print(sys.version.split()[0])"])
        if code == 0:
            out("  OK   Python %s" % text.strip())
            return True
    out("  Python 3.11 مش موجود.")
    if not have_winget():
        out("  FAILED  winget مش موجود، فمش قادر أنزّل Python لوحده.")
        out("  نزّله من https://www.python.org/downloads/windows/ (اختار 3.11) وبعدين شغّل setup.bat تاني.")
        return False
    if winget_install("Python.Python.3.11", "Python 3.11"):
        code, text = run(["py", "-3.11", "-c", "import sys; print(sys.version.split()[0])"])
        if code == 0:
            out("  OK   Python %s" % text.strip())
            return True
    out("  FAILED  Python لسه مش شغال. اقفل نافذة setup وافتحها تاني، أو نزّله من python.org.")
    return False


def install_ffmpeg():
    if have_ffmpeg():
        code, text = run(["ffmpeg", "-version"])
        first = (text or "").strip().splitlines()[0] if text.strip() else "ffmpeg"
        out("  OK   %s" % first[:60])
        return True
    out("  ffmpeg مش موجود في PATH.")
    if have_winget() and winget_install("Gyan.FFmpeg", "ffmpeg"):
        if have_ffmpeg():
            return True
        # winget نجح بس الـPATH في العملية دي قديم، وده مش فشل
        out("  OK   ffmpeg اتنزّل. محتاج تقفل النافذة وتفتح البرنامج تاني عشان PATH يتحدّث.")
        return True
    out("  FAILED  ffmpeg مش متاح. نزّله من https://www.gyan.dev/ffmpeg/builds/")
    out("  وفك الضغط وحط فولدر bin بتاعه في PATH.")
    return False


def install_packages():
    missing = [(module, package) for module, package in PACKAGES
               if module not in OPTIONAL_PACKAGES and not have_module(module)]
    if not missing:
        out("  OK   كل حزم بايثون موجودة")
        return core_packages_available()
    path = pinned_requirements()
    if not path:
        out("  FAILED  %s مش جانب البرنامج، ومفيش تثبيت من غيره." % PINNED_REQUIREMENTS)
        for module, package in missing:
            out("  %s  %s" % (package_status(module), package))
        return core_packages_available()
    # مرة واحدة للشجرة كلها: --require-hashes بيرفض أي ملف مش بصمته مكتوبة هنا.
    out("  بنثبت من %s (إصدار وبصمة) ..." % PINNED_REQUIREMENTS)
    code, text = run([sys.executable, "-m", "pip", "install", "--no-input",
                      "--require-hashes", "-r", path])
    if code != 0:
        for line in (text or "").strip().splitlines()[-3:]:
            out("    " + line)
    # الحالة بتتقرا بالاستيراد بعد التركيب، مش بكود خروج pip.
    for module, package in missing:
        out("  %s  %s" % (package_status(module), package))
    return core_packages_available()


def core_packages_available():
    """الحزم الأساسية بس: حزمة اختيارية ناقصة مش فشل في الإعداد."""
    return all(have_module(module) for module, _ in PACKAGES
               if module not in OPTIONAL_PACKAGES)


def package_status(module):
    if have_module(module):
        return "OK  "
    return "OPTIONAL" if module in OPTIONAL_PACKAGES else "FAILED"


def model_state():
    base = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
    folders = {"small": "small", "medium": "medium", "large": "large-v3"}
    def downloaded(size):
        root = os.path.join(base, "models--Systran--faster-whisper-" + folders.get(size, size))
        snaps = os.path.join(root, "snapshots")
        if not os.path.isdir(snaps):
            return False
        for name in os.listdir(snaps):
            if os.path.exists(os.path.join(snaps, name, "model.bin")):
                return True
        return False
    found = [size for size in ("small", "medium", "large") if downloaded(size)]
    return "، ".join(found) if found else "لسه (بيتنزل أول تفريغ)"


def main():
    check_only = "--check" in sys.argv
    # المثبت بينده بالفلاج ده: مكتبات بس، من غير winget ومن غير أي حاجة بتستنى رد
    packages_only = "--packages-only" in sys.argv
    ffmpeg_only = "--ffmpeg-only" in sys.argv
    out("")
    out("Mihbar v%s - فحص الأدوات" % APP_VERSION)
    out("=" * 46)

    results = {}
    if ffmpeg_only:
        out("[1/1] ffmpeg only")
        ok_ffmpeg = install_ffmpeg()
        out("")
        out("=" * 46)
        out("  %s  ffmpeg" % ("OK  " if ok_ffmpeg else "FAILED"))
        out("")
        return 0 if ok_ffmpeg else 1
    if packages_only:
        out("[1/1] Python packages only")
        results["packages"] = install_packages()
        out("")
        out("=" * 46)
        out("packages report - Mihbar v%s" % APP_VERSION)
        for module, package in PACKAGES:
            out("  %s  %s" % (package_status(module), package))
        out("")
        return 0 if results["packages"] else 1
    out("[1/3] Python")
    results["python"] = have_python() if check_only else install_python()
    if not results["python"]:
        out("")
        out("وقفت هنا: من غير Python مفيش حاجة هتشتغل.")
        return 2

    out("")
    out("[2/3] ffmpeg")
    results["ffmpeg"] = install_ffmpeg() if not check_only else have_ffmpeg()
    if check_only:
        out("  " + ("OK   ffmpeg موجود" if results["ffmpeg"] else "FAILED  ffmpeg مش موجود"))

    out("")
    out("[3/3] حزم بايثون")
    if check_only:
        # نفس القاعدة اللي التسطيب بيشتغل بيها: حزمة اختيارية ناقصة مش فشل.
        # قبل كده الفحص كان بيحسبها FAILED ويرجّع 1، والتسطيب على نفس الجهاز
        # كان بيرجّع 0 ويقول كله تمام - وبعدها "شغّل setup.bat تاني" ما كانش
        # بيعمل حاجة، لأن install_packages بتتخطى الاختيارية عن قصد.
        results["packages"] = core_packages_available()
        for module, package in PACKAGES:
            out("  %s  %s" % (package_status(module), package))
    else:
        results["packages"] = install_packages()

    out("")
    out("=" * 46)
    out("التقرير النهائي - Mihbar v%s" % APP_VERSION)
    out("  %s  Python 3.11" % ("OK  " if results["python"] else "FAILED"))
    out("  %s  ffmpeg" % ("OK  " if results["ffmpeg"] else "FAILED"))
    # القايمة من PACKAGES نفسها. السطور المكتوبة بالإيد كانت بتسيب أربع حزم
    # بتتسطّب فعلًا (fpdf2 وarabic-reshaper وpython-bidi وuharfbuzz) بره
    # التقرير، فالشخص ما كانش يعرف من التقرير إذا كان تصدير PDF هيشتغل.
    for module, package in PACKAGES:
        out("  %s  %s" % (package_status(module), package))
    out("  %s  demucs (اختياري)" % ("OK  " if have_module("demucs") else "--  مش متثبت"))
    out("  %s  ffsubsync (اختياري)" % ("OK  " if have_module("ffsubsync") else "--  مش متثبت"))
    out(subtitle_edit_line())
    out("  OK    موديلات التفريغ: %s" % model_state())
    out("=" * 46)
    if results["python"] and results["ffmpeg"] and results["packages"]:
        out("كله تمام. افتح البرنامج من الاختصار.")
        return 0
    out("فيه حاجة ناقصة (شوف FAILED فوق). صلّحها وشغّل setup.bat تاني.")
    return 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())
