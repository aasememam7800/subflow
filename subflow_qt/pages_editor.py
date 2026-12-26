# -*- coding: utf-8 -*-
"""محرر الترجمة: جدول السطور، تحرير مباشر، ترتيب وفحص، وحفظ بنسخة .bak.

نفس سلوك محرر Tk: التوقيت بيتحقق وقت الكتابة، «رتّب السطور» بيشغّل
subtitles.reflow(fix_timings(...)) بعائلة اللغة الصح، وكل حفظ بيعمل .bak
من الملف اللي كان موجود.
"""
import os

from PySide6 import QtCore, QtGui, QtGui as _QtGui, QtWidgets

import subtitles
from subtitles import DEFAULT_OUTLINE, SUBTITLE_FORMATS

import editor_document
from .pages import _scroll
from .pages_export import KINDS
from .strings import tr
from .widgets import PathPicker, SubtitlePathPicker, button, card, label
from .worker import TaskRunner
from . import cue_preview

VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm")

COLUMNS = ("#", "start", "end", "text", "state")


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


def _preview_failure(error):
    """خيط المعاينة: بيرجّع (مفتاح، تفاصيل) في سطر واحد.

    الترجمة بتتم على الخيط الرئيسي، والـtr مش بيتنده من هنا.
    """
    key = str(getattr(error, "key", "") or "cue_preview_failed")
    detail = str(getattr(error, "detail", "") or error or "")[:200]
    return key + "\n" + detail


class EditorPage(QtWidgets.QWidget):
    """صفحة التحرير: القراءة والكتابة فوريين، والمزامنة مع الصوت في خيط لوحده."""

    busyChanged = QtCore.Signal(bool)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.path = ""
        self.rows = []
        # مين كتب كل سطر: المحرك ولا المستخدم بإيده (editor_document).
        # ده اللي بيحمي التعديل اليدوي لما الترجمة تتشغّل تاني.
        self.document = editor_document.Document()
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
        # الحوار قابل للاستبدال في الاختبارات (زي window.ask_quit)
        self.confirm_tidy = self._confirm_tidy
        # مصدر الستايل اللي هيتحرق فعلًا. النافذة بتحطه على صفحة الحرق
        # (BurnPage.current_burn)، ولو مش موجود بنقراه من الإعدادات.
        self.burn_style_provider = None
        self._frames = None
        self._preview_cue = -1
        self._preview_workdir = ""
        self.preview_runner = TaskRunner(self)
        self.preview_runner.result.connect(self._on_frames)
        self.preview_runner.failed.connect(self._on_frames_failed)
        self.preview_runner.cancelled.connect(
            lambda: self._clear_frames(tr("cue_preview_cancelled")))
        self.preview_runner.finished.connect(self._on_frames_finished)

        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        self.title = label("", "H1")
        root.addWidget(self.title)

        self.file_card, fl = card()
        self.picker = SubtitlePathPicker(SUBTITLE_FORMATS)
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
        header.setSectionResizeMode(4, QtWidgets.QHeaderView.Fixed)
        self.table.setColumnWidth(0, 52)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(2, 110)
        self.table.setColumnWidth(4, 110)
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
        self.unprotect_btn = button("")
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn.clicked.connect(self.redo)
        self.unprotect_btn.clicked.connect(self.unprotect)
        tool_row.addWidget(self.undo_btn)
        tool_row.addWidget(self.redo_btn)
        tool_row.addWidget(self.unprotect_btn)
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
        for kind, name, _ext in KINDS:
            btn = button(name)
            btn.clicked.connect(lambda _c=False, k=kind: self.export(k))
            self.export_row.addWidget(btn)
            self.export_buttons[kind] = btn
        self.export_row.addStretch(1)
        tl.addLayout(extra)
        tl.addLayout(self.export_row)

        self.preview_card, pl = card()
        self.preview_title = label("", "H2")
        pl.addWidget(self.preview_title)
        self.preview_hint = label("", "Muted")
        pl.addWidget(self.preview_hint)
        self.video_picker = PathPicker(VIDEO_EXTS)
        pick_row = QtWidgets.QHBoxLayout()
        pick_row.setSpacing(8)
        pick_row.addWidget(self.video_picker, 1)
        self.preview_btn = button("")
        self.preview_btn.clicked.connect(self.render_frames)
        pick_row.addWidget(self.preview_btn)
        pl.addLayout(pick_row)

        # كادرين جانب بعض: بداية الكارت ونهايته، بنفس رسم الحرق
        frames_row = QtWidgets.QHBoxLayout()
        frames_row.setSpacing(12)
        self.frame_labels, self.frame_captions = {}, {}
        for key in ("start", "end"):
            column = QtWidgets.QVBoxLayout()
            column.setSpacing(6)
            caption = label("", "Muted")
            image = label("", "FramePreview")
            image.setAlignment(QtCore.Qt.AlignCenter)
            image.setMinimumSize(240, 135)
            image.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
            column.addWidget(caption)
            column.addWidget(image)
            frames_row.addLayout(column, 1)
            self.frame_labels[key] = image
            self.frame_captions[key] = caption
        pl.addLayout(frames_row)
        self.preview_status = label("", "Status", wrap=True)
        pl.addWidget(self.preview_status)
        # الفيديو الأخير هو اللي المستخدم شغال عليه، فبيبقى جاهز للمعاينة
        last_video = str(self.settings.get("last_video", "") or "")
        if last_video and os.path.isfile(last_video):
            self.video_picker.set_path(last_video)
        self.video_picker.pathChanged.connect(self._on_video_changed)

        root.addWidget(self.table_card)
        # المعاينة تحت الجدول: المستخدم بيختار السطر الأول، وبعدين يشوف كادره
        root.addWidget(self.preview_card)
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
        self.sync_btn.setText(tr("editor_sync"))
        self.table.setHorizontalHeaderLabels([tr("editor_col_index"), tr("editor_col_start"),
                                              tr("editor_col_end"), tr("editor_col_text"),
                                              tr("editor_col_state")])
        self.unprotect_btn.setText(tr("editor_unprotect"))
        self.unprotect_btn.setToolTip(tr("editor_unprotect_tip"))
        labels = {"add": tr("editor_add"), "delete": tr("editor_delete"), "merge": tr("editor_merge"),
                  "split": tr("editor_split"), "earlier": tr("editor_earlier"),
                  "later": tr("editor_later"), "tidy": tr("editor_tidy"), "check": tr("editor_check")}
        for key, text in labels.items():
            self.op_buttons[key].setText(text)
        # المفتاح لازم يبان من غير ما حد يقرا ورقة: الزرارين اللي بيزحزحوا
        # 0.1 ثانية بيقولوا مفتاحهم في التلميح، والمعاينة بتقول المسافة.
        self.op_buttons["earlier"].setToolTip(tr("editor_earlier_tip"))
        self.op_buttons["later"].setToolTip(tr("editor_later_tip"))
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
        self.preview_title.setText(tr("cue_preview"))
        self.preview_hint.setText(tr("cue_preview_hint"))
        self.preview_btn.setText(tr("cue_preview_render"))
        self.preview_btn.setToolTip(tr("cue_preview_key_tip"))
        self.video_picker.set_texts(tr("video_drop"), tr("choose"), tr("pick_video"))
        if self._frames is None and not self.preview_runner.is_running():
            for key in ("start", "end"):
                self.frame_labels[key].setText(tr("cue_preview_placeholder"))
                self.frame_captions[key].setText("")
            self.preview_status.setText(tr("cue_preview_idle"))
        if not self.path:
            self.status.setText(tr("editor_idle"))
        self._sync()

    # ---------- تحميل وحفظ ----------
    def load_file(self, path):
        self.path = str(path or "")
        if not self.path or not os.path.isfile(self.path):
            self.rows = []
            self.document = editor_document.Document()
            self._fill_table()
            self._sync()
            return
        try:
            rows = self.engine.read_subs(self.path)
        except Exception as error:
            self.status.setText(tr("editor_load_failed") % str(error)[:160])
            return
        self.rows = [[float(row[0]), float(row[1]), str(row[2])] for row in rows]
        # الأصل بيجي من الملف الجانبي جنب الترجمة (لو موجود)، والنصوص من الملف
        self.document = editor_document.attach(self.path, self.rows)
        self._undo, self._redo = [], []
        self.dirty = False
        self._fill_table()
        self.status.setText((tr("editor_loaded") % len(self.rows)) + self._protection_text())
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
        previous = self.path
        self.path = target
        if not self._write(target):
            self.path = previous
            return False
        # الاسم الظاهر بيتغيّر بعد ما الملف يتكتب: PathPicker بيرفض مسار مش موجود،
        # وshow_path بتحدّث العرض من غير ما تعيد تحميل الجدول (التراجع بيفضل).
        self.picker.show_path(target)
        return True

    def _records_edits(self):
        """الملف ده جاي من ترجمة؟ بنسجّل التعديلات للملفات اللي ليها أصل معروف بس.

        تعديل سطر في ملف أصل (اللي بيتفرّغ منه) مش تعديل على ترجمة، فما
        بيسيبش ملف `.edits.json` جانب الملف من غير سبب.
        """
        return bool(self.document.source_file)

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
        self.document.target_file = str(target or path)
        self.document.sync(self.rows)
        # الأصل لازم يتسجّل مع الملف، وإلا إعادة الترجمة مش هتعرف مين عدّل إيه.
        # وملف مش ترجمة (أصل المستخدم نفسه) ما بيسيبش ملف جانبي جنبه - إلا لو
        # فيه سطور محجوبة: الحجب مالوش مكان تاني، فسكوته معناه إنه اتشال.
        if self._records_edits() or self.document.blocked():
            editor_document.save_sidecar(self.document, self.document.target_file)
        if target and target != path:
            # ملف ass: اتحفظ SRT جانبه، والأصلي زي ما هو
            self.path = target
            self.picker.set_path(target)
            self.status.setText(tr("editor_saved_as_srt") % os.path.basename(target))
        else:
            self.status.setText(tr("editor_saved") % os.path.basename(target or path))
        self._sync()
        return True

    def open_in_editor(self):
        if not self.path:
            self.status.setText(tr("editor_no_file"))
            return
        problem = self.engine.open_in_subtitle_edit(self.path)
        if problem:
            self.status.setText(str(problem))

    # ---------- الجدول ----------
    def _protection_text(self):
        """جملة قصيرة للمستخدم: كام سطر محمي، وكام واحد أصله اتغيّر."""
        protected = len(self.document.protected())
        stale = len(self.document.stale_cues())
        parts = []
        if protected:
            parts.append(tr("editor_protected_count") % protected)
        if stale:
            parts.append(tr("editor_stale_count") % stale)
        return (" · " + " · ".join(parts)) if parts else ""

    @staticmethod
    def _state_text(state):
        if state == editor_document.STALE:
            return tr("editor_state_stale")
        if state == editor_document.EDITED:
            return tr("editor_state_edited")
        return ""

    def _state_tip(self, state):
        if state == editor_document.STALE:
            return tr("editor_state_stale_tip")
        if state == editor_document.EDITED:
            return tr("editor_state_edited_tip")
        return ""

    def _set_state_cell(self, row):
        """تحديث عمود الحماية لسطر واحد من غير ما نعيد رسم الجدول كله."""
        item = self.table.item(row, 4)
        if item is None or not 0 <= row < len(self.rows):
            return
        state = self.document.state_of(row)
        was = self._loading
        self._loading = True
        try:
            item.setText(self._state_text(state))
            item.setToolTip(self._state_tip(state))
        finally:
            self._loading = was

    def _fill_table(self):
        # المستند بيمشي مع السطور دايماً: أي تعديل يدوي بقى معروف باسم صاحبه
        self.document.sync(self.rows)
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
                state = self.document.state_of(index)
                mark = self._cell(self._state_text(state), editable=False)
                mark.setToolTip(self._state_tip(state))
                self.table.setItem(index, 4, mark)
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
            self.document.sync(self.rows)
            self._set_state_cell(row)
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
        # الكادرين اللي على الشاشة بيبقوا لكارت واحد بعينه. أول ما الكارت
        # يتغير (اختيار تاني أو تعديل نص أو وقت) بنمسحهم، عشان مفيش كادر قديم
        # يفضل شكله كأنه للكارت الجديد.
        if self._frames is not None or self.preview_runner.is_running():
            self._clear_frames(tr("cue_preview_cleared"))

    # ---------- معاينة الكادر من الحرق ----------
    def _cue(self):
        """الكارت اللي تحت المؤشر: (رقم الصف، البداية، النهاية، النص) أو None."""
        row = self._current_row()
        if row < 0 or row >= len(self.rows):
            return None
        start, end, text = self.rows[row]
        return (row, float(start), float(end), str(text))

    def _style_for_preview(self):
        """نفس الستايل اللي الحرق هيستخدمه: من صفحة الحرق لو موجودة."""
        provider = getattr(self, "burn_style_provider", None)
        if callable(provider):
            try:
                burn = provider()
                if burn and burn.get("style"):
                    return burn
            except Exception:
                self.engine.log_exception("burn style for the preview failed")
        family = self.engine.font_for_srt(self.path) if self.path else ""
        # «بدون حدود» (0) اختيار حقيقي في بانل الحرق؛ الغياب لوحده معناه الافتراضي.
        outline = self.settings.get("outline", DEFAULT_OUTLINE)
        if outline in (None, ""):
            outline = DEFAULT_OUTLINE
        style = self.engine.burn_style(int(self.settings.get("font_size", subtitles.DEFAULT_FONT_SIZE)
                                      or subtitles.DEFAULT_FONT_SIZE),
                                      self.settings.get("font_color", "White"),
                                      self.settings.get("position", "Bottom"),
                                      int(outline), family)
        return {"style": style,
                "top": str(self.settings.get("position", "Bottom")).lower() == "top"}

    def _say_preview(self, text):
        self.preview_status.setText(str(text or ""))

    def _clear_frames(self, message=None):
        """بيمسح الكادرين ويعرض إن مفيش كادر بدل ما يسيب صورة قديمة."""
        self._frames = None
        self._preview_cue = -1
        for key in ("start", "end"):
            self.frame_labels[key].clear()
            self.frame_labels[key].setText(tr("cue_preview_placeholder"))
            self.frame_captions[key].setText("")
        if message is not None:
            self._say_preview(message)
        self._drop_preview_files()

    def _drop_preview_files(self):
        if self.preview_runner.is_running():
            # الخيط لسه بيكتب جوّه المجلد؛ التمسيح بعد ما يخلص
            return
        workdir, self._preview_workdir = self._preview_workdir, ""
        if workdir:
            cue_preview.cleanup(workdir)

    def _on_video_changed(self, path):
        self.settings["last_video"] = str(path or "")
        self._clear_frames(tr("cue_preview_cleared"))

    def render_frames(self):
        """بيرسم كادر البداية وكادر النهاية لنفس الكارت، على خيط لوحده.

        كل قراءة من الواجهة بتتم هنا (الخيط الرئيسي)، والخيط بياخد قيم جاهزة.
        """
        if self.preview_runner.is_running():
            return
        cue = self._cue()
        if cue is None:
            self._clear_frames(tr("cue_preview_no_cue"))
            return
        video = self.video_picker.path()
        if not video or not os.path.isfile(video):
            self._clear_frames(tr("cue_preview_no_video"))
            return
        row, _start, _end, _text = cue
        try:
            burn = self._style_for_preview()
        except Exception as error:
            self.engine.log_exception("preview style failed")
            self._clear_frames(tr("cue_preview_failed") % str(error)[:160])
            return
        rows = [[float(item[0]), float(item[1]), str(item[2])] for item in self.rows]
        style, top = burn["style"], bool(burn.get("top"))
        self._clear_frames("")
        self._say_preview(tr("cue_preview_rendering"))
        self._preview_cue = row
        self.preview_btn.setEnabled(False)
        self.busyChanged.emit(True)
        self.preview_runner.start(
            lambda ctx: cue_preview.render(video, rows, row, style, top=top,
                                           cancel=ctx.cancel),
            on_error=_preview_failure)
        self._sync()

    def _on_frames(self, result):
        """النتيجة على الخيط الرئيسي: بنحمّل الصور ونعرضها مع الكارت بتاعها."""
        cue = self._cue()
        if not isinstance(result, dict) or cue is None or cue[0] != self._preview_cue:
            # الكارت اتغير وهو بيتعرض: الكادرين دول مش بتوعه
            self._clear_frames(tr("cue_preview_cleared"))
            return
        times = list(result.get("times") or [0.0, 0.0])
        shown = {}
        for key, caption in (("start", tr("cue_preview_at_start")),
                             ("end", tr("cue_preview_at_end"))):
            path = str(result.get(key) or "")
            pixmap = QtGui.QPixmap(path) if path else QtGui.QPixmap()
            if pixmap.isNull():
                self.frame_labels[key].setText(tr("cue_preview_placeholder"))
                continue
            self.frame_labels[key].setPixmap(pixmap.scaled(
                self.frame_labels[key].size(), QtCore.Qt.KeepAspectRatio,
                QtCore.Qt.SmoothTransformation))
            shown[key] = path
        if not shown:
            self._clear_frames(tr("cue_preview_failed") % "")
            return
        self.frame_captions["start"].setText(tr("cue_preview_at_start") % _time_text(times[0]))
        self.frame_captions["end"].setText(tr("cue_preview_at_end") % _time_text(times[1]))
        self._frames = shown
        self._preview_workdir = str(result.get("workdir") or "")
        self._say_preview("%s\n%s" % (tr("cue_preview_for") % (cue[0] + 1, _time_text(times[0]),
                                                             _time_text(times[1])),
                                       tr("cue_preview_ok")))

    def _on_frames_failed(self, message):
        """رسالة الخيط: (مفتاح، تفاصيل). الترجمة بتتم هنا."""
        key, _sep, detail = str(message or "").partition("\n")
        try:
            text = tr(key)
        except Exception:
            # مفتاح مش معروف: السبب اللي عندنا أحسن من مفتاح داخلي على الشاشة
            text = tr("cue_preview_failed") % (detail[:160] if detail else "")
        if "%s" in text:
            text = text % (detail[:160] if detail else "")
        self._clear_frames(text)

    def _on_frames_finished(self):
        self._drop_preview_files()
        self.busyChanged.emit(False)
        self._sync()

    # ---------- تعديل ----------
    def _push_undo(self):
        # الحماية بتترجع مع التراجع: سطر كان محمي قبل التعديل يرجع محمي
        self._undo.append(([list(row) for row in self.rows], self.document.snapshot()))
        if len(self._undo) > 50:
            self._undo.pop(0)
        self._redo = []

    def undo(self):
        if not self._undo:
            return
        self._redo.append(([list(row) for row in self.rows], self.document.snapshot()))
        self.rows, snapshot = self._undo.pop()
        self.document.restore(snapshot)
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_undone"))
        self._sync()

    def redo(self):
        if not self._redo:
            return
        self._undo.append(([list(row) for row in self.rows], self.document.snapshot()))
        self.rows, snapshot = self._redo.pop()
        self.document.restore(snapshot)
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

    def _focused_rows(self):
        """السطر اللي المستخدم واقف عليه في الجدول: الاختيار، وإلا مؤشر الجدول.

        ده للحالات اللي مفيش فيها رقم صريح (زرار أو اختصار). القرار نفسه في
        release_protection، وبياخد الأرقام من بره، عشان ما يبقاش معتمد على
        حالة الجدول الداخلية اللي بتختلف بين الأنظمة.
        """
        model = self.table.selectionModel()
        rows = sorted(index.row() for index in model.selectedRows()) if model else []
        if not rows:
            current = self.table.currentRow()
            if current < 0:
                current = self.table.currentIndex().row()
            if current >= 0:
                rows = [current]
        return [row for row in rows if 0 <= row < len(self.rows)]

    def release_protection(self, rows):
        """بيفك الحماية عن السطور اللي في rows بالظبط، ويحفظ السجل.

        مفيش أي قراءة لحالة الجدول هنا: اللي بيطلب فك الحماية هو اللي بيقول
        أنهي سطور. بيرجّع أرقام السطور اللي اتفكّت فعلاً.
        """
        freed = self.document.release(rows)
        if not freed:
            return []
        for row in freed:
            self._set_state_cell(row)
        if self.path and self._records_edits():
            editor_document.save_sidecar(self.document, self.path)
        self.status.setText(tr("editor_unprotected") % len(freed))
        self._sync()
        return freed

    def unprotect(self):
        """«اترجم السطور دي بالرغم من التعديل» من الزرار أو الاختصار.

        ده الطريق الصريح الوحيد لإعادة ترجمة سطر المستخدم عدّله: مفيش حاجة
        تمسح تعديله من غير ما يطلب هو.
        """
        rows = self._focused_rows()
        if not rows:
            self.status.setText(tr("editor_select_first"))
            return []
        return self.release_protection(rows)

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
        """«رتّب السطور» بيغير أكتر من الترتيب، فبيعلن اللي هيتغير ويستأذن قبل التنفيذ."""
        if not self.rows:
            return
        plan = self.engine.tidy_plan(self.rows)
        if not plan.get("changed"):
            self.status.setText(tr("editor_tidy_none"))
            return
        if not self.confirm_tidy(plan):
            self.status.setText(tr("editor_tidy_kept"))
            return
        self._push_undo()
        self.rows = [[float(row[0]), float(row[1]), str(row[2])]
                     for row in plan.get("rows") or []]
        self._fill_table()
        self.dirty = True
        self.status.setText(tr("editor_tidied") % len(self.rows))
        self._sync()

    def _confirm_tidy(self, plan):
        """حوار التأكيد: بيقول بالظبط كام سطر هيتحول لكام وكام توقيت هيتغير."""
        if plan.get("merged") or plan.get("split") or plan.get("retimed"):
            question = tr("editor_tidy_plan") % (plan.get("before", len(self.rows)),
                                                  plan.get("after", len(self.rows)),
                                                  plan.get("retimed", 0))
        else:
            question = tr("editor_tidy_sort_only") % plan.get("before", len(self.rows))
        answer = QtWidgets.QMessageBox.question(self, tr("editor_tidy"), question)
        return answer == QtWidgets.QMessageBox.Yes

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
        """إزاحة كل التوقيتات بمقدار واحد.

        الإزاحة أمر واحد على كل السطور، فلو سطر واحد هيبدأ قبل الصفر بنرفض
        الإزاحة كلها وما بنغيّرش حاجة: تطبيقها على الباقي بيكسر اللي المستخدم
        بيحاول يعمله (التوقيتات ما بقتش متزاحة مع بعض)، وشريط الحالة بيقول
        «اتزاح» وهو ما اتزاحش. الرسالة بتقول كام سطر بيمنع، وأكبر إزاحة سالبة
        تنفع، عشان المستخدم يختار رقم أصغر بنفسه.
        """
        if not self.rows:
            return
        delta = float(self.shift_box.value()) / 1000.0
        if not delta:
            return
        earliest = min(float(row[0]) for row in self.rows)
        if earliest + delta < 0:
            blocked = sum(1 for row in self.rows if float(row[0]) + delta < 0)
            self.status.setText(tr("editor_shift_refused")
                                % (blocked, len(self.rows), int(-earliest * 1000)))
            return
        self._push_undo()
        for row in self.rows:
            start = float(row[0]) + delta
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
        # مرة واحدة: استدعاء تاني بيعمل اختصارين بنفس المفتاح، وQt بيعتبرهم
        # غامضين وما بينفّذش ولا واحد فيهم.
        if getattr(self, "_shortcuts_installed", False):
            return
        self._shortcuts_installed = True
        for keys, slot in ((QtGui.QKeySequence.Save, self.save),
                           (QtGui.QKeySequence.Undo, self.undo),
                           (QtGui.QKeySequence.Redo, self.redo),
                           (QtGui.QKeySequence.Find, self._focus_find),
                           # الأقواس: نفس زرّي 0.1 ثانية. «[» قبل و«]» بعد،
                           # زي ما القوس بيتقفل على اليمين في الكتابة اللاتينية.
                           (QtGui.QKeySequence("["), lambda: self.nudge_key(-0.1)),
                           (QtGui.QKeySequence("]"), lambda: self.nudge_key(0.1)),
                           (QtGui.QKeySequence("Space"), self.space_key)):
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(keys), self)
            shortcut.activated.connect(slot)
        # نفس المفاتيح على الجدول عن طريق فلتر، لأن الجدول بياخد الحروف
        # المطبوعة لنفسه (شوف eventFilter).
        self._key_actions = {QtCore.Qt.Key_BracketLeft: lambda: self.nudge_key(-0.1),
                             QtCore.Qt.Key_BracketRight: lambda: self.nudge_key(0.1),
                             QtCore.Qt.Key_Space: self.space_key}
        for widget in (self.table, self.table.viewport()):
            widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        """الأقواس والمسافة على الجدول نفسه.

        الجدول بياكل أي حرف مطبوع وبيبدأ تعديل الخلية بيه، فاختصار عادي عمره ما
        بيشوف «[» ولا «]» ولا المسافة وهو اللي واخد الفوكس. الفلتر هنا بيلقطهم
        قبل الجدول، وبيرجّع True عشان ما يتعملش الاتنين. الكتابة جوه خلية
        (المحرر ابن الجدول) ما بتمرّش من هنا، فالحرف بيتكتب عادي.
        """
        if watched in (self.table, self.table.viewport()):
            if event.type() == QtCore.QEvent.KeyPress and not event.modifiers():
                key = event.key()
                if key in self._key_actions:
                    self._key_actions[key]()
                    return True
        return super().eventFilter(watched, event)

    @staticmethod
    def _focus_owns_key():
        """الفوكس في مكان بيتعامل مع المفتاح بنفسه؟

        مربع نص: المسافة والأقواس حروف بتتكتب، فتحويلها لاختصار بيمنع الكتابة.
        زر أو مربع اختيار: Qt بيدوّس عليه بالمسافة أصلًا، فلو الاختصار اشتغل
        كمان هيحصل الاتنين مع بعض. في الحالتين بنسيب المكان اللي فيه الفوكس
        يتصرف، والاختصار بيشتغل لما الفوكس يبقى على الجدول أو على الصفحة.
        """
        focus = QtWidgets.QApplication.focusWidget()
        if focus is None:
            return False
        return isinstance(focus, (QtWidgets.QLineEdit, QtWidgets.QPlainTextEdit,
                                 QtWidgets.QTextEdit, QtWidgets.QAbstractSpinBox,
                                 QtWidgets.QComboBox, QtWidgets.QAbstractButton))

    def nudge_key(self, seconds):
        """القوس: بيزحزح السطر أو السطور المختارة 0.1 ثانية، زي الزرار بالظبط."""
        if self._focus_owns_key() or self.is_busy():
            return
        self.nudge(seconds)

    def space_key(self):
        """المسافة: كادرا بداية السطر المختار ونهايته.

        النسخة دي مفيهاش مشغّل فيديو، فالمسافة بتعمل اللي الصفحة بتعمله فعلًا
        بدل ما تبقى مفتاح من غير وظيفة. لو المشغّل اتبنى بعدين، ده المكان اللي
        بيتغيّر فيه.
        """
        if self._focus_owns_key() or self.is_busy():
            return
        self.render_frames()

    def _focus_find(self):
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    # ---------- حالة ----------
    def is_busy(self):
        # خيط المزامنة أو خيط المعاينة: الاتنين شغل على نفس الصفحة
        return self.runner.is_running() or self.preview_runner.is_running()

    def has_unsaved(self):
        return bool(self.dirty)

    # ---------- الانشغال (المزامنة في خيط) ----------
    def set_locked(self, locked):
        self.locked = bool(locked)
        self._sync()

    def cancel(self):
        stopped = False
        if self.runner.is_running():
            self.runner.cancel()
            stopped = True
        if self.preview_runner.is_running():
            self.preview_runner.cancel()
        if stopped:
            self.status.setText(tr("stopping"))

    def wait_for_thread(self, timeout_ms=8000):
        synced = self.runner.wait(timeout_ms)
        preview = self.preview_runner.wait(timeout_ms)
        return bool(synced and preview)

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
        self.unprotect_btn.setEnabled(bool(has_rows) and bool(self.document.protected()))
        self.shift_btn.setEnabled(has_rows)
        self.preview_btn.setEnabled(has_rows and not self.locked
                                    and not self.preview_runner.is_running())
        self.video_picker.setEnabled(not self.locked)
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
