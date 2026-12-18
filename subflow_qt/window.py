# -*- coding: utf-8 -*-
import os
import sys
import time

from PySide6 import QtCore, QtGui, QtWidgets

import i18n
import memory_io
from . import icons, routing, theme, worker
from . import UI_NAME, UI_VERSION
from .pages import LogPage, SettingsPage, TranscribePage
from .pages_editor import EditorPage
from .pages_check import CheckPage
from .pages_music import MusicPage
from .pages_export import ExportPage
from .pages_tools import BurnPage, TranslatePage
from .strings import tr
from .watch_panel import WatchPanel
from .widgets import label
from .widgets import PathPicker, label


class MainWindow(QtWidgets.QMainWindow):
    folderDropped = QtCore.Signal(str)

    NAV = (("nav_transcribe", "transcribe"), ("nav_translate", "translate"), ("nav_burn", "burn"),
           ("nav_export", "export"), ("nav_editor", "editor"), ("nav_music", "music"),
           ("nav_check", "check"), ("nav_log", "log"), ("nav_settings", "settings"))

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        # عرض رسائل المحرك بيتسجّل هنا (الخيط الرئيسي) بدل استيراد engine جوّه الخيط
        render = getattr(engine, "render", None)
        if callable(render):
            worker.set_renderer(render)
        self.setObjectName("Root")
        # على شاشة 1080p بتكبير 200% المساحة المنطقية بتبقى 960x540 تقريبًا،
        # فحجم أدنى ثابت 900x640 كان هيطلع بره الشاشة. بنحسب من المتاح فعلاً.
        width, height, min_w, min_h = self._start_size()
        # الحد الأدنى لازم يكون أصغر من أو يساوي حجم البداية، وإلا Qt بيكبّر النافذة
        # عن الشاشة على 150% في شاشة 1366x768.
        self.setMinimumSize(min(min_w, width), min(min_h, height))
        self.resize(width, height)
        self.ask_quit = self._ask_quit
        self._quitting = False
        self._tray_hidden = False
        self._tray_close_shown = False
        self._last_watch_notice = float("-inf")
        self.session = {"video": "", "srt": "", "translated": ""}
        try:
            engine.configure_keys(settings)
        except Exception:
            engine.log_exception("configure_keys failed")

        central = QtWidgets.QWidget()
        central.setObjectName("Root")
        self.setCentralWidget(central)
        row = QtWidgets.QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        self.side = QtWidgets.QWidget()
        side = self.side
        side.setObjectName("Sidebar")
        side.setFixedWidth(self._sidebar_width())
        sl = QtWidgets.QVBoxLayout(side)
        sl.setContentsMargins(14, 22, 14, 18)
        sl.setSpacing(6)
        sl.addWidget(label(UI_NAME, "Brand"))
        sl.addWidget(label("v%s · engine %s" % (UI_VERSION, engine.APP_VERSION), "Version"))
        sl.addSpacing(14)

        self.stack = QtWidgets.QStackedWidget()
        self.transcribe = TranscribePage(engine, settings)
        self.translate = TranslatePage(engine, settings)
        self.burn = BurnPage(engine, settings)
        self.export_page = ExportPage(engine, settings)
        self.editor = EditorPage(engine, settings)
        # معاينة الكادر في المحرر بتاخد الستايل من صفحة الحرق نفسها، فاللي
        # بيتشاف هو اللي هيتحرق لما المستخدم يضغط «ابدأ الحرق» بعد كده.
        self.editor.burn_style_provider = self.burn.current_burn
        self.music = MusicPage(engine, settings)
        self.check_page = CheckPage(engine, settings)
        self.logs = LogPage(engine)
        self.prefs = SettingsPage(engine, settings)
        self.pages = [self.transcribe, self.translate, self.burn, self.export_page,
                      self.editor, self.music, self.check_page, self.logs, self.prefs]
        # المحرر كمان: المزامنة مع الصوت بتشغّل خيط، فلازم النافذة تستناه قبل القفل
        self.workers = [self.transcribe, self.translate, self.burn, self.export_page,
                        self.check_page, self.editor]
        for page in self.pages:
            self.stack.addWidget(page)

        self.nav = []
        group = QtWidgets.QButtonGroup(self)
        group.setExclusive(True)
        for index, (key, icon_name) in enumerate(self.NAV):
            btn = QtWidgets.QPushButton()
            btn.setObjectName("Nav")
            btn.setCheckable(True)
            btn.setIconSize(QtCore.QSize(20, 20))
            btn.setCursor(QtCore.Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, i=index: self.stack.setCurrentIndex(i))
            group.addButton(btn)
            sl.addWidget(btn)
            self.nav.append((btn, key))
        self.nav[0][0].setChecked(True)
        sl.addStretch(1)

        row.addWidget(side)      # أول عنصر: يمين في العربي، شمال في الإنجليزي
        row.addWidget(self.stack, 1)

        # الملف اللي بيتسحب على صفحة التفريغ مش لازم يكون فيديو: النافذة هي
        # اللي بتعرف الصفحات، فهي اللي بتوّدي كل نوع لمكانه.
        self.transcribe.router = self.route_paths
        # النافذة كلها هدف سحب: مش صندوق واحد بيتصوّب عليه
        self.setAcceptDrops(True)
        self._drop_frame = QtWidgets.QFrame(self)
        self._drop_frame.setObjectName("WindowDropFrame")
        self._drop_frame.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self._drop_frame.hide()
        for picker in self.findChildren(PathPicker):
            picker.folderDropped.connect(self.folderDropped)
        for page in self.workers:
            page.busyChanged.connect(self._on_busy)
        self.transcribe.translateRequested.connect(self._to_translate)
        self.transcribe.burnRequested.connect(self._to_burn)
        self.translate.translated.connect(self._on_translated)
        self.translate.burnRequested.connect(self._burn_after_translate)
        self.prefs.darkChanged.connect(self.set_dark)
        self.prefs.fontScaleChanged.connect(self.set_font_scale)
        self.prefs.languageChanged.connect(self.set_language)
        self.prefs.keysChanged.connect(self.translate.refresh_engines)
        self.prefs.updateCheckChanged.connect(self.set_update_check)
        self.watch = WatchPanel(self.transcribe)
        self.transcribe.install_watch_panel(self.watch)
        self._init_tray()
        self._refresh_icons()
        self.retranslate()
        self._standing_down = False
        # ملفات جاية من قايمة كليك يمين في المستكشف: المحرك بيسيبها في طابور،
        # والنافذة بتسحبه هنا على خيط الواجهة (خيط البورت ما ينفعش يلمس Qt)
        self.open_timer = QtCore.QTimer(self)
        self.open_timer.setInterval(300)
        self.open_timer.timeout.connect(self._take_open_paths)
        self.open_timer.start()
        # نبض الجلسة: بنسأل المحرك كل ٥ ثواني لو نسخة تانية خدت الجلسة
        self.session_timer = QtCore.QTimer(self)
        self.session_timer.setInterval(5000)
        self.session_timer.timeout.connect(self._watch_session)
        self.session_timer.start()

    # ---------- تنقّل ----------
    def show_page(self, page):
        index = self.pages.index(page)
        self.stack.setCurrentIndex(index)
        self.nav[index][0].setChecked(True)

    def _to_translate(self, srt):
        self.session.update(video=self.transcribe.last_video, srt=srt)
        self.translate.set_srt(srt)
        self.show_page(self.translate)

    def _to_burn(self, video, srt):
        self.session.update(video=video, srt=srt)
        self.burn.set_inputs(video, srt)
        self.show_page(self.burn)

    def _on_translated(self, path):
        self.session["translated"] = path

    def _burn_after_translate(self, srt):
        self.burn.set_inputs(self.session.get("video", ""), srt)
        self.show_page(self.burn)

    # ---------- السحب على النافذة كلها ----------
    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            self._set_drop_hover(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._set_drop_hover(False)

    def dropEvent(self, event):
        self._set_drop_hover(False)
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        if self.transcribe.is_busy() or self.transcribe.locked:
            # Qt can deliver a drop rejected by the disabled panel to this
            # window. Consuming that event must not sneak it into the queue.
            self._drop_notice(tr("drop_busy"))
            return
        folders = [path for path in paths if os.path.isdir(path)]
        files = [path for path in paths if path not in folders]
        messages = []
        if folders:
            # The separate watch panel owns enabling or repointing a watch.
            self.folderDropped.emit(folders[0])
            messages.append(tr("drop_folder_unconnected") % os.path.basename(folders[0]))
        if files:
            if any(path.lower().endswith(tuple(self.engine.INPUT_EXTS)) for path in files):
                self.show_page(self.transcribe)
            # Let routing choose the destination instead of overriding it afterward.
            self.transcribe.add_paths(files)
            messages.append(self.transcribe.status.text())
        if folders or self.stack.currentWidget() is not self.transcribe:
            self._drop_notice("  \u00b7  ".join(messages))

    def _drop_notice(self, message):
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        bar.showMessage(message, 8000)

    def _set_drop_hover(self, on):
        if on:
            self._drop_frame.setGeometry(self.rect())
            self._drop_frame.raise_()
        self._drop_frame.setVisible(on)

    # ---------- ملفات من كليك يمين في المستكشف ----------
    def _take_open_paths(self):
        take = getattr(self.engine, "take_open_paths", None)
        if not callable(take):
            return
        try:
            paths = take()
        except Exception:
            self.engine.log_exception("take_open_paths failed")
            return
        if paths:
            self.open_paths(paths)

    def open_paths(self, paths):
        """ملف من قايمة كليك يمين: النافذة بتظهر، والملف بياخد مساره ويبدأ.

        الفيديو والصوت بيروحوا للتفريغ ويبدأ على طول، لأن ده كل الغرض من اللفة دي.
        الترجمة والنص والمستند بيروحوا لمكانهم في route_paths. النوع اللي التطبيق
        ما بيعرفهوش بيتقال في رسالة، مش في سطر حالة ممكن ما يتشافش في نافذة لسه ظاهرة.
        """
        self._restore_window()
        self.show_page(self.transcribe)
        groups = routing.split(paths, self.engine.INPUT_EXTS)
        usable = any(groups.get(kind) for kind in
                     (routing.MEDIA, routing.SUBTITLE, routing.TEXT, routing.PAIRS,
                      routing.DOCUMENT))
        added = self.transcribe.add_paths(paths)
        if added and not self.transcribe.is_busy() and not self.transcribe.locked:
            self.transcribe.start()
        elif not usable:
            name = os.path.basename(str(paths[0])) if paths else ""
            QtWidgets.QMessageBox.information(self, "SubFlow",
                                              tr("route_unknown") % name)

    def route_paths(self, paths):
        """كل ملف مش فيديو اتسحب على صفحة التفريغ: نوعه، ومكانه، ورد للمستخدم.

        بيرجّع سطر واحد يتحط جنب الملفات لو كان فيه فيديو معاهم، أو يبقى هو
        رد الصفحة لو السحب كله ملفات مش فيديو.
        """
        groups = routing.split(paths, self.engine.INPUT_EXTS)
        said = []
        subtitles = groups.get(routing.SUBTITLE) or []
        if subtitles:
            name = os.path.basename(subtitles[0])
            if self.editor.has_unsaved():
                # Routing can run with the editor hidden. Even reopening the
                # same path would reload the file and reset its undo history.
                said.append(tr("route_subtitle_unsaved") % name)
            else:
                self.show_page(self.editor)
                self.editor.picker.set_path(subtitles[0])
                key = "route_subtitle_first" if len(subtitles) > 1 else "route_subtitle"
                said.append(tr(key) % name)
        pairs = groups.get(routing.PAIRS) or []
        if pairs:
            try:
                count = len(memory_io.read_pairs(pairs[0]))
            except Exception:
                count = 0
            self.prefs.offer_glossary(pairs[0])
            said.append(tr("route_pairs") % count if count else tr("route_text"))
            self.stack.setCurrentWidget(self.prefs)
            self.nav[8][0].setChecked(True)
        texts = groups.get(routing.TEXT) or []
        if texts:
            # نص من غير توقيتات: مكانه صفحة الترجمة في وضع النص، والناتج ملف
            # نصي مترجم - مش ترجمة، لأن مفيش توقيتات نخترعها
            self.stack.setCurrentWidget(self.translate)
            self.nav[1][0].setChecked(True)
            self.translate.picker.set_path(texts[0])
            said.append(tr("route_text"))
        documents_in = groups.get(routing.DOCUMENT) or []
        if documents_in:
            # المستند بيستخرج نصه ويترجم في نفس وضع النص
            self.stack.setCurrentWidget(self.translate)
            self.nav[1][0].setChecked(True)
            self.translate.picker.set_path(documents_in[0])
            said.append(tr("route_document") % os.path.basename(documents_in[0]))
        # كل سبب رفض ليه رسالة، لأن لكل سبب حل مختلف عند المستخدم
        for kind, key in (("encrypted", "doc_encrypted"), ("broken", "doc_broken"),
                          ("no_text", "doc_no_text"), ("legacy_word", "doc_legacy_word"),
                          ("legacy_excel", "doc_legacy_excel"),
                          ("legacy_powerpoint", "doc_legacy_powerpoint"),
                          ("presentation", "doc_presentation"),
                          ("apple_document", "doc_apple"), (routing.PDF, "doc_pdf")):
            found = groups.get(kind) or []
            if found:
                said.append(tr(key) % os.path.basename(found[0]))
        unknown = groups.get(routing.UNKNOWN) or []
        if unknown:
            said.append(tr("route_unknown") % os.path.basename(unknown[0]))
        return "  \u00b7  ".join(said)

    def _on_busy(self, _busy=None):
        for page in self.workers:
            others = any(other.is_busy() for other in self.workers if other is not page)
            page.set_locked(others)
        for index, page in enumerate(self.pages):
            btn = self.nav[index][0]
            btn.setProperty("busy", "true" if page in self.workers and page.is_busy() else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if not self.transcribe.is_busy() and self.transcribe.last_result:
            self.session.update(video=self.transcribe.last_video, srt=self.transcribe.last_result)
            self.translate.offer_last(self.transcribe.last_result)

    # ---------- مظهر ولغة ----------
    def set_update_check(self, enabled):
        """Settings switch: applied to the live notice, which gates its own call."""
        notice = getattr(self, "update_notice", None)
        if notice is not None:
            notice.set_enabled(bool(enabled))

    def _refresh_icons(self):
        colors = theme.palette(bool(self.settings.get("dark")))
        for (btn, _key), (_k, icon_name) in zip(self.nav, self.NAV):
            btn.setIcon(icons.icon(icon_name, colors["muted"], colors["accent"]))
        self.translate.set_icon_colors(colors)

    def retranslate(self):
        self.setWindowTitle("%s %s" % (UI_NAME, UI_VERSION))
        for btn, key in self.nav:
            btn.setText("  " + tr(key))
        for page in self.pages:
            page.retranslate()
        self.watch.retranslate()
        self.app_menu.setTitle(tr("watch_app_menu"))
        self.open_action.setText(tr("watch_open_app"))
        self.activity_action.setText(tr("watch_activity"))
        self.app_activity_action.setText(tr("watch_activity"))
        self.quit_action.setText(tr("watch_quit_app"))
        self.app_quit_action.setText(tr("watch_quit_app"))
        self._sync_tray()

    def apply_direction(self):
        rtl = i18n.language() == "ar"
        QtWidgets.QApplication.setLayoutDirection(QtCore.Qt.RightToLeft if rtl else QtCore.Qt.LeftToRight)

    def _save_settings(self):
        """حفظ من النافذة نفسها: الرفض بيتقال، مش يتبلع.

        نفس قاعدة صفحة الإعدادات: القرار في المحرك، والإظهار هنا. اللغة والثيم
        بيتغيّروا من النافذة كمان، مش من الصفحة بس.
        """
        # الرفض هو False صريحة: محرك مزيّف أو قديم بيرجّع None، وده مش رفض
        if self.engine.save_settings(self.settings) is not False:
            return True
        QtWidgets.QMessageBox.warning(self, tr("nav_settings"), tr("settings_not_saved"))
        return False

    def set_dark(self, dark):
        self.settings["dark"] = bool(dark)
        theme.apply(QtWidgets.QApplication.instance(), bool(dark),
                    self.settings.get("font_scale", 100))
        self._refresh_icons()
        self._save_settings()

    def set_font_scale(self, scale):
        """حجم خط جديد من الإعدادات: بنعيد تطبيق الثيم على طول."""
        self.settings["font_scale"] = int(scale or 100)
        theme.apply(QtWidgets.QApplication.instance(), bool(self.settings.get("dark")),
                    self.settings["font_scale"])
        self._refresh_icons()

    # ---------- مقاسات الشاشة ----------
    @staticmethod
    def _available():
        screen = QtWidgets.QApplication.primaryScreen()
        if screen is None:
            return None
        try:
            return screen.availableGeometry()
        except Exception:
            return None

    def _start_size(self):
        """حجم البداية والحد الأدنى، مقصوصين على المساحة المتاحة بعد التكبير."""
        rect = self._available()
        if rect is None or rect.width() < 200 or rect.height() < 200:
            return 1060, 760, 900, 560
        # 24 و60 بيسيبوا مساحة لإطار النافذة وشريط المهام
        available_w = max(480, rect.width() - 24)
        available_h = max(360, rect.height() - 60)
        width = min(1060, available_w)
        height = min(760, available_h)
        return width, height, min(900, width), min(560, height)

    def _sidebar_width(self):
        """عرض القايمة الجانبية من أطول نص فيها، مش رقم ثابت.

        على 200% والنص العربي الطويل، 220px كانت بتقطع «الإعدادات» و«التفريغ».
        """
        margin = 14 * 2
        icon = 20 + 10
        widest = 0
        metrics = self.fontMetrics()
        for key, _icon in self.NAV:
            try:
                widest = max(widest, metrics.horizontalAdvance(tr(key)))
            except Exception:
                widest = max(widest, 90)
        wanted = widest + margin + icon + 18
        rect = self._available()
        ceiling = int(rect.width() * 0.34) if rect is not None and rect.width() > 400 else 320
        # السقف بيكسب على الأرضية: في شاشة ضيقة، 190 ثابتة كانت بتكسر نسبة الـ34%
        return max(170, min(ceiling, max(200, wanted)))

    def showEvent(self, event):
        """لو النافذة طلعت أكبر من الشاشة (شاشة تانية بتكبير مختلف)، بنصغّرها مرة واحدة."""
        super().showEvent(event)
        if getattr(self, "_fitted", False):
            return
        self._fitted = True
        try:
            rect = self._available()
            if rect is None:
                return
            limit_w = max(480, rect.width() - 24)
            limit_h = max(360, rect.height() - 60)
            if self.width() > limit_w or self.height() > limit_h:
                self.resize(min(self.width(), limit_w), min(self.height(), limit_h))
        except Exception:
            self.engine.log_exception("showEvent fit failed")

    def set_language(self, code):
        code = "en" if str(code).startswith("en") else "ar"
        i18n.set_language(code)
        self.settings["ui_language"] = code
        self.apply_direction()
        self.retranslate()
        try:
            self.side.setFixedWidth(self._sidebar_width())
        except Exception:
            self.engine.log_exception("sidebar width after language change failed")
        # الرفض بيتقال، والاختيار شغال في الذاكرة لحد ما البرنامج يقفل
        self._save_settings()

    def _init_tray(self):
        assets = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(__file__)))
        icon = QtGui.QIcon(os.path.join(assets, "app.ico"))
        if icon.isNull():
            icon = icons.icon("transcribe", "#1f7a64")
        self.setWindowIcon(icon)
        self.tray = QtWidgets.QSystemTrayIcon(icon, self)
        self.tray_menu = QtWidgets.QMenu(self)
        self.open_action = self.tray_menu.addAction("", self._restore_window)
        self.activity_action = self.tray_menu.addAction("", self._open_watch_activity)
        self.tray_menu.addSeparator()
        self.quit_action = self.tray_menu.addAction("", self._request_quit)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.messageClicked.connect(self._open_watch_activity)
        self.app_menu = self.menuBar().addMenu("")
        self.app_activity_action = self.app_menu.addAction("", self._open_watch_activity)
        self.app_menu.addSeparator()
        self.app_quit_action = self.app_menu.addAction("", self._request_quit)
        self.app_quit_action.setShortcut(QtGui.QKeySequence("Ctrl+Q"))
        self.watch.configured.connect(self._sync_tray)
        self.watch.notice.connect(self._watch_notice)

    def _sync_tray(self):
        active = bool(self.watch.folder) and QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()
        self.watch.has_tray = active
        self.watch._refresh_status()
        self.tray.setToolTip("SubFlow: " + tr("watch_title"))
        self.tray.setVisible(active)

    def _tray_activated(self, reason):
        if reason in (QtWidgets.QSystemTrayIcon.Trigger, QtWidgets.QSystemTrayIcon.DoubleClick):
            self._restore_window()

    def _restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self._tray_hidden:
            self._tray_hidden = False
            QtWidgets.QApplication.instance().setQuitOnLastWindowClosed(self._previous_quit_policy)

    def _open_watch_activity(self):
        self._restore_window()
        self.show_page(self.transcribe)
        self.watch.show_activity()

    def _watch_notice(self, text):
        if self._tray_hidden and time.monotonic() - self._last_watch_notice >= 30:
            self._last_watch_notice = time.monotonic()
            self.tray.showMessage(tr("watch_activity"), text, QtWidgets.QSystemTrayIcon.Warning)

    def _request_quit(self):
        if self._quitting:
            return
        self._quitting = True
        if self._tray_hidden:
            self._restore_window()
        try:
            self.close()
        finally:
            self._quitting = False

    # ---------- قفل ----------
    def _ask_quit(self):
        answer = QtWidgets.QMessageBox.question(self, "SubFlow", tr("confirm_quit"))
        return answer == QtWidgets.QMessageBox.Yes

    def _watch_session(self):
        """لو نسخة تانية خدت الجلسة: بنوقف الشغل زي زرار الإلغاء، وبعدين نقفل بهدوء."""
        if self._standing_down:
            return                       # الرسالة بتظهر مرة واحدة بس
        try:
            lost = self.engine.session_lost()
        except Exception:
            lost = False
        if not lost:
            return
        self.session_timer.stop()
        self._standing_down = True
        self.watch.closing = True
        if self._tray_hidden:
            self._restore_window()
        for page in self.workers:
            try:
                if page.is_busy():
                    page.cancel()          # نفس مسار زرار «إلغاء»، والخيط بيفك لوحده
            except Exception:
                self.engine.log_exception("session stand-down cancel failed")
        message = tr("session_lost")
        try:
            editor = getattr(self, "editor", None)
            if editor is not None and editor.has_unsaved():
                message += "\n" + tr("session_lost_unsaved")
            else:
                message += "\n" + tr("session_lost_kept")
        except Exception:
            self.engine.log_exception("session stand-down message failed")
        QtWidgets.QMessageBox.information(self, "SubFlow", message)
        self.close()

    def closeEvent(self, event):
        app = QtWidgets.QApplication.instance()
        if not self._quitting and not self._standing_down and not app.isSavingSession():
            self._sync_tray()
            if self.tray.isVisible():
                event.ignore()
                if not self._tray_hidden:
                    self._previous_quit_policy = app.quitOnLastWindowClosed()
                self._tray_hidden = True
                app.setQuitOnLastWindowClosed(False)
                if self.watch.activity_dialog:
                    self.watch.activity_dialog.close()
                self.hide()
                if not self._tray_close_shown:
                    self._tray_close_shown = True
                    self.tray.showMessage("SubFlow", tr("watch_tray_hint"))
                return
        self.watch.closing = True
        try:
            self._close_app(event)
        finally:
            self.watch.closing = self._standing_down

    def _close_app(self, event):
        busy = [page for page in self.workers if page.is_busy()]
        if busy:
            # وقت الوقوف بسبب نسخة تانية مفيش سؤال: الشغل بيتلغي زي زرار الإلغاء
            if not self._standing_down and not self.ask_quit():
                event.ignore()
                return
            for page in busy:
                page.cancel()
            if not all(page.wait_for_thread(8000) for page in busy):
                # لسه بيوقّف ffmpeg/الموديل: بنسيب النافذة مفتوحة وبنقول للمستخدم،
                # بدل ما ضغطته على القفل تتجاهل من غير كلمة
                QtWidgets.QMessageBox.information(self, "SubFlow", tr("close_wait"))
                event.ignore()
                return
        # استيراد/تصدير الذاكرة بيمشي في خيط برضه: القفل وقت شغل بيسيب
        # QThread شغال، وQt بيعمل abort للتطبيق كله.
        prefs = getattr(self, "prefs", None)
        if prefs is not None and prefs.is_busy() and not prefs.wait_for_thread(8000):
            QtWidgets.QMessageBox.information(self, "SubFlow", tr("close_wait"))
            event.ignore()
            return
        editor = getattr(self, "editor", None)
        if editor is not None and editor.has_unsaved():
            answer = QtWidgets.QMessageBox.question(
                self, "SubFlow", tr("editor_unsaved_quit"))
            if answer != QtWidgets.QMessageBox.Yes:
                event.ignore()
                return
        # A QThread may have finished during wait_for_thread while the GUI was
        # blocked. Record its queued results before marking anything interrupted.
        if self.watch.active:
            QtCore.QCoreApplication.sendPostedEvents(self.transcribe, QtCore.QEvent.MetaCall)
        self.watch.shutdown()
        self.tray.hide()
        app = QtWidgets.QApplication.instance()
        if self._tray_hidden:
            self._tray_hidden = False
            app.setQuitOnLastWindowClosed(self._previous_quit_policy)
        self.engine.save_settings(self.settings)
        event.accept()
