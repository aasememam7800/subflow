# -*- coding: utf-8 -*-
"""الطابور: العمود اللي على اليمين في العربي.

كل ملف بيبان بحالته الحقيقية: فشل، بيتنسخ، محتاج مراجعة، خلص، مستني.
الملف الفاشل بيبقى أطول شوية وبيشيل "السجل" و"إعادة" جنبه، والماشي بيشيل
شريط تقدّم ووقت فاضل.
"""
import os
import unicodedata

import filestate
import i18n

from PySide6 import QtCore, QtGui, QtWidgets

from . import bidi, theme
from .pipeline_view import StageList
from .state import (DONE, FAILED, REVIEW, RUNNING, WAITING, MODE_TRANSCRIBE,
                    MODE_TRANSCRIBE_TRANSLATE, MODE_TRANSLATE)
import translate

from .strings import tr
from .widgets import button, label

# الملف اللي خلص خلاص: البدء بيتخطاه، و«إعادة» بترجّعه مستني.
FINISHED_STATES = tuple(state for state in filestate.ALL if state != filestate.FAILED)

# أرقام جسم الصف، مكتوبة مرة واحدة: _build بيبني بيها. لما كانت مكتوبة في الاتنين، أي تغيير في الهامش كان
# بيسيب حساب القص غلط من غير ما حاجة تقول.
BAR_WIDTH = 3          # شريط الحالة على أول الصف
BODY_MARGIN = 8        # هامش جسم الصف يمين وشمال
BODY_SPACING = 6       # المسافة بين عمود النص والشارة


def _name_room(content_width, chip_width):
    """العرض المتاح للاسم: محتوى الصف ناقص شريط الحالة والهوامش والمسافة والشارة.

    بتيجي بعرض المحتوى (contentsRect) مش بعرض الصف: الصف ليه إطار 1 بكسل من
    الستايل، فالليبل بياخد 2 بكسل أقل من حساب عرض الصف، والقص على الرقم الأكبر
    بيسيب آخر حرف مقصوص.
    """
    return content_width - BAR_WIDTH - 2 * BODY_MARGIN - BODY_SPACING - chip_width

def text_direction(text, fallback=QtCore.Qt.LeftToRight):
    """اتجاه فقرة النص: أول حرف قوي بيحدده (قاعدة P2/P3 في خوارزمية bidi).

    نفس القاعدة اللي Qt بتمشي عليها لما بتحل «leading»، فالليبل المخصّص
    والليبل العادي في نفس الصف بيبدأوا من نفس الحافة في اللغتين. العلامات
    اللي `bidi` بتحطها في أول النص (RLM، عزل الاتجاه) بتتحسب زي ما Qt
    بتحسبها: علامة RLM حرف قوي للاتجاه العام.
    """
    for character in str(text or ""):
        kind = unicodedata.bidirectional(character)
        if kind in ("R", "AL"):
            return QtCore.Qt.RightToLeft
        if kind == "L":
            return QtCore.Qt.LeftToRight
    return fallback


class ElidedLabel(QtWidgets.QLabel):
    """ليبل بيحتفظ بالنص كامل ويرسم المقصوص وقت الرسم.

    القص اللي بيتحسب مقدّمًا - في مؤقّت أو جوّه resizeEvent - بيبقى دايمًا
    لفة تخطيط ورا أي حاجة بتغيّر العرض من برّه الصف: شريط تمرير بيظهر لما
    شريط الأدوات يبان، فالعرض بيضيق بعد ما القص اتحسب. اتقاس على ويندوز:
    الاسم كان بيطلع أوسع من ليبلاته في ٧٤ من ٣٢٠ عرض، ولحد لفة كاملة بعد
    التصغير. الرسم بيقرا العرض اللي الليبل واخده فعلًا، فمفيش لفة يتأخر فيها،
    والقص بره مسار إعادة التخطيط اللي كان فيه الانهيار (#279).

    `text()` بيرجّع النص كامل - ده اللي بيتحفظ ويتكتب في الـtooltip - و
    `drawn_text()` هو اللي بيترسم. الاختبارات بتقيس اللي بيترسم، لأن ده اللي
    الشخص بيشوفه.
    """

    def __init__(self, text="", name=None, mode=QtCore.Qt.ElideMiddle, parent=None):
        super(ElidedLabel, self).__init__(text, parent)
        if name:
            self.setObjectName(name)
        self._mode = mode
        self.setTextFormat(QtCore.Qt.PlainText)

    def drawn_text(self):
        """النص اللي بيترسم فعلًا بالعرض الحالي.

        الحلقة مش تسامح: `elidedText` بيرجّع نص أوسع من الغرفة في نصوص عربية
        (بيختار حدود كلمات)، فالغرفة بتتقلّص بالزيادة لحد ما النص يدخل فعلًا.
        الحد الأعلى مكتوب وقليل.
        """
        text = self.text()
        room = self.contentsRect().width()
        if not text or room <= 0:
            return text
        metrics = self.fontMetrics()
        shown = metrics.elidedText(text, self._mode, room)
        for _pass in range(40):
            over = metrics.horizontalAdvance(shown) - room
            if over <= 0 or room <= 8:
                break
            room -= over
            shown = metrics.elidedText(text, self._mode, room)
        return shown

    def paintEvent(self, event):
        option = QtWidgets.QStyleOption()
        option.initFrom(self)
        painter = QtGui.QPainter(self)
        # «leading» بتتحل باتجاه فقرة النص، مش باتجاه الـwidget: ده اللي
        # بيخلّي سطر البيانات العربي والاسم اللي جنبه يبدأوا من نفس الحافة
        # (QLabel بتعمل كده جوّاها). الرسم هنا لازم يحلّها بنفس القاعدة، وإلا
        # الاسم كان بيترسم من الشمال وسطر البيانات من اليمين - اتقاس في
        # العربي: الاسم ١-١٦٢ وسطر البيانات ٥٣-١٩١ في ليبل ١٩٢.
        direction = text_direction(self.text(), self.layoutDirection())
        alignment = QtWidgets.QStyle.visualAlignment(direction, self.alignment())
        flags = int(alignment) | int(QtCore.Qt.TextSingleLine)
        self.style().drawItemText(
            painter, self.contentsRect(), flags, option.palette,
            self.isEnabled(), self.drawn_text(), self.foregroundRole())
        painter.end()


MODE_TEXT = {MODE_TRANSCRIBE: "mode_transcribe_short",
             MODE_TRANSCRIBE_TRANSLATE: "mode_transcribe_translate_short",
             MODE_TRANSLATE: "mode_translate_short"}

ROW_HEIGHT = 54
FAILED_HEIGHT = 66

STATE_COLORS = {
    FAILED: ("#e0574f", "#3a1a1a", "#f08a83"),
    REVIEW: ("#d9a13b", "#3a2e12", "#e8bb63"),
    RUNNING: ("#4c8ef7", "#16304d", "#7fb0ff"),
    DONE: ("#35a085", "#123a2b", "#4ade9b"),
    WAITING: ("#6b7178", "#20252a", "#9aa1a8"),
    # ملف من غير كلام: التشغيل خلص فعلًا، ومفيش حاجة تتعمل، ومفيش نجاح يتقال.
    # أخضر باهت: مش «تم» الزاهي، ومش رمادي «في الانتظار» اللي بيقول لسه مستني.
    "no_speech": ("#4d7f76", "#182b28", "#7fb8ac"),
}


PLACE_TEXT = {"online": "engine_cloud", "on_device": "on_device",
              "unknown": "engine_place_unknown"}


def footer_text(label, place):
    """نص فوتر المحرك: سطر المحرك، و«مش محتاج إنترنت» على المحلي بس.

    السطر ده كان بيتكوّن جوه `_refresh_footer` بس، فمفيش اختبار يقدر يشوفه من
    غير نافذة - ولذلك «مش محتاج إنترنت» كانت بتتحط على أي محرك من غير ما
    حاجة تفشل. دلوقتي التكوين نفسه في دالة، والاختبار بيقراها.
    """
    text = tr("engine_footer") % (label, tr(PLACE_TEXT.get(place, "on_device")))
    if place == "on_device":
        text += "\n" + tr("no_internet")
    return text


def disclosure_text(label, place):
    """السطر اللي بيقول النص بيروح فين، جنب زر البدء.

    زر البدء بيدخل التشغيل من أربع طرق، وواحدة بس منها بتعدّي على بطاقة
    «قبل البدء» اللي فيها الجملة دي. فالسطر ده على السطح نفسه، في كل الطرق.

    والمكان بيتقال على قد اللي نعرفه: محرك أونلاين بيقول إن النص بيروح لخدمة
    بره، والمحلي بيقول إنه بيفضل على الجهاز، والاسم اللي مش معروف بيقول إننا
    مش عارفين - مش «على الجهاز» احتياطي.
    """
    place = place if place in PLACE_TEXT else "unknown"
    # الاسم الفاضي بيسيب «بيروح لـ، خدمة برّه» - جملة مكسورة. الفاضي بياخد
    # كلمة «محرك» بدل ما يعدّي فاضي.
    label = str(label or "").strip() or tr("engine_word")
    if place == "online":
        return tr("disclosure_online") % label
    if place == "on_device":
        return tr("disclosure_on_device") % label
    return tr("disclosure_unknown") % label


def watch_activity_text(label, place):
    """سطر سجل المراقبة: بيقول النص بيروح فين، مش إن فيه ملف جه بس.

    الملف اللي بيتلقّط الساعة ٣ الفجر بيتنفّذ من غير حد قدام الشاشة، فالسطر
    اللي بيتشاف بعدين لازم يقول النص راح فين - وإلا التشغيل غير المراقَب
    بيقول «حصل» ومش بيقول «فين».
    """
    return tr("watch_activity_place") % (tr("watch_activity"),
                                         disclosure_text(label, place))


def engine_place(engine_name):
    """المحرك ده على الجهاز ولا بيبعت النص بره؟ ("on_device" أو "online")

    الفوتر كان بيحط «مش محتاج إنترنت» على أي محرك، و`_engine_place` كانت
    بترجّع «على الجهاز» دايمًا - فمحرك أونلاين كان الفوتر بيقول عنه إنه محلي
    ومش محتاج نت. السؤال بيتحسب من نفس القايمة اللي الترجمة بتستخدمها.
    """
    try:
        if translate.is_online_engine(engine_name):
            return "online"
        # الاسم اللي مش في قايمة المحليين برضه مش إجابة: `is_online_engine`
        # بترجّع False لأي اسم ما تعرفهوش، فاسم مش محرك كان بيتقال عليه
        # «محلي / من غير إنترنت» - جملة خصوصية غلط على حاجة مش معروفة.
        if translate.is_offline_engine(engine_name):
            return "on_device"
        # «تلقائي» مش محرك: بيختار واحد. وبيختار محلي طول ما الأونلاين مقفول
        # (وده الافتراضي)، فبيبقى على الجهاز؛ ولو الأونلاين مفتوح ممكن يختار
        # محرك بيبعت النص بره، فالإجابة الصحيحة ساعتها «مش معروف».
        if str(engine_name or "").strip().lower() == "auto":
            return "unknown" if translate.online_allowed() else "on_device"
        return "unknown"
    except Exception:
        # مش عارفين جهة المحرك: «على الجهاز» تبويب مش إجابة، و«من غير إنترنت»
        # على محرك أونلاين جملة غلط. فالتصنيف اللي بيفشل بيقول «مش معروف».
        return "unknown"


class _ChevronButton(QtWidgets.QPushButton):
    """زرار طي المراحل. السهم بيترسم بالإيد: الخطوط اللي معانا مش كلها فيها ▾،
    وكان بيطلع مربع فاضي في الكارت الفاشل."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._down = True
        self.setObjectName("Mini")
        self.setFixedSize(22, 20)
        self.setCursor(QtCore.Qt.PointingHandCursor)

    def set_down(self, down):
        down = bool(down)
        if down != self._down:
            self._down = down
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)          # الخلفية والإطار من الستايل شيت
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        color = self.palette().color(QtGui.QPalette.ButtonText)
        painter.setPen(QtGui.QPen(color, 1.6, QtCore.Qt.SolidLine,
                                  QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
        half_w, half_h = 3.6, 1.9
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self._down:
            points = [QtCore.QPointF(cx - half_w, cy - half_h),
                      QtCore.QPointF(cx, cy + half_h),
                      QtCore.QPointF(cx + half_w, cy - half_h)]
        else:
            points = [QtCore.QPointF(cx - half_w, cy + half_h),
                      QtCore.QPointF(cx, cy - half_h),
                      QtCore.QPointF(cx + half_w, cy + half_h)]
        painter.drawPolyline(points)


def chip_style(state):
    """لون الشارة بيتحسب من الحالة. مكان واحد، عشان التحديث في مكانه
    يستخدم نفس اللي البناء استخدمه."""
    border, background, foreground = STATE_COLORS.get(state, STATE_COLORS[WAITING])
    return ("QLabel#Chip { background: %s; color: %s; border: 1px solid %s;"
            " border-radius: 7px; padding: 2px 8px; font-size: 13px;"
            " font-weight: 600; }" % (background, foreground, border))


def _chip(text, state):
    widget = QtWidgets.QLabel(text)
    widget.setObjectName("Chip")
    widget.setAlignment(QtCore.Qt.AlignCenter)
    widget.setStyleSheet(chip_style(state))
    widget.setFixedHeight(24)
    return widget


def size_text(size_bytes):
    """حجم مقروء: MB تحت الجيجا، وGB فوقها. رقم مع وحدته في مقطع معزول."""
    try:
        size_bytes = int(size_bytes)
    except (TypeError, ValueError):
        return ""
    if size_bytes <= 0:
        return ""
    if size_bytes >= 1024 ** 3:
        return bidi.number("%.1f" % (size_bytes / float(1024 ** 3)), "GB")
    if size_bytes >= 1024 ** 2:
        return bidi.number("%d" % int(round(size_bytes / float(1024 ** 2))), "MB")
    # تحت الميجا: بالكيلو. قبل كده كان أي ملف صغير بيطلع "1 MB" وده كان كذب
    return bidi.number("%d" % max(1, int(round(size_bytes / 1024.0))), "KB")


class QueueRow(QtWidgets.QFrame):
    """صف واحد في الطابور. الارتفاع بيتحدد من الحالة زي التصميم."""

    clicked = QtCore.Signal(int)
    logRequested = QtCore.Signal(int)
    retryRequested = QtCore.Signal(int)
    redoRequested = QtCore.Signal(int)
    expandedChanged = QtCore.Signal(int, bool)
    openRequested = QtCore.Signal(str)

    def __init__(self, index, entry, selected=False, expanded=False, parent=None):
        super().__init__(parent)
        self.index = index
        self.entry = entry
        self.setObjectName("QueueRow")
        self.setProperty("state", entry.state)
        self._chip_state = entry.state
        self._bar_state = entry.state
        self.setProperty("selected", "true" if selected else "false")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.failed = entry.state == FAILED
        self.expanded = bool(expanded) and len(entry.pipeline) > 0
        self._pipeline_len = len(entry.pipeline)
        # الاسم الكامل، مش اللي على الشاشة: الليبل بيحمل نسخة مقصوصة، فمقارنة
        # نص الليبل بالاسم الكامل بتفضل صحيحة كل مرة والقص بيتحسب كل تيك.
        self._name_full = ""
        # عرض الشارة اللي القص اتحسب عليه آخر مرة. الشارة بتتغيّر عرضها مع
        # الحالة (نص أطول أو أقصر) من غير أي resize للصف، فلو القص اتحسب على
        # العرض القديم الاسم بيفضل مقصوص بمقاس شارة مش موجودة.
        self._chip_width = 0
        self._in_texts = False
        self._build()
        self._texts()
        self._apply_height()

    # ---------- بناء ----------
    def _build(self):
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        outer = QtWidgets.QHBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.bar = QtWidgets.QFrame()
        self.bar.setObjectName("QueueBar")
        self.bar.setFixedWidth(BAR_WIDTH)
        outer.addWidget(self.bar)          # أول عنصر: على اليمين في العربي

        body = QtWidgets.QHBoxLayout()
        body.setContentsMargins(BODY_MARGIN, 4, BODY_MARGIN, 4)
        body.setSpacing(BODY_SPACING)

        text = QtWidgets.QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        self.name = ElidedLabel("", "QueueName")
        self.name.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignVCenter)
        self.name.setFixedHeight(17)
        # عرض الليبل ما يتحددش بنصه: لو الليّ أوت بيديه عرض على حسب sizeHint،
        # كتابة نص مقصوص بتصغّر الليبل، فالغرفة اللي القص اتحسب عليها بتكبر
        # عنه والنص بيطلع أوسع منه لفة كاملة (اتقاس على ويندوز: ٧٤ من ٣٢٠
        # عرض). Ignored بيخلّي العرض من الليّ أوت بس، والقص بيتقارب في لفة.
        self.name.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                QtWidgets.QSizePolicy.Preferred)
        # تغيير الخط (ثيم، مقاس واجهة، شاشة بمعدل تكبير مختلف) بيغيّر قياسات
        # النص من غير أي resize للصف، فالقص القديم بيفضل على الشاشة. الفلتر
        # ده بيوصل التغيير للي بيحسب القص.
        self.name.installEventFilter(self)
        self.meta = label("", "QueueMeta")
        self.meta.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignVCenter)
        self.meta.setFixedHeight(17)
        # السبب هو محتوى الصف الفاشل، فاللينك مش بياخد من عرضه: اللينك زرار
        # في العمود الجانبي، والسبب بياخد عرض الكارت كله. القص بيحصل وقت
        # الرسم وبالعرض الحقيقي، فالنص اللي بيتخزن كامل واللي بيترسم بيدخل.
        self.reason = ElidedLabel("", "QueueReason", mode=QtCore.Qt.ElideRight)
        self.reason.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignVCenter)
        self.reason.setFixedHeight(22)
        self.reason.hide()
        # أرقام السطور اللي وقعت في الفحص: سطر لوحده تحت الحكم
        self.cues = label("", "QueueCues")
        self.cues.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignVCenter)
        self.cues.setTextFormat(QtCore.Qt.PlainText)
        self.cues.setFixedHeight(18)
        self.cues.hide()
        self.progress = QtWidgets.QProgressBar()
        self.progress.setObjectName("RowProgress")
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        self.stage_line = None
        self._has_stage_line = False
        text.addWidget(self.name)
        text.addWidget(self.meta)
        text.addWidget(self.reason)
        text.addWidget(self.cues)
        text.addWidget(self.progress)
        text.addStretch(1)

        side = QtWidgets.QVBoxLayout()
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(2)
        self.chip = _chip("", self.entry.state)
        self.retry = button("", "Mini")
        self.retry.setFixedHeight(20)
        self.retry.clicked.connect(lambda: self.retryRequested.emit(self.index))
        self.retry.hide()
        self.redo = button("", "Mini")
        self.redo.setFixedHeight(20)
        self.redo.clicked.connect(lambda: self.redoRequested.emit(self.index))
        self.redo.hide()
        # «السجل» زرار في العمود الجانبي، مش لينك جوّه سطر السبب: اللينك كان
        # بياكل من عرض السبب فيتحوّل «bad audio track» لـ«bad au…».
        self.log_btn = button("", "Mini")
        self.log_btn.setFixedHeight(20)
        self.log_btn.clicked.connect(lambda: self.logRequested.emit(self.index))
        self.log_btn.hide()
        self.expand_btn = _ChevronButton()
        self.expand_btn.setToolTip(tr("stages_word"))
        self.expand_btn.clicked.connect(self.toggle_expanded)
        self.expand_btn.setVisible(len(self.entry.pipeline) > 0)
        side.addWidget(self.chip, 0, QtCore.Qt.AlignTop)
        side.addWidget(self.retry, 0, QtCore.Qt.AlignTop)
        side.addWidget(self.redo, 0, QtCore.Qt.AlignTop)
        side.addWidget(self.log_btn, 0, QtCore.Qt.AlignTop)
        side.addWidget(self.expand_btn, 0, QtCore.Qt.AlignTop)
        side.addStretch(1)

        body.addLayout(text, 1)
        body.addLayout(side, 0)
        outer.addLayout(body, 1)
        column.addLayout(outer)
        # سطر المرحلة الحالية: جوه الكارت ده، تحت الاسم، وبعرض الكارت كله —
        # هو بيخص الملف ده، ومكانه فوق الكروت كان بيتقري على إنه بتاع
        # ملخص الدفعة لما الطابور فيه أكتر من ملف.
        self.stage_line_holder = QtWidgets.QWidget()
        self.stage_line_holder.setObjectName("QueueStageLine")
        holder = QtWidgets.QHBoxLayout(self.stage_line_holder)
        holder.setContentsMargins(11, 2, 8, 2)
        holder.setSpacing(0)
        self.stage_line_holder.hide()
        column.addWidget(self.stage_line_holder)
        # المراحل والمخارج بتفتح جوه الصف نفسه، مش تاب ولا نافذة تانية
        self.stage_list = StageList(self)
        self.stage_list.openRequested.connect(self.openRequested.emit)
        self.stage_holder = QtWidgets.QWidget()
        holder_layout = QtWidgets.QHBoxLayout(self.stage_holder)
        holder_layout.setContentsMargins(11, 0, 8, 4)
        holder_layout.setSpacing(0)
        holder_layout.addWidget(self.stage_list)
        self.stage_holder.setVisible(self.expanded)
        column.addWidget(self.stage_holder)


    # ---------- نصوص ----------
    def _leading_mark(self):
        """علامة اتجاه قبل اسم الملف في العربي.

        Qt بتحاذي السطر حسب اتجاه أول حرف فيه: اسم الملف لاتيني معزول، فسطر
        البيانات العربي جنبه كان بيقعد على الجهة التانية على نفس المحاذاة.
        علامة RLM واحدة بتخلّي السطرين من نفس الجهة، وما بتبانش.
        """
        return "\u200f" if i18n.language() == "ar" else ""

    def set_selected(self, selected):
        """الاختيار سمة على الصف، والستايل بيقراها وقت الـpolish."""
        value = "true" if selected else "false"
        if self.property("selected") != value:
            self.setProperty("selected", value)
            style = self.style()
            style.unpolish(self)
            style.polish(self)

    def update_from(self, entry, index=None):
        """الصف بيتحدّث في مكانه، بنفس الـwidget وبنفس التوصيلات.

        اللي بيتبني في __init__ ما بيتلمسش هنا: الليبلات والأزرار والإشارات
        بتفضل زي ما هي. اللي بيتغيّر مع الحالة والتقدّم هو اللي بيتعاد:
        الاسم والشارة وسطر الحالة والسبب والأرقام وشريط التقدّم ولونه
        والارتفاع وأزرار الإعادة.
        """
        if index is not None:
            self.index = index
        self.entry = entry
        if self.property("state") != entry.state:
            self.setProperty("state", entry.state)
            style = self.style()
            style.unpolish(self)
            style.polish(self)
        self.failed = entry.state == FAILED
        if not entry.pipeline:
            self.expanded = False
        # السهم وقايمة المراحل بيتبنوا كمان وقت البناء؛ لو المراحل اتغيّرت
        # بعد كده بيتحدّثوا هنا، وإلا السهم بيفضل مخفي أو ظاهر غلط.
        if len(entry.pipeline) != getattr(self, "_pipeline_len", 0):
            self._pipeline_len = len(entry.pipeline)
            self.refresh_stages(entry)
        self._texts()          # وبيعيد معاه الارتفاع وشريط التقدّم ولونه

    @staticmethod
    def _set_text(widget, value):
        """setText لما النص يتغيّر بس: نفس النص بيعمل relayout من غير داعي."""
        if widget.text() != value:
            widget.setText(value)

    def _texts(self):
        self._in_texts = True
        try:
            self._fill_texts()
        finally:
            self._in_texts = False

    def _fill_texts(self):
        entry = self.entry
        # كل سطر هنا بيشتغل مع كل تيك تقدّم، فالسؤال لكل واحد: بيتغيّر فعلًا
        # في التيك ده؟ اللي بيتغيّر بس مع الحالة أو مع اسم الملف بيتحرس،
        # واللي بيتغيّر كل تيك (شريط التقدّم، والـETA مرة في الثانية) بيمشي.
        self._set_text(self.chip, self._chip_text())
        # لون الشارة محسوب في الستايل وقت البناء، فلون حالة جديدة لازم يتعاد.
        # إعادة الستايل مش رخيصة (Qt بيعيد تحليلها ويعيد الـpolish)، فبتتعاد
        # لما الحالة تتغيّر بس.
        if getattr(self, "_chip_state", None) != entry.state:
            self._chip_state = entry.state
            self.chip.setStyleSheet(chip_style(entry.state))
        # عرض الشارة بيتغيّر مع نص الحالة من غير resize، فالاسم بيتعاد قصه
        # لما العرض ده يتغيّر - مش لما الاسم يتغيّر بس.
        # علامة الاتجاه جزء من الاسم المخزَّن: سطر البيانات العربي جنبه لازم
        # يبدأ من نفس الحافة، والقص بيتحسب على النص بالعلامة عشان المقارنة في
        # اختبار القص تفضل على نفس الأساس.
        name = self._leading_mark() + bidi.filename(entry.name)
        renamed = self._name_full != name
        if renamed:
            self._name_full = name
            self.name.setText(name)
        # عرض الشارة بيتغيّر مع نص الحالة من غير resize، فالاسم بيتعاد قصه لما
        # العرض ده يتغيّر - مش لما الاسم يتغيّر بس. والاسم الكامل بيتسجّل قبل
        # المقارنة، فالصف الجديد بيتقص مرة واحدة مش مرتين.
        chip_width = self.chip.sizeHint().width()
        if renamed or chip_width != self._chip_width:
            self._chip_width = chip_width
            # الاسم بيتقص وقت الرسم، والشارة بتاخد عرضها من الليّ أوت: الرسم
            # الجاي بيقرا العرض الجديد لوحده.
            self.name.update()
        if self.name.toolTip() != entry.path:
            self.name.setToolTip(entry.path)
        self._set_text(self.meta, self._meta_text())
        self.meta.setTextFormat(QtCore.Qt.PlainText)
        self.meta.setToolTip("")
        failed = entry.state == FAILED
        # كارت المراجعة (فحص التسليم) لازم يوري السبب وأرقام السطور زي الفاشل،
        # بس من غير زرار إعادة المحاولة لأنه مش فشل تشغيل
        reviewing = entry.state == REVIEW and bool(entry.error)
        if failed or reviewing:
            reason = entry.error or tr("log_hint")
            self._set_text(self.reason, str(reason))
            self._set_text(self.log_btn, tr("log_word"))
            self.log_btn.show()
            detail = str(getattr(entry, "delivery_detail", "") or "")
            self.reason.setToolTip(("%s\n%s" % (detail, reason)) if detail else str(reason))
            self.reason.show()
            cues = str(getattr(entry, "delivery_cues", "") or "")
            if cues:
                self._set_text(self.cues, tr("dc_short_cues") % cues)
                self.cues.show()
            else:
                self.cues.hide()
            self.meta.hide()
            self._set_text(self.retry, tr("retry"))
            self.retry.setVisible(failed)
            self.redo.hide()
        else:
            self.reason.hide()
            self.log_btn.hide()
            self.cues.hide()
            self.retry.hide()
            self._set_text(self.redo, tr("redo"))
            self.redo.setToolTip(tr("redo_tip"))
            self.redo.setVisible(self.entry.state in FINISHED_STATES)
            self.meta.show()
        self._apply_height()          # سطر الأرقام بيزوّد طول الصف
        running = entry.state == RUNNING
        self.progress.setVisible(running)
        if running:
            value = max(0, min(100, int(entry.progress)))
            if self.progress.value() != value:
                self.progress.setValue(value)
        if getattr(self, "_bar_state", None) != entry.state:
            self._bar_state = entry.state
            self.bar.setStyleSheet("background: %s; border-radius: 2px;"
                                   % STATE_COLORS.get(entry.state,
                                                      STATE_COLORS[WAITING])[0])

    def _chip_text(self):
        entry = self.entry
        if entry.state == REVIEW:
            return tr("chip_lines") % int(entry.low or entry.rows or 0)
        return tr(entry.state_key())

    def _meta_text(self):
        entry = self.entry
        bits = []
        if entry.state == RUNNING:
            if entry.eta:
                bits.append(tr("eta_left") % bidi.duration(entry.eta))
            # المدة الكاملة بتشيل مكان "فاضل": الراوينج بيشيل الاتنين مع بعض
            # بيعدّي عرض الخانة لما الشارة بتطول، فبنشيلها ونسيب الفاضل واللغة
            bits.append(tr_lang(entry.language) if entry.language else tr("lang_auto"))
        else:
            if entry.language:
                bits.append(tr_lang(entry.language))
            size = size_text(entry.size)
            if size:
                bits.append(size)
            if entry.duration:
                bits.append(bidi.duration(entry.duration))
            # الترجمة اللي جت مع الفيديو في نفس الدروب: من غير السطر ده الطابور
            # بيوري فيديو مستني التفريغ ومفيش أي إشارة إن ترجمة جت معاه.
            sibling = str(getattr(entry, "sibling_srt", "") or "")
            if sibling:
                bits.append(tr("srt_arrived_with_video")
                            % bidi.filename(os.path.basename(sibling)))
        return "  ·  ".join(bits)

    # ---------- أحداث ----------
    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.clicked.emit(self.index)
        super().mouseReleaseEvent(event)

    def enterEvent(self, event):
        self.setProperty("hover", "true")
        self._repolish()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setProperty("hover", "false")
        self._repolish()
        super().leaveEvent(event)

    def toggle_expanded(self, _checked=False):
        if len(self.entry.pipeline) == 0:
            return
        self.expanded = not self.expanded
        self.stage_holder.setVisible(self.expanded)
        self.stage_list.setVisible(self.expanded)
        self.expand_btn.set_down(not self.expanded)
        self._apply_height()
        self.expandedChanged.emit(self.index, self.expanded)

    def set_expanded(self, expanded):
        expanded = bool(expanded) and len(self.entry.pipeline) > 0
        if expanded != self.expanded:
            self.toggle_expanded()

    def add_stage_line(self, widget):
        """سطر المرحلة جوه الكارت ده، تحت الاسم."""
        layout = self.stage_line_holder.layout()
        if widget.parent() is not self.stage_line_holder:
            widget.setParent(self.stage_line_holder)
        layout.addWidget(widget)
        self.stage_line = widget
        self._has_stage_line = True
        self.stage_line_holder.show()
        # السطر بيتظهر ويتخفي بعد ما بيتحط في الكارت، فالارتفاع بيتحسب تاني
        # مع كل تغيير في ظهوره - وإلا الكارت بيفضل على طول قديم.
        widget.installEventFilter(self)
        self._apply_height()

    def release_stage_line(self):
        """السطر بيسيب الكارت قبل ما الكارت يتمسح.

        الصف بيتعاد بناؤه كل ما الملف يتغيّر، والودجت اللي جوه الصف بيتمسح
        معاه — فسطر التقدّم كان بيختفي أول تحديث للحالة.
        """
        widget, self.stage_line = self.stage_line, None
        self._has_stage_line = False
        self.stage_line_holder.hide()
        if widget is not None:
            widget.removeEventFilter(self)
            widget.setParent(None)
        # الكارت بيرجع لطوله في نفس اللحظة: من غير الحساب ده الارتفاع القديم
        # بيفضل (٢٢ بكسل زيادة) لحد أول تحديث حالة بعده.
        self._apply_height()
        return widget

    def refresh_stages(self, entry):
        self.entry = entry
        self.stage_list.refresh(entry)
        if len(entry.pipeline) == 0 and self.expanded:
            self.expanded = False
            self.stage_holder.setVisible(False)
        self.expand_btn.setVisible(len(entry.pipeline) > 0)
        self.stage_list.refresh(entry)
        self._apply_height()

    def _top_height(self):
        """طول الجزء العلوي من الصف: النص أو عمود الشارة والأزرار، أيهما أطول.

        في الصف الفاشل بيتخطى FAILED_HEIGHT، وكان بياكل من ارتفاع المراحل
        فيتقص آخر سطر فيها."""
        text = 0
        for widget in (self.name, self.meta, self.reason, self.cues, self.progress):
            if not widget.isHidden():
                text += widget.height() + 1
        side = self.chip.sizeHint().height()
        for widget in (self.retry, self.expand_btn):
            if not widget.isHidden():
                side += 2 + widget.height()
        return max(text, side) + 8          # هوامش الجسم 4 فوق و4 تحت

    def _apply_height(self):
        base = max(FAILED_HEIGHT if self.failed else ROW_HEIGHT, self._top_height())
        extra = 0
        if self.expanded:
            # العرض بيتحدد من الصف نفسه: من غير كده النص بيتحسب على عرض أوسع
            # ويتقص من الجناب بدل ما يلفّ. الارتفاع بيتقاس بنفس العرض، لأن
            # sizeHint بيحسب اللف على عرض تاني ويسيب آخر سطر مقصوص
            width = max(140, self.width() - 22)      # الشريط 3 + هوامش 11 و8
            self.stage_list.setFixedWidth(width)
            height = self.stage_list.heightForWidth(width)
            if height <= 0:
                height = self.stage_list.sizeHint().height()
            extra = max(24, height) + 4      # هامش تحت حاوية المراحل
        if self.stage_line is not None and self._has_stage_line \
                and not self.stage_line.isHidden():
            # السطر ارتفاعه ثابت (سطر واحد)، والحاوية هامشها ٢ تحت.
            # السطر المخفي مش بياخد مساحة: الكارت كان بيطول ٢٢ بكسل عشان
            # سطر متحطّ في الكارت بس مش معروض (مفيش ملف شغّال).
            extra += self.stage_line.height() + 2
        wanted = base + extra
        if self.height() != wanted:
            self.setFixedHeight(wanted)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # أول حساب للارتفاع بيحصل قبل ما الصف ياخد عرضه الحقيقي، فالمراحل
        # بتتثبّت على عرض ضيّق والنص بيتقص. أول ما العرض يتحدد بنعيد الحساب
        if self.expanded:
            self._apply_height()
        # الاسم والسبب بيتقصّوا بعد ما الحدث يخلص، مش جواه: أي relayout -
        # تغيير خط أو مجرد تغيير عرض - بينادي القص (elidedText) على نص عربي
        # جوّه الحدث، وده بينهار (#279). الصف الفاشل كان بيتأجّل له السبب بس،
        # والاسم كان لسه بيتقص في نفس الـrelayout - فاسم ملف عربي في الطابور
        # كان بينهار برضه عند تصغير النافذة (الانهيار ده ليه اختباره:
        # tests/test_queue_name_elide_on_relayout.py).
        self._schedule_texts()

    def _schedule_texts(self):
        """مؤقّت مملوك للصف، ومؤقّت واحد لإعادات التحجيم المتتالية.

        المؤقّت ابن الصف، فلو الصف اتشال قبل ما يشتغل، بيتشال معاه ومابيشتغلش:
        النسخة اللي كانت بـ`QTimer.singleShot(0, ...)` كانت بتفضل ماسكة الصف،
        وبتنادي عليه بعد ما widgetاته اتمسحت - فبدل الانهيار كان بيطلع
        RuntimeError في اللوج محدش بيقراه.
        """
        timer = getattr(self, "_texts_timer", None)
        if timer is None:
            timer = self._texts_timer = QtCore.QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(0)
            timer.timeout.connect(self._texts_after_resize)
        timer.start()

    def _texts_after_resize(self):
        try:
            import shiboken6
            if not shiboken6.isValid(self):
                return
        except Exception:
            return
        if self.failed and not self._in_texts:
            self._texts()

    def eventFilter(self, watched, event):
        """تغيير الخط بيعيد القص، وظهور سطر التقدّم واختفاؤه بيغيّر الارتفاع.

        الاتنين كانوا نسختين من نفس الدالة قبل الدمج: نسخة main بتراقب خط
        الاسم، ونسخة الفرع بتراقب سطر المرحلة. لو سبناها مكررة، واحدة بس
        اللي بتتنفّذ، فالدمج بيجمعهم هنا.
        """
        if watched is self.name and event.type() == QtCore.QEvent.FontChange:
            # الخط الجديد بيغيّر القياسات، والقص بيتحسب وقت الرسم: الرسم اللي
            # بعده بيقرا الخط الجديد لوحده، والمطلوب بس إنه يحصل.
            self.name.update()
        if watched is getattr(self, "stage_line", None) and event.type() in (
                QtCore.QEvent.Show, QtCore.QEvent.Hide):
            self._apply_height()
        return super(QueueRow, self).eventFilter(watched, event)

    def _repolish(self):
        self.style().unpolish(self)
        self.style().polish(self)


def tr_lang(code):
    """اسم اللغة بالعربي من جدول الترجمة اللي المحرك بيمشي عليه."""
    from .strings import language_name
    return language_name(code)


PHASE_TEXT = {
    "no_speech": "state_no_speech",
    "done": "state_done",
    "done_without_translation": "state_without_translation",
    "done_without_burn": "state_without_burn",
    "done_without_translation_and_burn": "state_without_translation_and_burn",
    "done_check_tail": "state_check_tail",
    "failed": "state_failed",
    "delivery_failed": "state_delivery_failed",
    "delivery_unverified": "state_delivery_unverified",
}


class QueuePanel(QtWidgets.QWidget):
    """العمود كله: العنوان، ملخص الدفعة، والملفات."""

    addRequested = QtCore.Signal()
    clearRequested = QtCore.Signal()
    # البدء والوقفة المؤقتة جنب القايمة نفسها: الزرار اللي بيبدأ لازم يبقى
    # في المكان اللي الشخص بيبص عليه، مش في نافذة تانية يدور عليها.
    startRequested = QtCore.Signal()
    pauseRequested = QtCore.Signal()
    fileSelected = QtCore.Signal(int)
    openFileRequested = QtCore.Signal(str)
    logRequested = QtCore.Signal(int)
    retryRequested = QtCore.Signal(int)
    redoRequested = QtCore.Signal(int)

    def __init__(self, batch, parent=None):
        super().__init__(parent)
        self.batch = batch
        self.setObjectName("QueuePanel")
        self.rows = []
        self._selected = 0
        self._expanded = 0

        root = QtWidgets.QVBoxLayout(self)
        # الهامش والمسافات أضيق شوية: على عمود 320 كان الرأس محتاج 326،
        # فزرار «مسح القايمة» و«إضافة ملفات» كانوا بيتقصّوا ("lear queu").
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(4)
        self.title = label("", "PanelTitle")
        self.count = label("", "PanelCount")
        self.start_btn = button("", "Primary")
        self.start_btn.clicked.connect(self.startRequested.emit)
        self.pause_btn = button("", "Mini")
        self.pause_btn.clicked.connect(self.pauseRequested.emit)
        self.pause_btn.hide()
        self._busy = False
        self.add_btn = button("", "Mini")
        self.add_btn.clicked.connect(self.addRequested.emit)
        self.clear_btn = button("", "Mini")
        self.clear_btn.clicked.connect(self.clearRequested.emit)
        head.addWidget(self.title)
        head.addWidget(self.count)
        head.addStretch(1)
        head.addWidget(self.clear_btn)
        head.addWidget(self.add_btn)
        root.addLayout(head)

        # البدء في سطر لوحده تحت رأس القايمة: بعرض العمود كله، فوق الملفات
        # مباشرة. في نفس سطر العنوان كان بيزوّد الرأس عن عرضه فالعنوان بيتقص.
        start_row = QtWidgets.QHBoxLayout()
        start_row.setSpacing(4)
        start_row.addWidget(self.start_btn, 1)
        start_row.addWidget(self.pause_btn)
        root.addLayout(start_row)
        # السطر اللي بيقول النص بيروح فين، تحت زر البدء على طول: التشغيل
        # بيدخل من هنا ومن إعادة المحاولة ومن المتابعة، والجملة لازم تكون
        # موجودة قبل الضغط مش في بطاقة ممكن حد ما يعدّيش عليها.
        self.disclosure = label("", "Hint")
        self.disclosure.setWordWrap(True)
        root.addWidget(self.disclosure)

        self.summary = QtWidgets.QFrame()
        self.summary.setObjectName("Summary")
        summary_layout = QtWidgets.QVBoxLayout(self.summary)
        summary_layout.setContentsMargins(10, 6, 10, 6)
        summary_layout.setSpacing(2)
        self.summary_line = label("", "SummaryLine")
        self.summary_line.setAlignment(QtCore.Qt.AlignCenter)
        self.summary_mode = label("", "SummaryMode")
        self.summary_mode.setAlignment(QtCore.Qt.AlignCenter)
        self.summary_states = label("", "SummaryLine")
        self.summary_states.setAlignment(QtCore.Qt.AlignCenter)
        self.summary_states.setWordWrap(True)
        summary_layout.addWidget(self.summary_line)
        summary_layout.addWidget(self.summary_mode)
        summary_layout.addWidget(self.summary_states)
        root.addWidget(self.summary)

        self.area = QtWidgets.QScrollArea()
        self.area.setObjectName("QueueScroll")
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.holder = QtWidgets.QWidget()
        self.holder.setObjectName("QueueHolder")
        self.rows_layout = QtWidgets.QVBoxLayout(self.holder)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(6)
        self.rows_layout.addStretch(1)
        self.area.setWidget(self.holder)
        root.addWidget(self.area, 1)

        self.empty = label("", "Muted")
        self.empty.setAlignment(QtCore.Qt.AlignCenter)
        self.empty.setWordWrap(True)
        root.addWidget(self.empty)

        self.footer = label("", "PanelFooter")
        self.footer.setAlignment(QtCore.Qt.AlignCenter)
        root.addWidget(self.footer)

        self.batch.changed.connect(self.rebuild)
        self.batch.fileChanged.connect(self._refresh_one)
        self.retranslate()
        self.rebuild()

    def add_progress(self, widget):
        """سطر التقدّم بيدخل جوه كارت الملف اللي بيتعالج، تحت اسمه."""
        self.progress_widget = widget
        self._place_progress()

    def _place_progress(self):
        """السطر بيتنقل لكارت الملف الحالي، وبيختفي لو مفيش ملف."""
        widget = getattr(self, "progress_widget", None)
        if widget is None:
            return
        try:
            current = self.batch.current()
        except Exception:
            current = None
        target = None
        for row in self.rows:
            if current is not None and row.entry is current:
                target = row
                break
        if target is None and self.rows:
            target = self.rows[min(max(self._selected, 0), len(self.rows) - 1)]
        for row in self.rows:
            if row is not target and row.stage_line is widget:
                row.release_stage_line()
        if target is None:
            widget.hide()
            return
        target.add_stage_line(widget)

    # ---------- نصوص ----------
    def set_busy(self, busy):
        """البدء بيقف وهو شغال، والوقفة بتبان بس وهو شغال."""
        self._busy = bool(busy)
        self._apply_busy()

    def _apply_busy(self):
        files = len(self.batch.files)
        busy = self._busy
        done = bool(self.batch.files) and all(entry.state in FINISHED_STATES
                                              for entry in self.batch.files)
        self.start_btn.setEnabled(bool(files) and not busy and not done)
        if busy:
            self.start_btn.setToolTip(tr("why_start_busy"))
        elif not files:
            self.start_btn.setToolTip(tr("why_start_empty"))
        elif done:
            self.start_btn.setToolTip(tr("why_start_all_done"))
        else:
            self.start_btn.setToolTip(tr("start_tip"))
        self.pause_btn.setVisible(busy)
        self.pause_btn.setEnabled(busy)
        self.add_btn.setEnabled(not busy)
        self.clear_btn.setEnabled(not busy)

    def retranslate(self):
        self.title.setText(tr("queue_title"))
        self.start_btn.setText(tr("start"))
        self.pause_btn.setText(tr("pause"))
        self.add_btn.setText("+ " + tr("add_files"))
        self.clear_btn.setText(tr("queue_clear"))
        self.clear_btn.setToolTip(tr("queue_clear_tip"))
        self.empty.setText(tr("queue_empty"))
        if getattr(self, "disclosure", None) is not None:
            self.disclosure.setText(disclosure_text(self._engine_label(), self._engine_place()))
        self.rebuild()

    # ---------- بناء ----------
    def rebuild(self):
        for row in self.rows:
            row.release_stage_line()
            row.setParent(None)
            row.deleteLater()
        self.rows = []
        files = self.batch.files
        self.empty.setVisible(not files)
        self.area.setVisible(bool(files))
        for index, entry in enumerate(files):
            row = QueueRow(index, entry, selected=(index == self._selected),
                           expanded=(index == self._expanded), parent=self.holder)
            self._wire(row)
            self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)
            self.rows.append(row)
        self._place_progress()
        self.refresh_summary()

    def _refresh_one(self, index):
        """صف واحد بيتغيّر: بيتحدّث في مكانه، ما بيتستبدلش.

        الاستبدال كان بيفصل الصف القديم قبل ما الجديد يبان، فكان فيه فراغ
        بيتشاف على الشاشة مع كل تحديث تقدّم، وكان كل تحديث بيتبني من الأول.
        """
        if 0 <= index < len(self.rows):
            entry = self.batch.files[index] if index < len(self.batch.files) else None
            if entry is None:
                self.rebuild()
                return
            row = self.rows[index]
            row.set_selected(index == self._selected)
            row.update_from(entry, index=index)
            self.refresh_summary()

    def _wire(self, row):
        row.clicked.connect(self._on_clicked)
        row.logRequested.connect(self.logRequested.emit)
        row.retryRequested.connect(self.retryRequested.emit)
        row.redoRequested.connect(self.redoRequested.emit)
        row.expandedChanged.connect(self._on_expanded)
        row.openRequested.connect(self._on_open)

    def _on_open(self, path):
        self.openFileRequested.emit(path)

    def _on_expanded(self, index, expanded):
        self._expanded = index if expanded else -1
        for position, row in enumerate(self.rows):
            if position != index and row.expanded:
                row.set_expanded(False)

    def refresh_stages(self, entry):
        """المراحل بتتحدّث في مكانها من غير إعادة بناء الطابور كله."""
        try:
            index = self.batch.files.index(entry)
        except ValueError:
            return
        if 0 <= index < len(self.rows):
            self.rows[index].refresh_stages(entry)

    def select(self, index):
        self._selected = int(index or 0)
        self._place_progress()
        for position, row in enumerate(self.rows):
            row.setProperty("selected", "true" if position == self._selected else "false")
            row._repolish()

    def _on_clicked(self, index):
        self.select(index)
        self.fileSelected.emit(index)

    def refresh_summary(self):
        files = self.batch.files
        word = tr("files_word") if len(files) != 1 else tr("file_word_one")
        self.count.setText(bidi.count("%d" % len(files), word) if files else "")
        self._apply_busy()
        # الصندوق المستدير ما بيترسمش وهو فاضي: كان بيبان إطار ملهوش لازمة
        self.summary.setVisible(bool(files))
        if not files:
            self.summary_line.setText("")
            self.summary_mode.setText("")
            self.summary_states.setText("")
            return
        # الوقت الفاضل: رقم من معدل مقاس، أو «مش معروف» - مش صفر ولا رقم
        # مخترع. الصفر بيتقري كأن الشغل خلص، والرقم المخترع بيتخطط عليه.
        left = self.batch.remaining()
        unfinished = any(entry.state in (WAITING, RUNNING) for entry in files)
        if unfinished and left <= 0:
            eta = tr("batch_eta_unknown") % (self._engine_label(),
                                              tr(PLACE_TEXT.get(self._engine_place(), "on_device")))
        else:
            eta = tr("eta_left") % bidi.duration(left)
        parts = [bidi.duration(self.batch.total_duration()), eta,
                 bidi.count("%d" % self.batch.finished_count(),
                            tr("of_word") + " " + bidi.isolate(str(len(files))))]
        self.summary_line.setText("  |  ".join(parts))
        self.summary_mode.setText(tr(MODE_TEXT.get(self.batch.mode, "mode_transcribe_short")))
        self.summary_states.setText(self._states_line())
        self.footer.setText(footer_text(self._engine_label(), self._engine_place()))
        if getattr(self, "disclosure", None) is not None:
            self.disclosure.setText(disclosure_text(self._engine_label(), self._engine_place()))

    def _states_line(self):
        """سطر الأعداد: كل حالة بفلوسها، من filestate نفسه مش من تخمين هنا."""
        counts = self.batch.phases()
        if not counts:
            return ""
        import filestate
        parts = []
        for phase in filestate.ALL:
            number = counts.get(phase, 0)
            if number:
                parts.append(bidi.count("%d" % number, tr(PHASE_TEXT.get(phase, "state_done"))))
        # «منهم اتحفظ ملف جزئي»: الفشل اللي ساب ملف نصّه متفرّغ مش زي فشل من غير أثر
        partial = sum(1 for entry in self.batch.files
                      if entry.phase == "failed" and getattr(entry, "srt", ""))
        if partial:
            parts.append(bidi.count("%d" % partial, tr("state_partial")))
        return "  |  ".join(parts)

    def _engine_that_will_run(self):
        """المحرك اللي التشغيل هيمشي بيه فعلًا، من نفس الدالة اللي التشغيل بيستخدمها.

        قبل كده الفوتر كان بيقرا اسم المحرك من القالب، والتشغيل بيقراه من
        إعدادات صفحة الأدوات الأول: صفحة الأدوات على Google والبطاقة ما
        اتلمستش = النص بيروح Google، والفوتر بيقول Argos و«على الجهاز» و«مش
        محتاج إنترنت». السطر ده كان بيطمّن المستخدم إن نصه ما سابش الجهاز وهو
        مسافر، فالسؤال بيتسأل مرة واحدة من المكان اللي بيجاوب عليه التشغيل.
        """
        try:
            chosen = str(self.batch.run_engine() or "")
        except Exception:
            # مش عارفين: ما بنخمّنش اسم محرك. الفوتر بيقول «مش معروف» بدل ما
            # يسمّي القالب ويسيب الشخص يفتكر إنه عارف.
            return ""
        # الاسم الفاضي معناه إن حتى الافتراضي ما اتسمّاش: المحرك نفسه مش متاح
        # (تحديث وحش أو مكتبة ناقصة). في الحالة دي `start_batch` بترمي عند
        # السطر 1137 - `settings["translate_engine_fallback"]` بينادي
        # `self.engine.default_engine()` بره أي try - فمفيش عامل بيتبني ومفيش
        # تشغيل يقول الفوتر عنه حاجة. الفوتر بيقول «مش معروف» بدل ما يطمّن.
        return chosen

    def _engine_label(self):
        """اسم المحرك من قايمة المحرك نفسها — مفيش اسم محرك مكتوب هنا."""
        wanted = self._engine_that_will_run()
        if not wanted:
            return tr("engine_not_known")
        try:
            for label_text, code in self.batch.engine.translate_engines(self.batch.settings) or []:
                if code == wanted:
                    return str(label_text).replace(" (offline)", "").replace(" (online)", "")
        except Exception:
            pass
        return str(wanted).capitalize()

    def _engine_place(self):
        wanted = self._engine_that_will_run()
        if not wanted:
            return "unknown"
        return engine_place(wanted)
