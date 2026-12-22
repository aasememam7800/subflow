# -*- coding: utf-8 -*-
"""معاينة الكارت: كادر البداية وكادر النهاية للسطر المختار.

الكادرين بيجاوبوا سؤال مختلف عن معاينة الـ٣٠ ثانية: «السطر ده هيبان إزاي
على الشاشة، في أوله وفي آخره؟» الرسم في خيط لوحده، والواجهة بتفضل شغالة.
"""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from subtitles import DEFAULT_OUTLINE

from . import cue_preview
from .strings import tr
from .widgets import ElidedLabel, button, label
from .worker import TaskRunner


def preview_failure(error):
    """خيط المعاينة: (مفتاح، تفاصيل) في سطر واحد. الـtr بيتنده على الخيط الرئيسي."""
    key = str(getattr(error, "key", "") or "cue_preview_failed")
    detail = str(getattr(error, "detail", "") or error or "")[:200]
    return key + "\n" + detail


def _status_maker(key, args=()):
    """دالة بترجّع نص الحالة باللغة الحالية.

    المفتاح بيفضل مفتاح، والنص الجاهز اللي جاي من بره بيتسيب زي ما هو،
    فالحالة بتتحوّل مع اللغة بدل ما تتجمّد على اللي كانت عليه.
    """
    text = str(key)
    try:
        tr(text)
    except KeyError:
        return lambda: text
    args = tuple(args or ())
    return lambda: tr(text) % args if args else tr(text)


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
        # آخر رسالة بتتخزن كدالة بترجّع النص، مش كنص جاهز: النص المحفوظ
        # كان بيفضل بلغة قديمة بعد تغيير لغة الواجهة.
        self._last_status = None
        self._frame_times = None
        self.runner = TaskRunner(self)
        self.runner.result.connect(self._on_frames)
        self.runner.failed.connect(self._on_failed)
        self.runner.cancelled.connect(lambda: self.clear("cue_preview_cancelled"))
        self.runner.finished.connect(self._on_finished)

        self.setObjectName("Card")
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(4)

        # رأس مطوي: المعاينة بتاخد مساحة الجدول لو فضلت مفتوحة على طول،
        # والاختيار بيتفضل محفوظ للمستخدم بين التشغيلات
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        self.header_btn = QtWidgets.QToolButton()
        self.header_btn.setObjectName("CuePreviewHeader")
        self.header_btn.setCheckable(True)
        self.header_btn.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.header_btn.setArrowType(QtCore.Qt.RightArrow)
        self.header_btn.toggled.connect(self.set_open)
        # الحالة بتتقصّ بـ(…) ومعاها التلميح: على عمود السطور (360) كانت
        # بتفرض 417 بكسل، فالكارت كان بيبقى أوسع من عموده والنص بيتقطع
        # في نص الكلمة. اللفّ كان هيطول الكارت ٥٨ بكسل، والعمود مش فاضي.
        self.summary = ElidedLabel("", QtCore.Qt.ElideRight)
        head.addWidget(self.header_btn, 0)
        head.addWidget(self.summary, 1)
        outer.addLayout(head)

        self.body = QtWidgets.QWidget()
        root = QtWidgets.QHBoxLayout(self.body)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(4)
        self.hint = label("", "Muted", wrap=True)
        self.render_btn = button("", "Mini")
        self.render_btn.clicked.connect(self.render)
        self.status = label("", "Muted", wrap=True)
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

        outer.addWidget(self.body)
        self.retranslate()
        self.clear("cue_preview_idle")
        self.set_open(bool(self.settings.get("preview_open", False)), remember=False)
        self._sync()

    # ---------- نصوص ----------
    def set_open(self, opened, remember=True):
        """فتح/طوي المعاينة، والاختيار بيتحفظ في الإعدادات."""
        opened = bool(opened)
        self.body.setVisible(opened)
        self.header_btn.setChecked(opened)
        self.header_btn.setArrowType(QtCore.Qt.DownArrow if opened else QtCore.Qt.RightArrow)
        self.header_btn.setText(tr("cue_preview"))
        if remember:
            self.settings["preview_open"] = opened
            try:
                self.engine.save_settings(self.settings)
            except Exception:
                self.engine.log_exception("saving the preview state failed")
        self._say_summary()

    def _say_summary(self):
        """وسطر ملخّص في الرأس المطوي: الحالة من غير ما تفتح حاجة."""
        if self.body.isVisible():
            self.summary.setText("")
            return
        self.summary.setText(self._status_text())

    def _status_text(self):
        """النص الحالي للحالة، بيتحسب باللغة اللي عليها الواجهة دلوقتي."""
        if self._last_status is None:
            return tr("cue_preview_idle")
        return str(self._last_status())

    def retranslate(self):
        self.header_btn.setText(tr("cue_preview"))
        self._say_summary()
        self.hint.setText(tr("cue_preview_hint"))
        self.render_btn.setText(tr("cue_preview_render"))
        if self._frames is None and not self.runner.is_running():
            for key in ("start", "end"):
                self.frame_labels[key].setText(tr("cue_preview_placeholder"))
                self.frame_captions[key].setText("")
        elif self._frame_times:
            self.frame_captions["start"].setText(
                tr("cue_preview_at_start") % _time_text(self._frame_times[0]))
            self.frame_captions["end"].setText(
                tr("cue_preview_at_end") % _time_text(self._frame_times[1]))
        if not self.runner.is_running():
            self.status.setText(self._status_text())

    # ---------- حالة ----------
    def set_video(self, path):
        path = str(path or "")
        if path != self.video:
            self.video = path
            self.clear("cue_preview_cleared")

    def set_style_provider(self, provider):
        self.burn_style_provider = provider

    def on_selection_changed(self, _index=None):
        """الكادرين بتوع كارت واحد: أول ما الاختيار يتغيّر بنمسحهم."""
        if self._frames is not None or self.runner.is_running():
            self.clear("cue_preview_cleared")
        else:
            self._sync()

    def clear(self, key=None, args=()):
        """يمسح الكادرين ويحفظ آخر رسالة كمفتاح، عشان تتحوّل مع اللغة."""
        self._frames = None
        self._frame_times = None
        self._preview_cue = -1
        for name in ("start", "end"):
            self.frame_labels[name].clear()
            self.frame_labels[name].setText(tr("cue_preview_placeholder"))
            self.frame_captions[name].setText("")
        if key is not None:
            args = tuple(args or ())
            if not key:
                self._last_status = None
                self.status.setText("")
            else:
                self._last_status = _status_maker(key, args)
                self.status.setText(self._last_status())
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
        # «بدون حدود» (0) اختيار حقيقي في بانل الحرق؛ الغياب لوحده معناه الافتراضي.
        outline = self.settings.get("outline", DEFAULT_OUTLINE)
        if outline in (None, ""):
            outline = DEFAULT_OUTLINE
        style = self.engine.burn_style(int(self.settings.get("font_size", 22) or 22),
                                       self.settings.get("font_color", "White"),
                                       self.settings.get("position", "Bottom"),
                                       int(outline), family)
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
            self.clear("cue_preview_no_cue")
            return False
        if not self.video or not os.path.isfile(self.video):
            self.clear("cue_preview_no_video")
            return False
        row = cue[0]
        try:
            burn = self._style()
        except Exception as error:
            self.engine.log_exception("preview style failed")
            self.clear("cue_preview_failed", (str(error)[:160],))
            return False
        rows = [[float(line.start), float(line.end), str(line.text)]
                for line in self.lineset.lines]
        style, top = burn["style"], bool(burn.get("top"))
        self.clear("")
        self._last_status = lambda: tr("cue_preview_rendering")
        self.status.setText(self._last_status())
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
            self.clear("cue_preview_cleared")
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
            self.clear("cue_preview_failed", ("",))
            return
        self.frame_captions["start"].setText(tr("cue_preview_at_start") % _time_text(times[0]))
        self.frame_captions["end"].setText(tr("cue_preview_at_end") % _time_text(times[1]))
        self._frames = shown
        self._frame_times = (times[0], times[1])
        self._workdir = str(result.get("workdir") or "")

        def status_now(index=cue[0], first=times[0], second=times[1]):
            return "%s\n%s" % (tr("cue_preview_for") % (index + 1, _time_text(first),
                                                        _time_text(second)),
                                tr("cue_preview_ok"))
        self._last_status = status_now
        self.status.setText(status_now())
        self._sync()

    def _on_failed(self, message):
        key, _sep, detail = str(message or "").partition("\n")
        key = key or "cue_preview_failed"
        self.clear(key, (detail,) if "%s" in tr(key) else ())

    def _on_finished(self):
        self.busyChanged.emit(False)
        self._sync()
