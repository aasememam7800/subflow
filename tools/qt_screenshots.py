# -*- coding: utf-8 -*-
"""لقطات الشاشة: بيشغّل النافذة الحقيقية ببيانات تجريبية ويصوّرها.

    QT_QPA_PLATFORM=offscreen python3 tools/qt_screenshots.py

الملفات بتتكتب في مجلد screenshots/. الأرقام هنا تجريبية (زي أي عرض تصميم)،
والشاشة نفسها هي اللي بتشتغل فعلًا — مش صورة مرسومة.
"""
import json
import os
import time
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.join(ROOT, "tools"))
import tkstub  # noqa: E402

tkstub.install()

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402
from subflow_qt import stages as stage_defs  # noqa: E402
from subflow_qt.state import (Batch, DONE, FAILED, REVIEW, RUNNING, WAITING,  # noqa: E402
                              LineSet, MODE_TRANSCRIBE)

LINES = [
    "والمشروع ده بدأ في 2019 بميزانية صغيرة جدًا",
    "وأول ما دخلنا السوق كان في منافسين كتير",
    "بس الفرق إننا كنا بنشتغل على الأرض",
    "مش من ورا مكتب زي ما الناس فاكرة",
    "الملف اللي إحنا بنتكلم عنه دلوقتي",
    "هو نفس الملف اللي كان على الشاشة",
    "خد وقت في المراجعة عشان الضوضاء",
    "بس النتيجة طلعت كويسة والحمد لله",
    "وبعدها بدأنا نشتغل على الترجمة",
    "وهنا بقى الجزء الأهم في الشغل كله",
]

# (الاسم، الحالة، عدد السطور المنخفضة، المدة، السبب، الحجم بالجيجا)
FILES = [
    ("مقابلة_المرعة.mov", FAILED, 0, "", "المسار الصوتي تالف", 0.0),
    ("42_المقابلة.mp4", REVIEW, 9, "0:12:40", "", 1.4),
    ("إعلان_الليل_30s.mp4", RUNNING, 0, "0:00:30", "", 0.021),
    ("درس_الأحياء_07.mp4", REVIEW, 31, "0:48:12", "", 3.1),
    ("بت_المؤتمر_اليوم1.mp4", DONE, 0, "1:06:03", "", 2.8),
    ("شهادة_العميل.mp4", DONE, 0, "0:01:12", "", 0.047),
    ("بودكاست_12_حلقة.mp3", WAITING, 0, "0:31:05", "", 0.029),
]


class DemoEngine(object):
    """نفس واجهة engine.py اللي الشاشة بتستعملها، من غير تفريغ حقيقي."""

    APP_VERSION = "9.9.9"
    INPUT_EXTS = (".mp4", ".mov", ".mp3", ".wav", ".m4a")
    LANGUAGES = [("Automatic", "auto"), ("Arabic", "ar"), ("English", "en"),
                 ("Turkish", "tr"), ("French", "fr")]

    def __init__(self, folder):
        self.folder = folder
        self.saved_settings = {}
        self.lines_path = os.path.join(folder, "42_المقابلة.srt")
        self.log_file = os.path.join(folder, "run.txt")
        with open(self.log_file, "w", encoding="utf-8") as handle:
            handle.write("SubFlow started\nffmpeg found\nfaster-whisper loaded\n")

    # ---- المحرك ----
    def render(self, value):
        return str(value)

    def log(self, _text):
        pass

    def log_exception(self, _note):
        pass

    def save_settings(self, settings):
        self.saved_settings = dict(settings)

    def load_settings(self):
        return dict(self.saved_settings)

    def output_dir(self):
        return "D:\\الليل\\مُصدَّر"

    def run_log_path(self):
        return self.log_file

    def logs_dir(self):
        return self.folder

    def open_folder(self, _path):
        pass

    def reveal(self, _path):
        pass

    def session_lost(self):
        return False

    def configure_keys(self, _settings):
        pass

    def video_hours(self, _path):
        return 0.21

    def audio_peaks(self, _path, buckets=220):
        import math
        return [abs(math.sin(index / 7.0)) * (0.35 + 0.65 * abs(math.sin(index / 31.0)))
                for index in range(buckets)]

    def burn_colors(self):
        return [("White", "#FFFFFF"), ("Yellow", "#FFE066"), ("Black", "#111111")]

    def burn_positions(self):
        return [("Bottom", "Bottom"), ("Top", "Top")]

    def burn_fonts(self):
        return ["Cairo", "Segoe UI", "Noto Naskh Arabic"]

    def sync_available(self):
        return True

    def sync_reason(self):
        return ""

    def burn_style(self, *_args, **_kwargs):
        return "FontName=Arial,FontSize=18"

    def font_for_srt(self, _path):
        return "Noto Naskh Arabic"

    def read_subs(self, path):
        return read_srt(path)

    def save_subs(self, path, rows):
        with open(path, "w", encoding="utf-8") as handle:
            for index, row in enumerate(rows, 1):
                handle.write("%d\n%s --> %s\n%s\n\n" % (index, stamp(row[0]), stamp(row[1]), row[2]))
        return path

    def tidy_rows(self, rows, _family=None):
        return rows

    def export_subs(self, _path, kind):
        return os.path.join(self.folder, "out." + kind), 412

    def check_status(self):
        return [{"key": "ffmpeg", "label": "ffmpeg", "value": "6.1", "state": "ok"},
                {"key": "whisper", "label": "faster-whisper", "value": "installed", "state": "ok"}]

    def translate_engines(self, _settings=None):
        return [("Argos (offline)", "argos"), ("Google (online)", "google")]

    def online_engine(self, name):
        return str(name or "").lower() in ("google", "mymemory", "deepl", "google_cloud")

    def translate_languages(self):
        return [("Arabic", "ar"), ("English", "en")]

    def new_job(self):
        import threading
        return {"cancel": threading.Event(), "proc": None}

    def friendly_error(self, error):
        return str(error)

    def preview_burn(self, *_args, **_kwargs):
        return ""

    def burn(self, *_args, **_kwargs):
        return ""

    def translate_file(self, *_args, **_kwargs):
        return ("", 0)

    def save_last_run(self, _paths):
        return True

    def last_run_action(self):
        return ("none", None)

    def missing_packages(self):
        return []


def stamp(seconds):
    total = int(round(seconds * 1000))
    hours, rest = divmod(total, 3600 * 1000)
    minutes, rest = divmod(rest, 60 * 1000)
    secs, millis = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def read_srt(path):
    rows = []
    with open(path, encoding="utf-8") as handle:
        blocks = handle.read().split("\n\n")
    for block in blocks:
        lines = [line for line in block.strip().splitlines() if line.strip()]
        if len(lines) >= 3 and "-->" in lines[1]:
            left, right = lines[1].split("-->")
            rows.append([to_seconds(left), to_seconds(right), " ".join(lines[2:])])
    return rows


def to_seconds(text):
    text = text.strip().replace(",", ".")
    hours, minutes, seconds = text.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def build_demo(folder):
    """ملف ترجمة 412 سطر + خريطة ثقة فيها 9 سطور منخفضة."""
    rows = []
    confidence = []
    start = 0.0
    for index in range(412):
        text = LINES[index % len(LINES)]
        end = start + 3.9
        rows.append([start, end, text])
        if index in (126, 129, 130, 131, 132, 133, 134, 135, 136):
            confidence.append(0.58 if index != 129 else 0.83)
        else:
            confidence.append(0.93 + (index % 5) * 0.01)
        start = end + 0.9
    path = os.path.join(folder, "42_المقابلة.srt")
    with open(path, "w", encoding="utf-8") as handle:
        for index, row in enumerate(rows, 1):
            handle.write("%d\n%s --> %s\n%s\n\n" % (index, stamp(row[0]), stamp(row[1]), row[2]))
    with open(path + ".confidence.json", "w", encoding="utf-8") as handle:
        json.dump({"lines": confidence}, handle)
    return path


def prepare(window, engine, srt_path):
    """حالة زي التصميم: ملف فاشل، ملف بيتنسخ، اتنين محتاجين مراجعة، واتنين خلصوا."""
    batch = window.batch
    batch.preset.name = "الليل ميديا"
    batch.preset.src = "ar"
    batch.preset.dst = "en"
    batch.preset.engine_name = "argos"
    batch.preset.out_dir = "D:\\الليل\\42_حلقة"
    batch.mode = MODE_TRANSCRIBE
    batch.files = []
    for name, state, low, duration, error, gigabytes in FILES:
        path = os.path.join(engine.folder, name)
        with open(path, "wb") as handle:
            handle.write(b"x" * 1024)
        entry = __import__("subflow_qt.state", fromlist=["BatchFile"]).BatchFile(path)
        entry.state = state
        entry.low = low
        entry.rows = 412 if state in (REVIEW, DONE) else 0
        entry.duration = to_seconds(duration) if duration else 0.0
        entry.size = int(gigabytes * 1024 ** 3) if gigabytes else entry.size
        entry.error = error
        # حالة المحرك زي ما filestate بيحسبها، عشان سطر الأعداد في التصميم يبان
        entry.phase = {"failed": "failed", "review": "done_check_tail",
                       "done": "done_without_burn"}.get(state, "")
        entry.language = "ar" if name.endswith((".mp4", ".mov")) else "auto"
        entry.expected = entry.duration * 1.25
        if state in (REVIEW, DONE):
            entry.srt = srt_path
        if state == RUNNING:
            entry.progress = 37
            entry.eta = 130.0
        batch.files.append(entry)
    # مراحل كل ملف: من أحداث حقيقية في التشغيل، وهنا بنحاكي الحالات للعرض
    demo = {
        0: [(stage_defs.AUDIO, stage_defs.DONE, 12.0, ""),
            (stage_defs.SEPARATE, stage_defs.DONE, 184.0, ""),
            (stage_defs.TRANSCRIBE, stage_defs.FAILED, 6.0, "")],
        1: [(stage_defs.AUDIO, stage_defs.DONE, 9.0, ""),
            (stage_defs.DENOISE, stage_defs.DONE, 41.0, ""),
            (stage_defs.SEPARATE, stage_defs.DONE, 184.0, "طلع vocals.wav و music.wav"),
            (stage_defs.TRANSCRIBE, stage_defs.DONE, 402.0,
             "541 سطر" if i18n.language() == "ar" else "541 lines"),
            (stage_defs.TRANSLATE, stage_defs.COMING, 0.0, "")],
        2: [(stage_defs.AUDIO, stage_defs.DONE, 7.0, ""),
            (stage_defs.SEPARATE, stage_defs.DONE, 61.0, ""),
            (stage_defs.TRANSCRIBE, stage_defs.RUNNING, 0.0, ""),
            (stage_defs.TRANSLATE, stage_defs.COMING, 0.0, ""),
            (stage_defs.BURN, stage_defs.COMING, 0.0, "")],
    }
    # سطرين مقفولين في الترجمة المعروضة، عشان علامة القفل تبان في اللقطة
    try:
        window.lineset.load(srt_path)
        window.lineset.toggle_protection([122, 125])
    except Exception:
        pass

    for index, entry in enumerate(batch.files):
        order = [row[0] for row in demo.get(index, [(stage_defs.AUDIO, stage_defs.COMING, 0, ""),
                                                    (stage_defs.TRANSCRIBE, stage_defs.COMING, 0, ""),
                                                    (stage_defs.TRANSLATE, stage_defs.COMING, 0, "")])]
        entry.pipeline = stage_defs.Pipeline(order)
        for stage_id, state, elapsed, result in demo.get(index, []):
            stage = entry.pipeline.get(stage_id)
            if stage is None:
                continue
            stage.state = state
            stage.result = result
            if elapsed:
                stage.started = 100.0
                stage.ended = 100.0 + elapsed
        if index == 2:
            stage = entry.pipeline.get(stage_defs.TRANSCRIBE)
            stage.started = time.monotonic() - 72
    # مخارج الملف المختار (ملفات حقيقية عشان زرار الفتح يبقى ليه معنى)
    outs = []
    for name in ("audio.wav", "vocals.wav", "no_vocals.wav"):
        path = os.path.join(engine.folder, name)
        with open(path, "wb") as handle:
            handle.write(b"x")
        outs.append({"kind": {"audio.wav": "audio", "vocals.wav": "vocals",
                             "no_vocals.wav": "music"}[name], "path": path})
    outs.append({"kind": "srt", "path": srt_path})
    batch.files[1].outputs = outs
    batch.files[0].outputs = [{"kind": "audio", "path": os.path.join(engine.folder, "audio.wav")}]

    batch.index = 1
    batch.changed.emit()
    for entry in batch.files:
        window.workspace.refresh_pipeline(entry)
    window.workspace.queue.select(1)
    window.show_file(1)
    window.lineset.edits = 3
    window.lineset.last_edit = 131
    window.lineset.select(130)
    window.workspace.lines.select_source(130)
    window.lineset.changed.emit()
    window.workspace.player.set_position(86)
    window.workspace.player.surface.set_text(LINES[4])
    window.workspace.waveform.set_position(86)


def grab(widget, path, width, height):
    """بيرسم الويدجت بمقاس الشاشة المطلوب بالظبط (من غير أي مدير نوافذ)."""
    widget.setParent(None)
    widget.setMinimumSize(0, 0)
    widget.setFixedSize(width, height)
    widget.show()
    for _ in range(8):
        QtWidgets.QApplication.processEvents()
    # الودجتس اللي اتنقلت (قوايم الخلايا) بتسيب بكسلات قديمة في المخزن لحد ما
    # إعادة رسم كاملة تحصل، فلازم repaint قبل التصوير
    widget.repaint()
    for _ in range(4):
        QtWidgets.QApplication.processEvents()
    image = widget.grab()
    image.save(path, "PNG")
    print("wrote", path, image.width(), "x", image.height())


def main():
    folder = tempfile.mkdtemp(prefix="subflow-shots-")
    srt_path = build_demo(folder)
    engine = DemoEngine(folder)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    i18n.set_language("ar")
    theme.apply(app, True, 100)
    from subflow_qt.window import MainWindow
    settings = {"dark": True, "ui_language": "ar", "font_scale": 100,
                "font_size": 28, "font_color": "White", "position": "Bottom", "outline": 3}
    window = MainWindow(engine, settings)
    window.apply_direction()
    prepare(window, engine, srt_path)
    out = os.path.join(ROOT, "screenshots")
    os.makedirs(out, exist_ok=True)
    grab(window.workspace, os.path.join(out, "ws_1440.png"), 1440, 900)
    window.workspace.setFixedSize(1366, 768)
    grab(window.workspace, os.path.join(out, "ws_1366.png"), 1366, 768)

    # لقطة قبل البدء بنفس حالة التصميم: مصدر عربي وفرع عربي، فالترجمة مقفولة
    # و«نسخ فقط — بدون ترجمة» هو الوضع المتاح، وده اللي بيشرحه السطر تحت الشيبس
    window.batch.preset.dst = "ar"
    window.batch.mode = MODE_TRANSCRIBE
    from subflow_qt.preflight import PreflightDialog
    dialog = PreflightDialog(window.batch, window)
    dialog.show()
    for _ in range(6):
        app.processEvents()
    grab(dialog, os.path.join(out, "pf_1440.png"), 900, 640)
    grab(dialog, os.path.join(out, "pf_1366.png"), 860, 600)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
