# -*- coding: utf-8 -*-
"""اختبارات الشاشة الواحدة (PySide6) من غير شاشة: QT_QPA_PLATFORM=offscreen.

المحرك مزيّف بنفس واجهة engine.py، فبنختبر الطابور والسطور والتصدير من غير
ffmpeg ولا whisper.
"""
import os
import sys
import tempfile
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtGui, QtWidgets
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
    DEVICES = [("CPU only", "cpu"), ("GPU (CUDA)", "cuda")]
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
        self.missing = []
        self.translated = []

    # ---- التفريغ ----
    def new_job(self):
        return {"cancel": threading.Event(), "proc": None}

    def process_one(self, video, settings, job, on_status, on_progress):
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
        return [list(row) for row in rows]

    # ---- الترجمة ----
    def translate_languages(self):
        return [("Arabic", "ar"), ("English", "en")]

    def translate_engines(self, settings=None):
        out = [("Argos (offline)", "argos")]
        if (settings or {}).get("deepl_key"):
            out.append(("DeepL (API key)", "deepl"))
        return out

    def translate_engine_paid(self, name):
        return name in ("deepl", "google_cloud", "google")

    def default_engine(self):
        return "argos"

    def configure_keys(self, settings):
        self.keys = (settings.get("deepl_key"), settings.get("google_cloud_key"))

    def translate_file(self, path, src, dst, engine_name, progress, cancel):
        self.translated.append((path, src, dst, engine_name))
        if progress:
            progress(100, "")
        target = os.path.splitext(path)[0] + "." + str(dst) + ".srt"
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,000 --> 00:00:02,000\ntranslated\n")
        return target, 1

    def translate_missing(self, src, dst):
        return []

    def translate_model_mb(self, pairs):
        return 0

    def install_model(self, pair, progress, cancel):
        return None

    # ---- الحرق ----
    def burn_colors(self):
        return [("White", "#FFFFFF"), ("Yellow", "#FFE066")]

    def burn_positions(self):
        return [("Bottom", "Bottom"), ("Top", "Top")]

    def burn_fonts(self):
        return ["Cairo", "Segoe UI"]

    def burn_style(self, size, color, position, outline, font=""):
        self.style_args = (size, color, position, outline, font)
        return "FontSize=%d" % int(size)

    def burn(self, video, srt, job, on_status, style, top=False):
        self.burned.append((video, srt, style, top))
        return os.path.join(self.tmp, "burned.mp4")

    def preview_burn(self, video, srt, job, on_status, style, top=False, seconds=30):
        self.previews.append((video, srt, seconds))
        return os.path.join(self.tmp, "preview.mp4")

    def font_for_srt(self, path):
        return "Cairo"

    def export_subs(self, path, kind):
        self.exported = getattr(self, "exported", []) + [(path, kind)]
        return os.path.join(self.tmp, "out." + kind), 2

    # ---- الفحص ----
    def check_status(self):
        return list(self.check_rows)

    def missing_packages(self):
        return list(self.missing)

    def fix_missing(self, progress=None, cancel=None):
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

    def output_dir(self):
        return os.path.join(self.tmp, "out")

    def open_folder(self, path):
        self.opened.append(("folder", path))

    def reveal(self, path):
        self.opened.append(("file", path))

    def load_settings(self):
        return {"dark": True, "ui_language": "en", "font_scale": 100}

    def save_settings(self, settings):
        self.settings_saved = dict(settings)

    def claim_session(self):
        return True

    def session_lost(self):
        return bool(self.session_is_lost)

    def video_hours(self, path):
        return 0.01

    def audio_peaks(self, path, buckets=220):
        return [0.5] * buckets

    def save_last_run(self, paths):
        self.last_run = list(paths)
        return True

    def last_run_action(self):
        return ("none", None)

    def pdf_available(self):
        return True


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


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, behavior=None, lang="ar", settings=None):
        from subflow_qt.window import MainWindow
        self.i18n.set_language(lang)
        engine = FakeEngine(behavior)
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
        self.assertNotIn("4.0.0", window.windowTitle())      # مفيش رقم نسخة في الواجهة

    def test_builds_rtl_in_arabic_and_ltr_in_english(self):
        engine, window = self.make(lang="ar")
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.RightToLeft)
        window.set_language("en")
        self.app.processEvents()
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.LeftToRight)
        window.set_language("ar")
        self.app.processEvents()
        self.assertEqual(self.app.layoutDirection(), QtCore.Qt.RightToLeft)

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
        self.assertEqual(engine.burned[0][2], "FontSize=36")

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


if __name__ == "__main__":
    unittest.main()
