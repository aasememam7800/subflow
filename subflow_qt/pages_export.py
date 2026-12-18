# -*- coding: utf-8 -*-
"""تصدير الترجمة لصيغ تانية: WebVTT وASS وSSA ونص عادي وWord وPDF.

الصفحة بتشتغل على ملف ترجمة موجود (srt أو ass)، والملف الجديد بيتكتب في فولدر
الناتج جنب باقي الملفات. الملف الأصلي ما بيتغيّرش خالص.
"""
import os

from PySide6 import QtCore, QtWidgets

from subtitles import SUBTITLE_FORMATS

from .pages import _scroll
from .strings import tr
from .widgets import SubtitlePathPicker, button, card, label
from .worker import TaskRunner

# (المفتاح عند المحرك، الاسم على الزرار، الامتداد)
KINDS = (("vtt", "WebVTT", ".vtt"),
         ("ass", "ASS", ".ass"),
         ("ssa", "SSA", ".ssa"),
         ("txt", "Text", ".txt"),
         ("docx", "Word", ".docx"),
         ("pdf", "PDF", ".pdf"))


class ExportPage(QtWidgets.QWidget):
    busyChanged = QtCore.Signal(bool)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.busy = False
        self.locked = False
        self.last_output = ""
        self.runner = TaskRunner(self)
        self.runner.status.connect(self._on_status)
        self.runner.result.connect(self._on_result)
        self.runner.failed.connect(self._on_failed)
        self.runner.cancelled.connect(self._on_cancelled)
        self.runner.finished.connect(self._on_finished)

        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        self.title = label("", "H1")
        root.addWidget(self.title)

        self.file_card, fl = card()
        self.file_title = label("", "H2")
        self.picker = SubtitlePathPicker(SUBTITLE_FORMATS)
        self.picker.pathChanged.connect(lambda _p: self._sync())
        self.hint = label("", "Muted", wrap=True)
        fl.addWidget(self.file_title)
        fl.addWidget(self.picker)
        self.se_row = QtWidgets.QHBoxLayout()
        self.edit_btn = button("")
        self.edit_btn.clicked.connect(self.open_in_subtitle_edit)
        self.se_row.addWidget(self.edit_btn)
        self.se_row.addStretch(1)
        fl.addLayout(self.se_row)
        fl.addWidget(self.hint)
        root.addWidget(self.file_card)

        self.formats_card, fm = card()
        self.formats_title = label("", "H2")
        fm.addWidget(self.formats_title)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(10)
        self.buttons = {}
        for kind, name, _ext in KINDS:
            btn = button(name, "Primary" if kind == "vtt" else "Ghost")
            btn.clicked.connect(lambda _c=False, k=kind: self.export(k))
            row.addWidget(btn)
            self.buttons[kind] = btn
        row.addStretch(1)
        fm.addLayout(row)
        self.note = label("", "Muted", wrap=True)
        fm.addWidget(self.note)
        root.addWidget(self.formats_card)
        root.addStretch(1)

        footer = QtWidgets.QWidget()
        footer.setObjectName("Page")
        foot = QtWidgets.QVBoxLayout(footer)
        foot.setContentsMargins(28, 10, 28, 20)
        foot.setSpacing(10)
        self.result_card, resl = card()
        self.result_text = label("", "Status", wrap=True)
        self.status = self.result_text
        resl.addWidget(self.result_text)
        rrow = QtWidgets.QHBoxLayout()
        self.open_dir_btn = button("")
        self.open_file_btn = button("")
        self.open_dir_btn.clicked.connect(lambda: self.engine.open_folder(self.engine.output_dir()))
        self.open_file_btn.clicked.connect(lambda: self.last_output and self.engine.reveal(self.last_output))
        rrow.addWidget(self.open_dir_btn)
        rrow.addWidget(self.open_file_btn)
        rrow.addStretch(1)
        resl.addLayout(rrow)
        self.result_card.hide()
        foot.addWidget(self.result_card)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(_scroll(inner), 1)
        outer.addWidget(footer)

        self.retranslate()
        self._sync()

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("nav_export"))
        self.file_title.setText(tr("srt_file"))
        self.picker.set_texts(tr("srt_drop"), tr("choose"), tr("pick_srt"))
        self.hint.setText(tr("export_hint"))
        self.formats_title.setText(tr("export_formats"))
        self.open_dir_btn.setText(tr("open_folder"))
        self.open_file_btn.setText(tr("open_file"))
        self.edit_btn.setText(tr("open_in_se"))
        if not self.busy and not self.result_card.isVisible():
            self.status.setText(tr("export_ready"))
        self._sync()

    def open_in_subtitle_edit(self):
        """بيفتح الترجمة في Subtitle Edit. المحرك بيرجّع نص المشكلة، أو فاضي لو نجح."""
        source = self.picker.path() or self.last_output
        if not source:
            self.status.setText(tr("se_no_file"))
            return
        problem = self.engine.open_in_subtitle_edit(source)
        if not problem:
            self.status.setText(tr("se_opened"))
            return
        self.status.setText(str(problem))
        QtWidgets.QMessageBox.information(self, tr("open_in_se"), str(problem))

    # ---------- حالة ----------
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
        return self.runner.wait(timeout_ms)

    def can_export(self):
        path = self.picker.path()
        return bool(path) and os.path.isfile(path)

    def _sync(self):
        ready = self.can_export() and not self.busy and not self.locked
        self.edit_btn.setEnabled(bool(self.picker.path() or self.last_output))
        pdf_ok = True
        try:
            pdf_ok = bool(self.engine.pdf_available())
        except Exception:
            pdf_ok = False
        for kind, _name, _ext in KINDS:
            enabled = ready and (pdf_ok or kind != "pdf")
            self.buttons[kind].setEnabled(enabled)
        self.note.setText("" if pdf_ok else tr("export_pdf_missing"))

    # ---------- الشغل ----------
    def export(self, kind):
        if self.busy or self.locked:
            return
        path = self.picker.path()
        if not path or not os.path.isfile(path):
            self.status.setText(tr("export_pick"))
            return
        self.busy = True
        self.busyChanged.emit(True)
        self.status.setText(tr("exporting"))
        self.result_card.show()
        self._sync()

        def work(ctx):
            return self.engine.export_subs(path, kind)

        self.runner.start(work, on_error=lambda error: str(error))

    def _on_status(self, text):
        self.status.setText(str(text))

    def _on_result(self, value):
        target, count = value
        self.last_output = target
        self.result_text.setText(tr("export_done") % os.path.basename(target))
        self.result_card.show()

    def _on_failed(self, message):
        self.result_text.setText(tr("export_failed") % str(message)[:200])
        self.result_card.show()

    def _on_cancelled(self):
        self.status.setText(tr("cancelled"))

    def _on_finished(self):
        self.busy = False
        self.busyChanged.emit(False)
        self._sync()
