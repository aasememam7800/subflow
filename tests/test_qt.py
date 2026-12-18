# -*- coding: utf-8 -*-
"""اختبارات الواجهة الجديدة (PySide6) من غير شاشة: QT_QPA_PLATFORM=offscreen + محرك مزيّف."""
import os
import sys
import tempfile
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from PySide6 import QtCore, QtTest, QtWidgets
    HAVE_QT = True
except Exception:  # pragma: no cover
    HAVE_QT = False


def _seconds(text):
    text = str(text).strip().replace(".", ",")
    hours, minutes, rest = text.split(":")
    seconds, millis = rest.split(",") if "," in rest else (rest, "0")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int((millis + "000")[:3]) / 1000.0


def read_simple_srt(path):
    """قارئ srt صغير للاختبارات بس (المحرك الحقيقي ليه قارئه)."""
    rows = []
    with open(path, encoding="utf-8-sig") as handle:
        text = handle.read()
    for block in text.split("\n\n"):
        lines = [line for line in block.strip().splitlines() if line.strip()]
        if len(lines) >= 2 and "-->" in lines[1]:
            left, right = lines[1].split("-->")
            rows.append([_seconds(left), _seconds(right), " ".join(lines[2:])])
    return rows


class FakeEngine:
    """نفس شكل engine.py بس من غير ffmpeg ولا whisper."""
    APP_VERSION = "9.9.9"
    INPUT_EXTS = (".mp4", ".mp3", ".wav")
    QUALITIES = [("Fast (small model)", "small"), ("More accurate, slower (medium model)", "medium")]
    DEVICES = [("CPU only", "cpu"), ("GPU (CUDA)", "cuda")]
    LANGUAGES = [("Automatic", "auto"), ("Arabic", "ar"), ("English", "en")]

    class Cancelled(Exception):
        pass

    def __init__(self, behavior=None):
        self.behavior = behavior or {}
        self.session_is_lost = False
        self.saved = []
        self.logs = []
        self.opened = []
        self.calls = []
        self.tmp = tempfile.mkdtemp()
        self.log_file = os.path.join(self.tmp, "run.txt")
        with open(self.log_file, "w", encoding="utf-8") as handle:
            handle.write("App started\nمرحبا\n")

    def new_job(self):
        return {"cancel": threading.Event(), "proc": None}

    def process_one(self, video, settings, job, on_status, on_progress):
        self.calls.append((video, dict(settings)))
        mode = self.behavior.get(os.path.basename(video), "ok")
        on_status("Working on " + os.path.basename(video))
        if mode == "fail":
            raise RuntimeError("boom")
        if mode == "fail_after_srt":
            # زي تفريغ مبتور: الترجمة الجزئية بتتحفظ وبعدها استثناء
            partial = os.path.join(self.tmp, "partial.srt")
            with open(partial, "w", encoding="utf-8") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
            raise RuntimeError("truncated")
        if mode == "slow":
            for step in range(400):
                if job["cancel"].is_set():
                    raise self.Cancelled()
                on_progress(step % 90, "0:10", "step", False)
                time.sleep(0.01)
        on_progress(50, "0:01", "half", False)
        on_progress(0, None, "busy", True)
        on_progress(100, None, "", False)
        srt, txt = os.path.join(self.tmp, "a.srt"), os.path.join(self.tmp, "a.txt")
        for path in (srt, txt):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
        return (srt, txt, {}, 7)


    # ---- مرحلة 2: ترجمة وحرق ----
    def translate_languages(self):
        return [("Arabic", "ar"), ("English", "en"), ("Korean", "ko")]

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

    def default_engine(self):
        return "argos"

    def configure_keys(self, settings):
        self.keys = (settings.get("deepl_key"), settings.get("google_cloud_key"))

    def translate_missing(self, src, dst):
        return list(self.missing_models) if (src, dst) == ("en", "ar") else []

    missing_models = []

    def translate_model_mb(self, pairs):
        return 120

    def install_model(self, pair, progress, cancel):
        for step in range(5):
            if cancel.is_set():
                raise self.Cancelled()
            progress(step * 20, 100)
        self.missing_models = [p for p in self.missing_models if p != pair]

    def save_key(self, field, value):
        """زي المحرك الحقيقي: بيرجّع False لو مفيش keyring، فالقيمة تتحفظ في الإعدادات."""
        self.key_saves = getattr(self, "key_saves", []) + [(field, value)]
        return False

    def memory_path(self):
        return os.path.join(self.tmp, "tm.db")

    def tm_stats(self):
        return {"entries": 0, "engines": 0}

    def parse_glossary(self, text):
        pairs = []
        for line in str(text or "").replace("\r", "\n").split("\n"):
            if "=" in line:
                source, target = line.split("=", 1)
                if source.strip() and target.strip():
                    pairs.append((source.strip(), target.strip()))
        return pairs

    def parse_corrections(self, text):
        return self.parse_glossary(text)

    def quality_pass(self, rows, family, settings=None, target=""):
        """تمريرة الجودة في المحرك الحقيقي؛ الاختبارات مش عايزة تشغّلها."""
        return rows, ""

    def translate_file(self, path, src, dst, engine, progress, cancel, **kwargs):
        # المحرك الحقيقي بياخد glossary/corrections/quality؛ الاختبار بيتجاهلها
        # بس لازم يقبلها، وإلا أي نداء من الواجهة كان بيرمي TypeError
        self.translate_calls = getattr(self, "translate_calls", []) + [(path, src, dst, engine)]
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

    def friendly_engine_error(self, engine, error):
        return "[%s] %s" % (engine, error)

    def download_reason(self, error):
        return "net: %s" % error

    def burn_colors(self):
        return [("White", "#FFFFFF"), ("Yellow", "#FFE066")]

    def burn_positions(self):
        return [("Bottom", "Bottom"), ("Top", "Top")]

    def burn_fonts(self):
        return ["Arial", "Tahoma"]

    def burn_style(self, size, color, position, outline, font=""):
        return "FontSize=%d,%s,%s,%d,%s" % (size, color, position, outline, font)

    # ---- آخر تشغيل ----
    def last_run(self):
        return list(getattr(self, "last_run_files", []))

    def save_last_run(self, paths):
        self.last_run_files = list(paths or [])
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

    def preflight(self, videos, settings):
        quality = (settings or {}).get("quality", "small")
        cached = self.model_cached(quality)
        free = self.free_space_gb()
        hours = self.video_hours(videos[0]) if videos else 0.0
        needed = 1.0 + (0.0 if cached else self.model_sizes_map.get(quality, 464) / 1024.0) + hours * 1.2
        return {"free_gb": round(free, 1), "needed_gb": round(needed, 1),
                "model_mb": 0 if cached else self.model_sizes_map.get(quality, 464),
                "model_cached": cached, "hours": round(hours, 2), "enough": free >= needed}

    # ---- الخطوات التلقائية بعد التفريغ ----
    def auto_after(self, video, srt, settings, on_status, job=None, progress=None):
        self.auto_calls = getattr(self, "auto_calls", []) + [(video, srt, dict(settings))]
        on_status("auto next steps")
        notes = list(self.behavior.get("auto_notes") or [])
        errors = [{"step": note, "message": self.behavior.get("auto_error", "engine down")}
                  for note in notes if note in ("translate", "burn")]
        import filestate
        return {"srt": srt, "lines": 4,
                "translated": "" if "translate" in notes else srt,
                "burned": "" if "burn" in notes else os.path.join(self.tmp, "video_subtitled.mp4"),
                "notes": notes, "errors": errors,
                "state": filestate.state_for(notes)}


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
        self.burn_calls = getattr(self, "burn_calls", []) + [(video, srt, style, bool(top))]
        mode = self.behavior.get(os.path.basename(video), "ok")
        on_status("burning")
        for _ in range(60 if mode == "slow" else 2):
            if job["cancel"].is_set():
                raise self.Cancelled()
            time.sleep(0.01)
        if mode == "fail":
            raise RuntimeError("ffmpeg exploded")
        return os.path.join(self.tmp, "video_subtitled.mp4")

    # ---- الفحص ----
    def check_status(self):
        rows = getattr(self, "status_rows", None)
        if rows is None:
            rows = [{"key": "python", "label": "Python 3.11", "value": "3.11.9", "state": "ok"},
                    {"key": "ffmpeg", "label": "ffmpeg", "value": "/usr/bin/ffmpeg", "state": "ok"},
                    {"key": "subs", "label": "pysubs2", "value": "not installed", "state": "missing"}]
        return [dict(row) for row in rows]

    def missing_packages(self):
        return [row["label"] for row in self.check_status() if row["state"] == "missing"]

    def fix_missing(self, progress=None, cancel=None):
        self.fix_calls = getattr(self, "fix_calls", 0) + 1
        if progress:
            progress("Collecting pip")
        if self.behavior.get("fix") == "fail":
            raise RuntimeError("pip is not here")
        if self.behavior.get("fix") == "slow":
            for _ in range(300):
                time.sleep(0.01)
        self.status_rows = [{"key": "subs", "label": "pysubs2", "value": "installed", "state": "ok"}]
        return "Successfully installed pysubs2"

    # ---- حزمة فصل الموسيقى ----
    def demucs_available(self):
        return bool(self.behavior.get("demucs", False))

    def musicpack_state(self):
        return self.behavior.get("pack_state", "missing")

    def musicpack_busy(self):
        return bool(self.behavior.get("pack_busy", False))

    def musicpack_elapsed(self):
        return 7

    def musicpack_phase(self):
        return ("running", "installing")

    def musicpack_start(self, model_only=False):
        self.pack_starts = getattr(self, "pack_starts", []) + [bool(model_only)]
        if self.behavior.get("pack_start", "ok") == "fail":
            return False
        self.behavior["pack_busy"] = True
        return True

    def musicpack_stop(self):
        self.pack_stops = getattr(self, "pack_stops", 0) + 1
        self.behavior["pack_busy"] = False

    def musicpack_text(self, detail, seconds):
        return "pack %s %ds" % (detail, seconds)

    def musicpack_failure(self, detail):
        return "failure %s" % detail

    def read_subs(self, path):
        self.read_calls = getattr(self, "read_calls", []) + [path]
        if self.behavior.get(os.path.basename(path)) == "bad":
            raise RuntimeError("broken file")
        rows = getattr(self, "rows_for", {}).get(path)
        if rows is not None:
            return [list(row) for row in rows]
        if os.path.isfile(path):
            return read_simple_srt(path)
        return [[0.0, 1.0, "first line"], [1.2, 2.0, "second line"]]

    def save_subs(self, path, rows):
        self.save_calls = getattr(self, "save_calls", []) + [path]
        self.saved_rows = [list(row) for row in rows]
        if self.behavior.get("save") == "fail":
            raise RuntimeError("no room on the disk")
        if not rows:
            raise RuntimeError("There are no lines in this file.")
        if os.path.splitext(str(path))[1].lower() not in (".srt", ".vtt"):
            return os.path.splitext(str(path))[0] + ".srt"
        return path

    def tidy_rows(self, rows, family=None):
        self.tidy_calls = getattr(self, "tidy_calls", 0) + 1
        return [[row[0], row[1], "tidy " + str(row[2])] for row in rows]

    def tidy_plan(self, rows, family=None):
        """زي المحرك الحقيقي: نتيجة + ملخص اللي هيتغيّر قبل التطبيق."""
        self.tidy_calls = getattr(self, "tidy_calls", 0) + 1
        self.tidy_plans = getattr(self, "tidy_plans", []) + [[list(row) for row in rows]]
        mode = self.behavior.get("tidy", "changed")
        result = [[row[0], row[1], "tidy " + str(row[2])] for row in rows]
        return {"rows": result, "before": len(rows), "after": len(rows),
                "merged": 0, "split": 0,
                "retimed": 1 if mode == "changed" else 0,
                "sorted": False, "changed": mode == "changed"}

    def online_engine(self, name):
        return str(name or "").lower() in ("mymemory", "google", "deepl", "google_cloud")

    def online_allowed(self):
        return bool(self.behavior.get("online", False))

    def check_rows(self, rows, family=None):
        return {"too_long": 1, "too_fast": 0, "lines": len(rows)}

    def family_for_text(self, text):
        return "arabic"

    def open_in_subtitle_edit(self, path):
        self.opened.append(("se", path))
        return ""

    def pdf_available(self):
        return bool(self.behavior.get("pdf", True))

    def export_subs(self, path, kind):
        self.export_calls = getattr(self, "export_calls", []) + [(path, kind)]
        mode = self.behavior.get(os.path.basename(path), "ok")
        if mode == "fail":
            raise RuntimeError("no room on the disk")
        if mode == "slow":
            for _ in range(300):
                time.sleep(0.01)
        return os.path.join(self.tmp, "out." + kind), 3

    def friendly_error(self, error):
        return "friendly: %s" % error

    def log(self, text):
        self.logs.append(text)

    def log_exception(self, note):
        self.logs.append(note)

    def session_lost(self):
        return bool(self.session_is_lost)

    def run_log_path(self):
        return self.log_file

    def logs_dir(self):
        return self.tmp

    def output_dir(self):
        return self.tmp

    def load_settings(self):
        return {"quality": "small", "device": "cpu", "language": "auto", "ui_language": "ar",
                "word_times": True, "timing": "fast", "dark": False}

    def save_settings(self, settings):
        self.saved.append(dict(settings))
        return True

    def open_folder(self, path):
        self.opened.append(path)

    def reveal(self, path):
        self.opened.append(path)


def wait_until(app, predicate, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return predicate()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class QtUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, behavior=None, lang="ar"):
        from subflow_qt.window import MainWindow
        self.i18n.set_language(lang)
        engine = FakeEngine(behavior)
        settings = engine.load_settings()
        settings["ui_language"] = lang
        self.theme.apply(self.app, False)
        window = MainWindow(engine, settings)
        window.apply_direction()
        window.show()
        self.app.processEvents()
        self.addCleanup(self._dispose, window)
        return window, engine

    def _dispose(self, window):
        window.close()
        window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.app.processEvents()

    def files(self, *names):
        folder = tempfile.mkdtemp()
        out = []
        for name in names:
            path = os.path.join(folder, name)
            with open(path, "wb") as handle:
                handle.write(b"x")
            out.append(path)
        return folder, out

    def test_builds_rtl_in_arabic_and_ltr_in_english(self):
        window, _ = self.make(lang="ar")
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.RightToLeft)
        # الـsidebar أول عنصر: لازم يبقى على اليمين في العربي
        self.assertGreater(window.centralWidget().layout().itemAt(0).widget().geometry().x(),
                           window.stack.geometry().x())
        window2, _ = self.make(lang="en")
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.LeftToRight)
        self.assertLess(window2.centralWidget().layout().itemAt(0).widget().geometry().x(),
                        window2.stack.geometry().x())
        self.make(lang="ar")  # يرجّع الاتجاه للعربي للاختبارات اللي بعده



    def test_the_motion_scale_lives_in_one_place(self):
        from subflow_qt import motion
        self.assertLess(motion.FAST, motion.BASE)
        self.assertLess(motion.BASE, motion.SLOW)
        self.assertEqual(motion.CURVE, QtCore.QEasingCurve.Type.OutCubic)
        # كل مساعدة بتاخد مدة من نفس المقياس، مفيش رقم مخترع في مكان تاني
        allowed = {motion.FAST, motion.BASE, motion.SLOW}
        for helper in (motion.fade_in, motion.settle, motion.progress):
            self.assertIn(helper.__defaults__[-1], allowed, helper.__name__)

    def test_reduced_motion_sets_the_final_state_at_once(self):
        from subflow_qt import motion
        old = os.environ.get("SUBFLOW_REDUCED_MOTION")
        os.environ["SUBFLOW_REDUCED_MOTION"] = "1"
        motion.forget()
        try:
            window, _ = self.make()
            page = window.transcribe
            self.assertIsNone(motion.fade_in(page.status))
            self.assertIsNone(motion.settle(page.queue_card))
            self.assertIsNone(motion.progress(page.bar, 42))
            self.assertEqual(page.bar.value(), 42)
            self.assertIsNone(page.status.graphicsEffect())
        finally:
            if old is None:
                os.environ.pop("SUBFLOW_REDUCED_MOTION", None)
            else:
                os.environ["SUBFLOW_REDUCED_MOTION"] = old
            motion.forget()

    def test_a_fade_runs_and_then_leaves_nothing_behind(self):
        from subflow_qt import motion
        old = os.environ.get("SUBFLOW_REDUCED_MOTION")
        os.environ["SUBFLOW_REDUCED_MOTION"] = "0"
        motion.forget()
        try:
            window, _ = self.make()
            label = window.transcribe.status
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

    def test_progress_moves_instead_of_jumping(self):
        from subflow_qt import motion
        old = os.environ.get("SUBFLOW_REDUCED_MOTION")
        os.environ["SUBFLOW_REDUCED_MOTION"] = "0"
        motion.forget()
        try:
            window, _ = self.make()
            page = window.transcribe
            page._on_progress(60, "", "", False)
            self.assertLess(page.bar.value(), 60)
            self.assertTrue(wait_until(self.app, lambda: page.bar.value() == 60, 8),
                            "the progress bar never reached 60 after its animation")
        finally:
            if old is None:
                os.environ.pop("SUBFLOW_REDUCED_MOTION", None)
            else:
                os.environ["SUBFLOW_REDUCED_MOTION"] = old
            motion.forget()

    def test_the_status_colour_follows_the_outcome(self):
        window, engine = self.make()
        page = window.transcribe
        folder, (a, b) = self.files("a.mp4", "b.mp4")
        page.add_paths([a, b])
        self.assertEqual(page.status.property("tone"), "ok")
        page._on_file_failed(a, "the audio stream is missing")
        self.assertEqual(page.status.property("tone"), "warn")
        self.assertIn("a.mp4", page.status.text())

    def test_the_status_line_names_the_first_failure_and_its_reason(self):
        # سطر الحالة كان بيقول «التفاصيل تحت» والتفاصيل في كارت فوق
        window, _ = self.make()
        page = window.transcribe
        folder, (a, b) = self.files("a.mp4", "b.mp4")
        page.add_paths([a, b])
        page._on_file_failed(a, "ffmpeg said the audio stream is missing")
        page._set_state(b, "done")
        page._on_all_done(False, 1, 1)
        status = page.status.text()
        self.assertIn("a.mp4", status)
        self.assertIn("ffmpeg said the audio stream is missing", status)
        # ومش مكرر في كارت النتيجة: الكارت بيعرض كل ملف بسطر، والملخص أعداد
        body = page.result_text.text()
        self.assertEqual(body.count("a.mp4"), 1)
        self.assertEqual(body.count("ffmpeg said the audio stream is missing"), 1)

    def test_a_disabled_start_button_says_why(self):
        window, _ = self.make()
        page = window.transcribe
        self.assertFalse(page.start_btn.isEnabled())
        self.assertTrue(page.start_btn.toolTip().strip())
        folder, (movie,) = self.files("movie.mp4")
        page.add_paths([movie])
        self.assertTrue(page.start_btn.isEnabled())
        self.assertEqual(page.start_btn.toolTip(), "")

    def test_every_button_style_answers_a_press(self):
        css = self.theme.stylesheet(False, 100)
        for name in ("Primary", "Ghost", "Danger", "Nav"):
            self.assertIn("QPushButton#%s:pressed" % name, css)

    def test_a_dropped_docx_goes_to_translate_in_text_mode(self):
        import zipfile
        window, _ = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "report.docx")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml",
                             '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                             'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>نص</w:t>'
                             '</w:r></w:p></w:body></w:document>')
        window.transcribe.add_paths([path])
        self.assertIs(window.stack.currentWidget(), window.translate)
        self.assertTrue(window.translate.text_mode())
        self.assertTrue(window.translate.document_mode())

    def test_an_encrypted_document_says_password_not_unsupported(self):
        # «محمي بكلمة سر» و«صيغة مش مدعومة» مشكلة مختلفة وحل مختلف
        window, _ = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "locked.docx")
        with open(path, "wb") as handle:
            handle.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
        window.transcribe.add_paths([path])
        message = window.transcribe.status.text()
        self.assertIn("كلمة سر", message)
        self.assertNotIn("مش مدعوم", message)

    def test_an_old_doc_says_which_format_and_what_to_do(self):
        window, _ = self.make()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "old.doc")
        open(path, "wb").write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
        window.transcribe.add_paths([path])
        message = window.transcribe.status.text()
        self.assertIn(".docx", message)

    def test_a_dropped_file_is_classified_by_what_it_is(self):
        from subflow_qt import routing
        folder = tempfile.mkdtemp()
        made = {}
        for name, body in (("movie.mp4", "x"), ("subs.srt", "1\n00:00:00,000 --> 00:00:01,000\nhi\n"),
                           ("styled.ass", "[Script Info]\n"), ("captions.vtt", "WEBVTT\n"),
                           ("captions.ssa", "[Script Info]\n"), ("glossary.txt", "name\tالاسم\nterm\tالمصطلح\n"),
                           ("transcript.txt", "just some words with no timings at all\n"),
                           ("sheet.docx", "x")):
            path = os.path.join(folder, name)
            open(path, "w", encoding="utf-8").write(body)
            made[name] = path
        exts = (".mp4", ".mp3", ".wav")
        self.assertEqual(routing.classify(made["movie.mp4"], exts), routing.MEDIA)
        self.assertEqual(routing.classify(made["subs.srt"], exts), routing.SUBTITLE)
        self.assertEqual(routing.classify(made["styled.ass"], exts), routing.SUBTITLE)
        self.assertEqual(routing.classify(made["captions.vtt"], exts), routing.SUBTITLE)
        self.assertEqual(routing.classify(made["captions.ssa"], exts), routing.SUBTITLE)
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
        from subflow_qt.strings import tr
        window, _ = self.make()
        folder = tempfile.mkdtemp()
        samples = (
            ("subs.srt", "1\n00:00:00,000 --> 00:00:01,000\nhello\n\n2\n00:00:02,000 --> 00:00:03,000\nworld\n"),
            ("captions.vtt", "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nhello\n"),
            ("captions.ssa", "[Script Info]\n"),
        )
        for name, body in samples:
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(body)
            window.transcribe.add_paths([path])
            self.assertIs(window.stack.currentWidget(), window.editor)
            self.assertEqual(window.editor.picker.path(), path)
            if name == "subs.srt":
                self.assertEqual(len(window.editor.rows), 2)
        unknown = os.path.join(folder, "thing.xyz")
        with open(unknown, "w", encoding="utf-8") as handle:
            handle.write("x")
        self.assertEqual(window.route_paths([unknown]),
                         tr("route_unknown") % os.path.basename(unknown))
        self.assertEqual(window.transcribe.queue, [])

    def test_a_dropped_text_file_says_it_has_no_timings(self):
        window, _ = self.make()
        folder = tempfile.mkdtemp()
        txt = os.path.join(folder, "transcript.txt")
        open(txt, "w", encoding="utf-8").write("words without any timing information\n")
        window.transcribe.add_paths([txt])
        # النص مالوش توقيتات، فمكانه صفحة الترجمة في وضع النص
        self.assertIs(window.stack.currentWidget(), window.translate)
        self.assertEqual(window.translate.picker.path(), txt)
        self.assertTrue(window.translate.text_mode())
        self.assertIn("توقيتات", window.translate.text_note.text())
        self.assertEqual(window.transcribe.queue, [])

    def test_a_dropped_glossary_goes_to_settings_ready_to_import(self):
        window, _ = self.make()
        folder = tempfile.mkdtemp()
        txt = os.path.join(folder, "glossary.txt")
        open(txt, "w", encoding="utf-8").write("name\tالاسم\nterm\tالمصطلح\n")
        window.transcribe.add_paths([txt])
        self.assertIs(window.stack.currentWidget(), window.prefs)
        self.assertEqual(window.prefs._pending_glossary, txt)
        self.assertIn("glossary.txt", window.prefs.glossary_hint.text())

    def test_add_paths_filters_dedupes_and_expands_folders(self):
        window, _ = self.make()
        page = window.transcribe
        folder, (a, b, c) = self.files("a.mp4", "b.MP3", "notes.txt")
        self.assertEqual(page.add_paths([a, c, a]), 1)        # txt مرفوض، المكرر مرفوض
        self.assertEqual(page.add_paths([folder]), 1)         # الفولدر: b بس (a موجود، txt مرفوض)
        self.assertEqual(len(page.queue), 2)
        self.assertEqual(page.list.count(), 2)
        self.assertEqual(page.add_paths(["/no/such/file.mp4"]), 0)
        self.assertTrue(page.start_btn.isEnabled())

    def test_full_run_two_files_reports_progress_and_finishes(self):
        window, engine = self.make()
        page = window.transcribe
        _, (a, b) = self.files("a.mp4", "b.mp3")
        page.add_paths([a, b])
        seen = {"busy": [], "ranges": set()}
        page.busyChanged.connect(seen["busy"].append)
        original = page.bar.setRange

        def record(lo, hi):
            seen["ranges"].add((lo, hi))
            original(lo, hi)
        page.bar.setRange = record
        page.start()
        self.assertTrue(page.is_busy())
        self.assertFalse(page.start_btn.isEnabled())
        self.assertTrue(wait_until(self.app, lambda: not page.is_busy() and page.thread is None))
        self.assertEqual(seen["busy"], [True, False])
        self.assertEqual(len(engine.calls), 2)
        self.assertIn((0, 0), seen["ranges"])                  # الشريط اللي بيلف اتعرض
        self.assertTrue(page.result_card.isVisible())
        self.assertIn("2", page.result_text.text())
        self.assertEqual(page.bar.value(), 100)
        self.assertTrue(page.start_btn.isEnabled())
        self.assertTrue(engine.saved)                           # الإعدادات اتحفظت

    def test_deferred_result_fit_after_its_label_is_deleted(self):
        from unittest.mock import patch
        from shiboken6 import isValid

        window, _engine = self.make(lang="en")
        page = window.transcribe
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
        from subflow_qt.strings import tr
        window, engine = self.make(lang="en")
        page = window.transcribe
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
        window, engine = self.make()
        page = window.transcribe
        _, (a,) = self.files("a.mp4")
        page.add_paths([a])
        page.q_box.setCurrentIndex(1)
        page.l_box.setCurrentIndex(2)
        page.precise_cb.setChecked(True)
        page.words_cb.setChecked(False)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: page.thread is None and not page.is_busy()))
        used = engine.calls[0][1]
        self.assertEqual((used["quality"], used["language"], used["timing"], used["word_times"]),
                         ("medium", "en", "precise", False))

    def test_one_failure_does_not_stop_the_queue(self):
        window, engine = self.make({"bad.mp4": "fail"})
        page = window.transcribe
        _, paths = self.files("bad.mp4", "good.mp4")
        page.add_paths(paths)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: page.thread is None and not page.is_busy()))
        self.assertEqual(len(engine.calls), 2)
        self.assertTrue(page.result_card.isVisible())
        self.assertTrue(any("Failed" in line for line in engine.logs))

    def test_all_failed_shows_failure_not_success(self):
        window, _ = self.make({"bad.mp4": "fail"})
        page = window.transcribe
        _, paths = self.files("bad.mp4")
        page.add_paths(paths)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: page.thread is None and not page.is_busy()))
        self.assertNotEqual(page.bar.value(), 100)
        self.assertFalse(page.open_file_btn.isVisible())

    def test_cancel_stops_and_ui_recovers(self):
        window, engine = self.make({"slow.mp4": "slow"})
        page = window.transcribe
        _, paths = self.files("slow.mp4", "after.mp4")
        page.add_paths(paths)
        page.start()
        self.assertTrue(wait_until(self.app, lambda: len(engine.calls) == 1))
        page.cancel()
        self.assertTrue(wait_until(self.app, lambda: page.thread is None and not page.is_busy()))
        self.assertEqual(len(engine.calls), 1)                  # التاني ما اتشغّلش
        self.assertTrue(page.start_btn.isEnabled())
        self.assertFalse(page.cancel_btn.isVisible())

    def test_close_while_busy_asks_then_cancels_cleanly(self):
        window, engine = self.make({"slow.mp4": "slow"})
        _, paths = self.files("slow.mp4")
        window.transcribe.add_paths(paths)
        window.transcribe.start()
        self.assertTrue(wait_until(self.app, lambda: len(engine.calls) == 1))
        window.ask_quit = lambda: False
        self.assertFalse(window.close())                        # رفض: النافذة تفضل
        self.assertTrue(window.transcribe.is_busy())
        window.ask_quit = lambda: True
        self.assertTrue(window.close())
        self.assertIsNone(window.transcribe.thread)

    def test_language_and_theme_switch_while_idle(self):
        window, engine = self.make()
        window.set_language("en")
        self.assertEqual(window.nav[0][0].text().strip(), "Transcribe")
        self.assertEqual(window.transcribe.start_btn.text(), "Start transcribing")
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.LeftToRight)
        window.set_dark(True)
        self.assertIn("#1e2022", self.app.styleSheet())
        self.assertEqual(engine.saved[-1]["ui_language"], "en")
        self.assertTrue(engine.saved[-1]["dark"])
        window.set_language("ar")
        self.assertEqual(window.nav[0][0].text().strip(), "التفريغ")
        self.assertEqual(window.transcribe.q_box.currentData(), "small")   # الاختيار ما اتمسحش

    def test_log_page_shows_file_tail(self):
        window, engine = self.make()
        window.show_page(window.logs)
        self.app.processEvents()
        self.assertIn("App started", window.logs.view.toPlainText())
        self.assertIn("مرحبا", window.logs.view.toPlainText())

    def test_screenshots_are_not_blank(self):
        out = os.environ.get("SUBFLOW_SHOT_DIR")
        window, _ = self.make()
        _, paths = self.files("lecture-1.mp4", "interview.mp3", "ep3.wav")
        window.transcribe.add_paths(paths)
        pix = window.grab()
        self.assertFalse(pix.isNull())
        image = pix.toImage()
        colors = {image.pixel(x, y) for x in range(0, image.width(), 40) for y in range(0, image.height(), 40)}
        self.assertGreater(len(colors), 3)
        if out:
            os.makedirs(out, exist_ok=True)
            pix.save(os.path.join(out, "qt_ar_light.png"))

    # ---------- ملفات جاية من كليك يمين في المستكشف ----------
    def test_a_handed_over_video_is_added_and_starts(self):
        window, engine = self.make({"slow.mp4": "slow"})
        page = window.transcribe
        _, (path,) = self.files("slow.mp4")
        window.open_paths([path])
        self.assertIn(path, page.queue)
        self.assertTrue(wait_until(self.app, lambda: len(engine.calls) == 1),
                        "a file handed over from Explorer did not start")
        page.cancel()
        self.assertTrue(wait_until(self.app, lambda: page.thread is None and not page.is_busy()))

    def test_a_handed_over_text_file_goes_where_it_belongs(self):
        window, engine = self.make()
        _, (path,) = self.files("notes.txt")
        window.open_paths([path])
        self.assertIs(window.stack.currentWidget(), window.translate)
        self.assertEqual(engine.calls, [], "a text file must not start a transcription")

    def test_a_type_the_app_cannot_use_is_said_in_a_message(self):
        window, engine = self.make()
        _, (path,) = self.files("archive.zip")
        seen = []
        real = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = staticmethod(
            lambda _parent, _title, text, *a, **k: seen.append(text))
        self.addCleanup(lambda: setattr(QtWidgets.QMessageBox, "information", real))
        window.open_paths([path])
        self.assertTrue(seen, "a file type the app cannot use was refused silently")
        self.assertIn("archive.zip", seen[0])
        self.assertEqual(engine.calls, [])

    def test_the_window_comes_up_when_the_app_is_in_the_tray(self):
        window, _ = self.make()
        window.hide()
        self.assertFalse(window.isVisible())
        _, (path,) = self.files("notes.txt")
        window.open_paths([path])
        self.assertTrue(window.isVisible(), "the window stayed hidden in the tray")


if __name__ == "__main__":
    unittest.main()
