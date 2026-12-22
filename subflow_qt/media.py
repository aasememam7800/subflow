# -*- coding: utf-8 -*-
"""العمود اللي على الشمال: الفيديو، الموجة، وتفاصيل السطر المختار.

التلاتة بيقروا من نفس الاختيار: السطر المختار بيتلوّن هنا وفي القايمة وفي
الموجة، فالواجهة بتتقري كأنها كائن واحد مش تلات حاجات منفصلة.
"""
import math
import os
import random

from PySide6 import QtCore, QtGui, QtWidgets

from subtitles import DEFAULT_OUTLINE

from . import bidi, theme
from .strings import tr
from .widgets import label


# الباكند صريح قبل تحميل مكتبة الوسائط: Qt 6.12 بيختار FFmpeg افتراضيًا على
# ويندوز، وباكند Media Foundation متوقف من 6.10 ومتوقع يتشال خالص. تثبيته على
# ffmpeg بيمنع السلوك إنه يختلف حسب بناء Qt اللي عند المستخدم.
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

try:                                     # الفيديو اختياري: لو مفيش باكند بنرسم إطار
    from PySide6 import QtMultimedia
    from PySide6 import QtMultimediaWidgets
    HAVE_MEDIA = True
except Exception:                        # pragma: no cover - بيتحدد على الجهاز
    QtMultimedia = None
    QtMultimediaWidgets = None
    HAVE_MEDIA = False


def _colors():
    return theme.palette(bool(theme.current_dark()))


def _audio_devices():
    """كروت الصوت اللي Qt شايفها. قايمة فاضية = مفيش مكان يطلع منه صوت."""
    try:
        return list(QtMultimedia.QMediaDevices.audioOutputs())
    except Exception:
        return []


class VideoSurface(QtWidgets.QGraphicsView):
    """مساحة 16:9: الفيديو لو الباكند موجود، وطبقة الترجمة فوقه في الحالتين.

    الترجمة بتترسم بنفس شكل الحرق (حافة سوداء + لون) عشان اللي شايفه هو اللي
    هيتحرق، مش حاجة قريبة منه.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Player")
        self.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.TextAntialiasing)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QtGui.QColor("#0a0c0e"))
        self.scene_ = QtWidgets.QGraphicsScene(self)
        self.setScene(self.scene_)
        self.video_item = None
        self.text = ""
        self.style = {"font_size": 28, "color": "#FFFFFF", "position": "Bottom",
                      "outline": DEFAULT_OUTLINE, "family": ""}
        self._picture = None
        self.player = None
        # أول كادر: Qt مابيرسمش أي إطار على QGraphicsVideoItem قبل التشغيل،
        # فالملف اللي اتفتح بيبان مربع فاضي لحد ما المستخدم يضغط تشغيل.
        self.poster_pending = False

    # ---------- الفيديو ----------
    def attach_video(self, path):
        """يوصّل مشغّل الفيديو لو الباكند متاح، وإلا بيسيب الإطار المرسوم."""
        self.detach_video()
        if not HAVE_MEDIA or not path:
            return False
        try:
            self.player = QtMultimedia.QMediaPlayer(self)
            # جهاز بلا كارت صوت (رَنَر CI، أو صندوق من غير PulseAudio):
            # توصيل QAudioOutput من غير جهاز بيسيب المشغّل واقف على Stopped،
            # فالملف ما بيتشغّلش خالص. الصورة مش محتاجة صوت.
            if _audio_devices():
                audio = QtMultimedia.QAudioOutput(self)
                self.player.setAudioOutput(audio)
            # عنصر الفيديو الرسمي جوه المشهد: الطبقة اللي فوقه بترسم الترجمة
            self.video_item = QtMultimediaWidgets.QGraphicsVideoItem()
            self.scene_.addItem(self.video_item)
            self.player.setVideoOutput(self.video_item)
            self.player.setSource(QtCore.QUrl.fromLocalFile(path))
            self.poster_pending = True
            self.player.mediaStatusChanged.connect(self._on_media_status)
            self._fit_video_item()
        except Exception:
            self.player = None
            return False
        return True

    def _on_media_status(self, status):
        """الملف بقى جاهز: بنعرض أول كادر بدل ما نسيب السطح فاضي."""
        try:
            from PySide6 import QtMultimedia
            ready = (QtMultimedia.QMediaPlayer.MediaStatus.LoadedMedia,
                     QtMultimedia.QMediaPlayer.MediaStatus.BufferedMedia)
        except Exception:
            return
        if status in ready and self.poster_pending:
            self.show_poster()

    def show_poster(self):
        """أول كادر من الملف من غير ما التشغيل يبدأ.

        تشغيل/إيقاف فورًا بيدي الإطار الأول من غير ما الصوت يشتغل ولا
        المشغّل يفضل شغال: الحالة بترجع Paused على 0.
        """
        self.poster_pending = False
        if self.player is None:
            return False
        try:
            self.player.play()
            self.player.pause()
            self.player.setPosition(0)
        except Exception:
            return False
        return True

    def _fit_video_item(self):
        if self.video_item is None:
            return
        rect = self.viewport().rect()
        self.scene_.setSceneRect(0, 0, rect.width(), rect.height())
        self.video_item.setSize(QtCore.QSizeF(rect.width(), rect.height()))
        self.video_item.setPos(0, 0)

    def detach_video(self):
        if self.video_item is not None:
            try:
                self.scene_.removeItem(self.video_item)
            except Exception:
                pass
            self.video_item = None
        if self.player is not None:
            try:
                self.player.stop()
                self.player.setSource(QtCore.QUrl())
            except Exception:
                pass
            self.player.deleteLater()
            self.player = None

    def position_ms(self):
        if self.player is not None:
            try:
                return int(self.player.position())
            except Exception:
                return 0
        return 0

    def seek(self, seconds):
        if self.player is not None:
            try:
                self.player.setPosition(int(max(0.0, float(seconds)) * 1000))
                return True
            except Exception:
                return False
        return False

    def play(self):
        if self.player is not None:
            try:
                self.player.play()
                return True
            except Exception:
                return False
        return False

    def set_rate(self, rate):
        """سرعة التشغيل. QtMultimedia مابيشغّلش لورا، فالسالب مش بيتبعت."""
        if self.player is not None:
            try:
                self.player.setPlaybackRate(max(0.25, float(rate)))
            except Exception:
                pass

    def rate(self):
        if self.player is not None:
            try:
                return float(self.player.playbackRate())
            except Exception:
                return 1.0
        return 1.0

    def is_playing(self):
        if self.player is None:
            return False
        try:
            from PySide6 import QtMultimedia
            return self.player.playbackState() == QtMultimedia.QMediaPlayer.PlaybackState.PlayingState
        except Exception:
            return False

    def pause(self):
        if self.player is not None:
            try:
                self.player.pause()
                return True
            except Exception:
                return False
        return False

    def set_frame(self, image):
        """إطار ثابت (لقطة) لو مفيش تشغيل فيديو."""
        self._picture = image
        self.viewport().update()

    def set_text(self, text):
        if text != self.text:
            self.text = str(text or "")
            self.viewport().update()

    def set_style(self, style):
        self.style = dict(style or {})
        self.viewport().update()

    # ---------- الرسم ----------
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_video_item()

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QtGui.QColor("#0a0c0e"))
        if self._picture is not None:
            painter.drawImage(rect, self._picture)
            return
        # إطار رمادي ضبابي زي التصميم لما مفيش صورة
        gradient = QtGui.QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.7)
        gradient.setColorAt(0.0, QtGui.QColor("#2c3138"))
        gradient.setColorAt(0.55, QtGui.QColor("#1a1e23"))
        gradient.setColorAt(1.0, QtGui.QColor("#0c0f12"))
        painter.fillRect(rect, gradient)

    def drawForeground(self, painter, rect):
        if not self.text:
            return
        # المستطيل اللي بيتحسب عليه النص هو اللي بيتشاف فعلًا، مش مستطيل
        # المشهد: المشهد أوسع من النافذة، فالنص كان بيرسم بره الحافة ويتقطع.
        try:
            visible = self.mapToScene(self.viewport().rect()).boundingRect()
            if visible.width() > 0:
                rect = rect.intersected(visible)
        except Exception:
            pass
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        size = int(self.style.get("font_size", 28) or 28)
        family = self.style.get("family") or ""
        font = QtGui.QFont(family) if family else QtGui.QFont()
        # نفس مقياس libass: الخط معرّف على ارتفاع 288، فبيتكبّر مع الإطار
        scale = max(0.35, rect.height() / 288.0)
        font.setPixelSize(max(11, int(size * scale)))
        font.setWeight(QtGui.QFont.DemiBold)
        # السطر الطويل بيتصغّر لحد ما يدخل الإطار بدل ما يتقطع من الجناب:
        # المعاينة دي المكان اللي بيتأكد فيه إن الصياغة صح.
        room = max(40.0, rect.width() - 16.0)
        metrics = QtGui.QFontMetricsF(font)
        for _ in range(24):
            width = metrics.horizontalAdvance(self.text)
            if width <= room or font.pixelSize() <= 11:
                break
            font.setPixelSize(max(11, int(font.pixelSize() * max(0.6, room / width))))
            metrics = QtGui.QFontMetricsF(font)
        # القصّ الأخير: مهما كان اتجاه النص، العرض المرسوم ما بيعديش المساحة.
        # ElideRight بيسيب بداية النص المنطقية ظاهرة في العربي والإنجليزي (اتأكدت
        # من الرسم: ElideLeft في العربي كان بياكل أول الجملة).
        shown = metrics.elidedText(self.text, QtCore.Qt.ElideRight, room)
        width = metrics.horizontalAdvance(shown)
        x = rect.center().x() - width / 2.0
        if str(self.style.get("position", "Bottom")).lower() == "top":
            y = rect.top() + rect.height() * 0.14
        else:
            y = rect.bottom() - rect.height() * 0.08
        path = QtGui.QPainterPath()
        path.addText(x, y, font, shown)
        outline = int(self.style.get("outline", DEFAULT_OUTLINE) or 0)
        if outline:
            pen = QtGui.QPen(QtGui.QColor("#000000"), outline, QtCore.Qt.SolidLine,
                             QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin)
            painter.strokePath(path, pen)
        painter.fillPath(path, QtGui.QColor(self.style.get("color", "#FFFFFF")))
        painter.restore()


class PlayerCard(QtWidgets.QWidget):
    """الفيديو + شريط التحكم + مفتاح «الڤيديو يتبع السطر»."""

    followChanged = QtCore.Signal(bool)
    playToggled = QtCore.Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duration = 0.0
        self.position = 0.0
        self.burned_path = ""
        self.follow = True
        self.playing = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        holder = QtWidgets.QWidget()
        holder.setObjectName("PlayerHolder")
        holder_layout = QtWidgets.QVBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        self.surface = VideoSurface()
        holder_layout.addWidget(self.surface)

        self.badge = QtWidgets.QLabel("", holder)
        self.badge.setObjectName("PlayerBadge")
        self.badge.move(10, 10)
        layout.addWidget(holder, 1)
        self._holder = holder

        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(8)
        self.play_btn = QtWidgets.QPushButton("\u25b6")
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setFixedSize(30, 30)
        self.play_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.play_btn.clicked.connect(self._toggle_play)
        self.time = label("", "PlayerTime")
        self.error = label("", "Warn")
        self.error.hide()
        self.follow_btn = QtWidgets.QPushButton()
        self.follow_btn.setObjectName("Toggle")
        self.follow_btn.setCheckable(True)
        self.follow_btn.setChecked(True)
        self.follow_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.follow_btn.toggled.connect(self._on_follow)
        # في العربي: المفتاح على اليمين (بداية السطر)، والزمن وزرار التشغيل على الشمال
        controls.addWidget(self.follow_btn)
        controls.addStretch(1)
        controls.addWidget(self.time)
        controls.addWidget(self.play_btn)
        layout.addWidget(self.error)
        layout.addLayout(controls)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self.retranslate()

    def retranslate(self):
        self.badge.setText(tr("burn_preview_badge"))
        self.follow_btn.setText(tr("follow_line"))
        self._refresh_time()

    # ---------- الحالة ----------
    def set_duration(self, seconds):
        self.duration = float(seconds or 0.0)
        self._refresh_time()

    def set_position(self, seconds):
        self.position = float(seconds or 0.0)
        self._refresh_time()

    def set_text(self, text):
        self.surface.set_text(text)

    def set_style(self, style):
        self.surface.set_style(style)

    def load_video(self, path):
        ok = self.surface.attach_video(path)
        if ok:
            self._timer.start()
            self.error.setText("")
            self.error.hide()
        else:
            self._timer.stop()
            # إطار ساكت معناه المستخدم مش عارف إذا كان الملف اتفتح ولا لأ
            self.error.setText(tr("player_cannot_open") % os.path.basename(str(path or "")))
            self.error.show()
        return ok

    def load_burned(self, path):
        """الملف المحروق: اللي المستخدم هيشحنه، مش الأصل."""
        if not path or not os.path.isfile(str(path)):
            return False
        self.burned_path = str(path)
        return self.load_video(self.burned_path)

    def _toggle_play(self):
        if self.playing:
            self.surface.pause()
            self.playing = False
            self.play_btn.setText("\u25b6")
        else:
            self.surface.play()
            self.playing = True
            self.play_btn.setText("\u23f8")
        self.playToggled.emit(self.playing)

    def _on_follow(self, checked):
        self.follow = bool(checked)
        self.followChanged.emit(self.follow)

    def seek(self, seconds):
        self.set_position(seconds)
        self.surface.seek(seconds)

    def _tick(self):
        if not self.playing:
            return
        ms = self.surface.position_ms()
        if ms:
            self.set_position(ms / 1000.0)

    def _refresh_time(self):
        self.time.setText("%s / %s" % (bidi.duration(self.position), bidi.duration(self.duration)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.badge.adjustSize()
        rtl = self.layoutDirection() == QtCore.Qt.RightToLeft
        x = self._holder.width() - self.badge.width() - 10 if rtl else 10
        self.badge.move(max(6, x), 10)


class Waveform(QtWidgets.QWidget):
    """الموجة: أعمدة الصوت، سبانات الكيوهات فوقها، والمؤشر.

    الأعمدة بتيجي من ffmpeg لو الملف موجود؛ ولو لأ، بنرسم شكل من السطور نفسها
    عشان الشاشة تفضل مقروءة بدل ما تبقى فاضية.
    """

    seekRequested = QtCore.Signal(float)
    lineClicked = QtCore.Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Waveform")
        # 88 هو الارتفاع المفضّل، بس على نافذة 760 يقدر يقلّ لـ56 بدل ما
        # يزقّ كارت التفاصيل بره الشاشة
        self.setMinimumHeight(56)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self.peaks = []
        self.rows = []
        self.duration = 0.0
        self.position = 0.0
        self.selected = 0
        self.setCursor(QtCore.Qt.PointingHandCursor)

    def sizeHint(self):
        """المفضّل 88 زي الأول، والحد الأدنى 56 هو اللي بيسمح بالتصغير."""
        hint = super().sizeHint()
        width = hint.width() if hint.width() > 0 else 240
        return QtCore.QSize(width, max(88, hint.height()))

    def set_data(self, rows, duration, peaks=None, selected=0):
        self.rows = list(rows or [])
        self.duration = float(duration or 0.0) or (self.rows[-1].end if self.rows else 0.0)
        self.selected = int(selected or 0)
        self.peaks = list(peaks or []) or self._derive()
        self.update()

    def set_position(self, seconds):
        self.position = float(seconds or 0.0)
        self.update()

    def set_selected(self, index):
        self.selected = int(index or 0)
        self.update()

    def _derive(self):
        """شكل من السطور: نفس عدد الأعمدة، بارتفاع مشتق من طول السطر."""
        count = 220
        random.seed(7)
        peaks = []
        for index in range(count):
            peaks.append(0.18 + 0.5 * abs(math.sin(index / 9.0)) * random.uniform(0.4, 1.0))
        return peaks

    # ---------- رسم ----------
    def paintEvent(self, event):
        colors = _colors()
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        rect = self.rect().adjusted(0, 0, 0, -16)
        painter.setPen(QtCore.Qt.NoPen)

        # سبانات الكيوهات
        span_top = rect.top()
        span_height = 14
        for index, line in enumerate(self.rows):
            if not self.duration:
                continue
            x1 = rect.left() + rect.width() * (line.start / self.duration)
            x2 = rect.left() + rect.width() * (line.end / self.duration)
            width = max(3.0, x2 - x1)
            active = (index + 1) == self.selected
            painter.setBrush(QtGui.QColor("#2b6fd8" if active else "#2b3642"))
            painter.drawRoundedRect(QtCore.QRectF(x1, span_top, width, span_height), 3, 3)

        # أعمدة الصوت
        bars = max(40, int(rect.width() / 4))
        base = rect.bottom()
        height = rect.height() - span_height - 8
        step = rect.width() / float(bars)
        painter.setBrush(QtGui.QColor("#5c6673"))
        peaks = self.peaks or []
        for index in range(bars):
            if peaks:
                value = peaks[int(index * len(peaks) / float(bars))]
            else:
                value = 0.2
            bar_height = max(2.0, float(value) * height)
            x = rect.left() + index * step
            painter.drawRoundedRect(QtCore.QRectF(x, base - bar_height, max(1.5, step - 1.6), bar_height),
                                    1.2, 1.2)

        # المؤشر
        if self.duration:
            x = rect.left() + rect.width() * min(1.0, self.position / self.duration)
            painter.setPen(QtGui.QPen(QtGui.QColor("#4c8ef7"), 1.4))
            painter.drawLine(QtCore.QPointF(x, rect.top()), QtCore.QPointF(x, rect.bottom()))

        # المسطرة
        painter.setFont(bidi.mono_font(13))
        painter.setPen(QtGui.QColor(colors["muted"]))
        if self.duration:
            for fraction in (0.0, 0.5, 1.0):
                seconds = self.duration * fraction
                text = bidi.duration(seconds)
                x = rect.left() + rect.width() * fraction
                if fraction == 0:
                    box = QtCore.QRectF(rect.left(), rect.bottom() + 2, 90, 15)
                    flags = QtCore.Qt.AlignLeft
                elif fraction == 1:
                    box = QtCore.QRectF(rect.right() - 90, rect.bottom() + 2, 90, 15)
                    flags = QtCore.Qt.AlignRight
                else:
                    box = QtCore.QRectF(x - 45, rect.bottom() + 2, 90, 15)
                    flags = QtCore.Qt.AlignHCenter
                painter.drawText(box, flags | QtCore.Qt.AlignVCenter, text)

    # ---------- أحداث ----------
    def _seconds_at(self, x):
        if not self.duration:
            return 0.0
        ratio = (x - self.rect().left()) / float(max(1, self.rect().width()))
        return max(0.0, min(self.duration, ratio * self.duration))

    def mousePressEvent(self, event):
        seconds = self._seconds_at(event.position().x())
        for index, line in enumerate(self.rows):
            if line.start <= seconds <= line.end:
                self.lineClicked.emit(index)
                break
        self.seekRequested.emit(seconds)

    def mouseMoveEvent(self, event):
        seconds = self._seconds_at(event.position().x())
        self.setToolTip(bidi.duration(seconds))


def _time_box():
    """صندوق تايم كود: عنوان صغير فوقه والقيمة جواه (زي التصميم)."""
    frame = QtWidgets.QFrame()
    frame.setObjectName("TimeBox")
    layout = QtWidgets.QVBoxLayout(frame)
    layout.setContentsMargins(8, 2, 8, 4)
    layout.setSpacing(0)
    caption = label("", "TimeCaption")
    caption.setAlignment(QtCore.Qt.AlignLeading | QtCore.Qt.AlignVCenter)
    edit = QtWidgets.QLineEdit()
    edit.setObjectName("TimeField")
    edit.setFont(bidi.mono_font(13))
    edit.setAlignment(QtCore.Qt.AlignRight)
    edit.setFrame(False)
    layout.addWidget(caption)
    layout.addWidget(edit)
    return frame, caption, edit


class LineDetail(QtWidgets.QWidget):
    """تفاصيل السطر المختار: التايم كود (قابل للتعديل)، سرعة القراءة، والأسلوب."""

    timeChanged = QtCore.Signal(int, str, float)     # فهرس، البداية/النهاية، الثواني
    flagToggled = QtCore.Signal(int)
    heardRequested = QtCore.Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.line = None
        self.index = -1
        self.style = {}
        self.setObjectName("DetailCard")
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        self.title = label("", "DetailTitle")
        self.flag_btn = QtWidgets.QPushButton()
        self.flag_btn.setObjectName("Mini")
        self.flag_btn.setCheckable(True)
        self.flag_btn.clicked.connect(lambda: self.flagToggled.emit(self.index))
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(self.flag_btn)
        root.addLayout(head)

        times = QtWidgets.QHBoxLayout()
        times.setSpacing(8)
        self.from_box, self.from_label, self.from_edit = _time_box()
        self.to_box, self.to_label, self.to_edit = _time_box()
        self.from_edit.editingFinished.connect(lambda: self._commit("start"))
        self.to_edit.editingFinished.connect(lambda: self._commit("end"))
        times.addWidget(self.from_box, 1)      # «من» على اليمين في العربي
        times.addWidget(self.to_box, 1)
        root.addLayout(times)

        self.speed = label("", "DetailMeta")
        self.speed_bar = QtWidgets.QProgressBar()
        self.speed_bar.setObjectName("RowProgress")
        self.speed_bar.setRange(0, 100)
        self.speed_bar.setTextVisible(False)
        self.speed_bar.setFixedHeight(4)
        root.addWidget(self.speed)
        root.addWidget(self.speed_bar)

        self.style_line = label("", "DetailMeta")
        self.style_line.setWordWrap(True)
        root.addWidget(self.style_line)

        self.preview = _StylePreview()
        self.preview_title = label("", "DetailMeta")
        root.addWidget(self.preview_title)
        root.addWidget(self.preview, 1)
        self.retranslate()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # لما العمود يبقى قصير (شريط الحرق مفتوح) الكارت بيتزنق وصناديق
        # التايم كود بتتقص. معاينة الأسلوب أول حاجة تتنازل، وهي أصغر جزء.
        # الترتيب: معاينة الأسلوب الأول، وبعدها سطر سرعة القراءة. «من» و«إلى»
        # ما بيصغروش ولا بيتقصّوا في أي حال.
        short = self.height() < 260
        if hasattr(self, "preview"):
            self.preview.setVisible(not short)
            self.preview_title.setVisible(not short)
        tight = self.height() < 220
        if hasattr(self, "speed"):
            self.speed.setVisible(not tight)
            self.speed_bar.setVisible(not tight)

    def retranslate(self):
        self.from_label.setText(tr("from_word"))
        self.to_label.setText(tr("to_word"))
        self.flag_btn.setText(tr("flag_line"))
        self.preview_title.setText(tr("style_preview_title"))
        if self.line is None:
            self.title.setText(tr("no_line_selected"))
            self.speed.setText("")
            self.style_line.setText("")
        else:
            self.show_line(self.index, self.line, self.style)

    def show_line(self, index, line, style=None):
        self.index = int(index)
        self.line = line
        if style is not None:
            self.style = dict(style)
        if line is None:
            self.title.setText(tr("no_line_selected"))
            self.from_edit.setText("")
            self.to_edit.setText("")
            self.speed.setText("")
            self.speed_bar.setValue(0)
            self.style_line.setText("")
            self.preview.set_text("")
            return
        # مفيش رقم ثقة هنا: القيمة مش معايَرة، واللون في القايمة والسطر
        # المتعلّم هما اللي بيقولوا إن السطر محتاج مراجعة.
        self.title.setText(tr("line_word") % (index + 1))
        self.from_edit.setText(bidi.srt_stamp(line.start))
        self.to_edit.setText(bidi.srt_stamp(line.end))
        self.flag_btn.setChecked(bool(line.flagged))
        seconds = max(0.1, line.end - line.start)
        speed = len(line.text) / seconds
        self.speed.setText(tr("reading_speed") % bidi.number("%.0f" % speed, tr("chars_second")))
        self.speed_bar.setValue(int(max(0, min(100, speed * 4))))
        self._paint_style()
        self.preview.set_text(line.text)
        self.preview.set_style(self.style)

    def set_style(self, style):
        self.style = dict(style or {})
        self._paint_style()
        self.preview.set_style(self.style)

    def _paint_style(self):
        if not self.style:
            self.style_line.setText("")
            return
        family = self.style.get("family") or tr("lang_auto")
        bits = ["%s %s" % (family, bidi.number(self.style.get("font_size", 28))),
                tr("outline_line") % bidi.percent(self.style.get("outline", DEFAULT_OUTLINE))]
        self.style_line.setText("  ·  ".join(str(bit) for bit in bits if str(bit).strip()))

    def _commit(self, field):
        if self.line is None:
            return
        seconds = bidi.parse_stamp(self.from_edit.text() if field == "start" else self.to_edit.text())
        if seconds is None:
            self.from_edit.setText(bidi.srt_stamp(self.line.start))
            self.to_edit.setText(bidi.srt_stamp(self.line.end))
            return
        self.timeChanged.emit(self.index, field, seconds)


class _StylePreview(QtWidgets.QWidget):
    """معاينة صغيرة لشكل السطر على الفيديو (نفس مقياس الحرق)."""

    def __init__(self):
        super().__init__()
        # 64 هو المفضّل؛ على نافذة 760 بيقدر يقلّ لـ48 بدل ما يمنع
        # العمود كله إنه يقصر
        self.setMinimumHeight(48)
        self.text = ""
        self.style = {}

    def set_text(self, text):
        self.text = str(text or "")
        self.update()

    def set_style(self, style):
        self.style = dict(style or {})
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        rect = QtCore.QRectF(self.rect())
        path = QtGui.QPainterPath()
        path.addRoundedRect(rect, 8, 8)
        painter.setClipPath(path)
        gradient = QtGui.QLinearGradient(0, 0, rect.width(), rect.height())
        gradient.setColorAt(0.0, QtGui.QColor("#39404a"))
        gradient.setColorAt(1.0, QtGui.QColor("#12161a"))
        painter.fillRect(rect, gradient)
        if not self.text:
            return
        size = int(self.style.get("font_size", 28) or 28)
        font = QtGui.QFont(self.style.get("family") or "")
        font.setPixelSize(max(10, int(size * rect.height() / 288.0 * 0.8)))
        font.setWeight(QtGui.QFont.DemiBold)
        metrics = QtGui.QFontMetricsF(font)
        shown = metrics.elidedText(self.text, QtCore.Qt.ElideRight, rect.width() - 16)
        width = metrics.horizontalAdvance(shown)
        x = rect.center().x() - width / 2.0
        y = rect.bottom() - rect.height() * 0.18
        text_path = QtGui.QPainterPath()
        text_path.addText(x, y, font, shown)
        outline = int(self.style.get("outline", DEFAULT_OUTLINE) or 0)
        if outline:
            painter.strokePath(text_path, QtGui.QPen(QtGui.QColor("#000000"), max(1.0, outline * 0.7),
                                                     QtCore.Qt.SolidLine, QtCore.Qt.RoundCap,
                                                     QtCore.Qt.RoundJoin))
        painter.fillPath(text_path, QtGui.QColor(self.style.get("color", "#FFFFFF")))
