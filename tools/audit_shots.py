# -*- coding: utf-8 -*-
"""Render every surface of the app for a visual audit.

    QT_QPA_PLATFORM=offscreen python3 tools/audit_shots.py

Writes PNGs to audit/ named <surface>_<width>_<lang>.png
"""
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import qt_screenshots as shots  # noqa: E402  (installs tkstub, sets env)

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt import stages as stage_defs  # noqa: E402
from subflow_qt.state import (Batch, BatchFile, DONE, FAILED, REVIEW, RUNNING,  # noqa: E402
                              WAITING, LineSet, MODE_TRANSCRIBE)

OUT = os.path.join(ROOT, "audit")
FOLDER = None
SRT = None
LONG_SRT = None
APP = None

LONG_CUE = ("والملف اللي إحنا بنتكلم عنه دلوقتي هو نفس الملف اللي كان على الشاشة "
            "في المقابلة اللي عملناها السنة اللي فاتت مع الفريق كله")


class Engine(shots.DemoEngine):
    def __init__(self, folder, missing=()):
        shots.DemoEngine.__init__(self, folder)
        self.missing = tuple(missing)

    def check_status(self):
        rows = [{"key": "ffmpeg", "label": "ffmpeg", "value": "6.1", "state": "ok"},
                {"key": "ffprobe", "label": "ffprobe", "value": "6.1", "state": "ok"}]
        for key, label in (("faster_whisper", "faster-whisper"),
                           ("ctranslate2", "ctranslate2"),
                           ("torch", "torch")):
            missing = key in self.missing
            rows.append({"key": key, "label": label,
                         "value": "" if missing else "installed",
                         "state": "missing" if missing else "ok"})
        return rows

    def missing_packages(self):
        return list(self.missing)

    def model_cached(self, _quality):
        return False

    def model_sizes(self):
        return {"small": 484, "medium": 1530, "large": 3090}

    def demucs_available(self):
        return False

    def cuda_available(self):
        return False

    def pdf_available(self):
        return False

    def translate_has_route(self, *_a, **_k):
        return True

    def default_engine(self):
        return ("argos", "Argos")

    def translate_missing(self, *_a, **_k):
        return []


def build_long_srt(folder):
    """An SRT where cue 6 is a real over-length subtitle."""
    rows = []
    start = 0.0
    for index in range(40):
        text = LONG_CUE if index == 5 else shots.LINES[index % len(shots.LINES)]
        end = start + 3.9
        rows.append([start, end, text])
        start = end + 0.9
    path = os.path.join(folder, "long_cue.srt")
    with open(path, "w", encoding="utf-8") as handle:
        for index, row in enumerate(rows, 1):
            handle.write("%d\n%s --> %s\n%s\n\n"
                         % (index, shots.stamp(row[0]), shots.stamp(row[1]), row[2]))
    with open(path + ".confidence.json", "w", encoding="utf-8") as handle:
        json.dump({"lines": [0.93] * len(rows)}, handle)
    return path


SETTINGS = {"dark": True, "ui_language": "ar", "font_scale": 100,
            "font_size": 28, "font_color": "White", "position": "Bottom",
            "outline": 3, "quality": "small"}


def new_window(lang, missing=(), dark=True):
    from subflow_qt.window import MainWindow
    i18n.set_language(lang)
    theme.apply(APP, dark, 100)
    settings = dict(SETTINGS)
    settings["ui_language"] = lang
    engine = Engine(FOLDER, missing)
    window = MainWindow(engine, settings)
    window._setup_shown = True
    window.apply_direction()
    return window, engine


def add_files(window, engine, spec):
    batch = window.batch
    batch.preset.name = "الليل ميديا" if i18n.language() == "ar" else "Night media"
    batch.preset.src = "ar"
    batch.preset.dst = "en"
    batch.preset.engine_name = "argos"
    batch.preset.out_dir = "D:\\الليل\\42_حلقة" if i18n.language() == "ar" else "D:\\Night\\42_ep"
    batch.mode = MODE_TRANSCRIBE
    batch.files = []
    for item in spec:
        path = os.path.join(engine.folder, item["name"])
        with open(path, "wb") as handle:
            handle.write(b"x" * 1024)
        entry = BatchFile(path)
        entry.state = item.get("state", WAITING)
        entry.duration = item.get("duration", 0.0)
        entry.size = item.get("size", 1024 * 1024)
        entry.rows = item.get("rows", 0)
        entry.low = item.get("low", 0)
        entry.error = item.get("error", "")
        entry.language = item.get("language", "ar")
        entry.expected = entry.duration * 1.25
        if item.get("srt"):
            entry.srt = item["srt"]
        if entry.state == RUNNING:
            entry.progress = item.get("progress", 37)
            entry.eta = item.get("eta", 130.0)
        order = [stage_defs.AUDIO, stage_defs.SEPARATE, stage_defs.TRANSCRIBE,
                 stage_defs.TRANSLATE, stage_defs.BURN]
        entry.pipeline = stage_defs.Pipeline(order)
        for stage_id, state, result in item.get("stages", []):
            stage = entry.pipeline.get(stage_id)
            if stage is None:
                continue
            stage.state = state
            stage.result = result
            stage.started = 100.0
            stage.ended = 130.0
        batch.files.append(entry)
    batch.index = 0
    batch.changed.emit()
    for entry in batch.files:
        window.workspace.refresh_pipeline(entry)


def select(window, index=0):
    window.workspace.queue.select(index)
    window.show_file(index)


def grab(widget, path, width, height):
    widget.setParent(None)
    widget.setMinimumSize(0, 0)
    widget.setFixedSize(width, height)
    widget.show()
    for _ in range(8):
        APP.processEvents()
    widget.repaint()
    for _ in range(4):
        APP.processEvents()
    image = widget.grab()
    image.save(path, "PNG")
    print("wrote", os.path.basename(path), image.width(), "x", image.height())


# ---------------------------------------------------------------- surfaces

def surface_empty(window, engine, lang):
    window.batch.files = []
    window.batch.changed.emit()
    window.workspace.refresh()


def surface_queued(window, engine, lang):
    add_files(window, engine, [
        {"name": "42_المقابلة.mp4" if lang == "ar" else "42_interview.mp4",
         "state": WAITING, "duration": 760.0, "size": 1400 * 1024 ** 2},
    ])
    select(window, 0)


def surface_running(window, engine, lang):
    add_files(window, engine, [
        {"name": "42_المقابلة.mp4" if lang == "ar" else "42_interview.mp4",
         "state": RUNNING, "duration": 760.0, "size": 1400 * 1024 ** 2,
         "stages": [(stage_defs.AUDIO, stage_defs.DONE, ""),
                    (stage_defs.SEPARATE, stage_defs.DONE, ""),
                    (stage_defs.TRANSCRIBE, stage_defs.RUNNING, "")]},
    ])
    select(window, 0)
    window._show_stop(True)
    window.workspace.player.surface.set_text(shots.LINES[4])
    window.workspace.waveform.set_position(86)


def surface_failed(window, engine, lang):
    add_files(window, engine, [
        {"name": "مقابلة_المرعة.mov" if lang == "ar" else "wedding_interview.mov",
         "state": FAILED, "duration": 0.0, "size": 900 * 1024 ** 2,
         "error": "المسار الصوتي تالف" if lang == "ar" else "audio track is corrupt",
         "stages": [(stage_defs.AUDIO, stage_defs.DONE, ""),
                    (stage_defs.SEPARATE, stage_defs.DONE, ""),
                    (stage_defs.TRANSCRIBE, stage_defs.FAILED, "")]},
    ])
    select(window, 0)


def _load_lines(window, path, select_index=0, protect=()):
    window.lineset.load(path)
    if protect:
        window.lineset.toggle_protection(list(protect))
    window.lineset.select(select_index)
    window.workspace.lines.select_source(select_index)
    window.lineset.changed.emit()


def surface_longcue(window, engine, lang):
    add_files(window, engine, [
        {"name": "42_المقابلة.mp4" if lang == "ar" else "42_interview.mp4",
         "state": REVIEW, "duration": 760.0, "size": 1400 * 1024 ** 2, "rows": 40,
         "low": 9, "srt": LONG_SRT},
    ])
    select(window, 0)
    _load_lines(window, LONG_SRT, 5)
    window.workspace.player.surface.set_text(LONG_CUE)


def surface_locked(window, engine, lang):
    add_files(window, engine, [
        {"name": "42_المقابلة.mp4" if lang == "ar" else "42_interview.mp4",
         "state": REVIEW, "duration": 760.0, "size": 1400 * 1024 ** 2, "rows": 40,
         "low": 9, "srt": SRT},
    ])
    select(window, 0)
    _load_lines(window, SRT, 12, protect=(11, 12, 13))


def surface_burn(window, engine, lang):
    add_files(window, engine, [
        {"name": "42_المقابلة.mp4" if lang == "ar" else "42_interview.mp4",
         "state": DONE, "duration": 760.0, "size": 1400 * 1024 ** 2, "rows": 40,
         "srt": SRT,
         "stages": [(stage_defs.AUDIO, stage_defs.DONE, ""),
                    (stage_defs.TRANSCRIBE, stage_defs.DONE, "541 سطر"),
                    (stage_defs.BURN, stage_defs.RUNNING, "")]},
    ])
    select(window, 0)
    _load_lines(window, SRT, 4)
    window.workspace.export_bar.style_btn.setChecked(True)
    window.workspace.burn_panel.setVisible(True)
    window.workspace.player.surface.set_text(shots.LINES[4])
    window.workspace.waveform.set_position(86)


def surface_format(window, engine, lang):
    add_files(window, engine, [
        {"name": "42_المقابلة.mp4" if lang == "ar" else "42_interview.mp4",
         "state": DONE, "duration": 760.0, "size": 1400 * 1024 ** 2, "rows": 40,
         "srt": SRT},
    ])
    select(window, 0)
    _load_lines(window, SRT, 2)
    window.set_export_formats()


def surface_preflight(window, engine, lang):
    add_files(window, engine, [
        {"name": "42_المقابلة.mp4" if lang == "ar" else "42_interview.mp4",
         "state": WAITING, "duration": 760.0, "size": 1400 * 1024 ** 2},
        {"name": "درس_الأحياء_07.mp4" if lang == "ar" else "biology_lesson_07.mp4",
         "state": WAITING, "duration": 2892.0, "size": 3200 * 1024 ** 2},
        {"name": "بودكاست_12_حلقة.mp3" if lang == "ar" else "podcast_ep12.mp3",
         "state": WAITING, "duration": 1865.0, "size": 30 * 1024 ** 2},
    ])
    from subflow_qt.preflight import PreflightDialog
    dialog = PreflightDialog(window.batch, window)
    return dialog


def surface_setup(window, engine, lang):
    from subflow_qt.setup_panel import SetupPanel
    panel = SetupPanel(engine, window.settings, window)
    panel.setWindowTitle(panel.windowTitle())
    return panel


def surface_log(window, engine, lang):
    with open(engine.log_file, "a", encoding="utf-8") as handle:
        for index in range(40):
            handle.write("2026-12-18 17:%02d:%02d  stage=transcribe file=%d/7 line=%d\n"
                         % (index % 60, (index * 7) % 60, index % 7 + 1, index * 13))
    return window.build_log_dialog()


def surface_settings(window, engine, lang):
    return window.build_settings_dialog()


WORKSPACE_SURFACES = [
    ("ws_empty", surface_empty),
    ("ws_queued", surface_queued),
    ("ws_running", surface_running),
    ("ws_failed", surface_failed),
    ("lines_longcue", surface_longcue),
    ("lines_locked", surface_locked),
    ("video_burn", surface_burn),
    ("export_format", surface_format),
]

DIALOG_SURFACES = [
    ("dlg_preflight", surface_preflight),
    ("dlg_setup", surface_setup),
    ("dlg_log", surface_log),
    ("dlg_settings", surface_settings),
]

SIZES = [(1060, 760), (1366, 768)]
LANGS = ["ar", "en"]


def main():
    global FOLDER, SRT, LONG_SRT, APP
    FOLDER = tempfile.mkdtemp(prefix="subflow-audit-")
    SRT = shots.build_demo(FOLDER)
    LONG_SRT = build_long_srt(FOLDER)
    APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    os.makedirs(OUT, exist_ok=True)

    only = sys.argv[1:] if len(sys.argv) > 1 else []

    for lang in LANGS:
        for width, height in SIZES:
            for name, builder in WORKSPACE_SURFACES:
                if only and name not in only:
                    continue
                window, engine = new_window(lang)
                result = builder(window, engine, lang)
                target = result if result is not None else window
                grab(target, os.path.join(OUT, "%s_%d_%s.png" % (name, width, lang)),
                     width, height)
                window.deleteLater()
            for name, builder in DIALOG_SURFACES:
                if only and name not in only:
                    continue
                missing = ("faster_whisper",) if name == "dlg_setup" else ()
                window, engine = new_window(lang, missing)
                result = builder(window, engine, lang)
                grab(result, os.path.join(OUT, "%s_%d_%s.png" % (name, width, lang)),
                     width - 60, height - 60)
                window.deleteLater()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
