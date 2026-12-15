# -*- coding: utf-8 -*-
"""تقرير مشكلة: نسخة البرنامج، بايثون، النظام، حالة الأدوات، وآخر سطور اللوج.

    py -3.11 report.py            # يكتب الملف ويطبع مساره
    py -3.11 report.py --print    # يطبع التقرير على الشاشة

بيتبني من غير أي أسرار: أي مفتاح API أو كلمة سر بتتشال من الإعدادات.
"""
import datetime
import os
import platform
import re
import shutil
import sys

# أي اسم إعداد فيه key/token/secret... بيتشال. النمط القديم كان بيمسك "api_key"
# بس، فمفتاح DeepL (deepl_key) كان بيطلع في التقرير زي ما هو.
SECRET = re.compile(r"(key|token|secret|password|passwd|credential)", re.I)
TAIL_LINES = 200


def _stub():
    return {"version": "?", "engine": "?", "logs": "", "run_log": "", "settings": {}}


def _from_engine():
    """يقرأ من المحرك الحقيقي لو متاح، ومن غير ما يفشل التقرير لو حصل خطأ."""
    info = _stub()
    try:
        import engine
    except BaseException as error:
        # البرنامج نفسه لما يفشل في التحميل بيقفل بـSystemExit، والتقرير لازم يشتغل وقتها.
        info["engine_error"] = "%s: %s" % (type(error).__name__, error)
        return info
    for key, getter in (("version", lambda: engine.UI_VERSION),
                        ("engine", lambda: engine.APP_VERSION),
                        ("logs", engine.logs_dir),
                        ("run_log", engine.run_log_path),
                        ("settings", engine.load_settings)):
        try:
            info[key] = getter()
        except BaseException as error:
            info["%s_error" % key] = "%s: %s" % (type(error).__name__, error)
    return info


def scrub(settings):
    """بينضّف الإعدادات من أي مفتاح أو سر قبل ما تدخل التقرير."""
    clean = {}
    for key, value in dict(settings or {}).items():
        if SECRET.search(str(key)):
            clean[key] = "***" if value else ""
        else:
            clean[key] = value
    return clean


def probe_tools():
    """حالة الأدوات اللي البرنامج محتاجها، بالاسم والمسار لو موجودة."""
    found = {}
    for name in ("ffmpeg", "ffprobe", "ffsubsync"):
        path = shutil.which(name) or ""
        found[name] = path or "not found"
    try:
        import PySide6
        found["PySide6"] = getattr(PySide6, "__version__", "installed")
    except Exception:
        found["PySide6"] = "not installed"
    for module in ("faster_whisper", "keyring", "pysubs2"):
        try:
            __import__(module)
            found[module] = "installed"
        except Exception:
            found[module] = "not installed"
    return found


def tail(path, lines=TAIL_LINES):
    if not path or not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().splitlines()[-lines:]
    except Exception as error:
        return ["(could not read log: %s)" % error]


def collect(info=None):
    info = info or _from_engine()
    log_path = info.get("run_log") or os.path.join(info.get("logs") or "", "subflow.log")
    return {
        "when": datetime.datetime.now().isoformat(timespec="seconds"),
        "ui_version": info.get("version", "?"),
        "engine_version": info.get("engine", "?"),
        "python": sys.version.replace("\n", " "),
        "platform": platform.platform(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "executable": sys.executable,
        "cwd": os.getcwd(),
        "tools": probe_tools(),
        "settings": scrub(info.get("settings")),
        "errors": {k: v for k, v in info.items() if k.endswith("_error")},
        "log_path": log_path,
        "log_tail": tail(log_path),
    }


def render(data):
    out = []
    out.append("SubFlow problem report")
    out.append("=" * 40)
    for key in ("when", "ui_version", "engine_version", "python", "platform",
                "frozen", "executable", "cwd", "log_path"):
        out.append("%-16s %s" % (key + ":", data.get(key)))
    if data.get("errors"):
        out.append("")
        out.append("errors while collecting:")
        for key, value in data["errors"].items():
            out.append("  %-16s %s" % (key + ":", value))
    out.append("")
    out.append("tools:")
    for name, value in sorted(data.get("tools", {}).items()):
        out.append("  %-16s %s" % (name + ":", value))
    out.append("")
    out.append("settings (secrets removed):")
    for name, value in sorted(data.get("settings", {}).items()):
        out.append("  %-16s %s" % (name + ":", value))
    out.append("")
    out.append("log tail (%d lines):" % len(data.get("log_tail", [])))
    out.extend(data.get("log_tail", []))
    out.append("")
    return "\n".join(out)


def default_path():
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(folder):
        folder = os.path.expanduser("~")
    return os.path.join(folder, "SubFlow-report-%s.txt" % stamp)


def write(path=None, info=None):
    data = collect(info)
    target = path or default_path()
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(render(data))
    return target


def crash_path(info=None):
    """مسار حزمة الانهيار: جنب اللوج، عشان المستخدم يلاقيها من غير بحث."""
    info = info or {}
    folder = str(info.get("logs") or "")
    if not folder:
        try:
            import engine
            folder = engine.logs_dir()
        except BaseException:
            folder = ""
    if not folder or not os.path.isdir(folder):
        folder = os.path.expanduser("~")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return os.path.join(folder, "SubFlow-crash-%s.txt" % stamp)


def write_crash(traceback_text, info=None, path=None):
    """حزمة تقرير كاملة مع نص الانهيار، بنفس التنضيف بتاع write(). بترجع المسار."""
    info = info or _from_engine()
    data = collect(info)
    crash = str(traceback_text or "").strip()
    target = path or crash_path(info)
    text = render(data) + "\ncrash:\n" + crash + "\n"
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text)
    return target


def main(argv):
    if "--print" in argv:
        print(render(collect()))
        return 0
    print(write())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
