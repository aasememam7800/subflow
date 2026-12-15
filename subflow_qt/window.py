# -*- coding: utf-8 -*-
from PySide6 import QtCore, QtWidgets

import i18n
from . import icons, theme
from . import UI_NAME, UI_VERSION
from .pages import LogPage, SettingsPage, TranscribePage
from .pages_editor import EditorPage
from .pages_check import CheckPage
from .pages_music import MusicPage
from .pages_export import ExportPage
from .pages_tools import BurnPage, TranslatePage
from .strings import tr
from .widgets import label


class MainWindow(QtWidgets.QMainWindow):
    NAV = (("nav_transcribe", "transcribe"), ("nav_translate", "translate"), ("nav_burn", "burn"),
           ("nav_export", "export"), ("nav_editor", "editor"), ("nav_music", "music"),
           ("nav_check", "check"), ("nav_log", "log"), ("nav_settings", "settings"))

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.setObjectName("Root")
        self.setMinimumSize(900, 640)
        self.resize(1060, 760)
        self.ask_quit = self._ask_quit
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

        side = QtWidgets.QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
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

        for page in self.workers:
            page.busyChanged.connect(self._on_busy)
        self.transcribe.translateRequested.connect(self._to_translate)
        self.transcribe.burnRequested.connect(self._to_burn)
        self.translate.translated.connect(self._on_translated)
        self.translate.burnRequested.connect(self._burn_after_translate)
        self.prefs.darkChanged.connect(self.set_dark)
        self.prefs.languageChanged.connect(self.set_language)
        self.prefs.keysChanged.connect(self.translate.refresh_engines)
        self._refresh_icons()
        self.retranslate()
        self._standing_down = False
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

    def apply_direction(self):
        rtl = i18n.language() == "ar"
        QtWidgets.QApplication.setLayoutDirection(QtCore.Qt.RightToLeft if rtl else QtCore.Qt.LeftToRight)

    def set_dark(self, dark):
        self.settings["dark"] = bool(dark)
        theme.apply(QtWidgets.QApplication.instance(), bool(dark))
        self._refresh_icons()
        self.engine.save_settings(self.settings)

    def set_language(self, code):
        code = "en" if str(code).startswith("en") else "ar"
        i18n.set_language(code)
        self.settings["ui_language"] = code
        self.apply_direction()
        self.retranslate()
        self.engine.save_settings(self.settings)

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
        editor = getattr(self, "editor", None)
        if editor is not None and editor.has_unsaved():
            answer = QtWidgets.QMessageBox.question(
                self, "SubFlow", tr("editor_unsaved_quit"))
            if answer != QtWidgets.QMessageBox.Yes:
                event.ignore()
                return
        self.engine.save_settings(self.settings)
        event.accept()
