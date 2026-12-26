# -*- coding: utf-8 -*-
"""قايمة السطور في النص: تايم كود SRT، النص، ونقطة ثقة بلون من غير رقم.

التعديل بيحصل في مكانه جوه الصف: المؤشر جوه النص، Enter بيحفظ، Ctrl+Z بيرجّع،
والحفظ بيمشي لوحده — مفيش زرار حفظ في التصميم الجديد.
الصف المختار بيتلوّن هو نفسه، وبيتلوّن معاه مكانه في الموجة وبانل التفاصيل،
فالتلاتة بيتقروا كأنهم حاجة واحدة.
"""
from PySide6 import QtCore, QtGui, QtWidgets

from . import bidi, theme
from .state import LOW_CONFIDENCE
from .strings import edited_count, tr
from .widgets import button, label

ROW_HEIGHT = 46
# الصف المختار بيكبر لو السطر لفّ: الرقم ده حد أدنى، مش ارتفاع ثابت.
SELECTED_HEIGHT = 58
SELECTED_PAD_TOP = 8
SELECTED_PAD_BOTTOM = 10
# مساحة فاضية تحت آخر صف: الصفوف ما تلزقش في آخر الإطار، عشان ما تبانش مقطوعة.
ROW_GAP = 12
ROW_INSET = 4
CHIP_WIDTH = 44
CONFIDENCE_DOT = 14
TIME_WIDTH = 112
INDEX_WIDTH = 34

LEVEL_COLORS = {
    "good": ("#123a2b", "#4ade9b", "#1e6b4c"),
    "medium": ("#3a2e12", "#e8bb63", "#6b5320"),
    "bad": ("#3a1a1a", "#f08a83", "#6b2b2b"),
}


def _colors():
    return theme.palette(bool(theme.current_dark()))


class LinesModel(QtCore.QAbstractListModel):
    """موديل بسيط فوق LineSet: العرض بيتغير من غير ما نعيد بناء القايمة."""

    def __init__(self, lineset, parent=None):
        super().__init__(parent)
        self.lineset = lineset
        self.visible = []
        self.filter = "all"
        self.refresh()

    def refresh(self):
        self.beginResetModel()
        self.visible = self.lineset.filtered(self.filter)
        self.endResetModel()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.visible)

    def source_index(self, row):
        if 0 <= row < len(self.visible):
            return self.visible[row]
        return -1

    def row_for_source(self, index):
        try:
            return self.visible.index(index)
        except ValueError:
            return -1

    def line(self, row):
        return self.lineset.at(self.source_index(row))

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        line = self.line(index.row())
        if line is None:
            return None
        if role == QtCore.Qt.DisplayRole:
            return line.text
        if role == QtCore.Qt.EditRole:
            return line.text
        if role == QtCore.Qt.UserRole:
            return self.source_index(index.row())
        return None

    def flags(self, index):
        if not index.isValid():
            return QtCore.Qt.NoItemFlags
        return QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEditable

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        if not index.isValid() or role != QtCore.Qt.EditRole:
            return False
        source = self.source_index(index.row())
        changed = self.lineset.set_text(source, value)
        if changed:
            self.dataChanged.emit(index, index, [QtCore.Qt.DisplayRole, QtCore.Qt.EditRole])
        return changed


class LineDelegate(QtWidgets.QStyledItemDelegate):
    """رسم الصف: تايم كود معزول LTR بأرقام جدولية، نص، ونقطة ثقة."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    # ---------- قياس ----------
    def _text_width(self, option):
        """عرض خانة النص، بنفس حساب paint."""
        view = getattr(self.panel, "view", None)
        width = option.rect.width()
        if view is not None and view.viewport().width() > 0:
            width = view.viewport().width()
        return max(80, width - 4 - 12 - INDEX_WIDTH - TIME_WIDTH - 16)

    @staticmethod
    def _wrap_flags(rtl):
        return (int(QtCore.Qt.AlignRight if rtl else QtCore.Qt.AlignLeft)
                | int(QtCore.Qt.AlignTop) | int(QtCore.Qt.TextWordWrap))

    @staticmethod
    def _drawn(text, row_rtl):
        """النص جاهز للرسم: معزول لو اتجاهه مختلف عن اتجاه الصف.

        من غير العزل ده، علامة القصّ (…) في سطر إنجليزي جوه واجهة عربي بتطلع
        على الشمال، لأن القوس البصري للفقرة عربي — فبتقرا كأن الكلام اتقطع من
        أوله وهو مقطوع من آخره.
        """
        text = str(text or "")
        own = bidi.is_rtl(text)
        if own is not None and bool(own) != bool(row_rtl):
            return bidi.isolate(text)
        return text

    def wrapped_height(self, text, width, rtl):
        metrics = QtGui.QFontMetrics(bidi.ui_font(14))
        box = metrics.boundingRect(QtCore.QRect(0, 0, int(width), 10000),
                                   self._wrap_flags(rtl), str(text or ""))
        return box.height()

    def selected_height(self, option, index):
        """ارتفاع الصف المختار: السطر كامل ملفوف، من غير قصّ."""
        line = self.panel.model.line(index.row())
        text = str(getattr(line, "text", "") or "")
        row_rtl = option.direction == QtCore.Qt.RightToLeft
        height = self.wrapped_height(
            self._drawn(text, row_rtl), self._text_width(option),
            bidi.text_direction(text, row_rtl))
        return max(SELECTED_HEIGHT, SELECTED_PAD_TOP + height + SELECTED_PAD_BOTTOM)

    def sizeHint(self, option, index):
        if index.row() == self.panel.selected_row():
            return QtCore.QSize(200, self.selected_height(option, index))
        return QtCore.QSize(200, ROW_HEIGHT)

    def paint(self, painter, option, index):
        line = self.panel.model.line(index.row())
        if line is None:
            return
        colors = _colors()
        # اتجاهين مش واحد: ترتيب الصف (الرقم والتايم كود) بيمشي مع الواجهة،
        # والنص نفسه بيمشي مع لغته. سطر عربي في واجهة إنجليزي بيتقري من اليمين،
        # وسطر إنجليزي في واجهة عربي بيتقري من الشمال — وإلا السطر التاني من
        # نص ملفوف بيطلع على الجهة الغلط ويبان كأن كلمة اتقطعت.
        rtl = option.direction == QtCore.Qt.RightToLeft
        text_rtl = bidi.text_direction(line.text, rtl)
        rect = option.rect.adjusted(2, 1, -2, -1)
        selected = index.row() == self.panel.selected_row()
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)

        if selected:
            # اللون من الـpalette: النص بيتلون بـ$text، فخلفية ثابتة غامقة في
            # الثيم الفاتح بتخلي السطر المحدد هو السطر اللي مش مقروء.
            painter.setBrush(QtGui.QColor(colors.get("row_selected", "#cfe9e1")))
            painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("row_selected_border", "#2f6fed")), 1))
            painter.drawRoundedRect(QtCore.QRectF(rect), 9, 9)
        elif option.state & QtWidgets.QStyle.State_MouseOver:
            painter.setBrush(QtGui.QColor(colors.get("row_hover_row", "#efece8")))
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawRoundedRect(QtCore.QRectF(rect), 9, 9)

        # ترتيب الصف زي التصميم (من بداية السطر في العربي): رقم السطر، النص،
        # التايم كود، ونقطة الثقة في آخر السطر.
        inner = rect.adjusted(6, 0, -6, 0)
        chip_rect = QtCore.QRect(inner.left() if rtl else inner.right() - CHIP_WIDTH,
                                 inner.top() + 11, CHIP_WIDTH, 22)
        time_left = (inner.left() + CHIP_WIDTH + 8) if rtl else (inner.right() - TIME_WIDTH)
        time_rect = QtCore.QRect(time_left, inner.top() + 3, TIME_WIDTH, 38)
        index_left = (inner.right() - INDEX_WIDTH) if rtl else inner.left()
        index_rect = QtCore.QRect(index_left, inner.top(), INDEX_WIDTH, 38)
        text_left = time_rect.right() + 8 if rtl else index_rect.right() + 8
        text_right = index_rect.left() - 8 if rtl else time_rect.left() - 8
        text_rect = QtCore.QRect(text_left, inner.top(), max(20, text_right - text_left), 38)

        # قفل صغير على السطر اللي المستخدم كتبه: المحرك مش بيكتب فوقه
        if self.panel.lineset.is_protected(self.panel.model.source_index(index.row())):
            lock = QtCore.QRect(index_rect.left() + (index_rect.width() - 14) // 2,
                                index_rect.bottom() - 12, 14, 12)
            painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("accent", "#2f6fed")), 1.6))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawArc(lock.adjusted(2, 0, -2, -6), 0, 180 * 16)
            painter.setBrush(QtGui.QColor(colors.get("accent", "#2f6fed")))
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawRoundedRect(lock.adjusted(0, 5, 0, 0), 2, 2)

        # رقم السطر
        painter.setFont(bidi.ui_font(13))
        painter.setPen(QtGui.QColor(colors["muted"]))
        align_index = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter if rtl else QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter
        source = self.panel.model.source_index(index.row())
        painter.drawText(index_rect, align_index, bidi.isolate(str(source + 1)))

        # التايم كود: سطرين (بداية/نهاية) في مقطع LTR معزول
        painter.setFont(bidi.mono_font(13))
        painter.setPen(QtGui.QColor(colors["muted"]))
        align = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter if rtl else QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter
        painter.drawText(QtCore.QRect(time_rect.left(), time_rect.top(), time_rect.width(), 19),
                         align, bidi.srt_stamp(line.start))
        painter.drawText(QtCore.QRect(time_rect.left(), time_rect.top() + 19, time_rect.width(), 19),
                         align, bidi.srt_stamp(line.end))

        # الثقة: نقطة بلون بس، من غير رقم.
        # القيمة اللي جاية من المحرك مش معايَرة، فأي رقم بيتقري كأنه حكم دقيق
        # وهو مش كده؛ اللون بيفضل يقول «السطر ده محتاج مراجعة»، والعدّادات فوق
        # بتفضل تعد السطور الضعيفة، والسطر المتعلّم بيفضل متعلّم.
        level = line.level
        if level:
            _background, foreground, border = LEVEL_COLORS[level]
            painter.setBrush(QtGui.QColor(foreground))
            painter.setPen(QtGui.QPen(QtGui.QColor(border), 1))
            painter.drawEllipse(QtCore.QRectF(chip_rect.center().x() - CONFIDENCE_DOT / 2.0,
                                              chip_rect.center().y() - CONFIDENCE_DOT / 2.0,
                                              CONFIDENCE_DOT, CONFIDENCE_DOT))
        if line.flagged:
            flag_rect = QtCore.QRect(chip_rect.left(), chip_rect.top() - 2, 12, 12)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor("#d9a13b"))
            painter.drawEllipse(flag_rect)

        # النص: الصف المختار بيلفّ ويوري السطر كامل، والباقي سطر واحد بيتقصّ.
        # السطر اللي بتختاره هو السطر اللي لازم تقدر تقراه من غير أداة تانية.
        painter.setFont(bidi.ui_font(14))
        painter.setPen(QtGui.QColor(colors["text"]))
        metrics = painter.fontMetrics()
        text_align = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter if text_rtl else \
            QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter
        if selected:
            body = QtCore.QRect(text_rect.left(), inner.top() + SELECTED_PAD_TOP,
                                text_rect.width(),
                                max(20, rect.height() - SELECTED_PAD_TOP - SELECTED_PAD_BOTTOM))
            painter.drawText(body, self._wrap_flags(text_rtl), self._drawn(line.text, rtl))
        else:
            # ElideRight بيسيب بداية السطر المنطقية ظاهرة في اللغتين
            text = metrics.elidedText(line.text, QtCore.Qt.ElideRight, text_rect.width())
            painter.drawText(text_rect, text_align, self._drawn(text, rtl))
        painter.restore()

    def helpEvent(self, event, view, option, index):
        """التلميح بيوري السطر كامل.

        القايمة بتقصّ النص بـ(…)، ومفيش مكان تاني على الشاشة تشوف فيه
        السطر كامل من غير ما تفتح محرر — فالتلميح هو المكان ده.
        """
        if event.type() == QtCore.QEvent.ToolTip and index is not None and index.isValid():
            line = self.panel.model.line(index.row())
            if line is not None and str(getattr(line, "text", "") or "").strip():
                text = line.text
                # التلميح بيحمل نص الاختصار بدل شريط ثابت جوه الصف: الشريط كان
                # بياكل تلت الصف المختار عشان يقول حاجة بتتقال مرة واحدة.
                if index.row() == self.panel.selected_row():
                    text = "%s\n\n%s" % (text, tr("inline_hint"))
                QtWidgets.QToolTip.showText(event.globalPos(), text, view)
                return True
        return super().helpEvent(event, view, option, index)

    # ---------- التعديل في مكانه ----------
    def createEditor(self, parent, option, index):
        editor = QtWidgets.QLineEdit(parent)
        editor.setObjectName("InlineEdit")
        line = self.panel.model.line(index.row())
        text_rtl = bidi.text_direction(getattr(line, "text", ""),
                                      option.direction == QtCore.Qt.RightToLeft)
        editor.setAlignment(QtCore.Qt.AlignRight if text_rtl else QtCore.Qt.AlignLeft)
        editor.setFont(bidi.ui_font(14))
        return editor

    def setEditorData(self, editor, index):
        line = self.panel.model.line(index.row())
        if line is not None:
            editor.setText(line.text)
            editor.selectAll()

    def setModelData(self, editor, model, index):
        text = editor.text().strip()
        if text:
            model.setData(index, text, QtCore.Qt.EditRole)

    def updateEditorGeometry(self, editor, option, index):
        rect = option.rect
        rtl = option.direction == QtCore.Qt.RightToLeft
        left = rect.left() + CHIP_WIDTH + 10 if rtl else rect.left() + TIME_WIDTH + 8
        right = rect.right() - TIME_WIDTH - 8 if rtl else rect.right() - CHIP_WIDTH - 10
        editor.setGeometry(QtCore.QRect(left, rect.top() + 6, max(60, right - left), 30))


class LinesView(QtWidgets.QListView):
    """القايمة نفسها. Enter بيحفظ، Esc بيلغي، والاختيار بيزوّد للـwaveform."""

    activated = QtCore.Signal(float)      # بداية السطر المختار (للتنقّل في الفيديو)

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setObjectName("LinesView")
        self.setUniformItemSizes(False)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.setEditTriggers(QtWidgets.QAbstractItemView.SelectedClicked
                             | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.setMouseTracking(True)

    def flush_layout(self):
        """أحجام الصفوف تتحدّث فورًا بدل ما تستنى مؤقت التخطيط.

        الصف المختار بارتفاع مختلف عن الباقي، والـview بيكاش الارتفاعات؛ من غير
        الفلاش ده، الصفوف بتترسم فوق بعضها في أول دورة بعد أي تغيير في الاختيار.
        """
        try:
            self.executeDelayedItemsLayout()
        except AttributeError:                        # pragma: no cover
            self.doItemsLayout()

    def keyPressEvent(self, event):
        if event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            index = self.currentIndex()
            if index.isValid() and self.state() != QtWidgets.QAbstractItemView.EditingState:
                self.edit(index)
                return
        if event.key() == QtCore.Qt.Key_Space:
            line = self.panel.model.line(self.currentIndex().row())
            if line is not None:
                self.activated.emit(line.start)
                return
        super().keyPressEvent(event)


class FilterChips(QtWidgets.QWidget):
    """شيبس الفلتر: الكل، منخفض الثقة، متعلّق — مع العدّادات الحقيقية."""

    changed = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.mode = "all"
        # صف بيلف: الشيبس كانت بتفرض ٤٩٥ بكسل على عمود السطور
        layout = FlowLayout(self, spacing=6)
        self.buttons = {}
        for key in ("all", "low", "flagged"):
            chip = QtWidgets.QPushButton()
            chip.setObjectName("FilterChip")
            chip.setCheckable(True)
            chip.setCursor(QtCore.Qt.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, k=key: self.select(k))
            layout.addWidget(chip)
            self.buttons[key] = chip
        self.buttons["all"].setChecked(True)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Minimum)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        layout = self.layout()
        return layout.heightForWidth(width) if layout is not None else -1

    def select(self, mode):
        self.mode = mode
        for key, chip in self.buttons.items():
            chip.setChecked(key == mode)
        self.changed.emit(mode)

    def retranslate(self, counts):
        self.buttons["all"].setText(tr("filter_all"))
        self.buttons["low"].setText(tr("filter_low") % int(counts.get("low", 0)))
        self.buttons["flagged"].setText(tr("filter_flagged") % int(counts.get("flagged", 0)))


class FlowLayout(QtWidgets.QLayout):
    """صف بيلف على سطر تاني لما المكان ما يكفيش، بدل ما يقطع آخر زرار."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return QtCore.Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._layout(QtCore.QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, apply=True)

    def sizeHint(self):
        """صف واحد: مجموع عرض العناصر. الحد الأدنى هو أوسع عنصر لوحده.

        لما كان sizeHint بيرجّع أوسع عنصر، الودجت كان بياخد عرض شيب واحد
        والباقي بيتحط بره حدوده — الشيبس اختفت.
        """
        margins = self.contentsMargins()
        width, height = 0, 0
        for item in self._items:
            hint = item.sizeHint()
            width += hint.width() + self._spacing
            height = max(height, hint.height())
        if self._items:
            width -= self._spacing
        return QtCore.QSize(width + margins.left() + margins.right(),
                            height + margins.top() + margins.bottom())

    def minimumSize(self):
        size = QtCore.QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QtCore.QSize(margins.left() + margins.right(),
                                   margins.top() + margins.bottom())

    def _layout(self, rect, apply):
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, line_height = area.x(), area.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and line_height > 0:
                x = area.x()
                y = y + line_height + self._spacing
                line_height = 0
            if apply:
                item.setGeometry(QtCore.QRect(QtCore.QPoint(x, y), hint))
            x = x + hint.width() + self._spacing
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class MoreButton(QtWidgets.QPushButton):
    """«المزيد»: نفس شكل أزرار الشريط، والسهم هو اللي بيقول إنها قايمة.

    السهم بيترسم بالإيد زي زرار طي المراحل في الطابور: خطوط ويندوز مش كلها
    فيها ▾، وكان بيطلع مربع فاضي. والسهم لوحده هو اللي بيفرّق الزرار عن
    الأزرار اللي جنبه، مش لون تاني ولا خلفية تانية.
    """

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setObjectName("Mini")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        # مساحة للسهم في الجهة اللي السهم فيها. في العربي السهم على الشمال،
        # والحشو على اليمين كان بيسيب السهم فوق أول حرف.
        self._place_the_arrow()

    def _place_the_arrow(self):
        """السهم في الجهة اللي النص بيبدأ منها، والحشو في الجهة التانية."""
        rtl = self.layoutDirection() == QtCore.Qt.RightToLeft
        self.setStyleSheet("padding-left: 20px;" if rtl else "padding-right: 20px;")

    def changeEvent(self, event):
        if event.type() == QtCore.QEvent.LayoutDirectionChange:
            self._place_the_arrow()
        super().changeEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setPen(QtGui.QPen(self.palette().color(QtGui.QPalette.ButtonText), 1.6,
                                  QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
        rtl = self.layoutDirection() == QtCore.Qt.RightToLeft
        cx, cy = (11.0 if rtl else self.width() - 11.0), self.height() / 2.0
        half_w, half_h = 3.4, 1.8
        painter.drawPolyline([QtCore.QPointF(cx - half_w, cy - half_h),
                              QtCore.QPointF(cx, cy + half_h),
                              QtCore.QPointF(cx + half_w, cy - half_h)])


class LinesPanel(QtWidgets.QWidget):
    """العمود الأوسط: العنوان، الفلتر، القايمة، وشريط اللي اتغيّر."""

    seekRequested = QtCore.Signal(float)
    undoRequested = QtCore.Signal()
    redoRequested = QtCore.Signal()
    syncRequested = QtCore.Signal()
    tidyRequested = QtCore.Signal()
    checkRequested = QtCore.Signal()

    def __init__(self, lineset, parent=None):
        super().__init__(parent)
        self.lineset = lineset
        self.setObjectName("LinesPanel")
        self.model = LinesModel(lineset, self)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(8)
        self.title = label("", "PanelTitle")
        self.counts = label("", "PanelCount")
        # سطر الحماية: كام سطر مقفول، وكام سطر أصله اتغيّر بعد القفل
        self.protection = label("", "Hint")
        self.protection.setWordWrap(True)
        head.addWidget(self.title)
        head.addWidget(self.counts)
        head.addStretch(1)
        self.undo_btn = button("", "Mini")
        self.redo_btn = button("", "Mini")
        self.undo_btn.clicked.connect(self.undoRequested.emit)
        self.redo_btn.clicked.connect(self.redoRequested.emit)
        head.addWidget(self.undo_btn)
        head.addWidget(self.redo_btn)
        root.addLayout(head)
        # سطر الحماية تحت العنوان: في نفس الصف كان بيزحم العدّادين
        # ويغطي عليهم في العرض الضيق.
        root.addWidget(self.protection)

        self.filters = FilterChips()
        self.filters.changed.connect(self.set_filter)
        root.addWidget(self.filters, 0, QtCore.Qt.AlignRight if self._rtl() else QtCore.Qt.AlignLeft)

        root.addLayout(self._build_tools())
        root.addWidget(self._build_shift_row())
        root.addWidget(self._build_find_row())

        self.view = LinesView(self)
        self.view.setModel(self.model)
        self.view.setItemDelegate(LineDelegate(self))
        self.view.activated.connect(self.seekRequested.emit)
        self.view.selectionModel().currentChanged.connect(self._on_current)
        self.view.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._open_menu)
        root.addWidget(self.view, 1)
        self._bind_editor_keys()

        # معاينة الكارت: كادر البداية وكادر النهاية للسطر المختار
        from .cuepreview_panel import CuePreviewPanel
        self.preview = CuePreviewPanel(self.lineset.engine, self.lineset,
                                       getattr(self.lineset, "settings", {}) or {}, self)
        root.addWidget(self.preview)
        self.lineset.selectionChanged.connect(self.preview.on_selection_changed)
        self.lineset.changed.connect(self.preview.on_selection_changed)

        self.strip = QtWidgets.QFrame()
        self.strip.setObjectName("UndoStrip")
        strip_layout = QtWidgets.QHBoxLayout(self.strip)
        strip_layout.setContentsMargins(10, 4, 10, 4)
        strip_layout.setSpacing(10)
        self.strip_text = label("", "UndoText")
        self.strip_undo = button("", "Mini")
        # «تراجع» في الشريط كان مقفول فعلًا وباين شغّال: نفس اللون ونفس الحد.
        # الدور ده بيخلّي الستايل يقدر يفرّق بينهم.
        self.strip_undo.setProperty("role", "undo")
        self.strip_undo.clicked.connect(self.undoRequested.emit)
        strip_layout.addWidget(self.strip_text, 1)
        strip_layout.addWidget(self.strip_undo)
        root.addWidget(self.strip)

        self.lineset.changed.connect(self.refresh)
        self.lineset.changed.connect(self._sync_live)
        self.lineset.protectionChanged.connect(self.view.viewport().update)
        self.lineset.protectionChanged.connect(self._refresh_protection_text)
        self.lineset.selectionChanged.connect(self._on_selection)
        # الاختيار اللي جاي من الفيديو ما بيرجّعش المشغّل لورا
        self._seek_on_select = True
        self.retranslate()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # لما الشريط السفلي بيتفتح (أسلوب الحرق) الارتفاع بيفضل قليل، والقايمة
        # كانت بتتزنق لصفر والصفوف تبان تحت صف الأدوات. المعاينة هي أول حاجة
        # تتنازل: هي معاينة مش المحرر نفسه، وبترجع أول ما المكان يكفي.
        height = self.height()
        if hasattr(self, "preview"):
            self.preview.setVisible(height >= 560)
        # الشريط السفلي (أسلوب الحرق) بياكل الارتفاع: القايمة مش بتتنازل،
        # والكتل الأقل قيمة هي اللي بتختفي بالترتيب ده.
        if hasattr(self, "strip"):
            self.strip.setVisible(height >= 500)
        # آخر صف ما يتقطعش نصّه. القايمة بتاخد ارتفاعها من التخطيط الأول،
        # وبعدها بنقفله على مجموع ارتفاعات الصفوف الحقيقية.
        if getattr(self, "view", None) is not None:
            self._schedule_snap()

    def _schedule_snap(self):
        """سناب على أول دورة أحداث: الارتفاع النهائي مش معروف قبل التخطيط."""
        if getattr(self, "_snap_pending", False):
            return
        self._snap_pending = True
        QtCore.QTimer.singleShot(0, self._run_snap)

    def _run_snap(self):
        self._snap_pending = False
        self._snap_rows()

    def _used_by_siblings(self, view):
        """تقدير احتياطي: البانل ناقص الكتل الظاهرة التانية."""
        inner = self.layout()
        if inner is None:
            return 0
        margins = inner.contentsMargins()
        used = margins.top() + margins.bottom()
        for index in range(inner.count()):
            item = inner.itemAt(index)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None and widget is not view and widget.isVisible():
                used += widget.height() + inner.spacing()
            elif widget is None and item.layout() is not None:
                used += item.layout().sizeHint().height() + inner.spacing()
        return used

    def _allotted_height(self, view):
        """المساحة الحقيقية اللي التخطيط بيدّيها للقايمة.

        الحساب القديم كان بيجمع ارتفاعات الإخوة من الـsizeHint، وطلع أكبر من
        المساحة الفعلية بـ٢٣ بكسل على ١٠٦٠x٧٦٠ مع شريط الحرق مفتوح: القايمة
        اتثبتت أطول من البانل، والبانل قصّ آخر ٢٣ بكسل منها. الصف اللي الحارس
        كان بيقول عليه «كامل» (visualRect جوه الـviewport) كان بيتقطع في الرسم،
        لأن الـviewport نفسه أطول من المكان المتاح.

        الحل: نسيب القايمة ترجع لحجمها الطبيعي ونسأل التخطيط نفسه، مش الـsizeHint.
        """
        layout = self.layout()
        if layout is None:
            return view.height()
        view.setMinimumHeight(0)
        view.setMaximumHeight(16777215)
        layout.invalidate()
        layout.activate()
        height = view.height()
        if height < ROW_HEIGHT:
            height = self.height() - self._used_by_siblings(view)
        return max(ROW_HEIGHT * 2, height)

    def _row_height(self, row):
        """ارتفاع الصف من نفس الديليجيت اللي بيرسمه، مش من كاش الـview."""
        view = self.view
        if row != self.selected_row():
            return ROW_HEIGHT
        option = QtWidgets.QStyleOptionViewItem()
        try:
            view.initViewItemOption(option)
        except AttributeError:                        # Qt5 fallback
            option.initFrom(view)
        option.direction = view.layoutDirection()
        option.rect = QtCore.QRect(0, 0, max(1, view.viewport().width()), ROW_HEIGHT)
        hint = view.itemDelegate().sizeHint(option, view.model().index(row, 0))
        return max(ROW_HEIGHT, hint.height())

    def _snap_rows(self):
        """الصف المختار كامل من فوق، وبعده صفوف كاملة، ومسافة تحت آخر صف.

        ثلاث حقائق لازم تتظبط مع بعض:
        - الصفوف مش بارتفاع واحد: المختار بيكبر لما السطر يلفّ.
        - الـview بيكاش ارتفاع كل صف، فلازم نبطّل الكاش (dataChanged) قبل القياس.
        - السكرول لازم يقف على أول الصف المختار بالظبط، وإلا يبان جزء صف فوق.
        """
        try:
            self._snap_rows_now()
        except RuntimeError:
            # النافذة اتقفلت والمؤقّت لسه في الطابور، أو الـview اتمسح قبل
            # القياس: كائن Qt خلص عمره، ومفيش حاجة تتقاس. من غير الحارس ده
            # كان RuntimeError بيطلع من حلقة الأحداث عند القفل السريع.
            return

    def _snap_rows_now(self):
        view = getattr(self, "view", None)
        if view is None or view.model() is None or view.model().rowCount() == 0:
            return
        if getattr(self, "_snapping", False):
            return
        self._snapping = True
        try:
            model = view.model()
            selected = self.selected_row()
            # الصف اللي كان مختار بقى قصير، والجديد أطول: الاتنين كاشهم بايت.
            for row in {selected, getattr(self, "_snap_selected", -1)}:
                if 0 <= row < model.rowCount():
                    index = model.index(row, 0)
                    model.dataChanged.emit(index, index)
            self._snap_selected = selected

            view.setViewportMargins(0, 0, 0, ROW_GAP)
            allotted = self._allotted_height(view)
            if view.minimumHeight() != allotted or view.maximumHeight() != allotted:
                view.setFixedHeight(allotted)
            view.flush_layout()
            if selected >= 0:
                view.scrollTo(model.index(selected),
                              QtWidgets.QAbstractItemView.PositionAtTop)

            top = view.indexAt(QtCore.QPoint(2, 2))
            first = top.row() if top.isValid() else 0
            room = max(ROW_HEIGHT, view.viewport().height() - ROW_INSET)
            total, index = 0, first
            while index < model.rowCount():
                height = self._row_height(index)
                if total + height > room:
                    break
                total += height
                index += 1
            if total <= 0:
                total = self._row_height(first)
            # الـviewport بيقف عند آخر صف كامل: الباقي مساحة فاضية جوه الإطار.
            margin = max(ROW_GAP, allotted - total)
            if view.viewportMargins().bottom() != margin:
                view.setViewportMargins(0, 0, 0, margin)
                view.flush_layout()
                if selected >= 0:
                    view.scrollTo(model.index(selected),
                                  QtWidgets.QAbstractItemView.PositionAtTop)
        finally:
            self._snapping = False


    def _rtl(self):
        return QtWidgets.QApplication.instance().layoutDirection() == QtCore.Qt.RightToLeft

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("lines_title"))
        self.undo_btn.setText(tr("undo_short"))
        self.redo_btn.setText(tr("redo_short"))
        self.strip_undo.setText(tr("undo_button"))
        if hasattr(self, "preview"):
            self.preview.retranslate()
        for name, (widget, key) in getattr(self, "tool_buttons", {}).items():
            widget.setText(tr(key))
            widget.setToolTip("%s (%s)" % (tr(key), self.SHORTCUTS[name]))
        for name, (action, key) in getattr(self, "menu_actions", {}).items():
            action.setText(self._action_text(name, key))
            action.setToolTip("%s (%s)" % (tr(key), self.SHORTCUTS[name]))
        if hasattr(self, "more_btn"):
            self.more_btn.setText(tr("editor_more"))
            self.more_btn.setToolTip(tr("editor_more_hint"))
        if hasattr(self, "_sync_available"):
            self.set_sync_available(self._sync_available, self._sync_reason)
        if hasattr(self, "shift_apply"):
            self.shift_apply.setText(tr("editor_shift"))
            self.shift_box.setToolTip(tr("editor_shift_hint"))
        if hasattr(self, "find_next_btn"):
            self.find_field.setPlaceholderText(tr("editor_find"))
            self.replace_field.setPlaceholderText(tr("editor_replace"))
            self.find_next_btn.setText(tr("editor_find_next"))
            self.replace_one_btn.setText(tr("editor_replace_one"))
            self.replace_all_btn.setText(tr("editor_replace_all"))
        self.filters.retranslate({"low": self.lineset.low_count(),
                                  "flagged": self.lineset.flagged_count()})
        self.refresh()

    def refresh(self):
        self.filters.retranslate({"low": self.lineset.low_count(),
                                  "flagged": self.lineset.flagged_count()})
        source = self.lineset.selected
        self.model.refresh()
        # إعادة بناء الموديل بتلغي التحديد: بنرجّع نفس السطر مكانه،
        # وإلا الصف المختار يختفي كل ما حد يعدّل سطر.
        row = self.model.row_for_source(source)
        if row >= 0 and self.view.currentIndex().row() != row:
            self.view.setCurrentIndex(self.model.index(row))
        total = len(self.lineset)
        low = self.lineset.low_count()
        self.counts.setText(tr("lines_count") % (total, low))
        self._refresh_protection_text()
        self.undo_btn.setEnabled(self.lineset.can_undo())
        self.redo_btn.setEnabled(self.lineset.can_redo())
        self._refresh_strip()
        self.view.viewport().update()

    def _refresh_strip(self):
        edits = self.lineset.edits
        if not edits:
            self.strip_text.setText(tr("no_edits"))
            self.strip_undo.setEnabled(False)
            return
        # الصيغة بتيجي من عدّاد بيعرف حالات العربي الأربعة، مش من قالب جمع واحد
        text = edited_count(edits)
        if self.lineset.last_edit:
            text += "  —  " + tr("last_edit_line") % int(self.lineset.last_edit)
        self.strip_text.setText(text)
        self.strip_undo.setEnabled(self.lineset.can_undo())

    # ---------- أدوات المحرر: أزرار ظاهرة وقايمة يمين واختصارات ----------
    SHORTCUTS = {
        "add": "Insert",
        "delete": "Del",
        "merge": "Ctrl+M",
        "split": "Ctrl+Shift+S",
        "find": "Ctrl+F / Ctrl+H",
        "replace": "Ctrl+H",
        "protect": "Ctrl+L",
        "accept": "",
        "unlock": "",
        "earlier": "Ctrl+Alt+Left",
        "later": "Ctrl+Alt+Right",
        "shift": "Ctrl+Alt+S",
        "timing": "Ctrl+Alt+T",
        "saveas": "Ctrl+Shift+W",
        "sync": "",
        "quality": "Ctrl+Alt+Q",
    }

    # الأدوات: خمسة أزرار ظاهرة والباقي في قايمة «المزيد».
    # الأربعة اللي بيتعدّل بيهم السطر (مسح، دمج، تقسيم) و«حفظ باسم» — عملية ملف
    # بيدوّر عليها بالاسم، وما ينفعش تتدفن — و«دوّر/استبدال» كإدخال واحد، لأن
    # الاتنين بيفتحوا نفس السطر.
    BAR_ACTIONS = (("add", "editor_add"), ("merge", "editor_merge"),
                   ("split", "editor_split"), ("find", "editor_find_replace"),
                   ("saveas", "editor_save_as"))
    MENU_ACTIONS = (("delete", "editor_delete"), ("protect", "protect_toggle"),
                    ("accept", "editor_accept"),
                    ("unlock", "protect_clear"), ("timing", "editor_timing"),
                    ("sync", "editor_sync"), ("quality", "editor_quality"))

    def _build_tools(self):
        row = FlowLayout(spacing=6)
        self.tool_row = row
        self.tool_buttons = {}
        for name, key in self.BAR_ACTIONS:
            widget = button("", "Mini")
            widget.setObjectName("Mini")
            widget.clicked.connect(lambda _c=False, n=name: self.run_editor_action(n))
            row.addWidget(widget)
            self.tool_buttons[name] = (widget, key)
        # «المزيد»: نفس الأفعال، نفس run_editor_action، نفس الاختصارات.
        # شكله زي أي زرار جنبه (QToolButton#Mini في الستايل)، والسهم هو اللي
        # بيقول إنه قايمة — قبل كده كان بخلفية مختلفة فبيبان مقفول.
        self.more_btn = MoreButton()
        self.more_menu = QtWidgets.QMenu(self.more_btn)
        self.menu_actions = {}
        for name, key in self.MENU_ACTIONS:
            action = self.more_menu.addAction("")
            action.triggered.connect(lambda _c=False, n=name: self.run_editor_action(n))
            self.menu_actions[name] = (action, key)
        self.more_btn.setMenu(self.more_menu)
        row.addWidget(self.more_btn)
        return row

    def _action_text(self, name, key):
        """نص القايمة: الاسم والاختصار جنبه، زي قايمة الزر الأيمن."""
        shortcut = self.SHORTCUTS.get(name, "")
        if shortcut:
            return "%s\t%s" % (tr(key), shortcut)
        return tr(key)

    def set_sync_available(self, available, reason=""):
        """زرار المزامنة: مقفول من غير ffsubsync، والسبب بيبان في التلميح."""
        # الحالة بتتخزن كمان عشان retranslate ما يمسحش السبب من التلميح
        self._sync_available = bool(available)
        self._sync_reason = str(reason or "")
        # المزامنة بقت في قايمة «المزيد»، فالإدخال هنا QAction مش QPushButton
        entry = self.menu_actions.get("sync") or self.tool_buttons.get("sync")
        if not entry:
            return
        widget = entry[0]
        widget.setEnabled(self._sync_available)
        widget.setToolTip(self._sync_reason if self._sync_reason else tr("editor_sync"))

    def _build_shift_row(self):
        """إزاحة كل التوقيتات: المقدار والزرار، ومخفيين لحد ما المستخدم يطلبه."""
        self.shift_row = QtWidgets.QFrame()
        self.shift_row.setObjectName("Card")
        layout = QtWidgets.QHBoxLayout(self.shift_row)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)
        self.shift_box = QtWidgets.QDoubleSpinBox()
        self.shift_box.setRange(-60000, 60000)
        self.shift_box.setDecimals(0)
        self.shift_box.setSingleStep(100)
        self.shift_box.setSuffix(" ms")
        self.shift_apply = button("", "Mini")
        self.shift_apply.clicked.connect(self.shift_all)
        layout.addWidget(self.shift_box)
        layout.addWidget(self.shift_apply)
        layout.addStretch(1)
        self.shift_row.hide()
        return self.shift_row

    def open_quality_menu(self):
        """«الجودة»: رتّب السطور وافحص الجودة — الاتنين تحسين لسطور موجودة."""
        menu = QtWidgets.QMenu(self)
        for key, action in (("editor_tidy", "tidy"), ("editor_check", "check")):
            item = menu.addAction(tr(key))
            item.triggered.connect(lambda _checked=False, a=action: self.run_editor_action(a))
        menu.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))
        return True

    def open_timing_menu(self):
        """«التوقيت»: التقديم والتأخير والإزاحة في مكان واحد، لأنهم كلهم تحريك وقت."""
        menu = QtWidgets.QMenu(self)
        for label_key, slot in ((("editor_earlier"), lambda: self.nudge(-0.1)),
                                (("editor_later"), lambda: self.nudge(0.1)),
                                (("editor_shift_open"), self.toggle_shift_row)):
            action = menu.addAction(tr(label_key))
            action.triggered.connect(lambda _checked=False, s=slot: s())
        menu.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))
        return True

    def toggle_shift_row(self):
        self.shift_row.setVisible(not self.shift_row.isVisible())
        if self.shift_row.isVisible():
            self.shift_box.setFocus()

    def shift_all(self):
        """إزاحة واحدة على كل السطور؛ لو سطر واحد هيعدّي الصفر بنرفض الكل."""
        if not self.lineset.lines:
            self.status_message(tr("editor_select_first"))
            return False
        delta = float(self.shift_box.value()) / 1000.0
        if not delta:
            return False
        blocked, largest = self.lineset.shift_all(delta)
        if blocked:
            self.status_message(tr("editor_shift_refused")
                                % (blocked, len(self.lineset), int(largest * 1000)))
            return False
        self.status_message(tr("editor_shifted") % len(self.lineset))
        return True

    def nudge(self, seconds):
        if not self.lineset.nudge(seconds):
            self.status_message(tr("editor_select_first"))
            return False
        return True

    def _build_find_row(self):
        self.find_row = QtWidgets.QFrame()
        self.find_row.setObjectName("Card")
        layout = QtWidgets.QHBoxLayout(self.find_row)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)
        self.find_field = QtWidgets.QLineEdit()
        self.replace_field = QtWidgets.QLineEdit()
        self.find_next_btn = button("", "Mini")
        self.replace_one_btn = button("", "Mini")
        self.replace_all_btn = button("", "Mini")
        self.find_next_btn.clicked.connect(self.find_next)
        self.replace_one_btn.clicked.connect(self.replace_one)
        self.replace_all_btn.clicked.connect(self.replace_all)
        layout.addWidget(self.find_field, 1)
        layout.addWidget(self.replace_field, 1)
        layout.addWidget(self.find_next_btn)
        layout.addWidget(self.replace_one_btn)
        layout.addWidget(self.replace_all_btn)
        self.find_row.hide()
        return self.find_row

    def _bind_editor_keys(self):
        """الاختصارات على القايمة نفسها: مش بتخطف مفاتيح باقي الشاشة."""
        pairs = (("Ctrl+Alt+Left", "earlier"), ("Ctrl+Alt+Right", "later"),
                 ("Ctrl+Alt+S", "shift"), ("Ctrl+Shift+W", "saveas"),
                 ("Ctrl+Alt+T", "timing"), ("Ctrl+Alt+Q", "quality"),
                 ("Insert", "add"), ("Del", "delete"), ("Ctrl+M", "merge"),
                 ("Ctrl+Shift+S", "split"), ("Ctrl+F", "find"), ("Ctrl+H", "replace"),
                 ("Ctrl+L", "protect"))
        for keys, name in pairs:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(keys), self.view)
            shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda n=name: self.run_editor_action(n))

    saveAsRequested = QtCore.Signal()

    def _current_source(self):
        row = self.selected_row()
        if row >= 0:
            return self.model.source_index(row)
        return self.lineset.selected

    def run_editor_action(self, name):
        if name == "sync":
            # المزامنة شغل على الملف كله مش على سطر، فبتتنفّذ قبل شرط السطر
            self.syncRequested.emit()
            return True
        if name == "check":
            self.checkRequested.emit()
            return True
        if name == "timing":
            self.open_timing_menu()
            return True
        if name == "quality":
            self.open_quality_menu()
            return True
        if name == "shift":
            self.toggle_shift_row()
            return True
        if name == "saveas":
            self.saveAsRequested.emit()
            return True
        if name in ("earlier", "later"):
            return self.nudge(-0.1 if name == "earlier" else 0.1)
        if name == "tidy":
            # الترتيب بيغيّر الملف كله، وبيسأل قبل ما يلمس أي سطر
            self.tidyRequested.emit()
            return True
        index = self._current_source()
        if index is None or index < 0:
            return False
        if name == "add":
            done = self.lineset.add_row(index)
            if done:
                self.select_source(index + 1)
            return done
        if name == "delete":
            done = self.lineset.delete_rows([index])
            if done:
                self.select_source(max(0, index - 1))
            return done
        if name == "merge":
            done = self.lineset.merge_with_next(index)
            if done:
                self.select_source(index)
            return done
        if name == "split":
            return self.lineset.split_row(index)
        if name == "protect":
            state = self.lineset.toggle_protection([index])
            if state is not None:
                self.status_message(tr("protect_on") if state else tr("protect_off"))
            self.view.viewport().update()
            return state is not None
        if name == "accept":
            # سطر واحد، فعل واحد: الترجمة الصح اللي هي نفس نص المصدر مالهاش
            # حاجة تتكتب، فلازم يكون فيه فعل بيقول «السطر ده سليم»
            cleared = self.lineset.accept_rows([index])
            if cleared:
                self.status_message(tr("editor_accepted"))
            self.view.viewport().update()
            return bool(cleared)
        if name == "unlock":
            return self.clear_protection()
        if name in ("find", "replace"):
            self.find_row.show()
            if name == "replace":
                self.replace_field.setFocus()
            else:
                self.find_field.setFocus()
            return True
        return False

    def find_next(self):
        needle = self.find_field.text()
        start = self._current_source() + 1
        found = self.lineset.find_next(needle, start)
        if found >= 0:
            self.select_source(found)
        return found

    def replace_one(self):
        index = self._current_source()
        line = self.lineset.at(index)
        needle = self.find_field.text()
        if line is None or not needle or needle not in line.text:
            return False
        self.lineset.set_text(index, line.text.replace(needle, self.replace_field.text(), 1))
        return True

    def replace_all(self):
        return self.lineset.replace_all(self.find_field.text(), self.replace_field.text())

    def clear_protection(self):
        """شيل كل الأقفال — بس بعد سؤال، لأن المحرك هيكتب فوق السطور دي تاني."""
        count = self.lineset.protected_count()
        if not count:
            self.status_message(tr("protect_none"))
            return False
        answer = QtWidgets.QMessageBox.question(
            self, tr("protect_clear"), tr("protect_clear_ask") % count,
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No)
        if answer != QtWidgets.QMessageBox.Yes:
            return False
        removed = self.lineset.clear_protection()
        self.status_message(tr("protect_cleared") % removed)
        self.view.viewport().update()
        return bool(removed)

    def _refresh_protection_text(self):
        """جملة قصيرة: كام سطر محمي، وكام واحد أصله اتغيّر (زي المحرر القديم)."""
        protected = 0
        stale = 0
        try:
            protected = int(self.lineset.protected_count())
        except Exception:
            protected = 0
        try:
            stale = len(self.lineset._document().stale_cues())
        except Exception:
            stale = 0
        parts = []
        if protected:
            parts.append(tr("editor_protected_count") % protected)
        if stale:
            parts.append(tr("editor_stale_count") % stale)
        self.protection.setText(" · ".join(parts))
        self.protection.setVisible(bool(parts))

    def status_message(self, text):
        """رسالة قصيرة في شريط «اللي اتغيّر» بدل نافذة."""
        if hasattr(self, "strip_text"):
            self.strip_text.setText(str(text))
            self.strip.show()

    def _sync_live(self):
        """السطور الحية: قراءة بس، والسبب مكتوب مش مخفي.

        من غير القفل ده كان المستخدم يقدر يكتب في سطر ملوش ملف، والحفظ يرفض،
        وبعدين الترجمة النهائية تمسح اللي كتبه من غير تحذير.
        """
        live = bool(getattr(self.lineset, "live", False))
        triggers = (QtWidgets.QAbstractItemView.NoEditTriggers if live
                    else QtWidgets.QAbstractItemView.SelectedClicked
                    | QtWidgets.QAbstractItemView.EditKeyPressed)
        if self.view.editTriggers() != triggers:
            self.view.setEditTriggers(triggers)
        if live:
            self.status_message(tr("editor_live_readonly"))

    def build_menu(self):
        """قايمة الأدوات: نفس الأزرار، والاختصار مكتوب جنب كل واحدة."""
        menu = QtWidgets.QMenu(self)
        for name, label_key in (("add", "editor_add"), ("delete", "editor_delete"),
                                ("merge", "editor_merge"), ("split", "editor_split"),
                                ("find", "editor_find_open"), ("replace", "editor_replace_open"),
                                ("protect", "protect_toggle"), ("unlock", "protect_clear")):
            action = menu.addAction("%s\t%s" % (tr(label_key), self.SHORTCUTS[name]))
            action.triggered.connect(lambda _c=False, n=name: self.run_editor_action(n))
        return menu

    def _open_menu(self, position):
        self.build_menu().exec(self.view.viewport().mapToGlobal(position))

    def set_filter(self, mode):
        self.model.filter = mode
        self.refresh()

    def selected_row(self):
        index = self.view.currentIndex()
        return index.row() if index.isValid() else -1

    def select_source(self, source_index, seek=True):
        """اختيار سطر من بره القايمة (من الموجة مثلًا) بنفس التمييز.

        `seek=False` لما الفيديو هو اللي بيمشي: الاختيار بيتحرّك مع الوقت،
        ومينفعش يرجّع المشغّل لأول السطر في كل مرة (الفيديو كان بيرجع لورا
        كل ما سطر جديد يبدأ).
        """
        if self.model.filter != "all":
            self.model.filter = "all"
            self.filters.select("all")
        row = self.model.row_for_source(source_index)
        if row < 0:
            return
        index = self.model.index(row)
        previous = self._seek_on_select
        self._seek_on_select = bool(seek)
        try:
            self.view.setCurrentIndex(index)
        finally:
            self._seek_on_select = previous
        self.view.scrollTo(index, QtWidgets.QAbstractItemView.EnsureVisible)

    def _on_current(self, current, _previous):
        if not current.isValid():
            return
        # الصف المختار بقى أطول من غيره: الارتفاع بيتغير مع كل اختيار.
        self._schedule_snap()
        source = self.model.source_index(current.row())
        if source == self.lineset.selected:
            self.view.viewport().update()
            return
        self.lineset.select(source)
        line = self.lineset.at(source)
        if line is not None and getattr(self, "_seek_on_select", True):
            self.seekRequested.emit(line.start)
        self.view.viewport().update()

    def _on_selection(self, source):
        if source < 0:
            return
        if self.model.source_index(self.selected_row()) == source:
            return
        self.select_source(source)
