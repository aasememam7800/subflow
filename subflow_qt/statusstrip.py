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
        # الفحص ليه خيطه: `refresh` بينادي `engine.check_status` اللي بيستورد
        # torch وبيشغّل ffmpeg وffprobe وffsubsync، وكان بيتنفّذ على خيط
        # الواجهة في بناء النافذة وبعد كل تغيير لغة.
        self.check_runner = TaskRunner(self)
        self.check_runner.result.connect(self._checked)
        self.check_runner.failed.connect(lambda _message: self._apply_rows([]))
        self._refresh_again = False
        self.retranslate()
        self.refresh()

    def retranslate(self):
        self.fix_btn.setText(tr("fix_missing"))
        self.refresh()

    def refresh(self):
        """حالة الأدوات بتتقرا بره خيط الواجهة، والشريط بيتحدّث لما ترجع."""
        if self.check_runner.is_running():
            # فحص شغال: اللي جاي هو الأحدث، فالنداء ده بيتنفّذ بعده مرة واحدة
            self._refresh_again = True
            return
        self._refresh_again = False

        def work(_ctx):
            try:
                return list(self.engine.check_status())
            except Exception:
                return []

        self.check_runner.start(work, on_error=lambda error: [])

    def _checked(self, rows):
        self._apply_rows(rows)
        if self._refresh_again:
            self._refresh_again = False
            self.refresh()

    def _apply_rows(self, rows):
        self.rows = list(rows or [])
        missing = [row for row in self.rows if row.get("state") == "missing"]
        if not missing:
            self.setVisible(False)
            self.text.setText("")
            return
        names = "، ".join(str(row.get("label")) for row in missing)
        # سبب فشل الإصلاح بيتحفظ: الفحص اللي بعده ما يمسحوش ويكتب «ناقص» بدله
        self.text.setText(self._last_error or (tr("tools_missing") % names))
        self._sync_fix_button()
        self.setVisible(True)
        self.changed.emit()

    def set_job_busy(self, busy):
        """قفل زرار الإصلاح وقت الشغل: من الصفوف اللي معانا، مش من فحص جديد.

        الفحص بقى على خيط تاني، فلو القفل استنى نتيجة فحص، الزرار بيفضل شغال
        طول ما الفحص بيجرى - والضغط عليه بيبدأ pip تحت تفريغ شغال.
        """
        self._job_busy = bool(busy)
        self._sync_fix_button()

    def _sync_fix_button(self):
        missing = any(row.get("state") == "missing" for row in self.rows)
        self.fix_btn.setEnabled(bool(missing) and not self.busy and not self._job_busy)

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
        done = self.check_runner.wait(timeout_ms)
        return self.runner.wait(timeout_ms) and done
