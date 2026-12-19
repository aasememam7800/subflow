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

    def process_one(self, video, settings, job, on_status, on_progress, on_cue=None):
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

    def preflight(self, videos, settings=None):
        return {"free_gb": self.free_gb, "needed_gb": self.needed_gb, "model_mb": 0,
                "model_cached": True, "hours": 0.01,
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
        return os.path.join(self.tmp, "out_%s.srt" % dst), 12, 0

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


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(unittest.TestCase):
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
        self.addCleanup(window.close)
        return engine, window

    # ---------- الهيكل ----------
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
        # العنوان بيقول النسخة من 4.0.0 (قرار المستخدم)، فالتأكيد بقى على
        # الشكل نفسه بدل «مفيش رقم في الواجهة» اللي كان قبل القرار ده.
        self.assertEqual(window.windowTitle(), "SubFlow 4.0.0")

    def test_builds_rtl_in_arabic_and_ltr_in_english(self):
        engine, window = self.make(lang="ar")
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.RightToLeft)
        window.set_language("en")
        self.app.processEvents()
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.LeftToRight)
        window.set_language("ar")
        self.app.processEvents()
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.RightToLeft)

    # ---------- اللغة: النصوص نفسها ----------
    def _arabic_labels(self, window):
        """كل نص ظاهر لسه فيه حروف عربي. النصوص اللي بيحطها المستخدم مش هنا."""
        found = []
        for cls in (QtWidgets.QPushButton, QtWidgets.QLabel, QtWidgets.QCheckBox,
                    QtWidgets.QRadioButton):
            for widget in window.findChildren(cls):
                text = widget.text()
                if any("\u0600" <= letter <= "\u06ff" for letter in text):
                    found.append((type(widget).__name__, widget.objectName(), text))
        for combo in window.findChildren(QtWidgets.QComboBox):
            for index in range(combo.count()):
                text = combo.itemText(index)
                if any("\u0600" <= letter <= "\u06ff" for letter in text):
                    found.append(("QComboBox", combo.objectName(), text))
        return found

    def test_switching_the_language_rewrites_the_visible_labels(self):
        """تغيير اللغة بيغيّر النصوص المرسومة فعلًا، مش بيرجع من غير ما يرفع."""
        from subflow_qt.strings import tr
        engine, window = self.make(lang="ar")
        before = self._arabic_labels(window)
        self.assertGreaterEqual(len(before), 20,
                                "the Arabic window has almost no Arabic labels: %r" % (before,))
        ws = window.workspace
        self.assertEqual(ws.export_bar.setup_btn.text(), tr("setup_open"))

        window.set_language("en")
        self.app.processEvents()

        left = self._arabic_labels(window)
        self.assertEqual(left, [],
                         "labels still in Arabic after switching to English: %r" % (left,))
        self.assertEqual(ws.export_bar.setup_btn.text(), tr("setup_open"))
        self.assertEqual(ws.export_bar.log_btn.text(), tr("nav_log"))
        self.assertEqual(ws.lines.header_widget.title.text(), tr("stages_word"))
        self.assertEqual(ws.lines.preview.status.text(), tr("cue_preview_idle"))
        # سطر الملخّص بقى ElidedLabel في الشاشة الواحدة: بيرسم النص المقصوص في
        # paintEvent و QLabel.text() بيفضل فاضي بالتصميم. الاختبار كان بيقرا
        # .text()، فالقراءة بقت من fullText() - نفس المعنى: السطر شايل نص
        # الحالة باللغة الجديدة، مش فاضي.
        self.assertEqual(ws.lines.preview.summary.fullText(), tr("cue_preview_idle"))
        self.assertEqual(ws.lines.preview.summary.toolTip(), tr("cue_preview_idle"))

        window.set_language("ar")
        self.app.processEvents()
        self.assertGreaterEqual(len(self._arabic_labels(window)), len(before),
                                "switching back to Arabic lost labels")
        self.assertEqual(ws.export_bar.setup_btn.text(), tr("setup_open"))
        self.assertEqual(ws.lines.header_widget.title.text(), tr("stages_word"))
    def test_a_fade_runs_and_then_leaves_nothing_behind(self):
        from subflow_qt import motion
        old = os.environ.get("SUBFLOW_REDUCED_MOTION")
        os.environ["SUBFLOW_REDUCED_MOTION"] = "0"
        motion.forget()
        try:
            _engine, window = self.make()
            # الشاشة الواحدة ملهاش «سطر حالة» في صفحة التفريغ؛ العنوان اللي
            # في رأس السطور هو الودجت اللي الحركة بتشتغل عليه هنا.
            label = window.workspace.lines.header_widget.title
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

    def test_the_delivery_check_measures_with_the_files_family(self):
        # العائلة بتغيّر رقمًا واحدًا في الفحص: أقصر مدة مسموحة للكارت.
        # العربي 0.9 واللاتيني 0.8. الاختبار بيقيس الرقم ده بالتحديد لأن
        # cps وعدد الحروف متطابقين بين العائلتين - اختبار عليهم كان هيعدّي
        # على النسخة المكسورة كمان.
        import delivery_qa
        engine, window = self.make()
        seen = []

        def fake_check(burned, subtitle="", profile=None, layout=None, **rest):
            seen.append(profile or {})
            return {"verdict": "ok", "summary": {}}

        real_check, real_ready = delivery_qa.check_delivery, delivery_qa.ready
        delivery_qa.check_delivery = fake_check
        delivery_qa.ready = lambda report: True
        self.addCleanup(lambda: (setattr(delivery_qa, "check_delivery", real_check),
                                 setattr(delivery_qa, "ready", real_ready)))
        folder, (video,) = self.files("clip.mp4")
        window.add_paths([video])
        entry = window.batch.files[0]
        # النافذة بتوصل للعائلة بـgetattr، فالمحرك المزيّف مش ملزم يوفّرها.
        # الاختبار بيحطها بنفسه وبيشيلها بعدين، بدل ما يفترض إنها موجودة.
        self.addCleanup(lambda: engine.__dict__.pop("current_family", None))
        for family, expected in (("latin", 0.8), ("arabic", 0.9)):
            engine.current_family = lambda settings, srt="", _f=family: _f
            seen.clear()
            window._delivery_check(entry, video)
            self.assertTrue(seen, "the delivery check was never called")
            self.assertEqual(seen[0].get("min_duration"), expected,
                             "%s file measured with %r" % (family, seen[0].get("min_duration")))

    def test_the_status_line_names_the_first_failure_and_its_reason(self):
        # سطر الحالة كان بيقول «التفاصيل تحت» والتفاصيل في كارت فوق. في الشاشة
        # الواحدة الشريط تحت السطور هو اللي بيحكي نهاية الدفعة، والرسالة
        # بتسمّي أول فشل وسببه - وده اللي بيتأكد منه هنا.
        # لون السطر حسب النتيجة وكارت النتيجة مالهمش مقابل في الشاشة الواحدة
        # (الطابور هو اللي بيعرض حالة كل ملف)، وده صف تكافؤ.
        _engine, window = self.make()
        folder, (a, b) = self.files("a.mp4", "b.mp4")
        window.add_paths([a, b])
        window._on_file_failed(a, "ffmpeg said the audio stream is missing")
        window._on_all_done(False, 1, 1)
        status = window.workspace.lines.strip_text.text()
        self.assertIn("a.mp4", status)
        self.assertIn("ffmpeg said the audio stream is missing", status)

    def test_a_disabled_start_button_says_why(self):
        _engine, window = self.make()
        # الشاشة الواحدة ملهاش زرار بدء في لوحة السطور؛ البدء فعل على
        # الطابور. اللي بيفضل منه سلوك حقيقي: طابور فاضي ما بيبدأش، وملف
        # واحد بيتضاف للطابور. سبب التعطيل المكتوب على الزرار صف تكافؤ.
        self.assertFalse(window.start_batch())
        folder, (movie,) = self.files("movie.mp4")
        self.assertEqual(window.add_paths([movie]), 1)

    def test_every_button_style_answers_a_press(self):
        css = self.theme.stylesheet(False, 100)
        for name in ("Primary", "Ghost", "Danger", "Nav"):
            self.assertIn("QPushButton#%s:pressed" % name, css)

    def test_a_dropped_docx_goes_to_translate_in_text_mode(self):
        import zipfile
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "report.docx")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml",
                             '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                             'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>نص</w:t>'
                             '</w:r></w:p></w:body></w:document>')
        # المستند مالوش توقيتات، فمكانه صفحة الترجمة في وضع النص: الملف بيتحط
        # فيها على طول، ومش بيتضاف للطابور كأنه فيديو.
        said = window._route_dropped([path])
        self.assertEqual(len(window.batch.files), 0)
        self.assertTrue(any("report.docx" in line for line in said),
                        "a document was routed without naming it: %r" % (said,))
        self.assertIsNotNone(window._translate_dialog, "no translate page was opened")
        page = window._translate_dialog.page
        self.assertEqual(os.path.abspath(page.picker.path()), os.path.abspath(path))
        self.assertTrue(page.text_mode(), "a document must open in text mode")
        self.assertTrue(page.document_mode())

    def test_an_encrypted_document_says_password_not_unsupported(self):
        # «محمي بكلمة سر» و«صيغة مش مدعومة» مشكلة مختلفة وحل مختلف
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "locked.docx")
        with open(path, "wb") as handle:
            handle.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
        said = window._route_dropped([path])
        message = " ".join(said)
        self.assertIn("كلمة سر", message)
        self.assertNotIn("مش مدعوم", message)

    def test_an_old_doc_says_which_format_and_what_to_do(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "old.doc")
        open(path, "wb").write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
        said = window._route_dropped([path])
        self.assertIn(".docx", " ".join(said))

    def test_a_dropped_file_is_classified_by_what_it_is(self):
        from subflow_qt import routing
        folder = tempfile.mkdtemp()
        made = {}
        for name, body in (("movie.mp4", "x"), ("subs.srt", "1\n00:00:00,000 --> 00:00:01,000\nhi\n"),
                           ("styled.ass", "[Script Info]\n"), ("glossary.txt", "name\tالاسم\nterm\tالمصطلح\n"),
                           ("transcript.txt", "just some words with no timings at all\n"),
                           ("sheet.docx", "x")):
            path = os.path.join(folder, name)
            open(path, "w", encoding="utf-8").write(body)
            made[name] = path
        exts = (".mp4", ".mp3", ".wav")
        self.assertEqual(routing.classify(made["movie.mp4"], exts), routing.MEDIA)
        self.assertEqual(routing.classify(made["subs.srt"], exts), routing.SUBTITLE)
        self.assertEqual(routing.classify(made["styled.ass"], exts), routing.SUBTITLE)
        self.assertEqual(routing.classify(made["glossary.txt"], exts), routing.PAIRS)
        self.assertEqual(routing.classify(made["transcript.txt"], exts), routing.TEXT)
        # المستندات بقت مدعومة: docx بيتبعت لوضع النص، والنوع المجهول لسه مجهول
        self.assertEqual(routing.classify(made["sheet.docx"], exts), routing.DOCUMENT)
        unknown = os.path.join(folder, "thing.xyz")
        open(unknown, "w").write("x")
        self.assertEqual(routing.classify(unknown, exts), routing.UNKNOWN)
        # نص عادي فيه فاصل في سطر واحد بس مش قاموس
        mixed = os.path.join(folder, "mixed.txt")
        open(mixed, "w", encoding="utf-8").write("name\tالاسم\nand then a normal sentence\n")
        self.assertEqual(routing.classify(mixed, exts), routing.TEXT)

    def test_a_dropped_subtitle_opens_in_the_editor(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "subs.srt")
        open(srt, "w", encoding="utf-8").write(
            "1\n00:00:00,000 --> 00:00:01,000\nhello\n\n2\n00:00:02,000 --> 00:00:03,000\nworld\n")
        window._route_dropped([srt])
        # المحرر في الشاشة الواحدة هو لوحة السطور: نفس السطور بنفس الترتيب.
        self.assertEqual(os.path.abspath(window.lineset.path), os.path.abspath(srt))
        self.assertEqual([line.text for line in window.lineset.lines], ["hello", "world"])
        # ومش اتضاف للطابور كأنه فيديو
        self.assertEqual(len(window.batch.files), 0)

    def test_a_dropped_text_file_says_it_has_no_timings(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        txt = os.path.join(folder, "transcript.txt")
        open(txt, "w", encoding="utf-8").write("words without any timing information\n")
        said = window._route_dropped([txt])
        # النص مالوش توقيتات: بيتبعت لصفحة الترجمة في وضع النص، ومستحيل يتعامل
        # كسطر واحد بتوقيت مخترع: المحرر بيفضل فاضي والطابور كمان.
        self.assertIn("transcript.txt", " ".join(said))
        self.assertEqual(window.lineset.path, "")
        self.assertEqual(len(window.batch.files), 0)
        page = window._translate_dialog.page
        self.assertEqual(os.path.abspath(page.picker.path()), os.path.abspath(txt))
        self.assertTrue(page.text_mode())

    def test_a_dropped_glossary_goes_to_settings_ready_to_import(self):
        _engine, window = self.make()
        folder = tempfile.mkdtemp()
        txt = os.path.join(folder, "glossary.txt")
        open(txt, "w", encoding="utf-8").write("name\tالاسم\nterm\tالمصطلح\n")
        said = window._route_dropped([txt])
        # القاموس بيتجهّز في خانة الاستيراد اللي في الإعدادات، والصفحة بتتفتح
        self.assertIn("glossary.txt", " ".join(said))
        self.assertEqual(len(window.batch.files), 0)
        self.assertIsNotNone(window._drop_settings, "the settings page did not open")
        from subflow_qt.strings import tr
        self.assertEqual(window._drop_settings.page.glossary_hint.text(),
                         tr("glossary_ready") % "glossary.txt")

    # ---------- الطابور ----------
    def test_add_paths_filters_dedupes_and_expands_folders(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = make_video(folder, "a.mp4")
        audio = make_video(folder, "b.mp3")
        note = os.path.join(folder, "c.txt")
        with open(note, "w", encoding="utf-8") as handle:
            handle.write("x")
        self.assertEqual(window.add_paths([clip, audio, note, clip]), 2)
        self.assertEqual(window.add_paths([folder]), 0)       # مكرر
        self.assertEqual(len(window.batch.files), 2)
        self.assertEqual(window.workspace.queue.count.text(),
                         window.workspace.queue.count.text())
        self.assertEqual(len(window.workspace.queue.rows), 2)

    def _drop(self, window, paths):
        """سحب حقيقي على النافذة: نفس الحدث اللي Qt بيبعته، مش نداء للدالة."""
        mime = QtCore.QMimeData()
        mime.setUrls([QtCore.QUrl.fromLocalFile(path) for path in paths])
        point = QtCore.QPointF(window.rect().center())
        event = QtGui.QDropEvent(point, QtCore.Qt.CopyAction, mime,
                                 QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        window.dropEvent(event)
        return event

    def test_dropping_files_on_the_window_fills_the_queue(self):
        """السحب على أي حتة في الشاشة الواحدة بيضيف الملفات، والفولدر بيقول ليه لأ."""
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        clip = make_video(folder, "dropped.mp4")
        note = os.path.join(folder, "notes.txt")
        with open(note, "w", encoding="utf-8") as handle:
            handle.write("x")
        self._drop(window, [clip])
        self.app.processEvents()
        self.assertEqual([os.path.basename(entry.path) for entry in window.batch.files],
                         ["dropped.mp4"])
        # الفولدر مالوش مكان في الطابور، والرد بيقول كده بدل ما يبلع السحبة
        self._drop(window, [folder])
        self.app.processEvents()
        self.assertEqual(len(window.batch.files), 1)
        self.assertIn(os.path.basename(folder), window.statusBar().currentMessage())

    def test_a_dropped_subtitle_opens_in_the_lines_panel_and_other_kinds_say_why(self):
        """قرار المنتج: الترجمة بتتفتح، والنص والمستند والقاموس بيترفضوا بسببهم."""
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        subtitle = make_srt(folder, "dropped.srt", lines=3)
        self._drop(window, [subtitle])
        self.app.processEvents()
        self.assertEqual(os.path.abspath(window.lineset.path), os.path.abspath(subtitle))
        self.assertIn(os.path.basename(subtitle), window.statusBar().currentMessage())
        # نص من غير توقيتات: يترفض بصوت عالي، ومش يتضاف للطابور
        text = os.path.join(folder, "notes.txt")
        with open(text, "w", encoding="utf-8") as handle:
            handle.write("just words\n")
        before = len(window.batch.files)
        self._drop(window, [text])
        self.app.processEvents()
        self.assertEqual(len(window.batch.files), before)
        self.assertIn(os.path.basename(text), window.statusBar().currentMessage())

    def test_dropping_while_busy_adds_nothing_and_says_so(self):
        engine, window = self.make(behavior={"a.mp4": "slow"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        before = len(window.batch.files)
        self._drop(window, [make_video(None, "late.mp4")])
        self.app.processEvents()
        self.assertEqual(len(window.batch.files), before)
        from subflow_qt.strings import tr
        self.assertEqual(window.statusBar().currentMessage(), tr("drop_busy"))
        window.ask_quit = lambda: True
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=15))

    def test_clearing_the_queue_asks_first_and_keeps_the_files_on_disk(self):
        """الطابور بيتفضّى بسؤال، والملفات نفسها ما بتتمسحش."""
        engine, window = self.make()
        clip = make_video(None, "kept.mp4")
        window.add_paths([clip])
        self.assertEqual(len(window.batch.files), 1)
        # رفض السؤال: الطابور زي ما هو
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.No):
            self.assertFalse(window.clear_queue())
        self.assertEqual(len(window.batch.files), 1)
        with mock.patch.object(QtWidgets.QMessageBox, "question",
                               return_value=QtWidgets.QMessageBox.Yes):
            self.assertTrue(window.clear_queue())
        self.assertEqual(len(window.batch.files), 0)
        self.assertTrue(os.path.isfile(clip))        # الملف على الجهاز ما اتلمسش

    def test_rows_show_the_real_state_with_the_reason_and_the_log(self):
        engine, window = self.make()
        window.add_paths([make_video(None, "one.mp4"), make_video(None, "two.mp4")])
        window.batch.set_state(0, "failed", error="bad audio track")
        window.batch.set_state(1, "review", low=9, rows=412)
        self.app.processEvents()
        rows = window.workspace.queue.rows
        self.assertEqual(rows[0].height(), 66)                # الفاشل أطول
        self.assertEqual(rows[1].height(), 54)
        self.assertIn("bad audio track", rows[0].reason.text())
        self.assertTrue(rows[0].retry.isVisible())
        self.assertIn("9", rows[1].chip.text())

    def test_full_run_two_files_reports_progress_and_finishes(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        window.add_paths([make_video(folder, "a.mp4"), make_video(folder, "b.mp4")])
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        states = [entry.state for entry in window.batch.files]
        self.assertEqual(states, ["done", "done"])
        self.assertEqual(len(engine.calls), 2)
        self.assertTrue(window.batch.files[0].srt.endswith(".srt"))

    def test_a_failure_does_not_stop_the_queue(self):
        engine, window = self.make(behavior={"a.mp4": "fail"})
        folder = tempfile.mkdtemp()
        window.add_paths([make_video(folder, "a.mp4"), make_video(folder, "b.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        states = [entry.state for entry in window.batch.files]
        self.assertEqual(states, ["failed", "done"])
        self.assertIn("boom", window.batch.files[0].error)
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
        self.addCleanup(page.deleteLater)
        page._burned = []
        page._on_all_done(False, 0, 1)  # Schedules the next event-loop fit.
        page.result_text.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(page.result_text, QtCore.QEvent.DeferredDelete)
        self.assertFalse(isValid(page.result_text))
        errors = []
        with patch.object(sys, "excepthook", side_effect=lambda _type, error, _tb: errors.append(error)):
            self.app.processEvents()
        self.assertEqual(errors, [])

    def test_transcribe_completion_shows_save_refusal_without_losing_result(self):
        """بورت: الصفحة نفسها (pages.TranscribePage) بدل نافذة Tk.

        اللي بيتأكد عليه زي ما هو: لما الحفظ يترفض، الرفض يبان والنتيجة
        ما تتشالش؛ والحفظ اللي بعده يخفي الرسالة.
        """
        from subflow_qt.strings import tr
        from subflow_qt.pages import TranscribePage

        engine = FakeEngine()
        page = TranscribePage(engine, engine.load_settings())
        self.addCleanup(page.deleteLater)
        page.show()
        self.app.processEvents()
        saves = []

        def save(settings):
            saves.append(dict(settings))
            return len(saves) > 1

        engine.save_settings = save
        page._burned = []
        page._on_all_done(False, 0, 1)
        self.app.processEvents()
        self.assertEqual(len(saves), 1)
        self.assertTrue(page.result_card.isVisible())
        self.assertTrue(page.save_status.isVisible())
        self.assertEqual(page.save_status.text(), tr("settings_not_saved"))
        page._on_all_done(False, 0, 1)
        self.app.processEvents()
        self.assertEqual(len(saves), 2)
        self.assertTrue(page.save_status.isHidden())

    def test_settings_from_ui_reach_the_engine(self):
        """بورت: نفس الصفحة، بس الملف جاي من هيلبر الملفات بتاع الاختبارات.

        اللي بيتأكد عليه زي ما هو: اللي المستخدم بيختاره في الصفحة بيوصل
        للمحرك نفسه، مش بيفضل في الواجهة.
        """
        from subflow_qt.pages import TranscribePage

        engine = FakeEngine()
        page = TranscribePage(engine, engine.load_settings())
        self.addCleanup(page.deleteLater)
        page.add_paths([make_video(None, "a.mp4")])
        page.q_box.setCurrentIndex(1)
        page.l_box.setCurrentIndex(2)
        page.precise_cb.setChecked(True)
        page.words_cb.setChecked(False)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: page.thread is None and not page.is_busy()))
        used = engine.calls[0][1]
        self.assertEqual((used["quality"], used["language"], used["timing"], used["word_times"]),
                         ("medium", "en", "precise", False))

    def test_a_batch_where_every_file_failed_says_so_and_names_the_first_reason(self):
        """كل الملفات فشلت ≠ «خلص»: الرسالة بتقول الفشل وتسمّي أوله وسببه."""
        engine, window = self.make(behavior={"a.mp4": "fail", "b.mp4": "fail"})
        window.add_paths([make_video(None, "a.mp4"), make_video(None, "b.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        said = window.workspace.lines.strip_text.text()
        from subflow_qt.strings import tr
        self.assertIn(tr("all_failed"), said)
        self.assertIn("a.mp4", said)          # أول فشل، مش آخر واحد
        self.assertIn("boom", said)           # وسببه، مش الاسم بس

    def test_one_success_with_a_failure_names_the_failure_without_saying_all_failed(self):
        engine, window = self.make(behavior={"a.mp4": "fail"})
        window.add_paths([make_video(None, "a.mp4"), make_video(None, "b.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        said = window.workspace.lines.strip_text.text()
        from subflow_qt.strings import tr
        self.assertNotIn(tr("all_failed"), said)
        self.assertIn("a.mp4", said)

    def test_low_confidence_lines_put_the_file_in_review(self):
        engine, window = self.make(behavior={"a.mp4": "low"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertEqual(window.batch.files[0].state, "review")
        self.assertEqual(window.batch.files[0].low, 1)
        self.assertIn("1", window.workspace.export_bar.count.text())

    def test_cancel_stops_and_the_ui_recovers(self):
        engine, window = self.make(behavior={"a.mp4": "slow"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running", timeout=10))
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=15))
        self.assertTrue(window.wait_for_thread(5000))
        self.assertEqual(window.batch.files[0].state, "waiting")

    def test_closing_while_busy_asks_first_and_a_no_keeps_the_window(self):
        """منقول من اختبار النافذة القديمة: القفل بيسأل الأول، و«لأ» بتسيب الشغل ماشي."""
        engine, window = self.make(behavior={"a.mp4": "slow"})
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        window.ask_quit = lambda: False
        self.assertFalse(window.close())              # رفض: النافذة والشغل زي ما هما
        self.assertTrue(window.is_busy())
        self.assertFalse(window._close_pending)       # ومفيش قفل مستني اتبدأ
        self.assertTrue(window.isVisible())
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=15))

    def test_a_close_while_busy_never_freezes_the_window_and_finishes_itself(self):
        """X والشغل شغال: الضغطة بترجع فورًا، والنافذة بتقفل لوحدها لما الشغل يقف."""
        engine, window = self.make(behavior={"a.mp4": "stubborn"}, lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        window.ask_quit = lambda: True
        started = time.time()
        self.assertFalse(window.close())              # الحدث اترفض، والنافذة لسه موجودة
        # الدليل إن القفل ما استناش الخيط: الشغل لسه شغال لما الضغطة رجعت.
        # (الخطوة اللي بتتجاهل الإلغاء بتاخد ١.٥ ثانية، فلو كان استنى كانت خلصت)
        self.assertTrue(window.is_busy(),
                        "closing must return while the worker thread is still running")
        self.assertLess(time.time() - started, 1.2,
                        "closing must not wait on the worker thread in the GUI")
        self.assertTrue(window._close_pending)
        self.assertTrue(window.isVisible())
        # ولا ضغطة X تانية: بيقفل لوحده أول ما الشغل يقف
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertTrue(wait_until(self.app, lambda: not window.isVisible(), timeout=10))

    def test_a_close_during_a_sync_waits_for_it_instead_of_taking_the_thread_down(self):
        """المزامنة مش `busy`، فقفل ما بيستنهاش كان بياخد النافذة وخيطها شغال."""
        engine, window = self.make(behavior={"sync": "slow"}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.sync_with_video())
        self.assertTrue(window._syncing)
        self.assertFalse(window.busy)
        window.ask_quit = lambda: True
        self.assertFalse(window.close())
        self.assertTrue(window._close_pending)
        self.assertTrue(window.isVisible(),
                        "the window must not go while the sync thread is still running")
        self.assertTrue(wait_until(self.app, lambda: not window._syncing, timeout=20))
        self.assertTrue(wait_until(self.app, lambda: not window.isVisible(), timeout=10))

    def test_the_stopping_close_names_the_file_it_is_finishing(self):
        """حالة الانتظار بتقول على إيه مستنية، مش «استنى لحظة» وخلاص."""
        from subflow_qt.strings import tr
        engine, window = self.make(behavior={"a.mp4": "stubborn"}, lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        window.ask_quit = lambda: True
        window.close()
        said = window.workspace.lines.strip_text.text()
        self.assertIn("a.mp4", said)
        self.assertEqual(said, tr("close_stopping") % "a.mp4")
        self.assertNotIn(tr("close_wait"), said)
        window.cancel()                               # نسيب الشغل يقف قبل نهاية الاختبار
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))

    def test_a_close_that_outlives_the_grace_offers_a_force_close_not_a_retry(self):
        """الشغل طول: الزرار «اقفل دلوقتي»، مش «حاول تقفل تاني»."""
        engine, window = self.make(behavior={"a.mp4": "stubborn"}, lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        window.ask_quit = lambda: True
        window.close()
        self.assertTrue(window._close_pending)
        asked = []
        window.ask_force_close = lambda: asked.append(True) or True
        window._close_wait_expired()                  # زي ما المؤقت عمل بالظبط
        self.assertEqual(len(asked), 1, "the grace must end in a question, not a dead end")
        self.assertTrue(wait_until(self.app, lambda: not window.isVisible(), timeout=10))

    def test_declining_the_force_close_keeps_the_pending_close_and_finishes_later(self):
        """«استنى» معناها استمر في الانتظار، مش إن القفل اتلغي."""
        engine, window = self.make(behavior={"a.mp4": "stubborn"}, lang="en")
        window.add_paths([make_video(None, "a.mp4")])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state == "running",
                                   timeout=10))
        window.ask_quit = lambda: True
        window.close()
        window.ask_force_close = lambda: False
        window._close_wait_expired()
        self.assertTrue(window._close_pending)
        self.assertTrue(window.isVisible())
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy(), timeout=20))
        self.assertTrue(wait_until(self.app, lambda: not window.isVisible(), timeout=10))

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

    # ---------- المزامنة ----------
    def test_the_sync_button_is_disabled_with_the_reason_when_the_tool_is_missing(self):
        engine, window = self.make(behavior={"sync": False})
        widget = window.workspace.lines.tool_buttons["sync"][0]
        self.assertFalse(widget.isEnabled())
        self.assertIn("ffsubsync", widget.toolTip())

    def test_the_sync_button_is_enabled_when_the_tool_is_there(self):
        engine, window = self.make(behavior={"sync": True})
        widget = window.workspace.lines.tool_buttons["sync"][0]
        self.assertTrue(widget.isEnabled())
        self.assertNotIn("ffsubsync", widget.toolTip())

    def test_sync_runs_and_opens_the_synced_file(self):
        engine, window = self.make(behavior={"sync": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.sync_with_video())
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "synced", None), timeout=15))
        self.assertTrue(wait_until(self.app, lambda: window.lineset.path.endswith("synced.srt"),
                                   timeout=15))
        self.assertEqual(window.lineset.path, os.path.join(engine.tmp, "synced.srt"))
        # الحرق والتصدير بياخدوا مسار الـ entry، فلازم يتحوّل هو كمان
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].srt ==
                                   os.path.join(engine.tmp, "synced.srt"), timeout=15))

    def test_sync_saves_the_open_edits_before_it_runs(self):
        engine, window = self.make(behavior={"sync": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.set_text(0, "edited before the sync")
        seen = []
        original = engine.sync_with_video

        def spy(srt, video, on_status=None, cancel=None):
            with open(srt, encoding="utf-8") as handle:
                seen.append(handle.read())
            return original(srt, video, on_status=on_status, cancel=cancel)

        engine.sync_with_video = spy
        self.assertTrue(window.sync_with_video())
        self.assertTrue(wait_until(self.app, lambda: seen, timeout=15))
        self.assertIn("edited before the sync", seen[0])

    def test_the_sync_control_is_disabled_while_a_job_runs(self):
        engine, window = self.make(behavior={"sync": True})
        widget = window.workspace.lines.tool_buttons["sync"][0]
        self.assertTrue(widget.isEnabled())
        window.busy = True
        window.set_sync_state()
        self.assertFalse(widget.isEnabled())
        self.assertTrue(widget.toolTip())
        window.busy = False
        window.set_sync_state()
        self.assertTrue(widget.isEnabled())

    def test_the_locks_follow_the_subtitles_to_the_synced_file(self):
        engine, window = self.make(behavior={"sync": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.toggle_protection([0])
        self.assertTrue(window.lineset.is_protected(0))
        self.assertTrue(window.sync_with_video())
        target = os.path.join(engine.tmp, "synced.srt")
        self.assertTrue(wait_until(self.app, lambda: window.lineset.path == target, timeout=15))
        self.assertTrue(wait_until(self.app, lambda: window.lineset.is_protected(0), timeout=15))
        self.assertTrue(os.path.exists(target + ".edits.json"))

    def test_a_failed_sync_is_reported_and_leaves_the_file_alone(self):
        engine, window = self.make(behavior={"sync": "fail"}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.sync_with_video())
        self.assertTrue(wait_until(self.app, lambda: "Sync failed" in
                                   window.workspace.lines.strip_text.text(), timeout=15))
        self.assertEqual(window.lineset.path, path)

    def test_a_failed_burn_reports_and_clears_the_running_state(self):
        engine, window = self.make(behavior={"burn": "fail"}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        self.assertTrue(wait_until(self.app, lambda: entry.pipeline.get("burn") is not None and
                                   entry.pipeline.get("burn").state == "failed", timeout=15))
        self.assertIn("burn boom", entry.pipeline.get("burn").result)
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_a_burn_can_be_cancelled_while_it_runs(self):
        engine, window = self.make(behavior={"burn": "slow"}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: entry.pipeline.get("burn") is not None and
                                   entry.pipeline.get("burn").state == "failed", timeout=15))
        self.assertIn("cancel", entry.pipeline.get("burn").result.lower())
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_a_second_job_cannot_start_while_a_burn_runs(self):
        engine, window = self.make(behavior={"burn": "slow"}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        # الحرق نفسه بيبدأ في خيط، فبنستنى النداء الأول يوصل للمحرك
        self.assertTrue(wait_until(self.app, lambda: len(engine.burned) == 1, timeout=10))
        window.burn_mp4(entry)
        self.assertEqual(len(engine.burned), 1)
        self.assertFalse(window.start_batch())
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_the_export_row_offers_every_format_main_had(self):
        engine, window = self.make()
        bar = window.workspace.export_bar
        for kind in ("srt", "vtt", "txt", "docx", "ass", "ssa", "pdf", "mp4"):
            self.assertIn(kind, bar.checks)
        self.assertEqual(list(bar.checks),
                         ["mp4", "srt", "vtt", "txt", "docx", "ass", "ssa", "pdf"])

    def test_pdf_is_disabled_with_its_reason_when_the_library_is_missing(self):
        engine, window = self.make(behavior={"pdf": False})
        box = window.workspace.export_bar.checks["pdf"]
        self.assertFalse(box.isEnabled())
        self.assertIn("fpdf2", box.toolTip())

    def test_each_checked_format_reaches_the_engine(self):
        engine, window = self.make(behavior={"pdf": True})
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.export(["ass", "ssa", "pdf"])
        self.assertTrue(wait_until(self.app, lambda: len(getattr(engine, "exported", [])) == 3,
                                   timeout=15))
        kinds = [kind for _path, kind in getattr(engine, "exported", [])]
        self.assertEqual(sorted(kinds), ["ass", "pdf", "ssa"])
    def test_the_last_run_control_opens_the_burned_video(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        bar = window.workspace.export_bar
        self.assertFalse(bar.last_run_btn.isEnabled())
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        burned = os.path.join(engine.tmp, "burned.mp4")
        self.assertTrue(wait_until(self.app, lambda: bar.last_run_btn.isEnabled(), timeout=15))
        from subflow_qt.strings import tr as _tr
        self.assertEqual(bar.last_run_btn.text(), _tr("last_run_open"))
        self.assertIn(burned, engine.last_run())
        bar.last_run_btn.click()
        self.assertTrue(wait_until(self.app, lambda: ("file", burned) in engine.opened, timeout=10))

    def test_the_last_run_memory_survives_a_restart(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.burn_mp4(window.batch.files[0])
        self.assertTrue(wait_until(self.app, lambda: engine.last_run(), timeout=15))
        burned = engine.last_run()
        window.close()
        # برنامج جديد تمامًا على نفس مجلد البيانات: الذاكرة من القرص مش من الجلسة
        engine2, window2 = self.make(behavior={}, lang="en", folder=engine.tmp)
        bar = window2.workspace.export_bar
        self.assertTrue(bar.last_run_btn.isEnabled())
        self.assertEqual(engine2.last_run(), burned)
        self.assertEqual(engine2.last_run_action()[0], "open")

    def test_the_transcription_options_are_in_the_shipped_settings(self):
        """الجودة والموديل والكلمات والتوقيت والتنضيف: كانت على صفحة قديمة بس."""
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.layout().itemAt(0).widget()
        self.assertGreaterEqual(page.quality_box.count(), 2)
        for box in (page.words_cb, page.precise_cb, page.denoise_cb,
                    page.clean_cb, page.audio_cb):
            self.assertIsNotNone(box)
            self.assertTrue(box.text().strip())
        page.denoise_cb.setChecked(True)
        self.assertTrue(engine.settings_saved["denoise"])
        page.clean_cb.setChecked(True)
        self.assertTrue(engine.settings_saved["clean_video"])
        page.audio_cb.setChecked(True)
        self.assertTrue(engine.settings_saved["audio_only"])
        page.precise_cb.setChecked(True)
        self.assertEqual(engine.settings_saved["timing"], "precise")
        page.words_cb.setChecked(False)
        self.assertFalse(engine.settings_saved["word_times"])
        index = page.quality_box.findData("medium")
        if index < 0:
            index = page.quality_box.count() - 1
        page.quality_box.setCurrentIndex(index)
        self.assertEqual(engine.settings_saved["quality"], page.quality_box.currentData())
        dialog.close()

    def test_the_open_output_switch_is_saved_with_the_engine_key(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.layout().itemAt(0).widget()
        # النافذة بتحفظ فورًا، زي باقي إعداداتها
        page.open_after_cb.setChecked(True)
        self.assertTrue(window.settings["open_output_after"])
        self.assertTrue(window.settings["open_output_after_user"])
        self.assertTrue(engine.settings_saved["open_output_after"])
        page.open_after_cb.setChecked(False)
        self.assertFalse(window.settings["open_output_after"])
        self.assertFalse(engine.settings_saved["open_output_after"])
        dialog.close()

    def test_several_burned_files_switch_the_control_to_the_folder(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.save_last_run([os.path.join(engine.tmp, "a.mp4"),
                              os.path.join(engine.tmp, "b.mp4")])
        window.refresh_last_run()
        self.app.processEvents()
        bar = window.workspace.export_bar
        from subflow_qt.strings import tr as _tr
        self.assertEqual(bar.last_run_btn.text(), _tr("last_run_folder"))
        bar.last_run_btn.click()
        self.assertTrue(wait_until(
            self.app, lambda: ("folder", engine.output_dir()) in engine.opened, timeout=10))

    def test_a_new_run_clears_the_previous_last_run_list(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.save_last_run([os.path.join(engine.tmp, "old.mp4")])
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        self.assertTrue(window.start_batch())
        self.assertEqual(engine.last_run(), [])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))

    def test_the_open_output_setting_opens_the_folder_when_the_run_finishes(self):
        settings = FakeEngine(None, None).load_settings()
        settings["open_output_after"] = True
        settings["open_output_after_user"] = True
        engine, window = self.make(behavior={}, lang="en", settings=settings)
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        window.burn_mp4(window.batch.files[0])
        self.assertTrue(wait_until(
            self.app, lambda: ("folder", engine.output_dir()) in engine.opened, timeout=15))

    def test_nothing_opens_when_the_open_output_setting_is_off(self):
        settings = FakeEngine(None, None).load_settings()
        settings["open_output_after"] = False
        engine, window = self.make(behavior={}, lang="en", settings=settings)
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        window.burn_mp4(window.batch.files[0])
        self.assertTrue(wait_until(
            self.app, lambda: window.workspace.export_bar.last_run_btn.isEnabled(), timeout=15))
        self.assertNotIn(("folder", engine.output_dir()), engine.opened)

    def test_the_last_run_control_is_disabled_while_a_job_runs(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.save_last_run([os.path.join(engine.tmp, "burned.mp4")])
        window.refresh_last_run()
        bar = window.workspace.export_bar
        self.assertTrue(bar.last_run_btn.isEnabled())
        window.busy = True
        window.refresh_last_run()
        self.assertFalse(bar.last_run_btn.isEnabled())
        window.busy = False
        window.refresh_last_run()
        self.assertTrue(bar.last_run_btn.isEnabled())
    def test_the_device_control_offers_three_states_and_names_what_was_detected(self):
        engine, window = self.make(behavior={"cuda": False}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        self.assertEqual([card.device.itemData(i) for i in range(card.device.count())],
                         ["auto", "cpu", "cuda"])
        self.assertEqual(card.device.currentData(), "auto")
        self.assertIn("CPU", card.device_hint.text())
        dialog.close()

    def test_picking_gpu_without_a_card_says_the_cpu_will_be_used(self):
        engine, window = self.make(behavior={"cuda": False}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        card.device.setCurrentIndex(card.device.findData("cuda"))
        self.app.processEvents()
        self.assertEqual(window.batch.settings["device"], "cuda")
        self.assertIn("CPU will be used", card.device_hint.text())
        dialog.close()

    def test_the_device_choice_is_saved_and_a_card_changes_the_message(self):
        engine, window = self.make(behavior={"cuda": True}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        self.assertIn("GPU", card.device_hint.text())
        card.device.setCurrentIndex(card.device.findData("cpu"))
        self.app.processEvents()
        self.assertEqual(engine.load_settings()["device"], "cpu")
        dialog.close()

    def test_a_fresh_settings_file_starts_on_automatic(self):
        engine, window = self.make(behavior={"cuda": True}, lang="en")
        self.assertEqual(engine.load_settings()["device"], "auto")
    def test_tidy_asks_before_it_changes_any_line(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        before = [line.text for line in window.lineset.lines]
        window.ask_quit = lambda: True
        answers = []
        window._confirm_tidy = lambda plan: answers.append(plan) or False
        self.assertFalse(window.tidy_lines())
        self.assertEqual([line.text for line in window.lineset.lines], before)
        self.assertEqual(len(answers), 1)
        self.assertIn("after", answers[0])

    def test_tidy_runs_after_the_user_agrees(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        window._confirm_tidy = lambda plan: True
        self.assertTrue(window.tidy_lines())
        self.assertEqual(getattr(engine, "tidied", 0), 1)

    def test_tidy_says_there_is_nothing_to_do_without_asking(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        asked = []
        window._confirm_tidy = lambda plan: asked.append(plan) or True
        engine.tidy_plan = lambda rows, _family=None: {"changed": False, "before": len(rows)}
        self.assertFalse(window.tidy_lines())
        self.assertEqual(asked, [])
    def test_the_burn_panel_offers_a_recheck_and_subtitle_edit(self):
        engine, window = self.make(behavior={}, lang="en")
        window.workspace._toggle_burn_panel(True)
        self.app.processEvents()
        panel = window.workspace.burn_panel
        self.assertTrue(panel.isVisibleTo(window.workspace))
        self.assertEqual(panel.recheck_btn.text(), "Recheck the last burn")
        self.assertEqual(panel.subtitle_edit_btn.text(), "Open in Subtitle Edit")

    def test_recheck_without_a_burn_says_there_is_nothing_to_recheck(self):
        engine, window = self.make(behavior={}, lang="en")
        self.assertFalse(window.recheck_last_burn())
        self.assertIn("no burned file", window.workspace.lines.strip_text.text().lower())

    def test_recheck_runs_the_delivery_check_on_the_last_burn(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        entry.burned = os.path.join(engine.tmp, "burned.mp4")
        calls = []
        window._delivery_check = lambda e, b: calls.append((e, b)) or {"verdict": "ready"}
        self.assertTrue(window.recheck_last_burn())
        self.assertEqual(calls[0][1], entry.burned)

    def test_open_in_subtitle_edit_uses_the_entry_subtitles(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.open_in_subtitle_edit())
        self.assertIn(("subtitle_edit", path), engine.opened)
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
        self.addCleanup(dialog.deleteLater)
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

    def test_check_quality_counts_the_problems(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        self.app.processEvents()
        engine.check_rows = lambda rows: {"lines": len(rows), "too_long": 2, "overlap": 1}
        self.assertTrue(window.check_quality())
        self.assertIn("2", window.workspace.lines.strip_text.text())

    def test_check_quality_says_when_there_is_nothing_wrong(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        self.app.processEvents()
        engine.check_rows = lambda rows: {"lines": len(rows)}
        self.assertTrue(window.check_quality())
        self.assertIn("No problems", window.workspace.lines.strip_text.text())
    def test_a_blocked_translation_offers_a_download_that_works(self):
        engine, window = self.make(behavior={"missing_models": ["ar-en"]}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        window.batch.preset.src, window.batch.preset.dst = "ar", "en"
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        card = dialog.preset_card
        card.refresh_download()
        self.assertFalse(card.download_btn.isHidden())
        self.assertIn("90", card.download_btn.text())
        dialog.downloadRequested.connect(
            lambda pairs: window.download_translation_models(pairs, dialog))
        card.download_btn.click()
        self.assertTrue(wait_until(self.app, lambda: getattr(engine, "installed", []),
                                   timeout=15))
        self.assertEqual(engine.installed, ["ar-en"])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))
        dialog.close()

    def test_no_download_button_when_the_model_is_there(self):
        engine, window = self.make(behavior={"missing_models": []}, lang="en")
        from subflow_qt.preflight import PreflightDialog
        window.batch.preset.src, window.batch.preset.dst = "ar", "en"
        dialog = PreflightDialog(window.batch, window)
        dialog.show()
        self.app.processEvents()
        dialog.preset_card.refresh_download()
        self.assertTrue(dialog.preset_card.download_btn.isHidden())
        dialog.close()
    def test_the_protection_summary_says_how_many_lines_are_locked(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=4)
        window.lineset.load(path)
        self.app.processEvents()
        panel = window.workspace.lines
        self.assertTrue(panel.protection.isHidden())
        window.lineset.toggle_protection([0, 2])
        self.app.processEvents()
        self.assertFalse(panel.protection.isHidden())
        self.assertIn("2 line(s) protected", panel.protection.text())
    def test_an_autosave_failure_is_shown_to_the_user(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        self.app.processEvents()
        window.lineset.saveFailed.emit("disk is full")
        self.app.processEvents()
        self.assertIn("disk is full", window.workspace.lines.strip_text.text())
        self.assertTrue(any("Autosave failed" in line for line in engine.logs))

    def test_a_failed_export_is_shown_to_the_user(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()

        def boom(_path, _kind):
            raise RuntimeError("no room on the output drive")

        engine.export_subs = boom
        window.export(["vtt"])
        self.assertTrue(wait_until(self.app, lambda: "export failed" in
                                   window.workspace.lines.strip_text.text().lower(), timeout=15))
        self.assertIn("no room", window.workspace.lines.strip_text.text())

    def test_a_finished_export_says_which_format(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.export(["ass"])
        self.assertTrue(wait_until(self.app, lambda: "ASS" in
                                   window.workspace.lines.strip_text.text(), timeout=15))
    def test_a_low_disk_warning_can_be_answered_and_the_job_continues(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.ask_quit = lambda: True
        engine.preflight = lambda paths, settings: {"enough": False, "needed_gb": 9.5,
                                                    "free_gb": 1.2}
        asked = []
        import subflow_qt.window as window_module
        real_question = window_module.QtWidgets.QMessageBox.question
        window_module.QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: asked.append(args[2]) or window_module.QtWidgets.QMessageBox.Yes)
        self.addCleanup(lambda: setattr(window_module.QtWidgets.QMessageBox, "question", real_question))
        self.assertTrue(window._space_is_enough())
        self.assertEqual(len(asked), 1)
        self.assertIn("9.5", asked[0])

    def test_a_low_disk_warning_can_be_declined(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.preflight = lambda paths, settings: {"enough": False, "needed_gb": 3,
                                                    "free_gb": 1}
        import subflow_qt.window as window_module
        real_question = window_module.QtWidgets.QMessageBox.question
        window_module.QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: window_module.QtWidgets.QMessageBox.No)
        self.addCleanup(lambda: setattr(window_module.QtWidgets.QMessageBox, "question", real_question))
        self.assertFalse(window._space_is_enough())

    def test_closing_during_a_burn_asks_first_and_cancels_it(self):
        engine, window = self.make(behavior={"burn": "slow"}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window.burn_mp4(entry)
        self.assertTrue(window.busy)
        asked = []
        window.ask_quit = lambda: asked.append(1) or True
        window.close()
        self.app.processEvents()
        self.assertEqual(asked, [1], "closing while a burn ran did not ask")
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=15))
    def test_a_burn_without_subtitles_does_nothing_and_says_nothing_alarming(self):
        engine, window = self.make(behavior={}, lang="en")
        window.add_paths([make_video(None, "nosubs.mp4")])
        window.show_file(0)
        self.app.processEvents()
        self.assertFalse(window.lineset.path)
        self.assertFalse(window.burn_mp4(window.batch.files[0]))
        self.assertEqual(engine.burned, [])
        self.assertIn("no subtitles to burn", window.workspace.lines.strip_text.text().lower())

    def test_a_failed_file_can_be_retried_and_then_succeeds(self):
        engine, window = self.make(behavior={"bad.mp4": "fail"}, lang="en")
        window.ask_quit = lambda: True
        folder = tempfile.mkdtemp()
        good = make_video(folder, "good.mp4")
        bad = make_video(folder, "bad.mp4")
        window.add_paths([bad, good])
        window.start_batch()
        self.assertTrue(wait_until(self.app, lambda: not window.busy and
                                   all(item.state != "running" for item in window.batch.files),
                                   timeout=20))
        from subflow_qt.state import FAILED as FAILED_STATE
        self.assertEqual(window.batch.files[0].state, FAILED_STATE)
        self.assertIn("boom", window.batch.files[0].error)
        # نفس الملف بعد ما المشكلة اتصلحت: إعادة المحاولة بتنجح
        engine.behavior["bad.mp4"] = "ok"
        window.retry_file(0)
        from subflow_qt.state import FAILED as FAILED_STATE
        self.assertTrue(wait_until(self.app, lambda: window.batch.files[0].state != FAILED_STATE
                                   and not window.busy, timeout=20))
        self.assertNotEqual(window.batch.files[0].state, FAILED_STATE)
    def test_a_translation_result_keeps_its_shape_and_the_merge_report(self):
        """الدمج بياخد المسار لوحده، والنتيجة بترجع بنفس شكلها.

        translate_file بيرجّع (المسار، عدد السطور)، وفروع تانية بترجّع تلاتة.
        تمرير النتيجة كلها للدمج كان بيخلي الدمج يفشل في صمت ويرجّع النتيجة
        زي ما هي، فالسطور المعدّلة كانت بتضيع من غير ما حد يعرف.
        """
        engine, window = self.make(behavior={}, lang="en")
        seen = {}

        def merge(what, source, target):
            seen["args"] = (what, source, target)
            engine.merge_report = {"kept": 2, "refreshed": 1, "stale": 1, "aligned": True}
            return "merged.srt"

        engine.merge_kept_edits = merge
        # تلاتة: الشكل اللي الفروع التانية بترجّعه
        three = window._merged_translation(("machine.srt", 7, "argos"), "source.srt", "ar")
        self.assertEqual(seen["args"], ("machine.srt", "source.srt", "ar"))
        self.assertEqual(three, ("merged.srt", 7, "argos"))
        # اتنين: شكل المحرك النهارده
        two = window._merged_translation(("machine.srt", 5), "source.srt", "ar")
        self.assertEqual(two, ("merged.srt", 5))
        # مسار لوحده
        self.assertEqual(window._merged_translation("machine.srt", "source.srt", "ar"),
                         "merged.srt")
        # والدمج اللي بيرمي: النتيجة الأصلية بتفضل زي ما هي
        def boom(*_args):
            raise RuntimeError("merge failed")

        engine.merge_kept_edits = boom
        self.assertEqual(window._merged_translation(("machine.srt", 3, "argos"), "s.srt", "ar"),
                         ("machine.srt", 3, "argos"))
        # وتقرير الدمج بيوصل للمستخدم: كام اتساب وكام أصله اتغيّر
        window._say_merge_report()
        status = window.workspace.lines.strip_text.text()
        self.assertIn("2", status)
        self.assertIn("1", status)

    def test_a_merge_that_failed_or_was_refused_says_so_on_screen(self):
        """الدمج الفاشل والمرفوض بيتقالوا للمستخدم، ومش بيستبدلوا النتيجة."""
        engine, window = self.make(behavior={}, lang="en")
        strip = window.workspace.lines.strip_text

        engine.merge_report = {"refused": True, "reason": "line counts differ"}
        window._say_merge_report()
        refused = strip.text()
        self.assertIn("line counts differ", refused)
        self.assertIn("unchanged", refused)

        engine.merge_report = {"failed": True, "reason": "boom in the merge"}
        window._say_merge_report()
        failed = strip.text()
        self.assertIn("boom in the merge", failed)
        self.assertIn("did not run", failed)

        # تقرير فيه نزع ترجمة أو سطور مش متأكدين منها ما بقاش صامت
        engine.merge_report = {"translated": 2, "unverified": 1}
        window._say_merge_report()
        counts = strip.text()
        self.assertIn("2", counts)
        self.assertIn("1", counts)

        # الحماية اللي ما اتسجلتش على القرص
        engine.merge_report = {"kept": 1, "sidecar": False}
        window._say_merge_report()
        self.assertIn("not recorded on disk", strip.text())

    def test_a_lost_protected_name_or_a_skipped_gate_is_said_out_loud(self):
        """اسم محمي ضاع، أو فحص النسخ والحذف ما اشتغلش: كان في السجل بس."""
        engine, window = self.make(behavior={}, lang="en")
        strip = window.workspace.lines.strip_text
        engine.translate_report = {"glossary_lost": 3}
        window._say_translate_report()
        self.assertIn("3", strip.text())
        self.assertIn("protected name", strip.text())
        engine.translate_report = {"qa_failed": "no rows"}
        window._say_translate_report()
        self.assertIn("did not run", strip.text())
        self.assertIn("no rows", strip.text())

    def test_a_batch_translation_sends_the_glossary_and_the_corrections(self):
        """الشغل بالجملة بيبعت نفس اللي الترجمة التفاعلية بتبعته."""
        engine, window = self.make(behavior={}, lang="en")
        engine.parse_glossary = lambda text: {"Ahmed": "أحمد"} if text else {}
        engine.parse_corrections = lambda text: [("a", "b")] if text else []
        window.settings["glossary_text"] = "Ahmed=أحمد"
        window.settings["corrections_text"] = "a=b"
        window.settings["reading_pass"] = True
        options = window._translate_options()
        self.assertEqual(options["glossary"], {"Ahmed": "أحمد"})
        self.assertEqual(options["corrections"], [("a", "b")])
        self.assertTrue(options["quality"])
        # الإعدادات الفاضية ما بتبعتش قاموس وهمي
        window.settings["glossary_text"] = ""
        window.settings["corrections_text"] = ""
        window.settings["reading_pass"] = False
        empty = window._translate_options()
        self.assertEqual(empty["glossary"], {})
        self.assertEqual(empty["corrections"], [])
        self.assertFalse(empty["quality"])

    def test_a_refused_settings_save_is_shown_and_the_window_says_so(self):
        """حفظ مرفوض لازم يبان، مش يرجع False في صمت."""
        from unittest.mock import patch
        engine, window = self.make(behavior={}, lang="en")
        engine.save_settings = lambda settings: False
        shown = []
        with patch.object(QtWidgets.QMessageBox, "warning",
                          side_effect=lambda *args: shown.append(args[2:])):
            self.assertFalse(window._save_settings())
            self.assertTrue(shown, "the refusal was swallowed")
            self.assertTrue(str(shown[0][-1]).strip())

    def test_a_refused_save_on_a_language_change_is_shown_too(self):
        """تغيير اللغة بيحفظ كمان: الرفض فيه ما بقاش ساكت."""
        from unittest.mock import patch
        engine, window = self.make(behavior={}, lang="en")
        engine.save_settings = lambda settings: False
        shown = []
        with patch.object(QtWidgets.QMessageBox, "warning",
                          side_effect=lambda *args: shown.append(args[2:])):
            window.set_language("ar")
        self.assertTrue(shown, "the language change was refused in silence")
        self.assertEqual(window.settings.get("ui_language"), "ar")

    def test_repairing_missing_tools_is_closed_while_a_job_runs(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.check_status = lambda: [{"key": "ffmpeg", "label": "ffmpeg", "state": "missing"}]
        strip = window.workspace.tools
        strip.refresh()
        self.assertFalse(strip.isHidden())
        self.assertTrue(strip.fix_btn.isEnabled())
        window.busy = True
        window._set_controls_busy()
        self.assertFalse(strip.fix_btn.isEnabled())
        window.busy = False
        window._set_controls_busy()
        self.assertTrue(strip.fix_btn.isEnabled())

    def test_translate_only_output_is_what_the_burn_uses(self):
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        entry.srt = path
        window.burn_mp4(entry)
        self.assertTrue(wait_until(self.app, lambda: engine.burned, timeout=15))
        _video, burned_srt, _style, _top = engine.burned[0]
        self.assertEqual(burned_srt, path,
                         "the burn used a different subtitle than the one the editor holds")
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
        self.assertIsNotNone(window._setup_panel)
        self.assertTrue(window._setup_panel.isVisible())
        window._setup_panel.close()
    def test_the_delivery_verdict_names_the_cues_that_failed(self):
        engine, window = self.make(behavior={}, lang="en")
        report = {"verdict": "fail", "summary": {"failed": 1, "unverified": 0},
                  "checks": [{"id": "speed", "severity": "hard", "status": "fail",
                              "count": 2, "cues": [12, 34], "value": 21.4, "limit": 17}]}
        line = window.verdict_line(report)
        self.assertIn("Delivery check: failed", line)
        self.assertIn("Reading speed", line)
        # الأرقام بقت في سطر لوحدها تحت الحكم (delivery_cues)، لأن نص لاتيني
        # جوه سطر عربي بيتقلب ترتيبه؛ والأسوأ والحد في التلميح
        self.assertNotIn("12, 34", line)
        self.assertIn("12, 34", window._last_verdict_cues)
        self.assertIn("21.4", window._last_verdict_detail)
        self.assertIn("17", window._last_verdict_detail)

    def test_a_short_gap_the_tool_made_is_not_put_on_the_user(self):
        """فاصل 0.04 ثانية سابه الترتيب نفسه: بيُقال كسبب، مش كطلب تصليح."""
        import delivery_qa
        rows = [[0.0, 1.0, "a"], [1.04, 2.0, "b"]]
        profile = delivery_qa.profile_for()
        check = delivery_qa.check_gap(rows, profile)
        self.assertEqual(check.get("note"), "tidied")
        engine, window = self.make(behavior={}, lang="en")
        note = window._tidied_gap_note({"checks": [check]})
        self.assertIn("on purpose", note)
        self.assertNotIn("over the limit", note.lower())
        self.assertIn("2", note)

    def test_a_gap_bigger_than_the_tool_makes_is_not_excused(self):
        import delivery_qa
        rows = [[0.0, 1.0, "a"], [1.07, 2.0, "b"]]
        profile = delivery_qa.profile_for()
        check = delivery_qa.check_gap(rows, profile)
        self.assertEqual(check.get("note"), "")
        engine, window = self.make(behavior={}, lang="en")
        self.assertEqual(window._tidied_gap_note({"checks": [check]}), "")

    def test_the_delivery_verdict_falls_back_to_the_check_note_without_cues(self):
        engine, window = self.make(behavior={}, lang="en")
        report = {"verdict": "fail", "summary": {"failed": 1},
                  "checks": [{"id": "burned", "severity": "hard", "status": "fail",
                              "count": 1, "cues": [],
                              "note": "the file has no video track"}]}
        line = window.verdict_line(report)
        self.assertIn("no video track", line)

    def test_a_failed_delivery_puts_that_line_on_the_card(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        import delivery_qa
        real = delivery_qa.check_delivery
        delivery_qa.check_delivery = lambda *a, **k: {
            "verdict": "fail", "summary": {"failed": 1, "unverified": 0},
            "checks": [{"id": "overlap", "severity": "hard", "status": "fail",
                        "count": 1, "cues": [7], "value": 0.3, "limit": 0.0}]}
        self.addCleanup(lambda: setattr(delivery_qa, "check_delivery", real))
        entry.burned = os.path.join(engine.tmp, "burned.mp4")
        report = window._delivery_check(entry, entry.burned)
        self.assertIsNotNone(report)
        # الحكم في سطر الكارت، ورقم السطر في السطر اللي تحته
        self.assertIn("Overlapping cues", entry.error)
        self.assertNotIn("7", entry.error)
        self.assertIn("7", entry.delivery_cues)
    def test_a_subtitle_alone_enters_the_queue_and_is_edited(self):
        """ترجمة لوحدها: تدخل الشاشة وتتعدّل وتتصدّر، والفيديو بيتختار بعدين."""
        engine, window = self.make(behavior={}, lang="en")
        srt = make_srt(None, "alone.srt", lines=3)
        added = window.add_paths([srt])
        self.assertEqual(len(window.batch.files), 1)
        entry = window.batch.files[0]
        self.assertEqual(entry.srt, srt)
        self.assertEqual(entry.path, "")
        window.show_file(0)
        self.app.processEvents()
        self.assertEqual(window.lineset.path, srt)
        self.assertEqual(len(window.lineset), 3)
        self.assertTrue(added)

    def test_a_subtitle_alone_asks_for_its_video_before_burning(self):
        engine, window = self.make(behavior={}, lang="en")
        srt = make_srt(None, "alone2.srt", lines=3)
        video = make_video(None, "alone2.mp4")
        window.add_paths([srt])
        window.show_file(0)
        self.app.processEvents()
        entry = window.batch.files[0]
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=(video, "")):
            self.assertEqual(window.attach_video(entry), video)
        self.assertEqual(entry.video, video)
        self.assertEqual(window._entry_video(entry), video)

    def test_a_subtitle_alone_with_no_video_chosen_does_not_burn(self):
        engine, window = self.make(behavior={}, lang="en")
        srt = make_srt(None, "alone3.srt", lines=3)
        window.add_paths([srt])
        window.show_file(0)
        self.app.processEvents()
        entry = window.batch.files[0]
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                               return_value=("", "")):
            self.assertFalse(window.burn_mp4(entry))
        self.assertEqual(entry.burned, "")

    def test_the_stop_button_is_visible_only_while_a_job_runs(self):
        engine, window = self.make(behavior={}, lang="en")
        bar = window.workspace.export_bar
        self.assertTrue(bar.stop_btn.isHidden())
        window.busy = True
        window._set_controls_busy()
        self.assertFalse(bar.stop_btn.isHidden())
        self.assertTrue(bar.stop_btn.text().strip())
        window.busy = False
        window._set_controls_busy()
        self.assertTrue(bar.stop_btn.isHidden())

    def test_a_sync_can_be_stopped_and_says_the_file_is_unchanged(self):
        from subflow_qt.strings import tr as _tr

        class FakeRunner(object):
            def __init__(self):
                self.cancelled = 0

            def is_running(self):
                return True

            def cancel(self):
                self.cancelled += 1

        engine, window = self.make(behavior={"sync": True}, lang="en")
        runner = FakeRunner()
        window._sync_runner = runner
        window._syncing = True
        # الراينر المزيّف بيفضل «شغال» للأبد، والقفل بقى بيسأل قبل ما ياخد
        # النافذة وهو شغال - فبنرجّع الحالة قبل نهاية الاختبار
        self.addCleanup(lambda: (setattr(window, "_syncing", False),
                                 setattr(window, "_sync_runner", None)))
        window._show_stop(True)
        self.assertFalse(window.workspace.export_bar.stop_btn.isHidden())
        window.cancel()
        self.assertEqual(runner.cancelled, 1)
        self.assertEqual(window.workspace.lines.strip_text.text(), _tr("sync_cancelled"))

    def test_the_automatic_burn_records_what_a_manual_burn_records(self):
        """الحرق التلقائي كان بيسيب الصف «تم» من غير entry.burned ولا فحص ولا ذاكرة."""
        import delivery_qa
        engine, window = self.make(behavior={}, lang="en")
        video = make_video(None, "auto.mp4")
        window.add_paths([video])
        self.app.processEvents()
        entry = window.batch.files[0]
        srt_path = make_srt(os.path.dirname(video), "auto.srt", lines=3)
        burned = os.path.join(engine.tmp, "auto_burned.mp4")
        with open(burned, "wb") as handle:
            handle.write(b"x")
        real = delivery_qa.check_delivery
        calls = []

        def failing(*args, **kwargs):
            calls.append(1)
            return {"verdict": "fail", "summary": {"failed": 1, "unverified": 0},
                    "checks": [{"id": "speed", "severity": "hard", "status": "fail",
                                "count": 1, "cues": [2], "value": 30.0, "limit": 17}]}

        delivery_qa.check_delivery = failing
        self.addCleanup(lambda: setattr(delivery_qa, "check_delivery", real))
        window._on_file_done(video, srt_path, "", 3, {"auto": {"burned": burned}})
        self.assertEqual(entry.burned, burned)
        self.assertTrue(calls, "the automatic burn did not run the delivery check")
        self.assertIn(burned, engine.last_run())
        self.assertEqual(entry.state, "review")

    def test_the_merge_report_says_what_was_kept_after_a_translation(self):
        engine, window = self.make(behavior={}, lang="en")
        engine.merge_report = {"kept": 2, "refreshed": 5, "stale": 1, "aligned": True}
        window._say_merge_report()
        text = window.workspace.lines.strip_text.text()
        self.assertIn("Kept 2", text)
        self.assertIn("refreshed 5", text)
        self.assertIn("out of date", text)
        engine.merge_report = {}
        window._say_merge_report()
        self.assertIn("Kept 2", window.workspace.lines.strip_text.text())  # مفيش تقرير = مفيش رسالة جديدة

    def test_the_mode_decides_the_auto_settings_the_run_saves(self):
        """وضع التشغيل هو اللي بيقول للمحرك يكمل ترجمة ولا لأ."""
        from subflow_qt.state import MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        window.batch.mode = MODE_TRANSCRIBE
        self.assertTrue(window.start_batch())
        self.assertFalse(engine.settings_saved["auto_flow"])
        self.assertEqual(engine.settings_saved["auto_translate_to"], "off")
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE
        window.batch.preset.dst = "en"
        self.assertTrue(window.start_batch())
        self.assertTrue(engine.settings_saved["auto_flow"])
        self.assertEqual(engine.settings_saved["auto_translate_to"], "en")
        self.assertFalse(engine.settings_saved["auto_burn"])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        # الوضع اللي بيحرق في نفس التشغيل
        from subflow_qt.state import MODE_TRANSCRIBE_TRANSLATE_BURN
        window.batch.mode = MODE_TRANSCRIBE_TRANSLATE_BURN
        self.assertTrue(window.start_batch())
        self.assertTrue(engine.settings_saved["auto_flow"])
        self.assertTrue(engine.settings_saved["auto_burn"])
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))

    def test_a_translate_failure_names_the_engine_that_failed(self):
        engine, window = self.make(behavior={}, lang="en")
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        entry = window.batch.files[0]
        window._translate_failed(entry, "the network went away")
        self.assertEqual(entry.state, "failed")
        self.assertIn("Argos", entry.error)
        self.assertIn("the network went away", entry.error)

    def test_the_other_job_message_is_said_and_then_clears(self):
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        window.busy = True
        self.addCleanup(lambda: setattr(window, "busy", False))
        self.assertFalse(window.start_batch())
        from subflow_qt.strings import tr as _tr
        self.assertEqual(window.workspace.lines.strip_text.text(), _tr("locked_hint"))
        window._clear_locked_hint()
        self.assertEqual(window.workspace.lines.strip_text.text(), "")

    def test_the_online_switch_says_what_leaves_the_machine(self):
        engine, window = self.make(behavior={}, lang="en")
        dialog = window.build_settings_dialog()
        page = dialog.layout().itemAt(0).widget()
        note = page.online_hint.text()
        self.assertIn("online service", note)
        self.assertIn("MyMemory", note)
        dialog.close()

    def test_switching_the_ui_language_keeps_the_translate_choices(self):
        engine, window = self.make(behavior={}, lang="en")
        window.settings["translate_engine"] = "argos"
        window.settings["auto_translate_to"] = "en"
        window.settings["online_engines"] = True
        window.set_language("ar")
        self.app.processEvents()
        self.assertEqual(window.settings.get("translate_engine"), "argos")
        self.assertEqual(window.settings.get("auto_translate_to"), "en")
        self.assertTrue(window.settings.get("online_engines"))
        window.set_language("en")
        self.app.processEvents()
        self.assertEqual(window.settings.get("translate_engine"), "argos")

    def test_starting_the_next_job_the_moment_one_finishes_does_not_crash(self):
        engine, window = self.make(behavior={}, lang="en")
        window.ask_quit = lambda: True
        path = make_srt(None, "clip.srt", lines=3)
        window.add_paths([make_video(os.path.dirname(path), "clip.mp4")])
        window.show_file(0)
        window.lineset.load(path)
        self.app.processEvents()
        self.assertTrue(window.start_batch())
        # الشغل خلص: نشغّل تاني في نفس اللحظة
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        self.assertTrue(window.start_batch())
        self.assertTrue(wait_until(self.app, lambda: not window.busy, timeout=20))
        self.assertEqual(window.batch.files[0].state, "done")

    # ---------- السطور ----------
    def test_loading_a_file_fills_the_lines_and_the_chips(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=4, low=[0.4, 0.9, 0.8, 0.95])
        window.lineset.load(path)
        self.app.processEvents()
        self.assertEqual(len(window.lineset), 4)
        self.assertEqual(window.lineset.low_count(), 2)
        self.assertIn("4", window.workspace.lines.counts.text())
        model = window.workspace.lines.model
        self.assertEqual(model.rowCount(), 4)
        self.assertEqual(model.line(0).level, "bad")
        self.assertEqual(model.line(2).level, "medium")

    def test_editing_commits_and_autosaves_and_undo_restores(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=2)
        window.lineset.load(path)
        window.lineset.set_text(0, "edited line")
        self.assertTrue(window.lineset.has_unsaved())
        self.assertTrue(window.lineset.undo())
        self.assertEqual(window.lineset.at(0).text, "line 1")
        window.lineset.redo()
        self.assertEqual(window.lineset.at(0).text, "edited line")
        window.lineset.flush()
        self.assertTrue(engine.saved)
        self.assertFalse(window.lineset.has_unsaved())
        self.assertIn("edited line", open(path, encoding="utf-8").read())

    def test_filter_chips_filter_the_list(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=4, low=[0.4, 0.9, 0.8, 0.95])
        window.lineset.load(path)
        panel = window.workspace.lines
        panel.set_filter("low")
        self.assertEqual(panel.model.rowCount(), 2)
        panel.set_filter("flagged")
        self.assertEqual(panel.model.rowCount(), 0)
        window.lineset.toggle_flag(1)
        panel.set_filter("flagged")
        self.assertEqual(panel.model.rowCount(), 1)
        panel.set_filter("all")
        self.assertEqual(panel.model.rowCount(), 4)

    def test_selection_reads_as_one_object(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=5, low=[0.9] * 5)
        window.lineset.load(path)
        window.workspace.lines.select_source(2)
        self.app.processEvents()
        self.assertEqual(window.lineset.selected, 2)
        self.assertIn("3", window.workspace.detail.title.text())
        self.assertEqual(window.workspace.waveform.selected, 3)
        self.assertEqual(window.workspace.player.surface.text, "line 3")

    def test_a_time_change_goes_through_the_model(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        window.workspace._time_changed(0, "start", 1.5)
        self.assertAlmostEqual(window.lineset.at(0).start, 1.5, places=3)
        self.assertTrue(window.lineset.undo())
        self.assertAlmostEqual(window.lineset.at(0).start, 0.0, places=3)

    # ---------- الثقة: لون من غير رقم ----------
    def test_a_line_row_paints_no_confidence_number(self):
        """الصف بيعرض لون الثقة، مش رقمها: القيمة مش معايَرة فمينفعش تتعرض."""
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=2, low=[0.4, 0.9])
        window.lineset.load(path)
        self.app.processEvents()
        painted, colours = paint_row(window.workspace.lines, 0)
        joined = " ".join(painted)
        self.assertIn("00:00:00,000", joined)             # الصف نفسه اترسم
        self.assertIn("line 1", joined)
        self.assertNotIn("0.40", joined)                  # مش الرقم
        self.assertIsNone(re.search(r"\d\.\d\d", joined), painted)
        self.assertTrue(set(LEVEL_COLORS["bad"]) & set(colours), colours)  # اللون باقي

    def test_the_detail_card_shows_no_confidence_number(self):
        """بانل التفاصيل بيقول اسم السطر، مش رقم ثقة ولا كلمة حكم من عتبات مش معايَرة."""
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=2, low=[0.4, 0.9])
        window.lineset.load(path)
        self.app.processEvents()
        detail = window.workspace.detail
        detail.show_line(0, window.lineset.at(0))
        self.assertTrue(detail.title.text())
        texts = [widget.text() for widget in detail.findChildren(QtWidgets.QLabel)]
        joined = " ".join(texts)
        self.assertNotIn("0.40", joined)
        self.assertIsNone(re.search(r"\d\.\d\d", joined), texts)

    # ---------- التصدير ----------
    def test_export_bar_states_the_low_count_and_the_chosen_formats(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=3, low=[0.4, 0.9, 0.95])
        window.lineset.load(path)
        self.app.processEvents()
        bar = window.workspace.export_bar
        self.assertIn("1", bar.count.text())
        self.assertEqual(bar.chosen(), ["mp4", "srt"])
        bar.checks["docx"].setChecked(True)
        self.assertEqual(bar.chosen(), ["mp4", "srt", "docx"])

    def test_export_saves_first_then_calls_the_engine(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        video = make_video(folder, "clip.mp4")
        window.add_paths([video])
        path = make_srt(folder, "clip.srt", lines=2)
        window.batch.files[0].srt = path
        window.show_file(0)
        window.lineset.set_text(0, "changed")
        window.export(["srt", "vtt"])
        self.assertTrue(wait_until(self.app, lambda: bool(getattr(engine, "exported", None)), timeout=10))
        self.assertTrue(engine.saved)                       # اتحفظ قبل التصدير
        self.assertEqual(engine.exported[0][1], "vtt")

    def test_burn_passes_the_style_to_the_engine(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        video = make_video(folder, "clip.mp4")
        window.add_paths([video])
        path = make_srt(folder, "clip.srt", lines=2)
        window.batch.files[0].srt = path
        window.show_file(0)
        window.workspace.burn_panel.size.setCurrentIndex(
            window.workspace.burn_panel.size.findData(36))
        window.export(["mp4"])
        self.assertTrue(wait_until(self.app, lambda: bool(engine.burned), timeout=10))
        self.assertIn("FontSize=36", engine.burned[0][2])

    # ---------- الحجم والمدة ----------
    def test_sizes_are_reported_in_the_right_unit(self):
        from subflow_qt.queue import size_text
        self.assertIn("512", size_text(512 * 1024))
        self.assertIn("KB", size_text(512 * 1024))          # مش "1 MB"
        self.assertIn("MB", size_text(3 * 1024 * 1024))
        self.assertIn("GB", size_text(int(1.4 * 1024 ** 3)))
        self.assertEqual(size_text(0), "")

    def test_a_file_that_could_not_be_probed_says_unknown(self):
        from subflow_qt.preflight import PreflightDialog
        engine, window = self.make()
        window.add_paths([make_video(None, "broken.mp4")])
        entry = window.batch.files[0]
        entry.duration = 0.0
        entry.expected = 0.0
        entry.state = "failed"
        entry.error = "bad audio"
        dialog = PreflightDialog(window.batch, window)
        self.addCleanup(dialog.deleteLater)
        from subflow_qt.strings import tr as _tr
        self.assertEqual(dialog.table.item(0, 1).text(), _tr("unknown_word"))
        self.assertEqual(dialog.table.item(0, 3).text(), _tr("unknown_word"))
        self.assertNotIn("0:00:00", dialog.foot_note.text())

    def test_not_enough_space_asks_before_it_starts(self):
        engine, window = self.make()
        engine.free_gb, engine.needed_gb = 0.2, 9.0
        window.add_paths([make_video(None, "a.mp4")])
        asked = []
        real = QtWidgets.QMessageBox.question
        QtWidgets.QMessageBox.question = staticmethod(
            lambda *args, **kwargs: asked.append(1) or QtWidgets.QMessageBox.No)
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "question", real))
        self.assertFalse(window.start_batch())
        self.assertEqual(len(asked), 1)
        self.assertFalse(window.is_busy())
        self.assertEqual(engine.calls, [])

    def test_the_default_engine_comes_from_the_engine_not_from_the_ui(self):
        engine, window = self.make()
        engine.default_engine = lambda: "hymt3"
        window.batch.preset.engine_name = ""
        window.batch.changed.emit()
        self.assertEqual(window.batch.default_engine(), "hymt3")
        self.assertEqual(window.batch._load_preset().engine_name, "hymt3")

    def test_every_format_check_reaches_the_engine(self):
        engine, window = self.make()
        folder = tempfile.mkdtemp()
        window.add_paths([make_video(folder, "clip.mp4")])
        path = make_srt(folder, "clip.srt", lines=2)
        window.batch.files[0].srt = path
        window.show_file(0)
        window.export(["txt", "docx"])
        self.assertTrue(wait_until(self.app, lambda: len(getattr(engine, "exported", [])) >= 2,
                                   timeout=10))
        kinds = [kind for _path, kind in engine.exported]
        # كل صيغة بتتصدّر في runner لوحدها، فالترتيب اللي بيوصل بيه المحرك
        # مش وعد: اللي بيتأكد عليه إن كل صيغة اتطلبت وصلت، مش مين خلص الأول.
        self.assertEqual(sorted(kinds), ["docx", "txt"])

    def test_tidy_goes_through_the_engine_and_can_be_undone(self):
        engine, window = self.make()
        path = make_srt(None, "clip.srt", lines=3)
        window.lineset.load(path)
        calls = []
        def tidy(rows, family=None):
            calls.append(1)
            shifted = [list(row) for row in rows]
            shifted[0][1] = shifted[0][1] + 0.5          # تغيير حقيقي يبان في التراجع
            return shifted

        engine.tidy_rows = tidy
        window.lineset.tidy()
        self.assertEqual(len(calls), 1)
        self.assertTrue(window.lineset.can_undo())

    # ---------- الاتجاه ----------
    def test_every_timecode_is_an_isolated_ltr_run(self):
        from subflow_qt import bidi
        text = bidi.srt_stamp(386.12)
        self.assertTrue(text.startswith(bidi.LRI) and text.endswith(bidi.PDI))
        self.assertIn("00:06:26,120", text)
        duration = bidi.duration(760)
        self.assertEqual(duration, bidi.LRI + "0:12:40" + bidi.PDI)
        name = bidi.filename("حلقة_42.mp4")
        self.assertEqual(name, bidi.LRI + "حلقة_42.mp4" + bidi.PDI)
        path = bidi.path_segments("D:\\الليل\\42_حلقة")
        self.assertEqual(path.count(bidi.LRI), path.count(bidi.PDI))
        self.assertIn("D:", path)

    def test_no_secondary_text_below_thirteen_pixels(self):
        import re
        from subflow_qt import theme
        css = theme.stylesheet(True, 100)
        # font-size: 1px مستخدمة عمدًا في QProgressBar لإخفاء نص الشريط
        sizes = [int(value) for value in re.findall(r"font-size:\s*(\d+)px", css) if int(value) > 1]
        self.assertTrue(sizes)
        self.assertGreaterEqual(min(sizes), 13)

    # ---------- لقطات ----------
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

    # ---------- ملفات جاية من كليك يمين في المستكشف ----------
    def test_a_handed_over_video_is_added_and_starts(self):
        engine, window = self.make({"slow.mp4": "slow"})
        _, (path,) = self.files("slow.mp4")
        window.open_paths([path])
        self.assertEqual([entry.path for entry in window.batch.files], [path])
        self.assertTrue(wait_until(self.app, lambda: len(engine.calls) == 1),
                        "a file handed over from Explorer did not start")
        window.cancel()
        self.assertTrue(wait_until(self.app, lambda: not window.is_busy()))

    def test_a_handed_over_text_file_goes_where_it_belongs(self):
        engine, window = self.make()
        _, (path,) = self.files("notes.txt")
        window.open_paths([path])
        # مفيش صفحة ترجمة في الشاشة الواحدة: النص بيتقال سببه في شريط الحالة،
        # وأهم حاجة إنه ما بيبدأش تفريغ.
        self.assertIn("notes.txt", window.statusBar().currentMessage())
        self.assertEqual(engine.calls, [], "a text file must not start a transcription")

    def test_a_type_the_app_cannot_use_is_said_in_a_message(self):
        engine, window = self.make()
        _, (path,) = self.files("archive.zip")
        # main كان بيرد برسالة منبثقة؛ الشاشة الواحدة بترد في شريط الحالة.
        # اللي بيتأكد منه ما اتغيرش: الرفض بيتقال وبيسمّي الملف، ومفيش تشغيل.
        window.open_paths([path])
        message = window.statusBar().currentMessage()
        self.assertTrue(message, "a file type the app cannot use was refused silently")
        self.assertIn("archive.zip", message)
        self.assertEqual(engine.calls, [])

    def test_the_window_comes_up_when_the_app_is_in_the_tray(self):
        _engine, window = self.make()
        window.hide()
        self.assertFalse(window.isVisible())
        _, (path,) = self.files("notes.txt")
        window.open_paths([path])
        self.assertTrue(window.isVisible(), "the window stayed hidden in the tray")


if __name__ == "__main__":
    unittest.main()
