# -*- coding: utf-8 -*-
"""العمود اللي على الشمال: الفيديو، الموجة، وتفاصيل السطر المختار.

التلاتة بيقروا من نفس الاختيار: السطر المختار بيتلوّن هنا وفي القايمة وفي
الموجة، فالواجهة بتتقري كأنها كائن واحد مش تلات حاجات منفصلة.
"""
import math
import os
import random

from PySide6 import QtCore, QtGui, QtWidgets

import subtitles
from subtitles import DEFAULT_OUTLINE, reading_speed

from . import bidi, burn_text, theme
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
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self.scene_ = QtWidgets.QGraphicsScene(self)
        self.setScene(self.scene_)
        # الخلفية بتتخزن في كاش: من غير كده كل إطار فيديو كان بيعيد رسم
        # التدرّج كله تحته، وده اللي كان بيبان وميض وإعادة رسم مع كل حركة.
        self.setCacheMode(QtWidgets.QGraphicsView.CacheBackground)
        self.setViewportUpdateMode(QtWidgets.QGraphicsView.MinimalViewportUpdate)
        self.setOptimizationFlag(QtWidgets.QGraphicsView.DontSavePainterState, True)
        self.video_item = None
        self.text = ""
        self.style = {"font_size": subtitles.DEFAULT_FONT_SIZE, "color": "#FFFFFF", "position": "Bottom",
                      "outline": DEFAULT_OUTLINE, "family": ""}
        self._picture = None
        self.player = None
        # مستطيل الصورة جوه السطح (16:9 جوّه المساحة المتاحة)، ومكانه هو اللي
        # بتترسم عليه الترجمة: الترجمة بتتقاس على الصورة مش على الحافة السودا.
        self._frame = QtCore.QRectF()
        self._fitted = None
        # رسالة الحالة: ملف مش بيتفك، أو مفيش فيديو. سطح فاضي من غير كلام
        # معناه المستخدم مش عارف إذا كان البرنامج شغال ولا لأ.
        self.message = ""
        # أول كادر: Qt مابيرسمش أي إطار على QGraphicsVideoItem قبل التشغيل،
        # فالملف اللي اتفتح بيبان مربع فاضي لحد ما المستخدم يضغط تشغيل.
        self.poster_pending = False

    # ---------- الفيديو ----------
    def attach_video(self, path):
        """يوصّل مشغّل الفيديو لو الباكند متاح، وإلا بيسيب الإطار المرسوم."""
        self.detach_video()
        if not HAVE_MEDIA or not path:
            return False
        # مسار مش موجود مش «اتفتح»: المشغّل بيبلع المصدر ويسيب سطح أسود،
        # والمستخدم بيشوف صورة مكسورة من غير سبب. الرفض هنا بيخلي الرسالة
        # تتقال في مكانها بدل ما السطح يفضل ساكت.
        if not os.path.isfile(str(path)):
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

    def video_aspect(self):
        """نسبة الصورة: من الفيديو نفسه لو معروف، وإلا 16:9."""
        try:
            native = self.video_item.nativeSize()
            if native.width() > 0 and native.height() > 0:
                return float(native.width()) / float(native.height())
        except Exception:
            pass
        return 16.0 / 9.0

    def frame_rect(self, viewport=None):
        """مستطيل الصورة جوه المساحة: 16:9 في النص، والحافة السودا حواليه.

        الأول كان الفيديو بيتفرد على عرض السطح وطوله، فالصورة كانت بتتشوه
        (سطح 440x168 = 2.6:1 لصورة 16:9)، والترجمة كانت بتتحسب على ارتفاع
        السطح مش على ارتفاع الصورة.
        """
        rect = QtCore.QRectF(viewport if viewport is not None else self.viewport().rect())
        if rect.width() <= 0 or rect.height() <= 0:
            return rect
        aspect = self.video_aspect()
        width = rect.width()
        height = width / aspect
        if height > rect.height():
            height = rect.height()
            width = height * aspect
        return QtCore.QRectF(rect.left() + (rect.width() - width) / 2.0,
                             rect.top() + (rect.height() - height) / 2.0,
                             width, height)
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
            from PySide6 import QtMultimedia
            if self.player.playbackState() == QtMultimedia.QMediaPlayer.PlaybackState.PlayingState:
                # شغال فعلًا: الإطار الأول مش محتاج، وإيقافه هنا هو العيب نفسه
                return False
        except Exception:
            pass
        try:
            self.player.play()
            self.player.pause()
            self.player.setPosition(0)
        except Exception:
            return False
        return True

    def _fit_video_item(self):
        """بيحط الصورة في مكانها جوّه السطح، وبيتخطّى لو المكان ما اتغيّرش.

        السطح كان بيعيد الضبط في كل resize ولو نفس المقاس، وده بيعيد رسم
        المشهد كله كل مرة (وميض مع كل حركة للنافذة).
        """
        viewport = QtCore.QRectF(self.viewport().rect())
        self._frame = self.frame_rect(viewport)
        if self.video_item is None:
            self._fitted = None
            return
        wanted = (viewport.width(), viewport.height(), self._frame.width(),
                  self._frame.height(), self._frame.left(), self._frame.top())
        if self._fitted == wanted:
            return
        self._fitted = wanted
        self.scene_.setSceneRect(0, 0, viewport.width(), viewport.height())
        self.video_item.setSize(QtCore.QSizeF(self._frame.width(), self._frame.height()))
        self.video_item.setPos(self._frame.left(), self._frame.top())

    def detach_video(self):
        """بيفصل المشغّل. الترتيب هنا مهم: أي إشارة بتوصل بعد مسح المشغّل
        بتبقى على كائن خلص عمره، وده اللي كان بيوقّع البرنامج عند القفل."""
        if self.video_item is not None:
            try:
                self.scene_.removeItem(self.video_item)
            except Exception:
                pass
            self.video_item = None
        player, self.player = self.player, None
        if player is not None:
            try:
                # الإشارات الأول: مشغّل بيتبعت له خطأ وهو بيتمسح كان بيكلّم
                # الكارت بعد ما بقى هو نفسه في الطريق للخروج.
                player.blockSignals(True)
            except Exception:
                pass
            try:
                player.stop()
                player.setVideoOutput(None)
                player.setSource(QtCore.QUrl())
            except Exception:
                pass
            try:
                player.deleteLater()
            except Exception:
                pass
        self._fitted = None
        self._frame = QtCore.QRectF()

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
            # طلب تشغيل حقيقي بيلغي بوستر «أول كادر»: البوستر بيعمل play/pause
            # عشان يجيب الإطار الأول، فلو سبناه يشتغل بعد التحميل بيوقّف
            # التشغيل اللي اتطلب، والمشغّل بيفضل Paused على 0 - اللي هو
            # بالظبط «سطح واقف على أول إطار» اللي المستخدم بيشوفه.
            self.poster_pending = False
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
        if dict(style or {}) == self.style:
            return
        self.style = dict(style or {})
        self.viewport().update()

    def set_message(self, text):
        """كلام على السطح بدل ما يسيب المستخدم قدام صندوق فاضي."""
        text = str(text or "")
        if text == self.message:
            return
        self.message = text
        self.viewport().update()

    # ---------- الرسم ----------
    def sizeHint(self):
        """الارتفاع من العرض بنسبة الصورة: 16:9، وبحد أدنى 160 وأقصى 320.

        السطح كان بياخد الحد الأدنى بس، فالصورة كانت شريط رفيع (440x168)
        والمساحة الفاضية تحت بيروح لمعاينة الأسلوب اللي بتقول نفس الكلام.
        """
        width = self.width() or 320
        return QtCore.QSize(width, int(max(160, min(320, width * 9 / 16.0))))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_video_item()

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QtGui.QColor("#0a0c0e"))
        if self._picture is not None:
            painter.drawImage(self._frame or rect, self._picture)
            return
        if self.video_item is not None:
            # الصورة بتغطي مكانها: رسم التدرّج تحتها كل إطار كان شغل ضايع
            # وسبب الوميض اللي المستخدم شافه.
            return
        # إطار رمادي ضبابي زي التصميم لما مفيش صورة
        gradient = QtGui.QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.7)
        gradient.setColorAt(0.0, QtGui.QColor("#2c3138"))
        gradient.setColorAt(0.55, QtGui.QColor("#1a1e23"))
        gradient.setColorAt(1.0, QtGui.QColor("#0c0f12"))
        painter.fillRect(rect, gradient)

    def drawForeground(self, painter, rect):
        if not self.text and not self.message:
            return
        # المستطيل اللي بيتحسب عليه النص هو اللي بيتشاف فعلًا، مش مستطيل
        # المشهد: المشهد أوسع من النافذة، فالنص كان بيرسم بره الحافة ويتقطع.
        try:
            visible = self.mapToScene(self.viewport().rect()).boundingRect()
            if visible.width() > 0:
                rect = rect.intersected(visible)
        except Exception:
            pass
        if self._frame.isEmpty():
            self._frame = self.frame_rect()
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        # النص بيتقري بمحرك النص بتاع Qt (ترتيب وتوصيل وخط بديل)، ومابيتقصّش:
        # اللي على السطح لازم يكون هو اللي هيتحرق، والحروف ما تنقصش.
        if self.text:
            burn_text.draw(painter, self._frame or rect, self.text, self.style,
                           self.style.get("position", "Bottom"))
        if self.message:
            painter.setPen(QtGui.QColor("#9aa4ae"))
            font = QtGui.QFont()
            font.setPixelSize(13)
            painter.setFont(font)
            painter.drawText(rect.adjusted(14, 14, -14, -14),
                             int(QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap), self.message)
        painter.restore()


class PlayerCard(QtWidgets.QWidget):
    """الفيديو + شريط التحكم + مفتاح «الڤيديو يتبع السطر»."""

    followChanged = QtCore.Signal(bool)
    playToggled = QtCore.Signal(bool)
    # السطر اللي تحت المؤشر: القايمة بتختاره، فالواجهة كلها بتتحرك مع بعضها
    cueFollowed = QtCore.Signal(int)
    # مكان المشغّل بيتحرك: الموجة بتتحرك معاه
    positionMoved = QtCore.Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duration = 0.0
        self.position = 0.0
        self.burned_path = ""
        self._loaded_path = ""
        self.follow = True
        self.playing = False
        # الفتح بيطلب تشغيل، والتشغيل بيبدأ أول ما الملف يبقى جاهز:
        # play() على مشغّل لسه بيحمّل بيرجع Paused على 0، وده بالظبط
        # «سطح واقف على أول إطار».
        self._autoplay_pending = False
        self._lookup = None
        self._shown = None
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
        # رسالة الفشل فيها اسم الملف، والعمود ضيق: بتلفّ بدل ما تتقصّ
        self.error.setWordWrap(True)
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

    def set_cue_lookup(self, lookup):
        """الشاشة بتدّي الكارت دالة: الثواني ← (فهرس السطر، السطر) أو لا شيء."""
        self._lookup = lookup

    def cue_at(self, seconds):
        """السطر اللي بيغطي اللحظة دي، من غير ما نلمس السطح."""
        if self._lookup is None:
            return None
        try:
            return self._lookup(float(seconds))
        except Exception:
            return None

    def follow_position(self, seconds=None):
        """السطر اللي تحت المؤشر بيتعرض على الصورة، والقايمة بتختاره.

        ده اللي كان ناقص: السطح كان بيعرض السطر المختار بس، فطول ما الفيديو
        شغال السطر ما بيمشيش مع الوقت، ومفيش حرق حي على الصورة.
        """
        if not self.follow:
            return None
        if seconds is None:
            seconds = self.position
        found = self.cue_at(seconds)
        if found is None:
            if self._shown is not None:
                self._shown = None
                self.surface.set_text("")
            return None
        index, row = found
        if index != self._shown:
            self._shown = index
            self.cueFollowed.emit(int(index))
        self.surface.set_text(getattr(row, "text", ""))
        return found

    def _on_follow(self, checked):
        self.follow = bool(checked)
        self.followChanged.emit(self.follow)

    def show_cue(self, index, text):
        """السطر المختار بإيد المستخدم: يتعرض فورًا، والاتّباع بيفضل شغال."""
        self._shown = int(index) if index is not None else None
        self.surface.set_text(text)

    def set_style(self, style):
        self.surface.set_style(style)

    def load_video(self, path, autoplay=True):
        self._loaded_path = str(path or "")
        ok = self.surface.attach_video(path)
        if ok:
            self._timer.start()
            self.error.setText("")
            self.error.hide()
            self.surface.set_message("")
            self._watch_player()
            # الفيديو بيفتح شغّال: بنطلب التشغيل دلوقتي، وبيبدأ أول ما الملف
            # يبقى جاهز. طلبه بدري على مشغّل لسه بيحمّل بيرجع Paused على 0.
            # autoplay=False للحالات اللي عايزة إطار واقف بالظبط (البوستر).
            self._autoplay_pending = bool(autoplay)
        else:
            self._timer.stop()
            # إطار ساكت معناه المستخدم مش عارف إذا كان الملف اتفتح ولا لأ
            self.error.setText(tr("player_cannot_open") % os.path.basename(str(path or "")))
            self.error.show()
            self.surface.set_message(self.error.text())
        return ok

    def _watch_player(self):
        """حالة التشغيل بتتقرأ من المشغّل نفسه، مش من زرار المستخدم.

        `playing` كان بيتحط من الزرار بس: لو الفيديو خلص أو المشغّل وقف،
        الزمن كان بيفضل واقف والزرار بيفضل على «إيقاف».

        الربط مرة واحدة لكل مشغّل: كل تحميل بيعمل مشغّل جديد، وربط متكرر
        على نفس المشغّل كان بيخلي الإشارة الواحدة تتنفّذ كذا مرة.
        """
        player = self.surface.player
        if player is None or player is getattr(self, "_watched", None):
            return
        self._watched = player
        try:
            player.playbackStateChanged.connect(self._on_state)
            player.mediaStatusChanged.connect(self._on_media_ready)
            player.errorOccurred.connect(self._on_error)
        except Exception:
            pass

    def _on_media_ready(self, status):
        """أول ما الملف يبقى جاهز، الفيديو اللي اتفتح بيبدأ لوحده."""
        if not self._autoplay_pending:
            return
        try:
            from PySide6 import QtMultimedia
            ready = (QtMultimedia.QMediaPlayer.MediaStatus.LoadedMedia,
                     QtMultimedia.QMediaPlayer.MediaStatus.BufferedMedia)
        except Exception:
            return
        if status not in ready:
            return
        self._autoplay_pending = False
        if self.playing:
            return
        self.play_from_burn()

    def _on_state(self, state):
        if not self._from_current_player():
            return
        try:
            from PySide6 import QtMultimedia
            playing = state == QtMultimedia.QMediaPlayer.PlaybackState.PlayingState
        except Exception:
            playing = False
        if playing != self.playing:
            self.playing = playing
            self.play_btn.setText("\u23f8" if playing else "\u25b6")
            self.playToggled.emit(playing)
        if playing:
            self.follow_position()

    def _from_current_player(self):
        """الإشارة دي من المشغّل اللي على السطح دلوقتي؟

        مشغّل قديم بيتبعت له خطأ بعد ما السطح راح لمشغّل تاني (أو ما بقاش
        فيه مشغّل) إشارته بتتساب: اللي بيتعرض دلوقتي هو اللي يهم.
        """
        player = getattr(self, "_watched", None)
        try:
            return player is not None and self.sender() is player \
                and self.surface.player is player
        except Exception:
            return False

    def _on_error(self, _error, reason=""):
        """ملف مش بيتفك: السطح بيقول السبب بدل ما يفضل فاضي."""
        if not self._from_current_player():
            return
        text = tr("player_cannot_open") % os.path.basename(
            str(self.burned_path or self._loaded_path or ""))
        if reason:
            text = "%s\n%s" % (text, str(reason)[:120])
        self.error.setText(text)
        self.error.show()
        self.surface.set_message(text)

    def load_burned(self, path):
        """الملف المحروق: اللي المستخدم هيشحنه، مش الأصل."""
        if not path or not os.path.isfile(str(path)):
            return False
        self.burned_path = str(path)
        return self.load_video(self.burned_path)

    def play_from_burn(self):
        """التشغيل بيبدأ مع الحرق: لو المؤشر برّه أي سطر، بنروح لبداية

        السطر اللي جاي (أو المختار)، والسطر يظهر على الصورة في نفس اللحظة.
        مكان واحد بيفتح التشغيل: الزرار، والملف اللي بيتفتح لوحده.
        """
        self.start_at_burn()
        self.surface.play()
        self.playing = True
        self.play_btn.setText("\u23f8")
        self.playToggled.emit(self.playing)

    def _toggle_play(self):
        # المستخدم قرر: مفيش تشغيل تلقائي بعد كده، حتى لو الملف لسه بيحمّل
        self._autoplay_pending = False
        if self.playing:
            self.surface.pause()
            self.playing = False
            self.play_btn.setText("\u25b6")
            self.playToggled.emit(self.playing)
        else:
            self.play_from_burn()

    def start_at_burn(self):
        """مكان التشغيل: السطر اللي المؤشر جوّاه، أو اللي بعده من أوله.

        من غير كده التشغيل بيبدأ في نص سطر أو في فراغ بين سطرين، وأول ما
        الحرق يظهر بيبقى السطر اتقطع من أوله.
        """
        here = self.cue_at(self.position)
        if here is not None:
            self.show_cue(here[0], getattr(here[1], "text", ""))
            return here
        nxt = self._next_cue(self.position)
        if nxt is None:
            return None
        self.seek(float(getattr(nxt[1], "start", self.position)))
        self.show_cue(nxt[0], getattr(nxt[1], "text", ""))
        return nxt

    def seek(self, seconds):
        self.set_position(seconds)
        self.surface.seek(seconds)

    def _next_cue(self, seconds):
        """أول سطر بيبدأ بعد اللحظة دي: بنجرّب على خطوات صغيرة معقولة."""
        if self._lookup is None:
            return None
        try:
            start = float(seconds)
            end = float(self.duration or start + 1.0)
        except Exception:
            return None
        step = 0.05
        moment = start
        while moment <= end:
            moment += step
            found = self.cue_at(moment)
            if found is not None:
                return found
        return None

    def _tick(self):
        if not self.playing:
            return
        ms = self.surface.position_ms()
        if ms:
            self.set_position(ms / 1000.0)
            # الصورة والقايمة بيمشوا مع الوقت
            self.follow_position()
            self.positionMoved.emit(self.position)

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
        # مكان الماوس: بيترسم في المسطرة تحت، مش كتلميح راكب على سبانات
        # السطور (التلميح كان بيغطي السطر اللي المستخدم بيحاول يقراه).
        self.hover = None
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
        # زمن الماوس: شارة صغيرة فوق المسطرة، جوه حدود الموجة
        if self.hover is not None:
            stamp = bidi.duration(self.hover)
            metrics = painter.fontMetrics()
            width = metrics.horizontalAdvance(stamp) + 10
            left = rect.left() + rect.width() * (self.hover / self.duration) - width / 2.0
            left = max(rect.left(), min(rect.right() - width, left))
            box = QtCore.QRectF(left, rect.bottom() - 17, width, 15)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor("#1b2026"))
            painter.drawRoundedRect(box, 3, 3)
            painter.setPen(QtGui.QColor(colors["text"]))
            painter.drawText(box, int(QtCore.Qt.AlignCenter), stamp)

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
        if seconds != self.hover:
            self.hover = seconds
            self.update()

    def leaveEvent(self, event):
        if self.hover is not None:
            self.hover = None
            self.update()
        super().leaveEvent(event)


def _time_box():
    """صندوق تايم كود: عنوان صغير فوقه والقيمة جواه (زي التصميم)."""
    frame = QtWidgets.QFrame()
    frame.setObjectName("TimeBox")
    layout = QtWidgets.QVBoxLayout(frame)
    layout.setContentsMargins(8, 4, 8, 6)
    layout.setSpacing(2)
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
        # الفيديو اللي فوق بيحرق السطر حي، فالمعاينة الصغيرة دي بتبقى تكرار
        # بياخد مساحة من غير فايدة
        self.has_video = False
        self._visible = {}
        self._applying = False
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
        # الصف ده جوه QWidget، والتخطيط اللي جوه ويدجت بياخد هوامش الستايل
        # الافتراضية، فالكارت بقى بيطلب ١٨ بكسل عرض و١٨ بكسل ارتفاع زيادة على
        # أي منصة قياسها ضيق. الصف مش محتاج الهوامش دي: الكارت هو اللي بيحط
        # الحواف، وده اللي main بيعمله.
        times.setContentsMargins(0, 0, 0, 0)
        self.from_box, self.from_label, self.from_edit = _time_box()
        self.to_box, self.to_label, self.to_edit = _time_box()
        self.from_edit.editingFinished.connect(lambda: self._commit("start"))
        self.to_edit.editingFinished.connect(lambda: self._commit("end"))
        times.addWidget(self.from_box, 1)      # «من» على اليمين في العربي
        times.addWidget(self.to_box, 1)
        self.times_holder = QtWidgets.QWidget()
        self.times_holder.setLayout(times)
        root.addWidget(self.times_holder)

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
        # مفيش سطر مختار: الكارت ما بيعرضش صناديق فاضية، بيقول إن مفيش حاجة
        # مختارة. الصناديق الفاضية دي هي اللي المستخدم كان بيشوفها مربعات
        # سودة تحت الفيديو.
        self.empty_hint = label("", "DetailMeta")
        self.empty_hint.setWordWrap(True)
        # بيفضل ملزوق تحت العنوان: من غير كده التخطيط بيكبّره على حساب
        # المساحة الفاضية، والنص يبان في نص الكارت
        self.empty_hint.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeading)
        self.empty_hint.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                                      QtWidgets.QSizePolicy.Maximum)
        root.addWidget(self.empty_hint)
        root.addWidget(self.preview_title)
        root.addWidget(self.preview, 1)
        self.retranslate()

    def set_has_video(self, loaded):
        """الفيديو موجود: المعاينة الصغيرة بتختفي، والسطح هو اللي بيعرض الحرق."""
        self.has_video = bool(loaded)
        self._apply_visibility()

    def _show(self, widget, wanted):
        """بيغيّر الظهور بس لما القيمة المطلوبة تتغيّر.

        setVisible بنفس القيمة بيعمل دورة تخطيط في Qt، ودورة التخطيط دي
        بترجّع resizeEvent، فالودجت كان بيلف في حلقة (ووقّع البرنامج).
        """
        wanted = bool(wanted)
        if self._visible.get(id(widget), None) == wanted:
            return
        self._visible[id(widget)] = wanted
        widget.setVisible(wanted)

    def _apply_visibility(self, from_resize=False):
        """مين يبان في الكارت: المحتوى لما فيه سطر، والحاجة اللي بتتنازل الأول.

        `from_resize` بيمسّ المعاينة بس: ارتفاع الكارت بيتغيّر لما نلمس
        الودجتس، فلمسها كلها من resizeEvent كان بيعمل حلقة لا تنتهي.
        """
        if getattr(self, "_applying", False):
            return
        self._applying = True
        try:
            short = self.height() < 260
            has_line = self.line is not None
            if not from_resize:
                for widget, wanted in ((self.times_holder, has_line), (self.speed, has_line),
                                       (self.speed_bar, has_line), (self.style_line, has_line),
                                       (self.empty_hint, not has_line),
                                       (self.flag_btn, has_line)):
                    self._show(widget, wanted)
            show_preview = has_line and not short and not self.has_video
            self._show(self.preview, show_preview)
            self._show(self.preview_title, show_preview)
        finally:
            self._applying = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # لما العمود يبقى قصير (شريط الحرق مفتوح) الكارت بيتزنق وصناديق
        # التايم كود بتتقص. معاينة الأسلوب أول حاجة تتنازل، وهي أصغر جزء.
        # الترتيب: معاينة الأسلوب الأول، وبعدها سطر سرعة القراءة. «من» و«إلى»
        # ما بيصغروش ولا بيتقصّوا في أي حال.
        self._apply_visibility(from_resize=True)
        tight = self.height() < 220
        if hasattr(self, "speed"):
            self.speed.setVisible(not tight)
            self.speed_bar.setVisible(not tight)

    def retranslate(self):
        self.from_label.setText(tr("from_word"))
        self.to_label.setText(tr("to_word"))
        self.flag_btn.setText(tr("flag_line"))
        self.preview_title.setText(tr("style_preview_title"))
        self.empty_hint.setText(tr("no_line_selected_hint"))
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
            self._apply_visibility()
            return
        # مفيش رقم ثقة هنا: القيمة مش معايَرة، واللون في القايمة والسطر
        # المتعلّم هما اللي بيقولوا إن السطر محتاج مراجعة.
        self.title.setText(tr("line_word") % (index + 1))
        self.from_edit.setText(bidi.srt_stamp(line.start))
        self.to_edit.setText(bidi.srt_stamp(line.end))
        self.flag_btn.setChecked(bool(line.flagged))
        seconds = max(0.1, line.end - line.start)
        speed = reading_speed(line.text, seconds)
        self.speed.setText(tr("reading_speed") % bidi.number("%.0f" % speed, tr("chars_second")))
        self.speed_bar.setValue(int(max(0, min(100, speed * 4))))
        self._paint_style()
        self.preview.set_text(line.text)
        self.preview.set_style(self.style)
        self._apply_visibility()

    def set_style(self, style):
        self.style = dict(style or {})
        self._paint_style()
        self.preview.set_style(self.style)

    def _paint_style(self):
        if not self.style:
            self.style_line.setText("")
            return
        family = self.style.get("family") or tr("lang_auto")
        bits = ["%s %s" % (family, bidi.number(self.style.get("font_size", subtitles.DEFAULT_FONT_SIZE))),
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
        # السطور اللي اترسمت آخر مرة: اللي في المعاينة هو اللي في الحرق
        self.drawn = []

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
        # نفس راسم نص الحرق: السطر بيتقري صح (عربي فيه رقم أو كلمة لاتينية
        # كان بيتطبع فوق نفسه)، ولو طويل بيتلفّ على سطرين بدل ما يتقصّ.
        self.drawn = burn_text.draw(painter, rect, self.text, self.style,
                                    self.style.get("position", "Bottom"))
