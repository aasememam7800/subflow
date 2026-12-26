# -*- coding: utf-8 -*-
"""اختبارات الشاشة الواحدة (PySide6) من غير شاشة: QT_QPA_PLATFORM=offscreen.

المحرك مزيّف بنفس واجهة engine.py، فبنختبر الطابور والسطور والتصدير من غير
ffmpeg ولا whisper.
"""
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

# بعد الحارس: الملف بيتستورد من غير Qt، وdestroy بترجع من غير ما تعمل حاجة
from qt_teardown import destroy  # noqa: E402
import brand


def wait_until(app, condition, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(condition())


def stamp(seconds):
    total = int(round(float(seconds) * 1000))
    hours, rest = divmod(total, 3600 * 1000)
    minutes, rest = divmod(rest, 60 * 1000)
    secs, millis = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


class FakeEngine(object):
    """نفس شكل engine.py بس من غير تفريغ حقيقي."""

    APP_VERSION = "9.9.9"
    INPUT_EXTS = (".mp4", ".mp3", ".wav")
    QUALITIES = [("Fast (small model)", "small"), ("More accurate (medium)", "medium")]
    DEVICES = [("Automatic (GPU if it works, otherwise CPU)", "auto"),
               ("CPU only", "cpu"), ("GPU (CUDA)", "cuda")]
    LANGUAGES = [("Automatic", "auto"), ("Arabic", "ar"), ("English", "en")]

    class Cancelled(Exception):
        pass

    def video_track(self, path):
        # الواجهة بقت بتاخد إجابة ffprobe من العامل بدل ما تسأل بنفسها؛
        # البديل الوهمي لازم يجاوب على نفس السؤال (زي ما بيجاوب على
        # has_video_stream)، وإلا الخيط بيموت في أول ملف.
        return self.behavior.get("video_track", True)

    def begin_batch(self):
        # العامل بيسأل المحرك عن دفعة قبل ما يبدأ: الموديل بيتحمّل مرة للقايمة.
        # البديل الوهمي لازم يجاوب على نفس السؤال، وإلا الخيط بيموت في أول ملف.
        import engine as real_engine
        return real_engine.Batch()

    def __init__(self, behavior=None, folder=None):
        self.behavior = behavior or {}
        self.session_is_lost = False
        self.saved = []
        self.logs = []
        self.opened = []
        self.calls = []
        self.burned = []
        self.previews = []
        self.tmp = folder or tempfile.mkdtemp()
        self.log_file = os.path.join(self.tmp, "run.txt")
        with open(self.log_file, "w", encoding="utf-8") as handle:
            handle.write("App started\nمرحبا\n")
        self.check_rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "ok", "state": "ok"}]
        self.free_gb = 99.0
        self.needed_gb = 1.0
        self.fix_error = None
        self.missing = []
        self.translated = []
        # حزمة فصل الموسيقى: نفس الأربع دوال اللي MusicPage بينادي عليها
        self.pack_starts = []
        self.pack_stops = 0
        self.pack_running = bool(self.behavior.get("pack_busy", False))

    # ---- التفريغ ----
    def new_job(self):
        return {"cancel": threading.Event(), "proc": None}

    def process_one(self, video, settings, job, on_status, on_progress, on_cue=None, batch=None):
        self.calls.append((video, dict(settings)))
        mode = self.behavior.get(os.path.basename(video), "ok")
        on_status("Working on " + os.path.basename(video))
        if mode == "fail":
            raise RuntimeError("boom")
        if mode == "slow":
            for step in range(400):
                if job["cancel"].is_set():
                    raise self.Cancelled()
                on_progress(step % 90, "0:10", "step", False)
                time.sleep(0.01)
        if mode == "stubborn":
            # خطوة واحدة طويلة بتتجاهل الإلغاء لحد ما تخلص (زي ffmpeg طويل)
            deadline = time.time() + float(self.behavior.get("stubborn_seconds", 1.5))
            while time.time() < deadline:
                on_progress(50, "0:10", "step", False)
                time.sleep(0.01)
            raise self.Cancelled()
        on_progress(50, "0:01", "half", False)
        on_progress(100, None, "", False)
        srt = os.path.join(self.tmp, os.path.splitext(os.path.basename(video))[0] + ".srt")
        txt = os.path.splitext(srt)[0] + ".txt"
        with open(srt, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n\n"
                         "2\n00:00:02,000 --> 00:00:04,000\nworld\n")
        with open(txt, "w", encoding="utf-8") as handle:
            handle.write("hello\nworld\n")
        if mode == "low":
            with open(srt + ".confidence.json", "w", encoding="utf-8") as handle:
                handle.write('{"lines": [0.4, 0.9]}')
        return (srt, txt, {}, 2)

    def friendly_error(self, error):
        return "Problem: %s" % error

    def auto_after(self, video, srt, settings, on_status, job=None, progress=None):
        """الخطوات اللي بعد التفريغ (ترجمة/حرق) — نفس توقيع المحرك."""
        if not settings.get("auto_flow"):
            return {"srt": srt, "lines": 0, "translated": "", "burned": "", "notes": []}
        on_status(("Translating...", ()))
        target = os.path.splitext(srt)[0] + "." + str(settings.get("auto_translate_to") or "en") + ".srt"
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\ntranslated\n")
        return {"srt": target, "lines": 2, "translated": target, "burned": "", "notes": []}

    def preflight(self, videos, settings=None, hours=None, estimated=False):
        # نفس توقيع المحرك الحقيقي: الواجهة بتمرر الساعات اللي الطابور عارفها
        # عشان ما يتشغّلش ffprobe على خيط الواجهة. بديل بيتقبل وسطين بس بيرمي
        # TypeError، والواجهة بتحوّله لصندوق تحذير مودال - وده اللي وقّف ثلاث
        # ملفات Qt لحد الـtimeout في shard 3.
        return {"free_gb": self.free_gb, "needed_gb": self.needed_gb, "model_mb": 0,
                "model_cached": True, "hours": 0.01 if hours is None else round(float(hours), 2),
                "hours_estimated": bool(estimated),
                "enough": self.free_gb >= self.needed_gb}

    # ---- السطور ----
    def read_subs(self, path):
        rows = []
        with open(path, encoding="utf-8") as handle:
            for block in handle.read().split("\n\n"):
                lines = [line for line in block.strip().splitlines() if line.strip()]
                if len(lines) >= 3 and "-->" in lines[1]:
                    left, right = lines[1].split("-->")
                    rows.append([_seconds(left), _seconds(right), " ".join(lines[2:])])
        return rows

    def save_subs(self, path, rows):
        self.saved.append((path, [list(row) for row in rows]))
        with open(path, "w", encoding="utf-8") as handle:
            for index, row in enumerate(rows, 1):
                handle.write("%d\n%s --> %s\n%s\n\n" % (index, stamp(row[0]), stamp(row[1]), row[2]))
        return path

    def tidy_rows(self, rows, _family=None):
        self.tidied = getattr(self, "tidied", 0) + 1
        out = [list(row) for row in rows]
        if out:
            out[0][2] = "tidied " + str(out[0][2]).strip()
        return out

    def tidy_plan(self, rows, _family=None):
        before = len(rows)
        after = max(1, before - 1) if before > 1 else before
        return {"changed": before > 0, "before": before, "after": after,
                "merged": max(0, before - after), "split": 0, "retimed": 1 if before else 0,
                "rows": [list(row) for row in rows]}

    # ---- الترجمة ----
    def translate_languages(self):
        return [("Arabic", "ar"), ("English", "en")]

    def last_merge_report(self):
        return dict(getattr(self, "merge_report", {}) or {})

    def last_translate_report(self):
        return dict(getattr(self, "translate_report", {}) or {})

    def translate_engines(self, settings=None):
        # كل المحركات دايماً، زي النسخة الحقيقية: الإعدادات بتغيّر إن المحرك
        # يشتغل ولا لأ، مش وجوده في القايمة.
        return [("Auto (offline)", "auto"), ("Argos (offline)", "argos"),
                ("Google (online)", "google"), ("MyMemory (online)", "mymemory"),
                ("DeepL (API key)", "deepl"), ("Google Cloud (API key)", "google_cloud")]

    def engine_needs_key(self, name):
        return str(name or "").lower() in ("deepl", "google_cloud")

    def engine_note(self, name, settings=None):
        settings = settings if settings is not None else getattr(self, "settings", {})
        if not self.online_engine(name):
            return ""
        if not (bool(settings.get("online_engines")) or self.behavior.get("online", False)):
            return "online_off"
        if self.engine_needs_key(name) and not str(settings.get("deepl_key") or "").strip():
            return "key_missing"
        return "keyed" if self.engine_needs_key(name) else "online"

    def translate_engine_paid(self, name):
        return name in ("deepl", "google_cloud", "google")

    def online_engine(self, name):
        return str(name or "").lower() in ("google", "mymemory", "deepl", "google_cloud")

    def engine_blocker(self, name, settings=None, src="", dst=""):
        # صفحة الترجمة بتسأل قبل ما تشتغل، والرد "" معناه المحرك قادر
        return ""

    def friendly_engine_error(self, name, error):
        return "Problem: %s" % error

    def translate_text_file(self, path, src, dst, engine, progress=None, cancel=None):
        # وضع النص: مفيش توقيتات، فالناتج ملف نصي مترجم جنب الأصل
        self.text_translated = getattr(self, "text_translated", []) + [(path, src, dst, engine)]
        if progress:
            progress(1, 1)
        target = os.path.splitext(path)[0] + "." + str(dst) + ".txt"
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("translated\n")
        return target, 1

    def translate_document(self, path, src, dst, engine, progress=None, cancel=None):
        self.documents_translated = getattr(self, "documents_translated", []) + [path]
        return self.translate_text_file(path, src, dst, engine, progress, cancel)

    def default_engine(self):
        return "argos"

    def configure_keys(self, settings):
        self.keys = (settings.get("deepl_key"), settings.get("google_cloud_key"))

    # ---- مساعدات المحرك اللي الواجهة بتنادي عليها ----
    def save_key(self, field, value):
        self.keys_saved = getattr(self, "keys_saved", []) + [(field, value)]
        return True

    def parse_glossary(self, text):
        return []

    def parse_corrections(self, text):
        return []

    def memory_path(self):
        return os.path.join(self.tmp, "tm.sqlite")

    def tm_stats(self):
        return {"entries": 0}

    def quality_pass(self, rows, family, settings=None, target=""):
        return [list(row) for row in rows], ""

    def translate_file(self, path, src, dst, engine, progress, cancel, **kwargs):
        # المحرك الحقيقي بياخد glossary/corrections/quality؛ الاختبار بيتجاهلها
        # بس لازم يقبلها، وإلا أي نداء من الواجهة كان بيرمي TypeError
        self.translate_calls = getattr(self, "translate_calls", []) + [(path, src, dst, engine)]
        self.translated.append((path, src, dst, engine))
        self.translate_kwargs = getattr(self, "translate_kwargs", []) + [dict(kwargs)]
        mode = self.behavior.get(os.path.basename(path), "ok")
        for step in range(40 if mode == "slow" else 3):
            if cancel.is_set():
                raise self.Cancelled()
            progress(0, 1, step, 40 if mode == "slow" else 3)
            time.sleep(0.01)
        if mode == "fail":
            raise RuntimeError("engine down")
        # الملف بيتكتب فعلاً وباسم بيخص الملف المصدر: مسار بيرجّع من غير ملف
        # بيخلي أي اختبار بيسأل «هل الترجمة اتعملت» بيعدّي وهو مش بيثبت حاجة
        target = os.path.join(self.tmp, "out_%s_%s.srt" % (dst, os.path.basename(path)))
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\ntranslated %s %s\n"
                         % (dst, os.path.basename(path)))
        return target, 12, 0

    def translate_has_route(self, src, dst):
        """الطريق موجود ولا لأ: الاختبار بيحدده بـno_route، والافتراضي موجود."""
        if self.behavior.get("no_route"):
            return False
        return bool(src) and bool(dst) and src != dst

    def translate_missing(self, src, dst):
        if src == dst:
            return []
        return list(self.behavior.get("missing_models", []))

    def translate_model_mb(self, pairs):
        return 90 * len(list(pairs or []))

    def install_model(self, pair, progress=None, cancel=None):
        self.installed = getattr(self, "installed", []) + [pair]
        if progress:
            progress(1, 1)
        return pair

    # ---- الحرق ----
    def burn_colors(self):
        return [("White", "#FFFFFF"), ("Yellow", "#FFE066")]

    def burn_positions(self):
        return [("Bottom", "Bottom"), ("Top", "Top")]

    def burn_fonts(self):
        return ["Cairo", "Segoe UI"]

    def burn_style(self, size, color, position, outline, font=""):
        return "FontSize=%d,%s,%s,%d,%s" % (size, color, position, outline, font)

    # ---- آخر تشغيل: بيتكتب على القرص زي المحرك الحقيقي ----
    def _last_run_path(self):
        return os.path.join(self.tmp, "last_run.json")

    def last_run(self):
        try:
            with open(self._last_run_path(), encoding="utf-8") as handle:
                return [str(item) for item in json.load(handle)]
        except Exception:
            return []

    def save_last_run(self, paths):
        try:
            with open(self._last_run_path(), "w", encoding="utf-8") as handle:
                json.dump([str(item) for item in (paths or [])], handle)
        except Exception:
            return False
        return True

    def last_run_action(self, paths=None):
        items = self.last_run() if paths is None else list(paths)
        if len(items) == 1:
            return ("open", items[0])
        if len(items) > 1:
            return ("folder", None)
        return ("none", None)

    # ---- المزامنة مع الصوت ----
    def sync_available(self):
        return bool(self.behavior.get("sync", False))

    def sync_reason(self):
        return "" if self.sync_available() else "Install ffsubsync first: pip install ffsubsync"

    def sync_with_video(self, srt, video, on_status=None, cancel=None):
        self.sync_calls = getattr(self, "sync_calls", []) + [(srt, video)]
        if on_status:
            on_status("syncing")
        if self.behavior.get("sync") == "fail":
            raise RuntimeError("ffsubsync is not here")
        if self.behavior.get("sync") == "slow":
            # ffsubsync طويل: بياخد وقته قبل ما يرد، ومش بيقف على طول
            deadline = time.time() + float(self.behavior.get("sync_seconds", 1.5))
            while time.time() < deadline:
                time.sleep(0.01)
        target = os.path.join(self.tmp, "synced.srt")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,500 --> 00:00:02,000\nsynced line\n")
        return target

    # ---- قبل التشغيل: الموديل والمساحة ----
    model_sizes_map = {"small": 464, "medium": 1460, "large": 2948}

    def model_sizes(self):
        return dict(self.model_sizes_map)

    def model_cached(self, quality):
        return bool(self.behavior.get("cached", False))

    def free_space_gb(self):
        return float(self.behavior.get("free_gb", 50.0))

    def quality_note(self, quality):
        if self.behavior.get("cached", False):
            return ""
        return "First run downloads the model (about %d MB)." % self.model_sizes_map.get(quality, 464)

    def video_hours(self, path):
        return float(self.behavior.get("hours", 0.25))

    # الدالة اللي فوق (preflight) هي المصدر: الدمج جاب نسخة تانية
    # بتتجاهل free_gb/needed_gb اللي الاختبارات بتظبطها


    # ---- الخطوات التلقائية بعد التفريغ ----


    def remembered_encoding(self, settings, path):
        table = (settings or {}).get("file_encodings") or {}
        return str(table.get(path) or "")

    def remember_encoding(self, settings, path, encoding):
        if not encoding:
            return
        table = dict((settings or {}).get("file_encodings") or {})
        table[path] = str(encoding)
        settings["file_encodings"] = table

    def import_glossary(self, path, settings, encoding=""):
        import memory_io
        pairs = memory_io.read_glossary(path, encoding or None)
        text, added = memory_io.merge_glossary_text(
            settings.get("glossary_text") or "", pairs)
        settings["glossary_text"] = text
        self.memory_calls = getattr(self, "memory_calls", []) + [("import_glossary", path)]
        return {"read": len(pairs), "added": added, "total": added}

    def export_glossary(self, path, settings):
        import memory_io
        pairs = []
        for line in str(settings.get("glossary_text") or "").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                source, _, target = line.partition("=")
                pairs.append((source.strip(), target.strip()))
        self.memory_calls = getattr(self, "memory_calls", []) + [("export_glossary", path)]
        return memory_io.write_glossary(path, pairs)

    def import_tm(self, path, encoding=""):
        import memory_io
        pairs = memory_io.read_tm(path, encoding or None)
        self.memory_calls = getattr(self, "memory_calls", []) + [("import_tm", path)]
        return {"read": len(pairs), "added": len(pairs), "total": len(pairs)}

    def export_tm(self, path, source_lang="", target_lang=""):
        import memory_io
        self.memory_calls = getattr(self, "memory_calls", []) + [("export_tm", path)]
        return memory_io.write_tm(path, [("cue", "سطر")])

    # ---- المزامنة مع الصوت ----
    def pdf_available(self):
        return bool(self.behavior.get("pdf", True))

    def cuda_available(self):
        return bool(self.behavior.get("cuda", False))

    def sync_available(self):
        return bool(self.behavior.get("sync", True))

    def sync_reason(self):
        if self.sync_available():
            return ""
        return "Install ffsubsync first: py -3.11 -m pip install ffsubsync"

    def sync_with_video(self, srt, video, on_status=None, cancel=None):
        if not self.sync_available():
            raise RuntimeError(self.sync_reason())
        if self.behavior.get("sync") == "fail":
            raise RuntimeError("ffsubsync exited with code 3")
        self.synced = getattr(self, "synced", []) + [(srt, video)]
        if on_status:
            on_status("syncing")
        target = os.path.join(self.tmp, "synced.srt")
        with open(srt, encoding="utf-8") as source, open(target, "w", encoding="utf-8") as out:
            out.write(source.read())
        return target

    # ---- حزمة فصل الموسيقى ----
    def musicpack_state(self):
        if self.behavior.get("pack_start") == "done":
            return "ready"
        return self.behavior.get("pack_state", "missing")

    def musicpack_busy(self):
        return self.pack_running

    def musicpack_phase(self):
        return ("download", "demucs")

    def musicpack_elapsed(self):
        return 12

    def musicpack_text(self, detail, seconds):
        return "pack installing %s %ds" % (detail, seconds)

    def musicpack_start(self, model_only=False):
        if self.behavior.get("pack_start") == "fail":
            return False
        self.pack_starts.append(model_only)
        self.pack_running = True
        return True

    def musicpack_stop(self):
        self.pack_stops += 1
        self.pack_running = False
        return True

    def completeness_for(self, srt):
        """حكم اكتمال التفريغ زي اللي المحرك بيكتبه في تقرير الثقة."""
        verdict = self.behavior.get("tail")
        if not verdict:
            return {}
        return {"verdict": verdict, "last_end": 120.0, "duration": 600.0,
                "tail_gap": 480.0}

    def font_for_srt(self, path):
        return "Arial"

    def burn(self, video, srt, job, on_status, style, top=False):
        self.burned.append((video, srt, style, top))
        mode = self.behavior.get("burn", "ok")
        if mode == "fail":
            raise RuntimeError("burn boom")
        if mode == "cancel":
            on_status("Burning...")
            if not job["cancel"].wait(10):
                raise RuntimeError("never cancelled")
            raise self.Cancelled()
        if mode == "slow":
            on_status("Burning...")
            if not job["cancel"].wait(0.6):
                raise RuntimeError("burn was not cancelled")
            raise self.Cancelled()
        return os.path.join(self.tmp, "burned.mp4")

    def preview_burn(self, video, srt, job, on_status, style, top=False, seconds=30):
        self.previews.append((video, srt, seconds))
        return os.path.join(self.tmp, "preview.mp4")


    def export_subs(self, path, kind):
        self.exported = getattr(self, "exported", []) + [(path, kind)]
        return os.path.join(self.tmp, "out." + kind), 2

    # ---- الفحص ----
    def demucs_available(self):
        return bool(self.behavior.get("demucs", False))

    def check_status(self):
        return list(self.check_rows)

    def missing_packages(self):
        return list(self.missing)

    def fix_missing(self, progress=None, cancel=None):
        if self.fix_error:
            raise RuntimeError(self.fix_error)
        if progress:
            progress("installing")
        self.missing = []
        self.check_rows = [dict(row, state="ok", value="ok") for row in self.check_rows]
        return "done"

    # ---- المظهر والحالة ----
    def render(self, value):
        return str(value)

    def log(self, text):
        self.logs.append(str(text))

    def log_exception(self, note):
        self.logs.append(str(note))

    def start_log(self):
        return None

    def run_log_path(self):
        return self.log_file

    def logs_dir(self):
        return self.tmp

    def data_dir(self):
        """مجلد بيانات لكل محرك اختبار: ملف الجلسة بيتحط فيه.

        من غيره كل نوافذ الاختبارات بتقرا وتكتب session.json واحد في /tmp،
        فاختبار بيسترجع طابور اختبار تاني.
        """
        return self.tmp

    def output_dir(self):
        return os.path.join(self.tmp, "out")

    def open_in_subtitle_edit(self, path):
        self.opened.append(("subtitle_edit", path))
        return True

    def open_folder(self, path):
        self.opened.append(("folder", path))

    def reveal(self, path):
        self.opened.append(("file", path))

    def load_settings(self):
        values = {"dark": True, "ui_language": "en", "font_scale": 100, "device": "auto"}
        values.update(getattr(self, "settings_saved", {}))
        return values

    def save_settings(self, settings):
        self.settings_saved = dict(settings)
        # قايمة كمان: اختبارات main بتقرا آخر حفظ من self.saved
        self.saved = getattr(self, "saved", []) + [dict(settings)]
        return True

    def claim_session(self):
        return True

    def session_lost(self):
        return bool(self.session_is_lost)

    # ---- الخروج ----
    # المحرك الحقيقي بيقطع الأمر الجاري، وبيفك القفل بنفسه، وبيخرج بالعملية.
    # الاختبار بيسجل النداءات دي بدل ما ينفذها.
    def stop_child(self, job):
        self.stopped_children = getattr(self, "stopped_children", []) + [job]
        proc = (job or {}).get("proc")
        if proc is None:
            return False
        proc.terminate()
        return True

    def release_lock(self):
        self.lock_released = True
        return True

    def exit_now(self, code=0):
        self.exited = int(code)



    def audio_peaks(self, path, buckets=220):
        return [0.5] * buckets




def _seconds(text):
    text = str(text).strip().replace(",", ".")
    hours, minutes, rest = text.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(rest)


def make_video(folder=None, name="clip.mp4"):
    folder = folder or tempfile.mkdtemp()
    path = os.path.join(folder, name)
    with open(path, "wb") as handle:
        handle.write(b"v")
    return path


def make_srt(folder=None, name="clip.srt", lines=3, low=None):
    folder = folder or tempfile.mkdtemp()
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        for index in range(1, lines + 1):
            handle.write("%d\n%s --> %s\nline %d\n\n"
                         % (index, stamp((index - 1) * 2), stamp(index * 2), index))
    if low:
        import json
        with open(path + ".confidence.json", "w", encoding="utf-8") as handle:
            json.dump({"lines": low}, handle)
    return path


if HAVE_QT:
    from subflow_qt.lines import LEVEL_COLORS  # noqa: E402

    class RecordingPainter(QtGui.QPainter):
        """بينتـر بيسجّل كل نص ولون اترسموا، عشان الاختبار يشوف اللي العين شايفاه."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.texts = []
            self.colours = []

        def drawText(self, *args):
            for value in args:
                if isinstance(value, str):
                    self.texts.append(value)
            return super().drawText(*args)

        def setBrush(self, brush):
            if isinstance(brush, QtGui.QColor):
                self.colours.append(brush.name())
            elif isinstance(brush, QtGui.QBrush):
                self.colours.append(brush.color().name())
            return super().setBrush(brush)

        def setPen(self, pen):
            if isinstance(pen, QtGui.QPen):
                self.colours.append(pen.color().name())
            return super().setPen(pen)


    def paint_row(panel, row):
        """يرسم صف واحد من القايمة ويجمع النصوص والألوان اللي اترسموا فعلًا."""
        index = panel.model.index(row, 0)
        option = QtWidgets.QStyleOptionViewItem()
        option.rect = QtCore.QRect(0, 0, 620, 46)
        option.state = QtWidgets.QStyle.State_Enabled
        pixmap = QtGui.QPixmap(620, 46)
        pixmap.fill(QtCore.Qt.black)
        painter = RecordingPainter(pixmap)
        panel.view.itemDelegate().paint(painter, option, index)
        painter.end()
        return painter.texts, painter.colours


class WorkspaceFixture:
    """Builds a fresh MainWindow per call; only QApplication is reused."""
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def files(self, *names):
        """ملفات في فولدر مؤقت: (الفولدر، المسارات) بالترتيب اللي الاختبار بيطلبه."""
        folder = tempfile.mkdtemp()
        paths = []
        for name in names:
            path = os.path.join(folder, name)
            with open(path, "wb") as handle:
                handle.write(b"v")
            paths.append(path)
        return folder, paths

    def make(self, behavior=None, lang="ar", settings=None, folder=None):
        from subflow_qt.window import MainWindow
        self.i18n.set_language(lang)
        engine = FakeEngine(behavior, folder)
        values = engine.load_settings() if settings is None else settings
        values["ui_language"] = lang
        self.theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        window.apply_direction()
        window.resize(1440, 900)
        window.show()
        self.app.processEvents()
        self.addCleanup(destroy, window)
        return engine, window


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(WorkspaceFixture, unittest.TestCase):
    def test_one_window_three_zones_and_no_steps(self):
        engine, window = self.make()
        ws = window.workspace
        self.assertTrue(ws.queue.isVisible())
        self.assertTrue(ws.lines.isVisible())
        self.assertTrue(ws.media.isVisible())
        self.assertTrue(ws.export_bar.isVisible())
        self.assertFalse(ws.burn_panel.isVisible())          # بانل صغير مقفول
        self.assertFalse(hasattr(window, "stack"))           # مفيش ويزارد
        self.assertFalse(hasattr(window, "nav"))
        # العنوان بيقول النسخة (قرار المستخدم). التأكيد بيقرا الرقم من مكانه
        # الواحد بدل ما يكتبه هنا: الرقم المكتوب خلى رفع النسخة يفشل في شظية
        # على ويندوز، والتست كان بيثبت نسخة مش بيثبت السلوك.
        from subflow_qt import UI_VERSION
        import i18n
        named = (brand.PRODUCT_NAME_AR if i18n.language() == "ar"
                 else brand.PRODUCT_NAME)
        self.assertEqual(window.windowTitle(), named + " " + UI_VERSION)

    def test_a_fade_runs_and_then_leaves_nothing_behind(self):
        from subflow_qt import motion
        old = os.environ.get("SUBFLOW_REDUCED_MOTION")
        os.environ["SUBFLOW_REDUCED_MOTION"] = "0"
        motion.forget()
        try:
            _engine, window = self.make()
            # الشاشة الواحدة ملهاش «سطر حالة» في صفحة التفريغ؛ العنوان اللي
            # في رأس السطور هو الودجت اللي الحركة بتشتغل عليه هنا.
            label = window.workspace.pipeline_strip.line
            animation = motion.fade_in(label)
            self.assertIsNotNone(animation)
            self.assertEqual(animation.duration(), motion.BASE)
            self.assertIsNotNone(label.graphicsEffect())
            # بنستنى الحركة تخلص، مش بنستنى الساعة: الودجت على مشغّل بطيء
            # بتاخد وقت أطول، والاختبار اللي بيقيس الوقت بيفشل عشوائيًا.
            self.assertTrue(wait_until(self.app, lambda: label.graphicsEffect() is None, 8),
                            "the fade finished but left its opacity effect on the widget")
        finally:
            if old is None:
                os.environ.pop("SUBFLOW_REDUCED_MOTION", None)
            else:
                os.environ["SUBFLOW_REDUCED_MOTION"] = old
            motion.forget()

    def test_every_button_style_answers_a_press(self):
        css = self.theme.stylesheet(False, 100)
        for name in ("Primary", "Ghost", "Danger", "Nav"):
            self.assertIn("QPushButton#%s:pressed" % name, css)

    def test_deferred_result_fit_after_its_label_is_deleted(self):
        """بورت: الصفحة نفسها (pages.TranscribePage) بدل نافذة Tk.

        السلوك اللي بيتأكد عليه ما اتغيّرش: الطلب المؤجّل لمقاس النص ما
        بيرميش بعد ما النص نفسه اتمسح.
        """
        from unittest.mock import patch
        from shiboken6 import isValid
        from subflow_qt.pages import TranscribePage

        engine = FakeEngine()
        page = TranscribePage(engine, engine.load_settings())
        self.addCleanup(destroy, page)
        page._burned = []
        page._on_all_done(False, 0, 1)  # Schedules the next event-loop fit.
        page.result_text.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(page.result_text, QtCore.QEvent.DeferredDelete)
        self.assertFalse(isValid(page.result_text))
        errors = []
        with patch.object(sys, "excepthook", side_effect=lambda _type, error, _tb: errors.append(error)):
            self.app.processEvents()
        self.assertEqual(errors, [])

    def test_every_button_style_the_shell_uses_answers_a_press(self):
        """كل ستايل زرار في الشل عنده حالة مضغوط، وإلا الزرار بيبان ميت تحت الإيد."""
        from subflow_qt import theme
        sheet = theme.stylesheet(True, 100) if hasattr(theme, "stylesheet") else ""
        if not sheet:
            app = QtWidgets.QApplication.instance()
            sheet = app.styleSheet()
        self.assertTrue(sheet)
        # الستايلات اللي الشل بيستخدمها فعلًا على أزرار
        for name in ("Primary", "Danger", "Ghost", "Mini", "PrimaryBlue", "ModeChip",
                     "Toggle", "FilterChip", "HeaderChip", "PlayButton"):
            self.assertIn("QPushButton#%s:pressed" % name, sheet,
                          "button style %s has no pressed state" % name)

    def test_the_window_renders_something_at_both_sizes(self):
        """الشاشة بترسم فعلًا: لقطة مش فاضية، بالمقاسين اللي التصميم اتسلّم بيهم."""
        out = os.environ.get("SUBFLOW_SHOT_DIR")
        engine, window = self.make()
        window.add_paths([make_video(None, "lecture-1.mp4")])
        self.app.processEvents()
        for width, height in ((1440, 900), (1366, 768)):
            window.resize(width, height)
            self.app.processEvents()
            window.repaint()
            self.app.processEvents()
            pix = window.grab()
            self.assertFalse(pix.isNull())
            image = pix.toImage()
            self.assertEqual((image.width(), image.height()), (width, height))
            colors = {image.pixel(x, y)
                      for x in range(0, image.width(), 40)
                      for y in range(0, image.height(), 40)}
            self.assertGreater(len(colors), 3)
            if out:
                os.makedirs(out, exist_ok=True)
                pix.save(os.path.join(out, "shell_%dx%d.png" % (width, height)))

    def test_the_music_page_has_a_way_in_from_the_pre_flight(self):
        engine, window = self.make(behavior={}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        opened = []
        window.open_music = lambda: opened.append(1)
        dialog.musicRequested.connect(window.open_music)
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.preset_card.music_btn.text(), "Music")
        dialog.preset_card.music_btn.click()
        self.assertEqual(opened, [1])
        dialog.close()

    def test_the_log_shows_the_tail_of_the_run_log_through_the_window(self):
        """السجل من النافذة بيعرض آخر اللي اتكتب، مش أول الملف."""
        engine, window = self.make()
        path = engine.run_log_path()
        with open(path, "w", encoding="utf-8") as handle:
            for index in range(400):
                handle.write("line %03d\n" % index)
        dialog = window.build_log_dialog()
        self.addCleanup(destroy, dialog)
        text = dialog.view.toPlainText()
        self.assertIn("line 399", text)          # الآخر موجود
        self.assertTrue(text.strip())

    def test_the_log_has_a_control_that_is_always_there(self):
        engine, window = self.make(behavior={}, lang="en")
        bar = window.workspace.export_bar
        self.assertEqual(bar.log_btn.text(), "Log")
        self.assertTrue(bar.log_btn.isEnabled())
        seen = []
        # النافذة بتربط نفسها بفتح السجل، والاختبار مش عايز يفتح حوار مودال
        window.workspace.logRequested.disconnect()
        window.workspace.logRequested.connect(lambda index: seen.append(index))
        bar.log_btn.click()
        self.assertEqual(seen, [-1])

    def test_repairing_missing_tools_is_closed_while_a_job_runs(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.check_status = lambda: [{"key": "ffmpeg", "label": "ffmpeg", "state": "missing"}]
        strip = window.workspace.tools
        strip.refresh()
        # الفحص بيجرى على خيط تاني: الشريط بيظهر مع نتيجته، مش مع النداء
        self.assertTrue(wait_until(self.app, lambda: not strip.isHidden(), timeout=10))
        self.assertTrue(strip.fix_btn.isEnabled())
        window.busy = True
        window._set_controls_busy()
        self.assertFalse(strip.fix_btn.isEnabled())
        window.busy = False
        window._set_controls_busy()
        self.assertTrue(strip.fix_btn.isEnabled())

    def test_the_setup_panel_names_the_four_blockers_and_what_happens_next(self):
        engine, window = self.make(behavior={"cached": False, "demucs": False}, lang="en")
        engine.check_rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "", "state": "missing"},
                             {"key": "faster_whisper", "label": "faster-whisper", "value": "",
                              "state": "missing"}]
        panel = window.open_setup()
        self.assertFalse(panel.isModal())
        rows = panel.rows
        self.assertEqual(rows["ffmpeg"]["state"].text(), "Missing")
        self.assertEqual(rows["packages"]["state"].text(), "Missing")
        self.assertIn("faster-whisper", rows["packages"]["note"].text())
        self.assertEqual(rows["model"]["state"].text(), "Missing")
        self.assertIn("464", rows["model"]["note"].text())
        self.assertIn("first run downloads", rows["model"]["note"].text())
        self.assertEqual(rows["demucs"]["state"].text(), "Optional")
        self.assertIn("CPU", panel.device_line.text())
        panel.close()

    def test_the_setup_panel_fixes_what_it_can_and_updates_itself(self):
        engine, window = self.make(behavior={"cached": False}, lang="en")
        engine.check_rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "", "state": "missing"}]
        panel = window.open_setup()
        panel.fixRequested.emit()
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))
        self.assertEqual(panel.rows["ffmpeg"]["state"].text(), "Ready")
        self.assertFalse(panel.rows["ffmpeg"]["action"].isVisible())
        panel.close()

    def test_the_setup_panel_does_not_block_the_window(self):
        engine, window = self.make(behavior={"cached": False}, lang="en")
        engine.check_rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "", "state": "missing"}]
        panel = window.open_setup()
        path = make_srt(None, "clip.srt", lines=2)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertEqual(len(window.batch.files), 1)
        self.assertTrue(window.lineset.path)
        panel.close()

    def test_the_setup_panel_reopens_from_the_bar(self):
        engine, window = self.make(behavior={"cached": True}, lang="en")
        bar = window.workspace.export_bar
        self.assertEqual(bar.setup_btn.text(), "Setup")
        seen = []
        window.workspace.setupRequested.connect(lambda: seen.append(1))
        bar.setup_btn.click()
        self.assertEqual(seen, [1])
        first = window.open_setup()
        second = window.open_setup()
        self.assertIs(first, second)
        first.close()

    def test_showing_the_window_opens_setup_when_a_tool_is_missing(self):
        engine, window = self.make(behavior={"cached": True}, lang="en")
        engine.check_rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "", "state": "missing"}]
        window._setup_shown = False
        window.hide()
        window.show()
        self.app.processEvents()
        # الفحص بيجرى على خيط تاني، ونافذة التجهيز بتتفتح مع نتيجته. نفس
        # الوعد (أداة ناقصة = نافذة تجهيز)، بس مش في نفس اللفة.
        self.assertTrue(wait_until(self.app, lambda: window._setup_panel is not None,
                                   timeout=15),
                        "a missing tool no longer opens the setup panel")
        self.assertTrue(window._setup_panel.isVisible())
        window._setup_panel.close()

    def test_no_secondary_text_below_thirteen_pixels(self):
        import re
        from subflow_qt import theme
        css = theme.stylesheet(True, 100)
        # font-size: 1px مستخدمة عمدًا في QProgressBar لإخفاء نص الشريط
        sizes = [int(value) for value in re.findall(r"font-size:\s*(\d+)px", css) if int(value) > 1]
        self.assertTrue(sizes)
        self.assertGreaterEqual(min(sizes), 13)

    def test_the_window_renders_something(self):
        engine, window = self.make()
        window.add_paths([make_video(None, "a.mp4")])
        path = make_srt(None, "a.srt", lines=6, low=[0.9] * 6)
        window.batch.files[0].srt = path
        window.show_file(0)
        self.app.processEvents()
        image = window.grab().toImage()
        self.assertFalse(image.isNull())
        colors = set()
        for x in range(0, image.width(), 40):
            for y in range(0, image.height(), 40):
                colors.add(image.pixelColor(x, y).name())
        self.assertGreater(len(colors), 3)

    def test_the_window_comes_up_when_the_app_is_in_the_tray(self):
        _engine, window = self.make()
        window.hide()
        self.assertFalse(window.isVisible())
        _, (path,) = self.files("notes.txt")
        window.open_paths([path])
        self.assertTrue(window.isVisible(), "the window stayed hidden in the tray")


if __name__ == "__main__":
    unittest.main()
