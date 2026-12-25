# -*- coding: utf-8 -*-
"""«السجل»: لوحة بتفتح من الملف الفاشل، فيها نسخ الكل وفتح فولدر السجلات."""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from . import closelog

from .strings import tr
from .widgets import button, label
from . import widgets

MAX_BYTES = 200_000


class LogDialog(QtWidgets.QDialog):
    """سجل التشغيل. بيفتح على آخر جزء، وفيه نسخ الكل وفتح الفولدر."""

    def closeEvent(self, event):
        # سطر واحد بيقول إن القفل ده اتطلب ومن أنهي زر، وبعدها السلوك زي ما هو
        closelog.dialog_closed("LogDialog")
        super().closeEvent(event)

    def __init__(self, engine, path="", parent=None):
        super().__init__(parent)
        self.engine = engine
        self.path = str(path or "")
        widgets.cap_to_screen(self, 620, 420)
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        self.title = label("", "PanelTitle")
        self.where = label("", "Hint")
        head.addWidget(self.title)
        head.addWidget(self.where, 1)
        root.addLayout(head)

        self.view = QtWidgets.QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        root.addWidget(self.view, 1)

        foot = QtWidgets.QHBoxLayout()
        self.copy_btn = button("", "Mini")
        self.folder_btn = button("", "Mini")
        self.close_btn = button("", "Mini")
        self.copy_btn.clicked.connect(self.copy_all)
        self.folder_btn.clicked.connect(self.open_folder)
        self.close_btn.clicked.connect(self.accept)
        foot.addWidget(self.copy_btn)
        foot.addWidget(self.folder_btn)
        foot.addStretch(1)
        foot.addWidget(self.close_btn)
        root.addLayout(foot)

        self.retranslate()
        self.refresh()

    def retranslate(self):
        self.title.setText(tr("log_word"))
        self.copy_btn.setText(tr("copy_all"))
        self.folder_btn.setText(tr("open_logs_folder"))
        self.close_btn.setText(tr("close_word"))

    def refresh(self):
        path = self.path
        if not path:
            try:
                path = self.engine.run_log_path()
            except Exception:
                path = ""
        self.path = path
        self.where.setText(self.engine.logs_dir() if hasattr(self.engine, "logs_dir") else "")
        text = ""
        try:
            if path and os.path.isfile(path):
                with open(path, "rb") as handle:
                    handle.seek(0, os.SEEK_END)
                    size = handle.tell()
                    handle.seek(max(0, size - MAX_BYTES))
                    text = handle.read().decode("utf-8", "replace")
        except Exception as error:
            text = str(error)
        self.view.setPlainText(text)
        self.view.moveCursor(QtGui.QTextCursor.End)

    def copy_all(self):
        QtWidgets.QApplication.clipboard().setText(self.view.toPlainText())

    def open_folder(self):
        try:
            self.engine.open_folder(self.engine.logs_dir())
        except Exception:
            self.engine.log_exception("opening the logs folder failed")
