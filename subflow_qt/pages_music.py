# -*- coding: utf-8 -*-
"""صفحة فصل الموسيقى: تجهيز حزمة demucs، والخيار اللي بيستخدمها قبل التفريغ.

التجهيز نفسه شغل musicpack.MusicPack: بينزّل الحزم في فولدر مؤقت، بيجرّبها على
ثانية صوت، وبعدين بيحطها في مكانها. الصفحة بتتابع الحالة كل ربع ثانية وبتعرض
النص بالعربي من نفس دوال المحرك (pack_text / pack_failure).
"""
from PySide6 import QtCore, QtWidgets

from .pages import _scroll
from .strings import tr
from .widgets import button, card, label


class MusicPage(QtWidgets.QWidget):
    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)

        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        self.title = label("", "H1")
        root.addWidget(self.title)

        self.pack_card, pl = card()
        self.pack_title = label("", "H2")
        self.state_label = label("", "Status", wrap=True)
        self.note = label("", "Muted", wrap=True)
        row = QtWidgets.QHBoxLayout()
        self.action_btn = button("", "Primary")
        self.action_btn.clicked.connect(self.toggle)
        row.addWidget(self.action_btn)
        row.addStretch(1)
        pl.addWidget(self.pack_title)
        pl.addWidget(self.state_label)
        pl.addWidget(self.note)
        pl.addLayout(row)
        root.addWidget(self.pack_card)

        self.use_card, ul = card()
        self.use_title = label("", "H2")
        self.demucs_cb = QtWidgets.QCheckBox()
        self.demucs_cb.setChecked(bool(settings.get("demucs")))
        self.demucs_cb.toggled.connect(self._on_toggle)
        self.use_note = label("", "Muted", wrap=True)
        ul.addWidget(self.use_title)
        ul.addWidget(self.demucs_cb)
        ul.addWidget(self.use_note)
        root.addWidget(self.use_card)
        root.addStretch(1)

        footer = QtWidgets.QWidget()
        footer.setObjectName("Page")
        foot = QtWidgets.QVBoxLayout(footer)
        foot.setContentsMargins(28, 10, 28, 20)
        self.status_card, sl = card()
        self.status = label("", "Status", wrap=True)
        sl.addWidget(self.status)
        foot.addWidget(self.status_card)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(_scroll(inner), 1)
        outer.addWidget(footer)

        self.retranslate()
        self.refresh()

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("nav_music"))
        self.pack_title.setText(tr("music_pack_title"))
        self.use_title.setText(tr("music_option_title"))
        self.demucs_cb.setText(tr("music_toggle"))
        self.refresh()

    # ---------- الحالة ----------
    def refresh(self):
        busy = False
        state = "missing"
        try:
            busy = bool(self.engine.musicpack_busy())
            state = str(self.engine.musicpack_state())
        except Exception:
            state = "missing"
        if busy:
            phase, detail = self.engine.musicpack_phase()
            seconds = int(self.engine.musicpack_elapsed())
            self.state_label.setText(str(self.engine.musicpack_text(detail or phase, seconds)))
            self.action_btn.setText(tr("music_cancel"))
            self.action_btn.setObjectName("Danger")
            if not self._timer.isActive():
                self._timer.start()
        else:
            if self._timer.isActive():
                self._timer.stop()
            if state == "ready":
                self.state_label.setText(tr("music_ready"))
                self.action_btn.setText(tr("music_finish"))
            elif state == "model-missing":
                self.state_label.setText(tr("music_model_missing"))
                self.action_btn.setText(tr("music_finish"))
            else:
                self.state_label.setText(tr("music_missing"))
                self.action_btn.setText(tr("music_install"))
            self.action_btn.setObjectName("Primary")
        self.note.setText("" if state == "ready" else tr("music_need_install"))
        ready = state == "ready"
        self.demucs_cb.setEnabled(ready)
        if not ready and self.demucs_cb.isChecked():
            self.demucs_cb.setChecked(False)
        self.use_note.setText("" if ready else tr("music_need_install"))
        self._repolish()

    def _repolish(self):
        self.action_btn.style().unpolish(self.action_btn)
        self.action_btn.style().polish(self.action_btn)

    # ---------- أفعال ----------
    def toggle(self):
        if self.engine.musicpack_busy():
            self.engine.musicpack_stop()
            self.status.setText(tr("stopping"))
            self.refresh()
            return
        state = str(self.engine.musicpack_state())
        model_only = state == "model-missing"
        if not self.engine.musicpack_start(model_only=model_only):
            self.status.setText(tr("music_failed") % tr("music_need_install"))
            return
        self.status.setText(tr("music_install"))
        self.refresh()

    def _on_toggle(self, checked):
        self.settings["demucs"] = bool(checked)
        try:
            self.engine.save_settings(self.settings)
        except Exception:
            self.engine.log_exception("save_settings failed")

    # ---------- واجهة النافذة ----------
    def is_busy(self):
        return False

    def has_unsaved(self):
        return False

    def shutdown(self):
        if self._timer.isActive():
            self._timer.stop()
