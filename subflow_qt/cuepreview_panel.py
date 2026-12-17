# -*- coding: utf-8 -*-
"""معاينة الكارت: كادر البداية وكادر النهاية للسطر المختار.

الكادرين بيجاوبوا سؤال مختلف عن معاينة الـ٣٠ ثانية: «السطر ده هيبان إزاي
على الشاشة، في أوله وفي آخره؟» الرسم في خيط لوحده، والواجهة بتفضل شغالة.
"""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from . import cue_preview
from .strings import tr
from .widgets import button, label
from .worker import TaskRunner


def preview_failure(error):
    """خيط المعاينة: (مفتاح، تفاصيل) في سطر واحد. الـtr بيتنده على الخيط الرئيسي."""
    key = str(getattr(error, "key", "") or "cue_preview_failed")
    detail = str(getattr(error, "detail", "") or error or "")[:200]
    return key + "\n" + detail


def _time_text(seconds):
    try:
        total = int(round(float(seconds) * 1000))
    except (TypeError, ValueError):
        return ""
    hours, rest = divmod(total, 3600 * 1000)
    minutes, rest = divmod(rest, 60 * 1000)
    secs, millis = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


class CuePreviewPanel(QtWidgets.QFrame):
    """الكادرين تحت المحرر: زرار رسم، صورتين، وسطر حالة."""

    busyChanged = QtCore.Signal(bool)

    def __init__(self, engine, lineset, settings=None, parent=None):
        super(CuePreviewPanel, self).__init__(parent)
        self.engine = engine
        self.lineset = lineset
        self.settings = settings if settings is not None else {}
        self.video = ""
        self.burn_style_provider = None
        self._frames = None
        self._preview_cue = -1
        self._workdir = ""
        self.runner = TaskRunner(self)
        self.runner.result.connect(self._on_frames)
        self.runner.failed.connect(self._on_failed)
        self.runner.cancelled.connect(lambda: self.clear(tr("cue_preview_cancelled")))
        self.runner.finished.connect(self._on_finished)

        self.setObjectName("Card")
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(8)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(4)
        self.title = label("", "H2")
        self.hint = label("", "Muted", wrap=True)
        self.render_btn = button("", "Mini")
        self.render_btn.clicked.connect(self.render)
        self.status = label("", "Muted", wrap=True)
        side.addWidget(self.title)
        side.addWidget(self.hint)
        side.addWidget(self.render_btn)
        side.addWidget(self.status)
        side.addStretch(1)
        root.addLayout(side, 0)

        self.frame_labels = {}
        self.frame_captions = {}
        for key in ("start", "end"):
            cell = QtWidgets.QVBoxLayout()
            cell.setSpacing(2)
            picture = QtWidgets.QLabel()
            picture.setObjectName("CueFrame")
            picture.setMinimumSize(150, 84)
            picture.setAlignment(QtCore.Qt.AlignCenter)
            picture.setScaledContents(False)
            caption = label("", "Muted")
            cell.addWidget(picture, 1)
            cell.addWidget(caption, 0)
            self.frame_labels[key] = picture
            self.frame_captions[key] = caption
            root.addLayout(cell, 1)

        self.retranslate()
        self.clear(tr("cue_preview_idle"))
        self._sync()

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("cue_preview"))
        self.hint.setText(tr("cue_preview_hint"))
        self.render_btn.setText(tr("cue_preview_render"))
        if self._frames is None and not self.runner.is_running():
            for key in ("start", "end"):
                self.frame_labels[key].setText(tr("cue_preview_placeholder"))
                self.frame_captions[key].setText("")
            self.status.setText(tr("cue_preview_idle"))

    # ---------- حالة ----------
    def set_video(self, path):
        path = str(path or "")
        if path != self.video:
            self.video = path
            self.clear(tr("cue_preview_cleared"))

    def set_style_provider(self, provider):
        self.burn_style_provider = provider

    def on_selection_changed(self, _index=None):
        """الكادرين بتوع كارت واحد: أول ما الاختيار يتغيّر بنمسحهم."""
        if self._frames is not None or self.runner.is_running():
            self.clear(tr("cue_preview_cleared"))
        else:
            self._sync()

    def clear(self, message=None):
        self._frames = None
        self._preview_cue = -1
        for key in ("start", "end"):
            self.frame_labels[key].clear()
            self.frame_labels[key].setText(tr("cue_preview_placeholder"))
            self.frame_captions[key].setText("")
        if message is not None:
            self.status.setText(str(message))
        if not self.runner.is_running():
            self._drop_files()
        self._sync()

    def _drop_files(self):
        workdir, self._workdir = self._workdir, ""
        if workdir:
            try:
                cue_preview.cleanup(workdir)
            except Exception:
                self.engine.log_exception("preview cleanup failed")

    def _cue(self):
        index = self.lineset.selected
        if index is None or index < 0 or index >= len(self.lineset.lines):
            return None
        line = self.lineset.lines[index]
        return (index, float(line.start), float(line.end), str(line.text))

    def _style(self):
        provider = getattr(self, "burn_style_provider", None)
        if callable(provider):
            try:
                burn = provider()
                if burn and burn.get("style"):
                    return burn
            except Exception:
                self.engine.log_exception("burn style for the preview failed")
        family = self.engine.font_for_srt(self.lineset.path) if self.lineset.path else ""
        style = self.engine.burn_style(int(self.settings.get("font_size", 22) or 22),
                                       self.settings.get("font_color", "White"),
                                       self.settings.get("position", "Bottom"),
                                       int(self.settings.get("outline", 2) or 2), family)
        return {"style": style,
                "top": str(self.settings.get("position", "Bottom")).lower() == "top"}

    def _sync(self):
        has_cue = self._cue() is not None
        running = self.runner.is_running()
        self.render_btn.setEnabled(bool(has_cue and self.video) and not running)

    # ---------- رسم ----------
    def render(self):
        if self.runner.is_running():
            return False
        cue = self._cue()
        if cue is None:
            self.clear(tr("cue_preview_no_cue"))
            return False
        if not self.video or not os.path.isfile(self.video):
            self.clear(tr("cue_preview_no_video"))
            return False
        row = cue[0]
        try:
            burn = self._style()
        except Exception as error:
            self.engine.log_exception("preview style failed")
            self.clear(tr("cue_preview_failed") % str(error)[:160])
            return False
        rows = [[float(line.start), float(line.end), str(line.text)]
                for line in self.lineset.lines]
        style, top = burn["style"], bool(burn.get("top"))
        self.clear("")
        self.status.setText(tr("cue_preview_rendering"))
        self._preview_cue = row
        self.busyChanged.emit(True)
        self.runner.start(
            lambda ctx: cue_preview.render(self.video, rows, row, style, top=top,
                                           cancel=ctx.cancel),
            on_error=preview_failure)
        self._sync()
        return True

    def _on_frames(self, result):
        cue = self._cue()
        if not isinstance(result, dict) or cue is None or cue[0] != self._preview_cue:
            # الكارت اتغيّر وهو بيتعرض: الكادرين دول مش بتوعه
            self.clear(tr("cue_preview_cleared"))
            return
        times = list(result.get("times") or [0.0, 0.0])
        shown = {}
        for key in ("start", "end"):
            path = str(result.get(key) or "")
            pixmap = QtGui.QPixmap(path) if path else QtGui.QPixmap()
            if pixmap.isNull():
                self.frame_labels[key].setText(tr("cue_preview_placeholder"))
                continue
            self.frame_labels[key].setPixmap(pixmap.scaled(
                self.frame_labels[key].size(), QtCore.Qt.KeepAspectRatio,
                QtCore.Qt.SmoothTransformation))
            shown[key] = path
        if not shown:
            self.clear(tr("cue_preview_failed") % "")
            return
        self.frame_captions["start"].setText(tr("cue_preview_at_start") % _time_text(times[0]))
        self.frame_captions["end"].setText(tr("cue_preview_at_end") % _time_text(times[1]))
        self._frames = shown
        self._workdir = str(result.get("workdir") or "")
        self.status.setText("%s\n%s" % (tr("cue_preview_for") % (cue[0] + 1,
                                                                _time_text(times[0]),
                                                                _time_text(times[1])),
                                       tr("cue_preview_ok")))
        self._sync()

    def _on_failed(self, message):
        key, _sep, detail = str(message or "").partition("\n")
        text = tr(key) if key else tr("cue_preview_failed")
        if "%s" in text:
            text = text % detail
        self.clear(text)

    def _on_finished(self):
        self.busyChanged.emit(False)
        self._sync()
