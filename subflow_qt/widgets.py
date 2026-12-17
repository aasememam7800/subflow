# -*- coding: utf-8 -*-
import os

from PySide6 import QtCore, QtGui, QtWidgets

from .strings import tr


def card(layout_cls=QtWidgets.QVBoxLayout, margins=(18, 16, 18, 16), spacing=10):
    frame = QtWidgets.QFrame()
    frame.setObjectName("Card")
    layout = layout_cls(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return frame, layout


# العناوين بتلفّ دايمًا: على 200% والنص العربي الطويل كانت بتتقطع من الآخر.
WRAPPING_NAMES = ("H1", "H2", "DropTitle")


def label(text="", name=None, wrap=None):
    widget = QtWidgets.QLabel(text)
    if name:
        widget.setObjectName(name)
    if wrap is None:
        wrap = name in WRAPPING_NAMES
    widget.setWordWrap(bool(wrap))
    return widget


def button(text, name="Ghost"):
    widget = QtWidgets.QPushButton(text)
    widget.setObjectName(name)
    widget.setCursor(QtCore.Qt.PointingHandCursor)
    return widget


class DropZone(QtWidgets.QFrame):
    """مربع رمي الملفات: بيقبل ملفات وفولدرات بالسحب، وبالضغط بيفتح اختيار ملفات."""

    pathsDropped = QtCore.Signal(list)
    clicked = QtCore.Signal()

    def __init__(self, title="", hint=""):
        super().__init__()
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setAlignment(QtCore.Qt.AlignCenter)
        layout.setSpacing(6)
        self.title = label(title, "DropTitle")
        self.title.setAlignment(QtCore.Qt.AlignCenter)
        self.hint = label(hint, "Muted")
        self.hint.setAlignment(QtCore.Qt.AlignCenter)
        # نتيجة آخر رمي، جوه المربع نفسه: المستخدم بيبص على المربع اللي رمى
        # فيه، مش على قايمة تحته ولا على سطر حالة في آخر الصفحة.
        self.result = label("", "DropResult")
        self.result.setAlignment(QtCore.Qt.AlignCenter)
        self.result.setWordWrap(True)
        self.result.hide()
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        layout.addWidget(self.result)
        self._hover(False)

    def set_texts(self, title, hint):
        self.title.setText(title)
        self.hint.setText(hint)

    def _hover(self, on):
        self.setProperty("hover", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def _state(self, state):
        """حالة المربع للستايل: "ok" بعد رمي ناجح، "error" بعد رفض."""
        self.setProperty("state", state or "")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def show_result(self, text, ok=True):
        """نتيجة الرمي تظهر جوه المربع، ومعاها لون: نجاح أو رفض."""
        self.result.setText(str(text or ""))
        self.result.setVisible(bool(str(text or "").strip()))
        self._state("ok" if ok else "error")

    def clear_result(self):
        self.result.setText("")
        self.result.hide()
        self._state("")

    def dragEnterEvent(self, event):
        if self.isEnabled() and event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._hover(True)
            # المربع يقول إنه هيقبل: مش بس لون الحدود بيتغير.
            self._idle_hint = self.hint.text()
            self.hint.setText(tr("drop_release"))
            self._state("ok")
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._hover(False)
        self.hint.setText(getattr(self, "_idle_hint", self.hint.text()))
        # نتيجة سابقة بتفضل معروضة؛ الحالة بترجع زي ما كانت.
        self._state("ok" if self.result.isVisible() and self.result.text() else "")

    def dropEvent(self, event):
        self._hover(False)
        self.hint.setText(getattr(self, "_idle_hint", self.hint.text()))
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.pathsDropped.emit(paths)
        else:
            # رمي حاجة مش ملف من الجهاز (نص أو لينك): بنقولها بدل ما نسكت.
            event.ignore()
            self.show_result(tr("no_valid"), ok=False)

    def mouseReleaseEvent(self, event):
        if self.isEnabled() and event.button() == QtCore.Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class ElidedLabel(QtWidgets.QLabel):
    """لابل بيقصّ النص من النص (…) بدل ما يكبّر النافذة لو المسار طويل."""

    def __init__(self, text=""):
        super().__init__(text)
        self._full = text
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(40)

    def setText(self, text):
        self._full = text
        self.setToolTip(text)
        super().setText("")
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setPen(self.palette().color(QtGui.QPalette.WindowText))
        shown = self.fontMetrics().elidedText(self._full, QtCore.Qt.ElideMiddle, max(10, self.width()))
        painter.drawText(self.rect(), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeading, shown)


class PathPicker(QtWidgets.QFrame):
    """صندوق اختيار ملف واحد: سحب وإفلات أو زرار. بيعرض اسم الملف بعد الاختيار."""

    pathChanged = QtCore.Signal(str)

    def __init__(self, exts):
        super().__init__()
        self.exts = tuple(e.lower() for e in exts)
        self._path = ""
        self._hint = ""
        self._dialog_title = ""
        self.setObjectName("Picker")
        self.setAcceptDrops(True)
        self.setMinimumHeight(58)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 10, 8)
        layout.setSpacing(10)
        self.text = ElidedLabel("")
        self.button = button("")
        self.button.clicked.connect(self.browse)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.button)
        self._refresh()

    def set_texts(self, hint, button_text, dialog_title):
        self._hint, self._dialog_title = hint, dialog_title
        self.button.setText(button_text)
        self._refresh()

    def path(self):
        return self._path

    def set_path(self, path):
        path = os.path.abspath(path) if path else ""
        if path and (not os.path.isfile(path) or not path.lower().endswith(self.exts)):
            return False
        self._path = path
        self._refresh()
        self.pathChanged.emit(self._path)
        return True

    def show_path(self, path):
        """يعرض مسار من غير ما يطلق pathChanged.

        بيستخدمه المحرر بعد «حفظ باسم»: الملف بقى موجود والاسم الظاهر لازم
        يتغيّر، من غير ما الجدول يتقرا من القرص تاني والتراجع يتضيّع.
        """
        path = os.path.abspath(path) if path else ""
        self._path = path
        self._refresh()
        return True

    def clear(self):
        self.set_path("")

    def _refresh(self):
        # اسم الملف بس (المسار الكامل في الـtooltip)، ومعزول LTR عشان الاسم العربي المختلط ما يتلخبطش
        shown = "\u2066%s\u2069" % os.path.basename(self._path) if self._path else self._hint
        self.text.setText(shown)
        self.text.setToolTip(self._path)
        self.setProperty("filled", "true" if self._path else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def browse(self):
        pattern = " ".join("*" + e for e in self.exts)
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, self._dialog_title, "",
                                                        "%s (%s)" % (self._dialog_title, pattern))
        if path:
            self.set_path(path)

    def _hover(self, on):
        self.setProperty("hover", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event):
        if self.isEnabled() and event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._hover(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._hover(False)

    def dropEvent(self, event):
        self._hover(False)
        for url in event.mimeData().urls():
            if url.isLocalFile() and self.set_path(url.toLocalFile()):
                event.acceptProposedAction()
                return


class StylePreview(QtWidgets.QWidget):
    """معاينة حيّة لشكل الترجمة (نفس مقياس libass: الارتفاع 288، هامش 30)."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(150)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self.text = "Subtitles"
        self.size, self.color, self.position, self.outline, self.family = 22, "#FFFFFF", "Bottom", 2, "Segoe UI"

    def set_style(self, size, color, position, outline, family, text=None):
        self.size, self.color, self.position = int(size), color, position
        self.outline, self.family = int(outline), family or "Segoe UI"
        if text is not None:
            self.text = text
        self.update()

    def heightForWidth(self, width):
        return int(width * 9 / 16)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        rect = QtCore.QRectF(self.rect())
        clip = QtGui.QPainterPath()
        clip.addRoundedRect(rect, 12, 12)
        painter.setClipPath(clip)
        grad = QtGui.QLinearGradient(0, 0, rect.width(), rect.height())
        grad.setColorAt(0, QtGui.QColor("#3a4150"))
        grad.setColorAt(1, QtGui.QColor("#15181d"))
        painter.fillRect(rect, grad)
        scale = rect.height() / 288.0
        font = QtGui.QFont(self.family)
        font.setPixelSize(max(8, int(self.size * scale)))
        metrics = QtGui.QFontMetricsF(font)
        x = (rect.width() - metrics.horizontalAdvance(self.text)) / 2
        if str(self.position).lower() == "top":
            y = 30 * scale + metrics.ascent()
        else:
            y = rect.height() - 30 * scale - metrics.descent()
        path = QtGui.QPainterPath()
        path.addText(x, y, font, self.text)
        if self.outline > 0:
            pen = QtGui.QPen(QtGui.QColor("#000000"), self.outline * 2 * scale,
                             QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin)
            painter.strokePath(path, pen)
        painter.fillPath(path, QtGui.QColor(self.color))


class SliderField(QtWidgets.QWidget):
    """سلايدر + رقم بجانبه (بدل spinbox). نفس واجهة QSpinBox: value/setValue/valueChanged."""

    valueChanged = QtCore.Signal(int)

    def __init__(self, low, high):
        super().__init__()
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.slider.setRange(low, high)
        self.number = QtWidgets.QLabel(str(low))
        self.number.setMinimumWidth(28)
        self.number.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.number)
        self.slider.valueChanged.connect(self._changed)

    def _changed(self, value):
        self.number.setText(str(value))
        self.valueChanged.emit(int(value))

    def value(self):
        return int(self.slider.value())

    def setValue(self, value):
        self.slider.setValue(int(value))
        self.number.setText(str(self.slider.value()))
