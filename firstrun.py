# -*- coding: utf-8 -*-
"""أول تشغيل: بيفحص المكتبات المطلوبة، وبيحمّل الناقص بس، بشريط تقدم من غير كونسول."""

import importlib.util
import diag
import os
import queue
import subprocess
import sys
import threading


from i18n import t

REQUIRED = [
    ("faster_whisper", "faster-whisper", True),
    ("tkinterdnd2", "tkinterdnd2", False),
    ("pysubs2", "pysubs2", True),
    ("ctranslate2", "ctranslate2", True),
    ("sentencepiece", "sentencepiece", True),
    # تصدير PDF/Word للعربي (exports.py): bootstrap.py كان بيسطّبهم وفحص أول تشغيل لأ
    ("fpdf", "fpdf2", False),
    ("arabic_reshaper", "arabic-reshaper", False),
    ("bidi", "python-bidi", False),
    ("uharfbuzz", "uharfbuzz", False),
]


def missing_packages():
    """جوّه الحزمة كل حاجة مدمجة، فمفيش حاجة ناقصة نحمّلها."""
    if getattr(sys, "frozen", False):
        return []
    return _missing_packages()


def console_python():
    """بايثون ب_stdio سليم: البرنامج شغال بـ pythonw ومفيش stdio معاه."""
    exe = sys.executable or ""
    if os.path.basename(exe).lower().startswith("pythonw"):
        candidate = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(candidate):
            return candidate
    return exe or "python"


def have(module):
    """فحص حقيقي: بنجرب نستورد الموديول مش بس نشوفه في المسار."""
    if module == "customtkinter":
        try:
            __import__("customtkinter")
            return True
        except Exception:
            return False
    try:
        return importlib.util.find_spec(module) is not None
    except Exception:
        return False


def _missing_packages():
    """[(module, package, required)] اللي مش موجودة فعلًا."""
    return [(m, p, r) for m, p, r in REQUIRED if not have(m)]


def _pip_install(package):
    """بينزّل حزمة واحدة، وبيرجع (نجح؟, آخر سطر من الرسالة)."""
    command = [console_python(), "-m", "pip", "install", "--no-input",
               "--disable-pip-version-check", package]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as error:
        return False, str(error)[:200]
    tail = ""
    try:
        for raw in process.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if line:
                tail = line
        process.wait(timeout=1800)
    except Exception as error:
        try:
            process.kill()
        except Exception:
            diag.swallowed()
        return False, str(error)[:200]
    return process.returncode == 0, tail[-160:]


def run(parent=None):
    """يفتح نافذة تقدم ويحمّل الناقص. بيرجع True لو كل حاجة بقت جاهزة."""
    import ui

    todo = missing_packages()
    window = ui.Toplevel(parent)
    window.title("SubFlow")
    window.geometry("520x260")
    try:
        window.resizable(False, False)
    except Exception:
        diag.swallowed()

    title = ui.Label(window, text=t("Getting SubFlow ready"), font=("Segoe UI", 16, "bold"),
                     anchor="e")
    title.pack(fill="x", padx=18, pady=(16, 4))
    status = ui.Label(window, text=t("Checking what is already on this PC..."),
                      font=("Segoe UI", 11), anchor="e", wraplength=470)
    status.pack(fill="x", padx=18, pady=(0, 8))
    bar = ui.Progressbar(window, mode="determinate", maximum=100)
    bar.pack(fill="x", padx=18, pady=6)
    detail = ui.Label(window, text="", font=("Segoe UI", 9), anchor="e", wraplength=470)
    detail.pack(fill="x", padx=18)

    events = queue.Queue()
    results = {"ok": True}

    def worker():
        total = len(todo)
        if not total:
            events.put(("done", 100, t("Everything is already on this PC.")))
            return
        for index, (module, package, required) in enumerate(todo):
            events.put(("status", int(100 * index / total),
                        t("Installing: ") + package))
            ok, tail = _pip_install(package)
            if not ok:
                results["ok"] = False
                events.put(("error", int(100 * index / total), package))
            else:
                events.put(("note", int(100 * (index + 1) / total),
                            t("Installed: ") + package))
        events.put(("done", 100, t("Done. Starting SubFlow.")))

    def pump():
        try:
            while True:
                kind, percent, text = events.get_nowait()
                if kind == "status":
                    status.configure(text=text)
                    bar.set(percent)
                elif kind == "note":
                    detail.configure(text=text)
                    bar.set(percent)
                elif kind == "error":
                    detail.configure(text=text + " - " + t("could not be installed"))
                else:
                    status.configure(text=text)
                    bar.set(100)
                    window.after(600, window.destroy)
        except queue.Empty:
            pass
        if window.winfo_exists():
            window.after(150, pump)

    threading.Thread(target=worker, daemon=True).start()
    window.after(150, pump)
    try:
        window.grab_set()
    except Exception:
        diag.swallowed()
    try:
        window.wait_window()
    except Exception:
        diag.swallowed()
    return results["ok"]
