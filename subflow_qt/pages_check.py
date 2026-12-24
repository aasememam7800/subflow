# -*- coding: utf-8 -*-
"""صفحة الفحص: حالة كل أداة، وزر يثبّت الناقص المطلوب بس."""
import os

from PySide6 import QtCore, QtWidgets

from .pages import _scroll
from .strings import tr
from .widgets import button, card, label
from .worker import TaskRunner

COLORS = {"ok": "#35a085", "missing": "#e05a5a", "optional": "#9b9792", "warn": "#b4791a"}


class CheckPage(QtWidgets.QWidget):
    busyChanged = QtCore.Signal(bool)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.busy = False
        self.locked = False
        self.rows = []
        self.runner = TaskRunner(self)
        self.runner.status.connect(self._on_status)
        self.runner.result.connect(self._on_result)
        self.runner.failed.connect(self._on_failed)
        self.runner.cancelled.connect(lambda: self.status.setText(tr("cancelled")))
        self.runner.finished.connect(self._on_finished)
        # الفحص ليه خيطه: `refresh` بينادي `check_status` اللي بيستورد torch
        # وبيشغّل ffmpeg وffprobe وffsubsync. على خيط الواجهة كانت صفحة الفحص
        # بتفتح واقفة، وزرار «افحص» بيجمّدها تاني.
        self.check_runner = TaskRunner(self)
        self.check_runner.result.connect(self._checked)
        self.check_runner.failed.connect(self._check_failed)
        self._refresh_again = False

        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        self.title = label("", "H1")
        root.addWidget(self.title)

        self.tools_card, tl = card()
        self.rows_layout = QtWidgets.QGridLayout()
        self.rows_layout.setHorizontalSpacing(14)
        self.rows_layout.setVerticalSpacing(8)
        self.rows_layout.setColumnStretch(1, 1)
        tl.addLayout(self.rows_layout)
        self.value_labels = {}
        self.name_labels = {}
        root.addWidget(self.tools_card)

        buttons = QtWidgets.QHBoxLayout()
        self.check_btn = button("", "Primary")
        self.fix_btn = button("")
        self.report_btn = button("")
        self.check_btn.clicked.connect(self.refresh)
        self.fix_btn.clicked.connect(self.fix)
        self.report_btn.clicked.connect(self.write_report)
        buttons.addWidget(self.check_btn)
        buttons.addWidget(self.fix_btn)
        buttons.addWidget(self.report_btn)
        buttons.addStretch(1)
        tl.addLayout(buttons)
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
        self.title.setText(tr("nav_check"))
        self.check_btn.setText(tr("check_again"))
        self.fix_btn.setText(tr("check_fix"))
        self.report_btn.setText(tr("report_btn"))
        # الصفوف بتتبني من المحرك باللغة الحالية، فبنعيد بناءها كلها مش القيم بس
        self.refresh()

    # ---------- تقرير المشكلة ----------
    def write_report(self):
        """بيكتب ملف فيه نسخة البرنامج والأدوات وآخر اللوج، من غير أي مفاتيح."""
        try:
            import report
            path = report.write()
        except Exception as error:
            self.status.setText(tr("report_failed") % str(error)[:160])
            return
        self.status.setText(tr("report_done") % path)
        QtWidgets.QMessageBox.information(self, tr("report_btn"), tr("report_done") % path)

    # ---------- الحالة ----------
    def refresh(self):
        """الفحص بيتنفّذ بره خيط الواجهة، والصفحة بتتحدّث لما ترجع."""
        if self.check_runner.is_running():
            # فحص شغال: اللي جاي هو الأحدث، فالنداء ده بيتنفّذ بعده مرة واحدة
            self._refresh_again = True
            return
        self._refresh_again = False

        def work(_ctx):
            try:
                return list(self.engine.check_status())
            except Exception as error:
                return {"error": str(error)[:160]}

        self.check_runner.start(work, on_error=lambda error: {"error": str(error)[:160]})

    def _checked(self, rows):
        if isinstance(rows, dict) and rows.get("error"):
            self.rows = []
            self.status.setText(tr("check_install_failed") % rows["error"])
            self._build_rows()
            self._sync()
        else:
            self.rows = list(rows or [])
            self._build_rows()
            missing = [row["label"] for row in self.rows if row["state"] == "missing"]
            self.status.setText(tr("check_missing") % ", ".join(missing)
                                if missing else tr("check_ok"))
            self.fix_btn.setEnabled(bool(missing) and not self.busy and not self.locked)
            self._sync()
        if self._refresh_again:
            self._refresh_again = False
            self.refresh()

    def _check_failed(self, message):
        self.status.setText(tr("check_install_failed") % str(message)[:160])
        self._sync()
        missing = [row["label"] for row in self.rows if row["state"] == "missing"]
        self.status.setText(tr("check_missing") % ", ".join(missing) if missing else tr("check_ok"))
        self.fix_btn.setEnabled(bool(missing) and not self.busy and not self.locked)
        self._sync()

    def _build_rows(self):
        keys = [row["key"] for row in self.rows]
        if list(self.value_labels) == keys:
            # نفس الأدوات: بنحدّث القيم **والأسماء** مكانها. الاسم كان بيتساب زي ما هو،
            # فبعد تغيير لغة الواجهة كانت الأسماء تفضل بلغة قديمة لحد ما البرنامج يتقفل
            for row in self.rows:
                value = self.value_labels[row["key"]]
                value.setText(str(row["value"]))
                value.setStyleSheet("color: %s;" % COLORS.get(row["state"], COLORS["optional"]))
                name = self.name_labels.get(row["key"])
                if name is not None:
                    name.setText(str(row["label"]))
            return
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.value_labels = {}
        for index, row in enumerate(self.rows):
            name = label(row["label"], "H2")
            name.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            name.setMinimumWidth(200)
            value = label(str(row["value"]), "Muted", wrap=True)
            value.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            value.setStyleSheet("color: %s;" % COLORS.get(row["state"], COLORS["optional"]))
            self.rows_layout.addWidget(name, index, 0)
            self.rows_layout.addWidget(value, index, 1)
            self.value_labels[row["key"]] = value
            self.name_labels[row["key"]] = name
        self.rows_layout.invalidate()
        self.tools_card.updateGeometry()

    # ---------- التثبيت ----------
    def fix(self):
        if self.busy or self.locked:
            return
        packages = []
        try:
            packages = list(self.engine.missing_packages())
        except Exception:
            packages = []
        if not packages:
            self.status.setText(tr("check_nothing_to_fix"))
            return
        self.busy = True
        self.busyChanged.emit(True)
        self.status.setText(tr("check_installing") % ", ".join(packages))
        self._sync()

        def work(ctx):
            return self.engine.fix_missing(progress=ctx.status, cancel=ctx.cancel)

        self.runner.start(work, on_error=lambda error: str(error))

    def _on_status(self, text):
        self.status.setText(str(text))

    def _on_result(self, tail):
        self.refresh()
        # رسالة "اقفل وافتح" هي المهمة بعد التثبيت، فما تتكتبش فوقها رسالة الفحص
        self.status.setText(tr("check_install_done"))

    def _on_failed(self, message):
        self.status.setText(tr("check_install_failed") % str(message)[:200])

    def _on_finished(self):
        self.busy = False
        self.busyChanged.emit(False)
        self._sync()

    # ---------- واجهة النافذة ----------
    def is_busy(self):
        return self.busy

    def set_locked(self, locked):
        self.locked = bool(locked)
        self._sync()

    def cancel(self):
        if self.busy:
            self.runner.cancel()
            self.status.setText(tr("stopping"))

    def wait_for_thread(self, timeout_ms=8000):
        done = self.check_runner.wait(timeout_ms)
        return self.runner.wait(timeout_ms) and done

    def has_unsaved(self):
        return False

    def _sync(self):
        self.check_btn.setEnabled(not self.busy)
        missing = any(row["state"] == "missing" for row in self.rows)
        self.fix_btn.setEnabled(bool(missing) and not self.busy and not self.locked)
