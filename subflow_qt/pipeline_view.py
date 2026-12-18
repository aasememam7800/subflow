# -*- coding: utf-8 -*-
"""عرض المراحل: قايمة تحت كل ملف في الطابور، وشريط في النص.

المراحل بتترسم من `Pipeline.snapshot()` — يعني من أحداث المحرك نفسها. مفيش
تقدّم مخترع: اللي شغال بيبان بوقته الفعلي، واللي لسه ما بدأش مكتوب إنه جاي.
"""
from PySide6 import QtCore, QtGui, QtWidgets

from . import bidi, theme
from .stages import COMING, DONE, FAILED, RUNNING, SKIPPED
from .strings import tr
from .widgets import label

OUTPUT_KEYS = {
    "audio": "out_audio",
    "denoised": "out_denoised",
    "vocals": "out_vocals",
    "music": "out_music",
    "clean_video": "out_clean_video",
    "audio_copy": "out_audio_copy",
    "srt": "out_srt",
    "txt": "out_txt",
    "burned": "out_burned",
}

STATE_COLORS = {
    COMING: "#6b7178",
    RUNNING: "#4c8ef7",
    DONE: "#35a085",
    FAILED: "#e0574f",
    SKIPPED: "#8b9299",
}

STATE_MARKS = {COMING: "\u00b7", RUNNING: "\u25cf", DONE: "\u2713", FAILED: "\u2715",
               SKIPPED: "\u2013"}


def _colors():
    return theme.palette(bool(theme.current_dark()))


def stage_line(stage, now=None):
    """سطر واحد: الحالة، الاسم، وقته، ونتيجته بالكلام."""
    color = STATE_COLORS.get(stage["state"], STATE_COLORS[COMING])
    mark = STATE_MARKS.get(stage["state"], "\u00b7")
    bits = ['<span style="color:%s;">%s</span>' % (color, mark),
            '<span style="color:%s;">%s</span>'
            % (_colors()["text"], _escape(stage["title"]).replace(" ", "&nbsp;"))]
    if stage["state"] == RUNNING:
        bits.append('<span style="color:%s;">%s</span>'
                    % (color, bidi.duration(stage["elapsed"])))
    elif stage["state"] in (DONE, FAILED, SKIPPED) and stage.get("elapsed"):
        bits.append('<span style="color:%s;">%s</span>'
                    % (_colors()["muted"], bidi.duration(stage["elapsed"])))
    if stage.get("result"):
        bits.append('<span style="color:%s;">%s</span>'
                    % (_colors()["muted"], _escape(stage["result"])))
    return " ".join(bits)


def strip_html(snapshot, now=None):
    """سطر مضغوط للمراحل: بيرسم كل المراحل في سطر واحد بيلف لو المساحة ضاقت."""
    parts = []
    for stage in snapshot:
        color = STATE_COLORS.get(stage["state"], STATE_COLORS[COMING])
        mark = STATE_MARKS.get(stage["state"], "\u00b7")
        # اسم المرحلة ما يتقسمش على سطرين: «Burn in» كان بيسيب «in» لوحدها
        text = _escape(stage["title"]).replace(" ", "&nbsp;")
        if stage["state"] == RUNNING:
            text = "%s %s" % (text, bidi.duration(stage["elapsed"]))
        parts.append('<span style="color:%s;">%s</span> <span style="color:%s;">%s</span>'
                     % (color, mark, _colors()["text"] if stage["state"] != COMING
                        else _colors()["muted"], text))
    return "  \u00b7  ".join(parts)


def _escape(text):
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def outputs_html(outputs):
    """المخارج كروابط: الضغط على أي واحد بيفتح الملف نفسه."""
    parts = []
    for item in outputs or []:
        label_text = "%s \u00b7 %s" % (output_label(item["kind"]), bidi.filename(item["path"]))
        parts.append('<a href="%s" style="color:%s; text-decoration:none;">%s</a>'
                     % (_escape(item["path"]), _colors()["text"], _escape(label_text)))
    return "  \u00b7  ".join(parts)


def output_label(kind):
    return tr(OUTPUT_KEYS.get(kind, kind))


def _width_ignored(widget):
    """ياخد أي عرض ييجي، ويسيب الارتفاع يتحسب من اللف.

    setSizePolicy(Ignored, Preferred) بيمسح علامة heightForWidth اللي QLabel
    بيحطها لما يلف، فالجداول كانت بتدي الليبل ارتفاع سطر واحد بس وآخر سطر
    مرحلة يتقص. بنغيّر العرض بس ونسيب العلامة زي ما هي.
    """
    policy = widget.sizePolicy()
    policy.setHorizontalPolicy(QtWidgets.QSizePolicy.Ignored)
    policy.setVerticalPolicy(QtWidgets.QSizePolicy.Preferred)
    widget.setSizePolicy(policy)


class StageList(QtWidgets.QWidget):
    """قايمة المراحل والمخارج تحت الملف في الطابور."""

    openRequested = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StageList")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        self.setMinimumWidth(0)
        _width_ignored(self)
        self.title = label("", "StageTitle")
        self.rows = QtWidgets.QLabel()
        self.rows.setTextFormat(QtCore.Qt.RichText)
        self.rows.setWordWrap(True)
        self.rows.setMinimumWidth(0)
        _width_ignored(self.rows)
        self.rows.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignTop)
        self.outputs_title = label("", "StageTitle")
        self.outputs = QtWidgets.QLabel()
        self.outputs.setTextFormat(QtCore.Qt.RichText)
        self.outputs.setWordWrap(True)
        self.outputs.setMinimumWidth(0)
        _width_ignored(self.outputs)
        self.outputs.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignTop)
        self.outputs.linkActivated.connect(self.openRequested.emit)
        layout.addWidget(self.title)
        layout.addWidget(self.rows)
        layout.addWidget(self.outputs_title)
        layout.addWidget(self.outputs)
        self.retranslate()

    def retranslate(self):
        self.title.setText(tr("stages_word"))
        self.outputs_title.setText(tr("outputs_word"))

    def refresh(self, entry):
        snapshot = entry.pipeline.snapshot()
        self.rows.setText("<br>".join(stage_line(stage) for stage in snapshot))
        self.rows.setVisible(bool(snapshot))
        self.title.setVisible(bool(snapshot))
        outputs = list(getattr(entry, "outputs", []) or [])
        self.outputs.setText(outputs_html(outputs))
        self.outputs.setToolTip(tr("open_word"))
        self.outputs_title.setVisible(bool(outputs))
        self.outputs.setVisible(bool(outputs))


class PipelineStrip(QtWidgets.QWidget):
    """شريط المراحل في النص: سطر مضغوط + مخارج الملف بزرار فتح لكل واحد."""

    openRequested = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PipelineStrip")
        self.entry = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.title = label("", "StageTitle")
        self.line = label("", "StageLine")
        self.line.setTextFormat(QtCore.Qt.RichText)
        # سطر المراحل بيلف على سطر تاني بدل ما يقطع «Translate» عند ١٠٦٠
        self.line.setWordWrap(True)
        self.line.setMinimumHeight(17)
        self.line.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignTop)
        self.title.setFixedHeight(16)
        self.outputs = QtWidgets.QLabel()
        self.outputs.setTextFormat(QtCore.Qt.RichText)
        self.outputs.setWordWrap(True)
        self.outputs.setMinimumWidth(0)
        _width_ignored(self.outputs)
        self.outputs.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignTop)
        self.outputs.linkActivated.connect(self.openRequested.emit)
        self.outputs.setFixedHeight(20)
        self.outputs.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignVCenter)
        layout.addWidget(self.title)
        layout.addWidget(self.line)
        layout.addWidget(self.outputs)
        # الارتفاع من محتواه: ٧٨ الثابت كانت بتسيب فراغ فوق وتحت، ولو المراحل
        # لفّت سطر زيادة السطر الأخير بيتقص.
        self.setMinimumHeight(self.sizeHint().height())
        self.setMinimumWidth(0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.retranslate()

    def retranslate(self):
        self.title.setText(tr("stages_word"))
        if self.entry is not None:
            self.refresh(self.entry)

    def refresh(self, entry):
        self.entry = entry
        snapshot = entry.pipeline.snapshot() if entry is not None else []
        self.line.setText(strip_html(snapshot))
        self.setVisible(bool(snapshot))
        outputs = list(getattr(entry, "outputs", []) or []) if entry is not None else []
        self.outputs.setText(outputs_html(outputs))
        self.outputs.setToolTip(tr("open_word"))
        self.outputs.setVisible(bool(outputs))
        # الارتفاع بيتحسب كل ما المراحل تتغيّر: الشريط بيتبني مرة، والمراحل
        # بتزيد وتقل بعد كده (حرق يدوي، ترجمة، مرحلة بتتخطى).
        self.setMinimumHeight(self.layout().sizeHint().height())
