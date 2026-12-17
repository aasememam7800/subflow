# -*- coding: utf-8 -*-
"""نافذة التجهيز: إيه اللي ناقص، وإيه اللي بيحصل بعد كده، وإزاي يتصلّح.

مش بتمنع البرنامج: المستخدم يقدر يقفلها ويشتغل باللي موجود، وبتفتح تاني
من زرار «التجهيز» في الشريط السفلي.
"""
from PySide6 import QtCore, QtWidgets

from .strings import tr
from .widgets import button, label


class SetupPanel(QtWidgets.QDialog):
    """أربع حاجات بتمنع أول نتيجة، كل واحدة بحالتها وزرارها."""

    fixRequested = QtCore.Signal()
    musicRequested = QtCore.Signal()

    def __init__(self, engine, settings=None, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.settings = dict(settings or {})
        self.setObjectName("Setup")
        self.setModal(False)
        self.setWindowTitle(tr("setup_open"))
        self.setMinimumWidth(620)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        head = QtWidgets.QHBoxLayout()
        self.title = label("", "PanelTitle")
        self.close_btn = button("\u00d7", "Mini")
        self.close_btn.clicked.connect(self.close)
        head.addWidget(self.close_btn)
        head.addWidget(self.title)
        head.addStretch(1)
        root.addLayout(head)

        self.rows = {}
        for key in ("ffmpeg", "packages", "model", "demucs"):
            card = QtWidgets.QFrame()
            card.setObjectName("Card")
            row = QtWidgets.QHBoxLayout(card)
            row.setContentsMargins(10, 8, 10, 8)
            row.setSpacing(10)
            name = label("", "DetailTitle")
            state = label("", "Hint")
            note = label("", "Hint")
            note.setWordWrap(True)
            action = button("", "Mini")
            row.addWidget(name)
            row.addWidget(state)
            row.addWidget(note, 1)
            row.addWidget(action)
            root.addWidget(card)
            self.rows[key] = {"card": card, "name": name, "state": state,
                              "note": note, "action": action}

        self.rows["ffmpeg"]["action"].clicked.connect(self.fixRequested.emit)
        self.rows["packages"]["action"].clicked.connect(self.fixRequested.emit)
        self.rows["demucs"]["action"].clicked.connect(self.musicRequested.emit)
        self.rows["model"]["action"].hide()

        self.device_line = label("", "Hint")
        self.device_line.setWordWrap(True)
        root.addWidget(self.device_line)
        self.note = label("", "Hint")
        self.note.setWordWrap(True)
        root.addWidget(self.note)

        self.retranslate()
        self.refresh()

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("setup_title"))
        self.rows["ffmpeg"]["name"].setText(tr("setup_ffmpeg"))
        self.rows["packages"]["name"].setText(tr("setup_packages"))
        self.rows["model"]["name"].setText(tr("setup_model") % self._quality())
        self.rows["demucs"]["name"].setText(tr("setup_demucs"))
        for key in ("ffmpeg", "packages"):
            self.rows[key]["action"].setText(tr("setup_fix"))
        self.rows["demucs"]["action"].setText(tr("setup_demucs_open"))
        self.note.setText(tr("setup_note"))

    # ---------- الحالة ----------
    def _quality(self):
        return str(self.settings.get("quality", "small"))

    def _missing_tools(self):
        try:
            rows = list(self.engine.check_status())
        except Exception:
            return [], []
        ffmpeg = [row for row in rows if row.get("key") == "ffmpeg" and row.get("state") == "missing"]
        packages = [row for row in rows
                    if row.get("key") != "ffmpeg" and row.get("state") == "missing"]
        return ffmpeg, packages

    def refresh(self):
        """بيقرا الحالة الحقيقية من المحرك كل مرة، عشان بعد الإصلاح تتحدّث لوحدها."""
        ffmpeg, packages = self._missing_tools()
        self._set("ffmpeg", not ffmpeg, tr("setup_ffmpeg"))
        self._set("packages", not packages,
                  ", ".join(str(row.get("label")) for row in packages))
        self._set_model()
        self._set_demucs()
        self._set_device()

    def _set(self, key, ok, detail):
        row = self.rows[key]
        row["state"].setText(tr("setup_ready") if ok else tr("setup_missing"))
        row["note"].setText("" if ok else detail)
        row["action"].setVisible(not ok)
        row["action"].setEnabled(not ok)

    def _set_model(self):
        row = self.rows["model"]
        quality = self._quality()
        try:
            ready = bool(self.engine.model_cached(quality))
        except Exception:
            ready = False
        if ready:
            row["state"].setText(tr("setup_ready"))
            row["note"].setText(tr("setup_model_ready"))
            return
        size = 0
        try:
            size = int(dict(self.engine.model_sizes()).get(quality, 0))
        except Exception:
            size = 0
        row["state"].setText(tr("setup_missing"))
        # الجملة اللي بتقول اللي بيحصل بعد كده، مش بس إن فيه حاجة ناقصة
        row["note"].setText(tr("setup_model_next") % size if size else tr("setup_model_ready"))

    def _set_demucs(self):
        row = self.rows["demucs"]
        try:
            ready = bool(self.engine.demucs_available())
        except Exception:
            ready = False
        row["state"].setText(tr("setup_ready") if ready else tr("setup_optional"))
        row["note"].setText(tr("setup_demucs_ready") if ready else tr("setup_demucs_missing"))
        row["action"].setVisible(not ready)
        row["action"].setEnabled(not ready)

    def _set_device(self):
        try:
            card = bool(self.engine.cuda_available())
        except Exception:
            card = False
        self.device_line.setText(tr("device_gpu_here") if card else tr("device_no_gpu"))

    def set_fixing(self, text=""):
        for key in ("ffmpeg", "packages"):
            row = self.rows[key]
            row["action"].setEnabled(False)
            row["state"].setText(tr("setup_fixing") % str(text or ""))
