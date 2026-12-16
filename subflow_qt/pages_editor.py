# -*- coding: utf-8 -*-
"""محرر الترجمة: جدول السطور، تحرير مباشر، ترتيب وفحص، وحفظ بنسخة .bak.

نفس سلوك محرر Tk: التوقيت بيتحقق وقت الكتابة، «رتّب السطور» بيشغّل
subtitles.reflow(fix_timings(...)) بعائلة اللغة الصح، وكل حفظ بيعمل .bak
من الملف اللي كان موجود.
"""
import os

from PySide6 import QtCore, QtGui, QtGui as _QtGui, QtWidgets

from .pages import _scroll
from .strings import tr
from .widgets import PathPicker, StylePreview, button, card, label
from .worker import TaskRunner

COLUMNS = ("#", "start", "end", "text")
# الحفظ التلقائي كل ٣٠ ثانية: قريب من كلام المستخدم، وبعيد عن قرص الملفات
AUTOSAVE_MS = 30000


def _time_text(seconds):
    seconds = max(0.0, float(seconds or 0))
    millis = int(round(seconds * 1000))
    hours, millis = divmod(millis, 3600000)
    minutes, millis = divmod(millis, 60000)
    secs, millis = divmod(millis, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def _parse_time(text):
    raw = str(text or "").strip().replace(".", ",")
    if not raw:
        return None
    parts = raw.split(":")
    try:
        if len(parts) == 3:
            hours, minutes, rest = parts
        elif len(parts) == 2:
            hours, minutes, rest = "0", parts[0], parts[1]
        else:
            return None
        if "," in rest:
            seconds, millis = rest.split(",")
        else:
            seconds, millis = rest, "0"
        millis = (millis + "000")[:3]
        value = int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000.0
        return value if value >= 0 else None
    except Exception:
        return None


class EditorPage(QtWidgets.QWidget):
    """صفحة التحرير: القراءة والكتابة فوريين، والمزامنة مع الصوت في خيط لوحده."""

    busyChanged = QtCore.Signal(bool)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.path = ""
        self.project_path = ""
        self.video_path = ""
        self._recovery_checked = False
        self.rows = []
        self.dirty = False
        self._loading = False
        self._undo = []
        self._redo = []
        self.current = 0
        self.locked = False
        self.runner = TaskRunner(self)
        self.runner.status.connect(lambda text: self.status.setText(text))
        self.runner.result.connect(self._on_synced)
        self.runner.failed.connect(lambda message: self.status.setText(
            tr("editor_sync_failed") % message))
        self.runner.cancelled.connect(lambda: self.status.setText(tr("cancelled")))
        self.runner.finished.connect(self._on_sync_finished)
        # حفظ تلقائي جنب المشروع، كل نص دقيقة، وبس لما يكون فيه تعديلات حقيقية
        self.autosave_timer = QtCore.QTimer(self)
        self.autosave_timer.setInterval(AUTOSAVE_MS)
        self.autosave_timer.timeout.connect(self.autosave_now)
        self.autosave_timer.start()

        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        self.title = label("", "H1")
        root.addWidget(self.title)

        self.file_card, fl = card()
        self.picker = PathPicker((".srt", ".ass"))
        self.picker.pathChanged.connect(self.load_file)
        fl.addWidget(self.picker)
        file_row = QtWidgets.QHBoxLayout()
        self.save_btn = button("", "Primary")
        self.save_as_btn = button("")
        self.open_se_btn = button("")
        self.save_btn.clicked.connect(self.save)
        self.save_as_btn.clicked.connect(self.save_as)
        self.sync_btn = button("")
        self.sync_btn.clicked.connect(self.sync_with_video)
        self.open_se_btn.clicked.connect(self.open_in_editor)
        file_row.addWidget(self.save_btn)
        file_row.addWidget(self.save_as_btn)
        file_row.addWidget(self.sync_btn)
        file_row.addWidget(self.open_se_btn)
        file_row.addStretch(1)
        fl.addLayout(file_row)
        project_row = QtWidgets.QHBoxLayout()
        self.project_new_btn = button("")
        self.project_open_btn = button("")
        self.project_save_btn = button("")
        self.project_save_as_btn = button("")
        self.project_new_btn.clicked.connect(self.project_new)
        self.project_open_btn.clicked.connect(self.project_open)
        self.project_save_btn.clicked.connect(self.project_save)
        self.project_save_as_btn.clicked.connect(self.project_save_as)
        for btn in (self.project_new_btn, self.project_open_btn,
                    self.project_save_btn, self.project_save_as_btn):
            project_row.addWidget(btn)
        project_row.addStretch(1)
        fl.addLayout(project_row)
        root.addWidget(self.file_card)

        self.table_card, tl = card()
        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([""] * len(COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked
                                   | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.table.setMinimumSize(300, 160)
        self.table.setSizeAdjustPolicy(QtWidgets.QAbstractScrollArea.AdjustIgnored)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.Fixed)
        header.setSectionResizeMode(2, QtWidgets.QHeaderView.Fixed)
        header.setSectionResizeMode(3, QtWidgets.QHeaderView.Stretch)
        self.table.setColumnWidth(0, 52)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(2, 110)
        # صفّين: البحث في صف، والاستبدال في صف. صف واحد طويل كان بيخلي أقل عرض
        # للنافذة أوسع من 900، فيطلع سكرول أفقي وزرار «اختار» يخرج بره الشاشة
        find_row = QtWidgets.QHBoxLayout()
        find_row.setSpacing(8)
        self.find_edit = QtWidgets.QLineEdit()
        self.replace_edit = QtWidgets.QLineEdit()
        for field in (self.find_edit, self.replace_edit):
            # حد أدنى صغير: الحقل بياخد المساحة المتاحة، مش هو اللي يوسّع الصفحة
            field.setMinimumWidth(80)
        self.find_btn = button("")
        self.replace_btn = button("")
        self.replace_all_btn = button("")
        self.find_btn.clicked.connect(self.find_next)
        self.replace_btn.clicked.connect(self.replace_one)
        self.replace_all_btn.clicked.connect(self.replace_all)
        find_row.addWidget(self.find_edit, 1)
        find_row.addWidget(self.find_btn)
        tl.addLayout(find_row)
        replace_row = QtWidgets.QHBoxLayout()
        replace_row.setSpacing(8)
        replace_row.addWidget(self.replace_edit, 1)
        replace_row.addWidget(self.replace_btn)
        replace_row.addWidget(self.replace_all_btn)
        tl.addLayout(replace_row)

        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._update_preview)
        tl.addWidget(self.table)

        # صف تعديل وصف أدوات، عشان ما يبقوش سطر واحد أطول من الشباك في العربي
        self.op_buttons = {}
        rows = (("add", self.add_row), ("delete", self.delete_rows),
                ("merge", self.merge_next), ("split", self.split_row),
                ("earlier", lambda: self.nudge(-0.1)), ("later", lambda: self.nudge(0.1)))
        tools = (("tidy", self.tidy), ("check", self.check))
        # صفّين بدل صف واحد: 6 أزرار في سطر كانت بتخلي أقل عرض للصفحة أوسع
        # من النافذة عند 900، فيطلع سكرول أفقي
        edit_rows = (rows[:3], rows[3:])
        for group in edit_rows:
            edit_row = QtWidgets.QHBoxLayout()
            edit_row.setSpacing(8)
            for key, slot in group:
                btn = button("")
                btn.clicked.connect(slot)
                edit_row.addWidget(btn)
                self.op_buttons[key] = btn
            edit_row.addStretch(1)
            tl.addLayout(edit_row)
        tool_row = QtWidgets.QHBoxLayout()
        tool_row.setSpacing(8)
        for key, slot in tools:
            btn = button("")
            btn.clicked.connect(slot)
            tool_row.addWidget(btn)
            self.op_buttons[key] = btn
        tool_row.addStretch(1)
        self.undo_btn = button("")
        self.redo_btn = button("")
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn.clicked.connect(self.redo)
        tool_row.addWidget(self.undo_btn)
        tool_row.addWidget(self.redo_btn)
        tl.addLayout(tool_row)

        extra = QtWidgets.QHBoxLayout()
        extra.setSpacing(8)
        self.shift_label = label()
        self.shift_box = QtWidgets.QDoubleSpinBox()
        self.shift_box.setRange(-60000, 60000)
        self.shift_box.setDecimals(0)
        self.shift_box.setSingleStep(100)
        self.shift_box.setSuffix(" ms")
        self.shift_btn = button("")
        self.shift_btn.clicked.connect(self.shift_all)
        extra.addWidget(self.shift_label)
        extra.addWidget(self.shift_box)
        extra.addWidget(self.shift_btn)
        extra.addStretch(1)
        self.export_row = QtWidgets.QHBoxLayout()
        self.export_row.setSpacing(8)
        self.export_label = label()
        self.export_row.addWidget(self.export_label)
        self.export_buttons = {}
        for kind, name, _ext in (("vtt", "WebVTT", ".vtt"), ("ass", "ASS", ".ass"),
                                 ("docx", "Word", ".docx"), ("pdf", "PDF", ".pdf")):
            btn = button(name)
            btn.clicked.connect(lambda _c=False, k=kind: self.export(k))
            self.export_row.addWidget(btn)
            self.export_buttons[kind] = btn
        self.export_row.addStretch(1)
        tl.addLayout(extra)
        tl.addLayout(self.export_row)

        self.preview = StylePreview()
        self.preview.setMaximumHeight(96)
        tl.addWidget(self.preview)
        root.addWidget(self.table_card)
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
        self._sync()
        self.install_shortcuts()

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("nav_editor"))
        self.picker.set_texts(tr("srt_drop"), tr("choose"), tr("pick_srt"))
        self.save_btn.setText(tr("editor_save"))
        self.save_as_btn.setText(tr("editor_save_as"))
        self.open_se_btn.setText(tr("editor_open_se"))
        self.project_new_btn.setText(tr("project_new"))
        self.project_open_btn.setText(tr("project_open"))
        self.project_save_btn.setText(tr("project_save"))
        self.project_save_as_btn.setText(tr("project_save_as"))
        self.sync_btn.setText(tr("editor_sync"))
        self.table.setHorizontalHeaderLabels([tr("editor_col_index"), tr("editor_col_start"),
                                              tr("editor_col_end"), tr("editor_col_text")])
        labels = {"add": tr("editor_add"), "delete": tr("editor_delete"), "merge": tr("editor_merge"),
                  "split": tr("editor_split"), "earlier": tr("editor_earlier"),
                  "later": tr("editor_later"), "tidy": tr("editor_tidy"), "check": tr("editor_check")}
        for key, text in labels.items():
            self.op_buttons[key].setText(text)
        self.undo_btn.setText(tr("editor_undo"))
        self.redo_btn.setText(tr("editor_redo"))
        self.find_edit.setPlaceholderText(tr("editor_find"))
        self.replace_edit.setPlaceholderText(tr("editor_replace"))
        self.find_btn.setText(tr("editor_find_next"))
        self.replace_btn.setText(tr("editor_replace_one"))
        self.replace_all_btn.setText(tr("editor_replace_all"))
        self.shift_label.setText(tr("editor_shift"))
        self.shift_btn.setText(tr("editor_apply"))
        self.export_label.setText(tr("editor_export_row"))
        if not self.path:
            self.status.setText(tr("editor_idle"))
        self._sync()

    # ---------- تحميل وحفظ ----------
    def load_file(self, path):
        self.path = str(path or "")
        if not self.path or not os.path.isfile(self.path):
            self.rows = []
            self._fill_table()
            self._sync()
            return
        try:
            rows = self.engine.read_subs(self.path)
        except Exception as error:
            self.status.setText(tr("editor_load_failed") % str(error)[:160])
            return
        self.rows = [[float(row[0]), float(row[1]), str(row[2])] for row in rows]
        self._undo, self._redo = [], []
        self.dirty = False
        self._fill_table()
        self.status.setText(tr("editor_loaded") % len(self.rows))
        self._sync()

    def save(self):
        if not self.path:
            self.status.setText(tr("editor_no_file"))
            return False
        return self._write(self.path)

    def save_as(self):
        if not self.rows:
            self.status.setText(tr("editor_nothing"))
            return False
        target, _filter = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("editor_save_as"), self.path or "", "SRT (*.srt)")
        if not target:
            return False
        if not target.lower().endswith(".srt"):
            target += ".srt"
        self.path = target
        self.picker.set_path(target)
        return self._write(target)

    def _write(self, path):
        if not self.rows:
            # «اختار الكل ثم امسح ثم احفظ» كان بيكتب ملف صفر فوق ترجمته
            self.status.setText(tr("editor_empty_save"))
            return False
        try:
            target = self.engine.save_subs(path, self.rows)
        except Exception as error:
            self.status.setText(tr("editor_save_failed") % str(error)[:160])
            return False
        self.dirty = False
        if target and target != path:
            # ملف ass: اتحفظ SRT جانبه، والأصلي زي ما هو
            self.path = target
            self.picker.set_path(target)
            self.status.setText(tr("editor_saved_as_srt") % os.path.basename(target))
        else:
            self.status.setText(tr("editor_saved") % os.path.basename(target or path))
        self._sync()
        return True

    # ---------- المشروع (.subflow): جديد، فتح، حفظ، حفظ باسم ----------
    def showEvent(self, event):
        super().showEvent(event)
        if not self._recovery_checked:
            self._recovery_checked = True
            self.offer_recovery()

    def _remember_project(self):
        """آخر مشروع بيتحفظ في الإعدادات، عشان الاسترجاع بعد انهيار يعرف يفتحه."""
        if not self.project_path:
            return
        try:
            self.settings["last_project"] = self.project_path
            self.engine.save_settings(self.settings)
        except Exception:
            self.engine.log_exception("remember last project failed")

    def offer_recovery(self):
        """لو فيه حفظ تلقائي أحدث من المشروع: نسأل، والجواب بيحدد مصيره."""
        path = str(self.settings.get("last_project") or "")
        if not path:
            return False
        newer = self.engine.project_newer_autosave(path)
        if not newer:
            return False
        data, reason = self.engine.project_open(newer)
        if reason:
            # نسخة تالفة ما تسدّش الطريق: بتتشال والمشروع بيفتح عادي بعدها
            self.engine.project_discard_autosave(path)
            self.status.setText(tr("project_open_failed") % str(reason)[:160])
            return False
        answer = QtWidgets.QMessageBox.question(
            self, "SubFlow", tr("project_recover"),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.Yes)
        if answer != QtWidgets.QMessageBox.Yes:
            self.engine.project_discard_autosave(path)
            return False
        self._apply_project(data, path)
        # المسترجع مش مكتوب في المشروع نفسه، فالسطور دي تعديلات لسه ما اتحفظتش
        self.dirty = True
        self.status.setText(tr("project_recovered") % os.path.basename(path))
        return True

    def _project_data(self):
        """المشروع من حالة المحرر: الفيديو والترجمة والسطور اللي في الجدول."""
        data = self.engine.project_new()
        self.engine.project_add_file(data, self.video_path, self.path, self.rows)
        return data

    def _confirm_discard(self):
        """حارس التعديلات. True معناها كمّل (اتحفظ أو المستخدم اختار يرمي التعديلات)."""
        if not self.dirty:
            return True
        answer = QtWidgets.QMessageBox.question(
            self, "SubFlow", tr("project_unsaved"),
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard
            | QtWidgets.QMessageBox.Cancel, QtWidgets.QMessageBox.Save)
        if answer == QtWidgets.QMessageBox.Cancel:
            return False
        if answer == QtWidgets.QMessageBox.Save:
            return bool(self.save())
        return True

    def project_new(self):
        if not self._confirm_discard():
            return False
        self.project_path = ""
        self.video_path = ""
        self.path = ""
        self.rows = []
        self._undo, self._redo = [], []
        self.dirty = False
        self.picker.set_path("")
        self._fill_table()
        self.status.setText(tr("project_new_ready"))
        self._sync()
        return True

    def project_open(self, path=""):
        if not self._confirm_discard():
            return False
        target = str(path or "")
        if not target:
            target, _chosen = QtWidgets.QFileDialog.getOpenFileName(
                self, tr("project_open"), self.engine.output_dir(),
                "%s (*%s)" % (tr("project_file"), self.engine.PROJECT_EXTENSION))
        if not target:
            return False
        data, reason = self.engine.project_open(target)
        if reason:
            self.status.setText(tr("project_open_failed") % str(reason)[:160])
            return False
        return self._apply_project(data, target)

    def _apply_project(self, data, path):
        """بيفتح أول ملف في المشروع في المحرر (المحرر بيحرّر ملف واحد في المرة)."""
        files = (data or {}).get("files") or []
        entry = files[0] if files else {}
        self.project_path = str(path or "")
        self.video_path = str(entry.get("video") or "")
        self.path = str(entry.get("srt") or "")
        self.picker.set_path(self.path)
        self.rows = [[float(row[0]), float(row[1]), str(row[2])]
                     for row in (entry.get("lines") or [])]
        self._undo, self._redo = [], []
        self.dirty = False
        self._fill_table()
        self._remember_project()
        self.status.setText(tr("project_opened") % (os.path.basename(self.project_path),
                                                    len(self.rows)))
        self._sync()
        return True

    def project_save(self):
        if not self.project_path:
            return self.project_save_as()
        return self._write_project(self.project_path)

    def project_save_as(self):
        target, _chosen = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("project_save_as"), self.project_path or "",
            "%s (*%s)" % (tr("project_file"), self.engine.PROJECT_EXTENSION))
        if not target:
            return False
        if not self.engine.project_is_project_file(target):
            target += self.engine.PROJECT_EXTENSION
        return self._write_project(target)

    def _write_project(self, path):
        saved, reason = self.engine.project_save(self._project_data(), path)
        if reason:
            self.status.setText(tr("project_save_failed") % str(reason)[:160])
            return False
        self.project_path = saved or path
        # المشروع نفسه بقى أحدث من نسخة الحفظ التلقائي، فمش محتاجينها تاني
        self.engine.project_discard_autosave(self.project_path)
        self._remember_project()
        self.status.setText(tr("project_saved") % os.path.basename(self.project_path))
        return True

    def autosave_now(self):
        """حفظ تلقائي جنب المشروع. مشروع لسه ما اتحفظش مالهوش مكان، فبيتخطّى بهدوء."""
        if not self.dirty or not self.project_path:
            return False
        saved, reason = self.engine.project_save_autosave(self._project_data(),
                                                         self.project_path)
        if reason:
            # فشل الحفظ التلقائي ما بيوقفش الشغل: التعديلات لسه في الجدول
            self.status.setText(tr("project_autosave_failed") % str(reason)[:160])
            return False
        self.status.setText(tr("project_autosaved") % os.path.basename(saved or ""))
        return True

    def open_in_editor(self):
        if not self.path:
            self.status.setText(tr("editor_no_file"))
            return
        problem = self.engine.open_in_subtitle_edit(self.path)
        if problem:
            self.status.setText(str(problem))

    # ---------- الجدول ----------
    def _fill_table(self):
        self._loading = True
        try:
            self.table.setRowCount(len(self.rows))
            for index, row in enumerate(self.rows):
                self.table.setItem(index, 0, self._cell(str(index + 1), editable=False))
                self.table.setItem(index, 1, self._cell(_time_text(row[0])))
                self.table.setItem(index, 2, self._cell(_time_text(row[1])))
                text = self._cell(str(row[2]))
                text.setTextAlignment(self._alignment(str(row[2])))
                self.table.setItem(index, 3, text)
        finally:
            self._loading = False
        self._update_preview()

    @staticmethod
    def _alignment(text):
        """محاذاة السطر حسب كتابته: عربي/عبري يمين، لاتيني شمال.

        القرار على أول حرف من كتابة RTL في السطر (مش على الأرقام والعلامات، عشان
        سطر زي «123 - مرحبا» يتحاذى يمين زي باقي العربي).
        """
        for char in str(text or ""):
            if char.isspace() or char.isdigit() or not char.isalpha():
                continue
            if "\u0590" <= char <= "\u08ff" or "\ufb1d" <= char <= "\ufdff":
                return QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter
            return QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter
        return QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter     # أرقام بس: زي العربي


    def _cell(self, text, editable=True):
        item = QtWidgets.QTableWidgetItem(text)
        if not editable:
            item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        return item

    def _on_item_changed(self, item):
        if self._loading:
            return
        row, column = item.row(), item.column()
        if row >= len(self.rows):
            return
        value = item.text()
        if column in (1, 2):
            seconds = _parse_time(value)
            if seconds is None:
                self._loading = True
                item.setText(_time_text(self.rows[row][column - 1]))
                self._loading = False
                self.status.setText(tr("editor_bad_time") % value)
                return
            start, end = self.rows[row][0], self.rows[row][1]
            if column == 1:
                if seconds >= end:
                    seconds = max(0.0, end - 0.2)
            else:
                if seconds <= start:
                    seconds = start + 0.2
            self._push_undo()
            self.rows[row][column - 1] = round(seconds, 3)
            self._loading = True
            item.setText(_time_text(self.rows[row][column - 1]))
            self._loading = False
        else:
            self._push_undo()
            self.rows[row][2] = value
        self.dirty = True
        self._update_preview()
        self._sync()

    def _current_row(self):
        rows = self._selected_rows()
        if rows:
            return rows[0]
        return 0 if self.rows else -1

    def _selected_rows(self):
        """الصفوف المختارة. لو مفيش اختيار صريح بنستخدم الصف الحالي (self.current)."""
        model = self.table.selectionModel()
        rows = sorted(index.row() for index in model.selectedRows()) if model else []
        if not rows and self.rows:
            rows = [min(max(0, self.current), len(self.rows) - 1)]
        return rows

    def _update_preview(self):
        model = self.table.selectionModel()
        picked = sorted(index.row() for index in model.selectedRows()) if model else []
        if picked:
            self.current = picked[0]
        row = self._current_row()
        text = self.rows[row][2] if 0 <= row < len(self.rows) else tr("editor_preview_text")
        family = self.engine.family_for_text(text) if text else "latin"
        self.preview.set_style(int(self.settings.get("font_size", 22) or 22),
                               dict(self.engine.burn_colors()).get(
                                   self.settings.get("font_color", "White"), "#FFFFFF"),
                               self.settings.get("position", "Bottom"),
                               int(self.settings.get("outline", 2) or 2),
                               self.engine.font_for_srt(self.path) if self.path else "Segoe UI",
                               text or tr("editor_preview_text"))

    # ---------- تعديل ----------
    def _push_undo(self):
        self._undo.append([list(row) for row in self.rows])
        if len(self._undo) > 50:
            self._undo.pop(0)
        self._redo = []

    def undo(self):
        if not self._undo:
            return
        self._redo.append([list(row) for row in self.rows])
        self.rows = self._undo.pop()
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_undone"))
        self._sync()

    def redo(self):
        if not self._redo:
            return
        self._undo.append([list(row) for row in self.rows])
        self.rows = self._redo.pop()
        self._fill_table()
        self.dirty = True
        self._sync()

    def add_row(self):
        self._push_undo()
        row = self._current_row()
        if self.rows:
            start = self.rows[max(0, row)][1]
        else:
            start = 0.0
        self.rows.insert(max(0, row) + 1 if self.rows else 0, [round(start, 3), round(start + 1.0, 3), ""])
        self._fill_table()
        self.dirty = True
        self._sync()

    def delete_rows(self):
        rows = self._selected_rows()
        if not rows:
            self.status.setText(tr("editor_select_first"))
            return
        self._push_undo()
        for index in reversed(rows):
            if 0 <= index < len(self.rows):
                self.rows.pop(index)
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_deleted") % len(rows))
        self._sync()

    def merge_next(self):
        row = self._current_row()
        if row < 0 or row + 1 >= len(self.rows):
            self.status.setText(tr("editor_select_first"))
            return
        self._push_undo()
        current, following = self.rows[row], self.rows[row + 1]
        text = (str(current[2]).strip() + " " + str(following[2]).strip()).strip()
        self.rows[row] = [current[0], max(current[1], following[1]), text]
        self.rows.pop(row + 1)
        self._fill_table()
        self.dirty = True
        self._sync()

    def split_row(self):
        row = self._current_row()
        if row < 0:
            self.status.setText(tr("editor_select_first"))
            return
        start, end, text = self.rows[row]
        words = str(text).split()
        if len(words) < 2:
            self.status.setText(tr("editor_split_short"))
            return
        cut = len(words) // 2
        middle = round((float(start) + float(end)) / 2.0, 3)
        self._push_undo()
        self.rows[row] = [start, middle, " ".join(words[:cut])]
        self.rows.insert(row + 1, [middle, end, " ".join(words[cut:])])
        self._fill_table()
        self.dirty = True
        self._sync()

    def nudge(self, seconds):
        rows = self._selected_rows() or ([self._current_row()] if self._current_row() >= 0 else [])
        if not rows:
            self.status.setText(tr("editor_select_first"))
            return
        self._push_undo()
        for index in rows:
            if 0 <= index < len(self.rows):
                start, end, text = self.rows[index]
                start = max(0.0, float(start) + seconds)
                end = max(start + 0.2, float(end) + seconds)
                self.rows[index] = [round(start, 3), round(end, 3), text]
        self._fill_table()
        self.dirty = True
        self._sync()

    def tidy(self):
        if not self.rows:
            return
        self._push_undo()
        self.rows = [[float(row[0]), float(row[1]), str(row[2])]
                     for row in self.engine.tidy_rows(self.rows)]
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_tidied") % len(self.rows))
        self._sync()

    def check(self):
        if not self.rows:
            return
        counts = self.engine.check_rows(self.rows)
        total = sum(value for key, value in counts.items() if key != "lines")
        if not total:
            self.status.setText(tr("editor_check_ok"))
            return
        parts = []
        for kind, text in (("too_long", tr("editor_issue_long")), ("too_fast", tr("editor_issue_fast")),
                           ("too_short", tr("editor_issue_short")), ("overlap", tr("editor_issue_overlap")),
                           ("backwards", tr("editor_issue_backwards"))):
            if counts.get(kind):
                parts.append(text % counts[kind])
        self.status.setText(tr("editor_check_result") % ", ".join(parts))

    # ---------- بحث وتبديل ----------
    def _find(self, start_row=0):
        needle = self.find_edit.text().strip().lower()
        if not needle:
            return -1
        for index in range(max(0, start_row), len(self.rows)):
            if needle in str(self.rows[index][2]).lower():
                return index
        for index in range(0, max(0, start_row)):
            if needle in str(self.rows[index][2]).lower():
                return index
        return -1

    def find_next(self):
        if not self.rows:
            return
        found = self._find(self._current_row() + 1)
        if found < 0:
            self.status.setText(tr("editor_not_found"))
            return
        self.current = found
        self.table.selectRow(found)
        self.table.scrollToItem(self.table.item(found, 3))
        self._update_preview()

    def replace_one(self):
        row = self._current_row()
        needle = self.find_edit.text()
        if row < 0 or not needle:
            return
        text = str(self.rows[row][2])
        if needle.lower() not in text.lower():
            self.find_next()
            return
        self._push_undo()
        position = text.lower().index(needle.lower())
        self.rows[row][2] = text[:position] + self.replace_edit.text() + text[position + len(needle):]
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_replaced") % 1)
        self._sync()

    def replace_all(self):
        needle = self.find_edit.text()
        if not needle or not self.rows:
            return
        self._push_undo()
        count = 0
        for row in self.rows:
            text = str(row[2])
            hits = text.lower().count(needle.lower())
            if hits:
                count += hits
                out, index = [], 0
                low = text.lower()
                while True:
                    found = low.find(needle.lower(), index)
                    if found < 0:
                        out.append(text[index:])
                        break
                    out.append(text[index:found])
                    out.append(self.replace_edit.text())
                    index = found + len(needle)
                row[2] = "".join(out)
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_replaced") % count)
        self._sync()

    # ---------- إزاحة وتصدير ----------
    def shift_all(self):
        if not self.rows:
            return
        delta = float(self.shift_box.value()) / 1000.0
        if not delta:
            return
        self._push_undo()
        for row in self.rows:
            start = max(0.0, float(row[0]) + delta)
            end = max(start + 0.2, float(row[1]) + delta)
            row[0], row[1] = round(start, 3), round(end, 3)
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_shifted") % len(self.rows))
        self._sync()

    def export(self, kind):
        if not self.rows:
            self.status.setText(tr("editor_nothing"))
            return
        if not self.path:
            self.status.setText(tr("editor_no_file"))
            return
        if self.dirty and not self.save():
            self.status.setText(tr("editor_save_first"))
            return
        try:
            target, _count = self.engine.export_subs(self.path, kind)
        except Exception as error:
            self.status.setText(tr("export_failed") % str(error)[:160])
            return
        self.status.setText(tr("editor_exported") % os.path.basename(target))

    # ---------- اختصارات ----------
    def install_shortcuts(self):
        for keys, slot in ((QtGui.QKeySequence.Save, self.save),
                           (QtGui.QKeySequence.Undo, self.undo),
                           (QtGui.QKeySequence.Redo, self.redo),
                           (QtGui.QKeySequence.Find, self._focus_find)):
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(keys), self)
            shortcut.activated.connect(slot)

    def _focus_find(self):
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    # ---------- حالة ----------
    def is_busy(self):
        # خيط المزامنة هو اللي بيشغّل الصفحة، مش التعديلات
        return self.runner.is_running()

    def has_unsaved(self):
        return bool(self.dirty)

    # ---------- الانشغال (المزامنة في خيط) ----------
    def set_locked(self, locked):
        self.locked = bool(locked)
        self._sync()

    def cancel(self):
        if self.runner.is_running():
            self.runner.cancel()
            self.status.setText(tr("stopping"))

    def wait_for_thread(self, timeout_ms=8000):
        return self.runner.wait(timeout_ms)

    def _on_sync_finished(self):
        self.busyChanged.emit(False)
        self._sync()

    def _on_synced(self, target):
        if not target:
            self.status.setText(tr("editor_sync_failed") % "no output file")
            return
        self.load_file(target)
        self.status.setText(tr("editor_synced") % os.path.basename(target))

    def sync_with_video(self):
        """مزامنة الترجمة مع صوت الفيديو (ffsubsync). النتيجة بتتفتح في المحرر زي Tk."""
        if self.is_busy() or not self.path:
            return
        reason = ""
        try:
            reason = self.engine.sync_reason()
        except Exception:
            self.engine.log_exception("sync_reason failed")
        if reason:
            self.status.setText(reason)
            return
        if self.dirty and not self.save():
            return
        pattern = " ".join("*" + ext for ext in (".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm"))
        video, _chosen = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("editor_sync_pick"), self.engine.output_dir(),
            "%s (%s)" % (tr("editor_sync_video"), pattern))
        if not video:
            return
        self.video_path = video
        path = self.path
        self.status.setText(tr("editor_syncing"))
        self.busyChanged.emit(True)
        self._sync()
        self.runner.start(
            lambda ctx: self.engine.sync_with_video(path, video, ctx.status, ctx.cancel),
            on_error=lambda error: self.engine.friendly_error(error))

    def _sync(self):
        has_rows = bool(self.rows)
        for key, btn in self.op_buttons.items():
            btn.setEnabled(has_rows or key == "add")
        self.save_btn.setEnabled(bool(self.path) and self.dirty)
        self.save_as_btn.setEnabled(has_rows)
        self.project_save_btn.setEnabled(bool(self.project_path))
        self.open_se_btn.setEnabled(bool(self.path))
        try:
            reason = self.engine.sync_reason()
        except Exception:
            self.engine.log_exception("sync_reason failed")
            reason = tr("editor_sync_failed") % ""
        self.sync_btn.setEnabled(bool(self.path) and not reason and not self.is_busy()
                                 and not self.locked)
        self.sync_btn.setToolTip(reason or tr("editor_sync"))
        self.undo_btn.setEnabled(bool(self._undo))
        self.redo_btn.setEnabled(bool(self._redo))
        self.shift_btn.setEnabled(has_rows)
        self.find_btn.setEnabled(has_rows)
        self.replace_btn.setEnabled(has_rows)
        self.replace_all_btn.setEnabled(has_rows)
        pdf_ok = True
        try:
            pdf_ok = bool(self.engine.pdf_available())
        except Exception:
            pdf_ok = False
        for kind, btn in self.export_buttons.items():
            btn.setEnabled(has_rows and (pdf_ok or kind != "pdf"))
