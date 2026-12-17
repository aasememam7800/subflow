# -*- coding: utf-8 -*-
"""شريط حالة الأدوات فوق: تحذير بالناقص وزرار إصلاح، بدل تاب الفحص.

الشريط مخفي تمامًا لما كل حاجة موجودة، فالشاشة العادية مافيهاش ضوضاء.
"""
from PySide6 import QtCore, QtWidgets

from .strings import tr
from .widgets import button, label
from .worker import TaskRunner


class ToolsStrip(QtWidgets.QFrame):
    """كل أداة ناقصة سطر تحذير، وزرار واحد بيصلّح الناقص المطلوب بس."""

    changed = QtCore.Signal()

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setObjectName("StatusStrip")
        self.busy = False
        self.rows = []
        self._last_error = ""
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(10)
        self.text = label("", "StatusText")
        self.text.setWordWrap(True)
        self.fix_btn = button("", "Mini")
        self.fix_btn.clicked.connect(self.fix)
        layout.addWidget(self.text, 1)
        layout.addWidget(self.fix_btn)
        # شغل البرنامج كله (تفريغ/حرق) بيقفل «صلّح الناقص» كمان: مفيش pip
        # بيشتغل تحت تفريغ شغال
        self._job_busy = False
        self.runner = TaskRunner(self)
        self.runner.status.connect(self._on_status)
        self.runner.result.connect(lambda _r: self.refresh())
        self.runner.failed.connect(self._on_failed)
        self.runner.finished.connect(self._on_finished)
        self.retranslate()
        self.refresh()

    def retranslate(self):
        self.fix_btn.setText(tr("fix_missing"))
        self.refresh()

    def refresh(self):
        try:
            rows = list(self.engine.check_status())
        except Exception:
            rows = []
        self.rows = rows
        missing = [row for row in rows if row.get("state") == "missing"]
        if not missing:
            self.setVisible(False)
            self.text.setText("")
            return
        names = "، ".join(str(row.get("label")) for row in missing)
        self.text.setText(tr("tools_missing") % names)
        self.fix_btn.setEnabled(not self.busy and not self._job_busy)
        self.setVisible(True)
        self.changed.emit()

    def set_job_busy(self, busy):
        self._job_busy = bool(busy)
        self.refresh()

    def fix(self):
        if self.busy:
            return
        self._last_error = ""
        self.busy = True
        self.fix_btn.setEnabled(False)
        self.text.setText(tr("check_installing") % "")

        def work(ctx):
            return self.engine.fix_missing(progress=ctx.status, cancel=ctx.cancel)

        self.runner.start(work, on_error=lambda error: str(error))

    def _on_status(self, text):
        self.text.setText(str(text))

    def _on_failed(self, message):
        # سبب الفشل بيتحفظ: refresh بعد كده ما يمسحوش ويكتب «ناقص» بدله
        self._last_error = tr("check_install_failed") % str(message)[:160]
        self.text.setText(self._last_error)

    def _on_finished(self):
        self.busy = False
        self.refresh()
        if self._last_error:
            self.text.setText(self._last_error)
            self.setVisible(True)

    def is_busy(self):
        return self.busy

    def cancel(self):
        if self.busy:
            self.runner.cancel()

    def wait_for_thread(self, timeout_ms=8000):
        return self.runner.wait(timeout_ms)
