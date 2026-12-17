# -*- coding: utf-8 -*-
import os

from PySide6 import QtCore, QtWidgets

import filestate
import i18n
from .strings import tr
from .widgets import DropZone, button, card, label
from .worker import (MemoryIOWorker, TranscribeWorker, _text, release_thread,
                     track_thread)


def _scroll(inner):
    area = QtWidgets.QScrollArea()
    area.setObjectName("ScrollArea")
    area.setWidgetResizable(True)
    area.setFrameShape(QtWidgets.QFrame.NoFrame)
    area.setWidget(inner)
    inner.setObjectName("Page")
    return area


class TranscribePage(QtWidgets.QWidget):
    busyChanged = QtCore.Signal(bool)
    translateRequested = QtCore.Signal(str)
    burnRequested = QtCore.Signal(str, str)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.queue = []
        self.thread = None
        self.worker = None
        self.busy = False
        self.locked = False
        self._status_before_lock = ""
        self.last_result = ""
        self.last_video = ""
        self.last_info = {}
        self._hours = {}
        self._done = 0
        self._failed = 0
        # حالة كل ملف بالمسار: تم / من غير ترجمة / من غير حرق /
        # تم بس راجع آخر الملف / فشل
        self._states = {}
        self._reasons = {}
        # ملفات فشلت بس ترجمتها الجزئية اتحفظت: الفشل مش معناه مفيش ناتج
        self._partial_failed = []

        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        self.title = label("", "H1")
        root.addWidget(self.title)

        self.drop = DropZone("", "")
        self.drop.pathsDropped.connect(self.add_paths)
        self.drop.clicked.connect(self.choose_files)
        root.addWidget(self.drop)

        # القايمة
        self.queue_card, ql = card()
        head = QtWidgets.QHBoxLayout()
        self.queue_title = label("", "H2")
        self.queue_count = label("", "Muted")
        head.addWidget(self.queue_title)
        head.addStretch(1)
        head.addWidget(self.queue_count)
        ql.addLayout(head)
        self.list = QtWidgets.QListWidget()
        self.list.setMinimumHeight(86)
        self.list.setMaximumHeight(110)
        self.list.setTextElideMode(QtCore.Qt.ElideMiddle)
        ql.addWidget(self.list)
        row = QtWidgets.QHBoxLayout()
        self.choose_btn = button("")
        self.clear_btn = button("")
        self.choose_btn.clicked.connect(self.choose_files)
        self.clear_btn.clicked.connect(self.clear_queue)
        self.last_run_btn = button("")
        self.last_run_btn.clicked.connect(self.open_last_run)
        row.addWidget(self.choose_btn)
        row.addWidget(self.clear_btn)
        row.addStretch(1)
        row.addWidget(self.last_run_btn)
        ql.addLayout(row)
        root.addWidget(self.queue_card)

        # الخيارات
        self.opt_card, ol = card()
        self.opt_title = label("", "H2")
        ol.addWidget(self.opt_title)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.q_label, self.l_label, self.d_label = label(), label(), label()
        self.q_box, self.l_box, self.d_box = (QtWidgets.QComboBox(), QtWidgets.QComboBox(),
                                              QtWidgets.QComboBox())
        for r, (lab, box) in enumerate(((self.q_label, self.q_box), (self.l_label, self.l_box),
                                        (self.d_label, self.d_box))):
            grid.addWidget(lab, r, 0)
            grid.addWidget(box, r, 1)
        grid.setColumnStretch(1, 1)
        ol.addLayout(grid)
        self.words_cb = QtWidgets.QCheckBox()
        self.precise_cb = QtWidgets.QCheckBox()
        # كل الخيارات في شبكة عمودين: الصفحة تفضل قصيرة، والخيارات المهمة توصل
        # قبل الفوتر من غير سكرول. الشرح الكامل في التلميح (tooltip).
        self.denoise_cb = QtWidgets.QCheckBox()
        self.clean_cb = QtWidgets.QCheckBox()
        self.audio_cb = QtWidgets.QCheckBox()
        self.open_after_cb = QtWidgets.QCheckBox()
        boxes = QtWidgets.QGridLayout()
        boxes.setHorizontalSpacing(14)
        boxes.setVerticalSpacing(6)
        for position, box in enumerate((self.words_cb, self.precise_cb,
                                        self.denoise_cb, self.clean_cb,
                                        self.audio_cb)):
            boxes.addWidget(box, position // 2, position % 2)
        boxes.setColumnStretch(0, 1)
        boxes.setColumnStretch(1, 1)
        ol.addLayout(boxes)

        self.pre_label = label("", "Muted", wrap=True)
        ol.addWidget(self.pre_label)
        self.q_box.currentIndexChanged.connect(lambda _i: self._update_precheck())
        root.addWidget(self.opt_card)

        # التشغيل
        self.run_card, rl = card()
        self.status = label("", "Status", wrap=True)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.eta = label("", "Muted")
        rl.addWidget(self.status)
        rl.addWidget(self.bar)
        rl.addWidget(self.eta)
        # الخطوات الجاية تلقائي: ترتيب، ترجمة، حرق — في كارت التشغيل تحت عشان
        # تبقى ظاهرة من غير سكرول مهما كان حجم النافذة
        self.auto_cb = QtWidgets.QCheckBox()
        self.open_after_cb = QtWidgets.QCheckBox()
        auto_row = QtWidgets.QHBoxLayout()
        auto_row.setSpacing(10)
        auto_row.addWidget(self.auto_cb)
        auto_row.addWidget(self.open_after_cb)
        auto_row.addStretch(1)
        rl.addLayout(auto_row)
        self.auto_lang_label = label("", "Muted")
        self.auto_lang = QtWidgets.QComboBox()
        self.auto_lang.setMinimumWidth(150)
        self.auto_burn_cb = QtWidgets.QCheckBox()
        auto_lang_row = QtWidgets.QHBoxLayout()
        auto_lang_row.setSpacing(10)
        auto_lang_row.addWidget(self.auto_lang_label)
        auto_lang_row.addWidget(self.auto_lang)
        auto_lang_row.addWidget(self.auto_burn_cb)
        auto_lang_row.addStretch(1)
        rl.addLayout(auto_lang_row)
        self.auto_cb.toggled.connect(lambda _on: self._sync_auto())
        buttons = QtWidgets.QHBoxLayout()
        self.start_btn = button("", "Primary")
        self.cancel_btn = button("", "Danger")
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn.clicked.connect(self.cancel)
        buttons.addWidget(self.start_btn)
        buttons.addWidget(self.cancel_btn)
        buttons.addStretch(1)
        rl.addLayout(buttons)

        # النتيجة
        self.result_card, resl = card()
        self.result_text = label("", "Status", wrap=True)
        resl.addWidget(self.result_text)
        # زرارين في كل سطر بدل أربعة في سطر واحد: الأربعة كانوا بيتقصّوا في
        # عرض عادي، وده أول حاجة المستخدم بيشوفها بعد التشغيل.
        rrow = QtWidgets.QGridLayout()
        rrow.setHorizontalSpacing(8)
        rrow.setVerticalSpacing(8)
        self.go_translate_btn = button("", "Primary")
        self.go_burn_btn = button("")
        self.go_translate_btn.clicked.connect(lambda: self.last_result and self.translateRequested.emit(self.last_result))
        self.go_burn_btn.clicked.connect(
            lambda: self.last_result and self.burnRequested.emit(self.last_video, self.last_result))
        rrow.addWidget(self.go_translate_btn, 0, 0)
        rrow.addWidget(self.go_burn_btn, 0, 1)
        self.open_dir_btn = button("")
        self.open_file_btn = button("")
        self.open_dir_btn.clicked.connect(lambda: self.engine.open_folder(self.engine.output_dir()))
        self.open_file_btn.clicked.connect(lambda: self.last_result and self.engine.reveal(self.last_result))
        rrow.addWidget(self.open_dir_btn, 1, 0)
        rrow.addWidget(self.open_file_btn, 1, 1)
        rrow.setColumnStretch(0, 1)
        rrow.setColumnStretch(1, 1)
        resl.addLayout(rrow)
        self.result_card.hide()
        root.addStretch(1)

        # التشغيل والنتيجة ثابتين تحت: زرار «ابدأ» ما يتخبّاش وراء سكرول
        footer = QtWidgets.QWidget()
        footer.setObjectName("Page")
        fl = QtWidgets.QVBoxLayout(footer)
        fl.setContentsMargins(28, 10, 28, 20)
        fl.setSpacing(10)
        fl.addWidget(self.result_card)
        fl.addWidget(self.run_card)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = _scroll(inner)
        outer.addWidget(self.scroll, 1)
        # تنبيه صغير: الصفحة أطول من الشاشة، ولازم يبان إن فيه حاجة تحت
        self.more_hint = label("", "Muted")
        self.more_hint.setAlignment(QtCore.Qt.AlignCenter)
        outer.addWidget(self.more_hint)
        outer.addWidget(footer)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _lo, hi: self.more_hint.setVisible(hi > 0))

        self._fill_combos()
        self.words_cb.setChecked(bool(settings.get("word_times", True)))
        self.precise_cb.setChecked(str(settings.get("timing", "fast")) == "precise")
        self.denoise_cb.setChecked(bool(settings.get("denoise", False)))
        self.clean_cb.setChecked(bool(settings.get("clean_video", False)))
        self.audio_cb.setChecked(bool(settings.get("audio_only", False)))
        self.auto_cb.setChecked(bool(settings.get("auto_flow", False)))
        self.auto_burn_cb.setChecked(bool(settings.get("auto_burn", True)))
        self.open_after_cb.setChecked(bool(settings.get("open_output_after", False)))
        self._burned = []
        self.retranslate()
        self._sync_buttons()

    # ---------- نصوص ----------
    def _fill(self, box, pairs, code):
        box.blockSignals(True)
        box.clear()
        index = 0
        for position, (key, value) in enumerate(pairs):
            box.addItem(i18n.t(key), value)
            if value == code:
                index = position
        box.setCurrentIndex(index)
        box.blockSignals(False)

    def _fill_combos(self):
        s = self.settings
        self._fill(self.q_box, self.engine.QUALITIES, s.get("quality", "small"))
        self._fill(self.l_box, self.engine.LANGUAGES, s.get("language", "auto"))
        self._fill(self.d_box, self.engine.DEVICES, s.get("device", "cpu"))

    def retranslate(self):
        self.title.setText(tr("nav_transcribe"))
        self.drop.set_texts(tr("drop_title"), tr("drop_hint"))
        self.queue_title.setText(tr("queue"))
        self.choose_btn.setText(tr("choose_files"))
        self.clear_btn.setText(tr("clear"))
        self.opt_title.setText(tr("options"))
        self.q_label.setText(tr("quality"))
        self.l_label.setText(tr("language"))
        self.d_label.setText(tr("device"))
        self.words_cb.setText(tr("word_times"))
        self.precise_cb.setText(tr("precise"))
        self.denoise_cb.setText(tr("denoise"))
        self.clean_cb.setText(tr("clean_video"))
        self.audio_cb.setText(tr("audio_only"))
        self.auto_cb.setText(tr("auto_flow"))
        self.open_after_cb.setText(tr("open_after"))
        self.more_hint.setText(tr("more_below"))
        self.more_hint.setVisible(self.scroll.verticalScrollBar().maximum() > 0)
        self._refresh_last_run()
        self._update_precheck()
        self.denoise_cb.setToolTip(tr("denoise_hint"))
        self.clean_cb.setToolTip(tr("clean_hint"))
        self.audio_cb.setToolTip(tr("audio_hint"))
        self.auto_cb.setToolTip(tr("auto_flow_hint"))
        self.auto_lang_label.setText(tr("auto_translate"))
        self.auto_burn_cb.setText(tr("auto_burn"))
        self._fill_auto_lang()
        self.start_btn.setText(tr("start"))
        self.cancel_btn.setText(tr("cancel"))
        self.open_dir_btn.setText(tr("open_folder"))
        self.open_file_btn.setText(tr("open_result"))
        self.go_translate_btn.setText(tr("go_translate"))
        self.go_burn_btn.setText(tr("go_burn"))
        self.settings_codes = (self.q_box.currentData(), self.l_box.currentData(), self.d_box.currentData())
        self._fill_combos_keep()
        self._update_count()
        self._update_precheck()
        if not self.busy and not self.result_card.isVisible():
            self.status.setText(tr("idle"))

    def _fill_combos_keep(self):
        q, l, d = self.settings_codes
        self._fill(self.q_box, self.engine.QUALITIES, q)
        self._fill(self.l_box, self.engine.LANGUAGES, l)
        self._fill(self.d_box, self.engine.DEVICES, d)
    def _fill_auto_lang(self):
        """لغة الترجمة التلقائية: «من غير ترجمة» + نفس لغات تاب الترجمة."""
        code = self.settings.get("auto_translate_to", "off") or "off"
        pairs = [(tr("auto_off"), "off")] + list(self.engine.translate_languages())
        self._fill(self.auto_lang, pairs, code)

    def _sync_auto(self):
        """لغة الترجمة وخيار الحرق بيشتغلوا بس لما الوضع التلقائي شغال."""
        on = self.auto_cb.isChecked() and not self.busy
        self.auto_lang.setEnabled(on)
        self.auto_lang_label.setEnabled(on)
        self.auto_burn_cb.setEnabled(on)

    # ---------- القايمة ----------
    def _update_count(self):
        self.queue_count.setText(tr("queue_count") % len(self.queue) if self.queue
                                 else tr("queue_empty"))

    def add_paths(self, paths):
        exts = tuple(self.engine.INPUT_EXTS)
        found = []
        for path in paths:
            path = os.path.abspath(path)
            if os.path.isdir(path):
                try:
                    names = sorted(os.listdir(path))
                except OSError:
                    names = []
                found += [os.path.join(path, n) for n in names
                          if n.lower().endswith(exts) and os.path.isfile(os.path.join(path, n))]
            elif os.path.isfile(path) and path.lower().endswith(exts):
                found.append(path)
        added = 0
        for path in found:
            if path not in self.queue:
                self.queue.append(path)
                self.list.addItem(os.path.basename(path))
                added += 1
        self._update_count()
        self._update_precheck()
        self._sync_buttons()
        if added:
            self.result_card.hide()
            self.status.setText(tr("added") % added)
        else:
            self.status.setText(tr("no_valid"))
        return added

    def choose_files(self):
        if self.busy:
            return
        pattern = " ".join("*" + e for e in self.engine.INPUT_EXTS)
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, tr("dialog_title"), "",
                                                          "%s (%s)" % (tr("dialog_title"), pattern))
        if paths:
            self.add_paths(paths)

    def clear_queue(self):
        if self.busy:
            return
        self.queue.clear()
        self.list.clear()
        self._states.clear()
        self._reasons.clear()
        self._update_count()
        self._update_precheck()
        self._sync_buttons()
        self.status.setText(tr("idle"))

    # ---------- التشغيل ----------
    def is_busy(self):
        return self.busy

    def set_locked(self, locked):
        was = self.locked
        self.locked = bool(locked)
        self._sync_buttons()
        if self.locked and not was and not self.busy:
            # رسالة «فيه شغل تاني شغال» بتتكتب مرة واحدة، والنص القديم محفوظ
            self._status_before_lock = self.status.text()
            self.status.setText(tr("locked_hint"))
        elif was and not self.locked and self.status.text() == tr("locked_hint"):
            # القفل بيفك لما الشغل يخلص أو يتلغي، فالرسالة ما تفضلش عالقة
            self.status.setText(self._status_before_lock or tr("idle"))
            self._status_before_lock = ""

    def _sync_buttons(self):
        busy = self.busy
        self.start_btn.setEnabled(bool(self.queue) and not busy and not self.locked)
        if hasattr(self, "last_run_btn"):
            self._refresh_last_run()
        self.cancel_btn.setEnabled(busy)
        for widget in (self.drop, self.choose_btn, self.clear_btn, self.q_box, self.l_box,
                       self.d_box, self.words_cb, self.precise_cb, self.denoise_cb,
                       self.clean_cb, self.audio_cb, self.auto_cb, self.open_after_cb):
            widget.setEnabled(not busy)
        self._sync_auto()
        self.cancel_btn.setVisible(busy)

    def _first_hours(self):
        """طول أول ملف بالساعات، محسوب مرة واحدة لكل ملف (probe_video بيسأل ffmpeg)."""
        if not self.queue:
            return 0.0
        path = self.queue[0]
        if path not in self._hours:
            self._hours[path] = self.engine.video_hours(path)
        return self._hours[path]

    def preflight(self):
        """نفس حساب المساحة بتاع المحرك، بالطول المحسوب هنا بدل ما نسأل ffmpeg كل مرة."""
        info = self.engine.preflight([self.queue[0]] if self.queue else [], self._collect())
        if self.queue:
            info["hours"] = round(self._first_hours(), 2)
            needed = 1.0 + (info["model_mb"] / 1024.0) + info["hours"] * 1.2 * (
                2.2 if self.settings.get("demucs") else 1.0)
            info["needed_gb"] = round(needed, 1)
            info["enough"] = info["free_gb"] >= needed
        return info

    def _refresh_last_run(self):
        """زر آخر تشغيل: مقفول لما مفيش حرق، وبيقول «فولدر» لما يبقى فيه أكتر من فيديو."""
        try:
            kind, _target = self.engine.last_run_action()
        except Exception:
            self.engine.log_exception("last_run_action failed")
            kind = "none"
        self.last_run_btn.setText(tr("last_run_folder") if kind == "folder"
                                  else tr("last_run_open"))
        self.last_run_btn.setEnabled(kind != "none" and not self.busy)
        self.last_run_btn.setVisible(True)

    def open_last_run(self):
        kind, target = self.engine.last_run_action()
        if kind == "open":
            self.engine.reveal(target)
        elif kind == "folder":
            self.engine.open_folder(self.engine.output_dir())

    def _update_precheck(self):
        """سطر صغير قبل التشغيل: موديل الجودة دي، والمساحة المطلوبة مقابل المتاحة."""
        quality = self.q_box.currentData() or self.settings.get("quality", "small")
        parts = []
        try:
            missing = self.engine.missing_packages()
        except Exception:
            self.engine.log_exception("missing_packages failed")
            missing = []
        if missing:
            # برنامج ناقصه حاجة: بنقولها قبل ما يبدأ، مش بعد ما يفشل
            parts.append(tr("pre_missing") % ", ".join(missing))
        note = ""
        try:
            note = self.engine.quality_note(quality)
        except Exception:
            self.engine.log_exception("quality_note failed")
        if note:
            parts.append(note)
        elif quality:
            parts.append(tr("pre_model_ready"))
        if self.queue:
            try:
                info = self.preflight()
            except Exception:
                self.engine.log_exception("preflight failed")
                info = None
            if info:
                parts.append(tr("space_line") % (info["needed_gb"], info["free_gb"]))
                if not info["enough"]:
                    parts.append(tr("space_low"))
        self.pre_label.setText("\n".join(parts))

    def _space_is_enough(self):
        """قبل ما نبدأ: لو المساحة أقل من المطلوب، نسأل. False معناها المستخدم قال لأ."""
        try:
            info = self.preflight()
        except Exception:
            self.engine.log_exception("preflight failed")
            return True
        if info["enough"]:
            return True
        message = tr("space_line") % (info["needed_gb"], info["free_gb"])
        answer = QtWidgets.QMessageBox.question(
            self, tr("space_title"), message + "\n\n" + tr("space_continue"),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        return answer == QtWidgets.QMessageBox.Yes

    def _collect(self):
        self.settings["quality"] = self.q_box.currentData()
        self.settings["language"] = self.l_box.currentData()
        self.settings["device"] = self.d_box.currentData()
        self.settings["word_times"] = self.words_cb.isChecked()
        self.settings["timing"] = "precise" if self.precise_cb.isChecked() else "fast"
        self.settings["denoise"] = self.denoise_cb.isChecked()
        self.settings["clean_video"] = self.clean_cb.isChecked()
        self.settings["audio_only"] = self.audio_cb.isChecked()
        self.settings["auto_flow"] = self.auto_cb.isChecked()
        self.settings["auto_translate_to"] = self.auto_lang.currentData() or "off"
        self.settings["auto_burn"] = self.auto_burn_cb.isChecked()
        self.settings["open_output_after"] = self.open_after_cb.isChecked()
        if self.open_after_cb.isChecked():
            # علامة إن ده اختياره هو، مش القيمة الافتراضية القديمة (نفس Tk)
            self.settings["open_output_after_user"] = True
        return self.settings

    def start(self):
        # القفل لازم يتفحص هنا (مش في الزرار بس): أي مسار بيستدعي start() مباشرة (اختصار، ثغرة) ما ينفعش
        # يشغّل تفريغ وفيه ترجمة/حرق شغّالين (الاتنين بيتشاركوا WORK_DIR في المحرك).
        if self.busy or self.locked or not self.queue:
            return
        settings = self._collect()
        if not self._space_is_enough():
            self.status.setText(tr("space_cancelled"))
            return
        self.engine.save_settings(settings)
        self.busy = True
        self._done = self._failed = 0
        self.last_result = ""
        self.last_info = {}
        self._burned = []
        # تشغيل جديد: الحالات القديمة ما تورّثش لملف اتشغّل تاني
        self._states.clear()
        self._reasons.clear()
        self._partial_failed = []
        self.engine.save_last_run([])
        self._refresh_last_run()
        self.result_card.hide()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.eta.setText("")
        self.status.setText(tr("busy_hint"))
        self._sync_buttons()
        self.busyChanged.emit(True)

        # الصفحة بتفتح قفل "مشغول" أول ما all_done توصل، قبل ما الخيط القديم يخلّص تنضيفه.
        # لو بدأنا تفريغ جديد دلوقتي لازم نستنى القديم الأول، وإلا اتمسح وهو لسه بيقفل (كراش).
        old_thread, old_worker = self.thread, self.worker
        if old_thread is not None:
            release_thread(old_thread)
            if old_worker is not None:
                old_worker.deleteLater()
            self.thread = self.worker = None
        thread = track_thread(QtCore.QThread())
        worker = TranscribeWorker(self.engine, self.queue, settings)
        self.thread, self.worker = thread, worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.status.connect(self.status.setText)
        worker.progress.connect(self._on_progress)
        worker.file_started.connect(self._on_file_started)
        worker.file_done.connect(self._on_file_done)
        worker.file_failed.connect(self._on_file_failed)
        worker.all_done.connect(self._on_all_done)
        # مباشر (مش queued): لو الواجهة واقفة في thread.wait() وقت القفل، الـqueued مكانش هيتنفّذ
        # أبدًا (deadlock لحد ما المهلة تخلص). quit() آمنة من أي خيط.
        worker.all_done.connect(thread.quit, QtCore.Qt.DirectConnection)
        # التنضيف مربوط بالخيط ده بالذات (مش self.thread): إشارة قديمة متأخرة ما تلمسش الجديد
        thread.finished.connect(lambda t=thread, w=worker: self._cleanup_thread(t, w))
        thread.start()

    def cancel(self):
        if self.worker is not None and self.busy:
            self.worker.cancel()
            self.status.setText(tr("stopping"))
            self.cancel_btn.setEnabled(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_result_text()

    def _on_progress(self, percent, eta, note, indeterminate):
        if indeterminate:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(max(0, min(100, percent)))
        parts = []
        if note:
            parts.append(note)
        if eta:
            parts.append(tr("remaining") % _text(eta))
        self.eta.setText("  \u00b7  ".join(parts))

    def _on_file_started(self, index, total, name):
        self.status.setText(tr("file_of") % (index, total, name))
        self.bar.setRange(0, 100)
        self.bar.setValue(0)

    def _on_file_done(self, video, srt, txt, rows, info=None):
        self._done += 1
        self.last_result = srt
        self.last_video = video
        self.last_info = dict(info or {})
        burned = (self.last_info.get("auto") or {}).get("burned")
        if burned:
            self._burned.append(burned)
        self._set_state(video, self.last_info.get("state") or filestate.DONE,
                        self.last_info.get("errors") or [],
                        reason=self._tail_reason(self.last_info))

    def _tail_reason(self, info):
        """سبب «راجع آخر الملف»: الأرقام الحقيقية، ومعاها حالة الخطوات
        التلقائية لو كانت اتخطّت، عشان السطر يقول الحقيقتين مش واحدة."""
        tail = (info or {}).get("tail") or {}
        if not tail:
            return ""
        try:
            reason = tr("tail_reason") % (float(tail.get("last_end") or 0),
                                          float(tail.get("duration") or 0),
                                          float(tail.get("tail_gap") or 0))
        except (TypeError, ValueError):
            reason = tr("state_check_tail")
        auto_state = (info or {}).get("auto_state")
        if auto_state and auto_state != filestate.DONE:
            reason += " · " + self._state_label(auto_state)
        return reason

    def _set_state(self, video, state, errors=(), reason=""):
        """حالة الملف بتتحفظ، وبتتكتب على سطره في القايمة على طول."""
        state = str(state or filestate.DONE)
        self._states[video] = state
        reason = str(reason or "")
        if not reason:
            for item in errors or ():
                message = str((item or {}).get("message") or "").strip()
                if message:
                    reason = message
                    break
        self._reasons[video] = reason
        row = self.queue.index(video) if video in self.queue else -1
        if 0 <= row < self.list.count():
            name = os.path.basename(video)
            text = name if state == filestate.DONE else "%s — %s" % (name, self._state_label(state))
            self.list.item(row).setText(text)
            self.list.item(row).setToolTip(reason or text)

    def _state_label(self, state):
        return tr({filestate.DONE: "state_done",
                   filestate.DONE_WITHOUT_TRANSLATION: "state_without_translation",
                   filestate.DONE_WITHOUT_BURN: "state_without_burn",
                   filestate.DONE_WITHOUT_TRANSLATION_AND_BURN: "state_without_translation_and_burn",
                   filestate.DONE_CHECK_TAIL: "state_check_tail",
                   filestate.FAILED: "state_failed"}.get(state, "state_done"))

    def _extra_lines(self):
        """سطور النتيجة: اللي الوضع التلقائي عمله والملفات الزيادة اللي المحرك طلّعها."""
        info = self.last_info or {}
        lines = []
        auto = info.get("auto") or {}
        if auto:
            if auto.get("lines"):
                lines.append(tr("auto_tidied") % int(auto["lines"]))
            if auto.get("translated"):
                lines.append(tr("auto_translated") % os.path.basename(auto["translated"]))
            if auto.get("burned"):
                lines.append(tr("auto_burned") % os.path.basename(auto["burned"]))
            notes = list(auto.get("notes") or [])
            if "model" in notes:
                lines.append(tr("auto_skipped_model"))
            if "no_video" in notes:
                lines.append(tr("auto_skipped_video"))
        extras = list(info.get("extras") or [])
        for path in extras:
            name = os.path.basename(path)
            if name.endswith(".wav"):
                lines.append(tr("extra_audio") % name)
            else:
                lines.append(tr("extra_clean") % name)
        return lines

    def _on_file_failed(self, video, message, info=None):
        self._failed += 1
        if (info or {}).get("partial_srt"):
            # فشل بس الترجمة الجزئية اتحفظت: السطر بيقول السبب، والملخص
            # بيقول إن فيه ناتج على الجهاز مش إن مفيش حاجة خالص
            self._partial_failed.append(video)
        self._set_state(video, filestate.FAILED, [{"message": message}])
        self.status.setText(tr("failed_file") % (os.path.basename(video), message))

    def _state_lines(self):
        """سطر لكل ملف مش «تم»: اسمه وحالته وسبب الفشل الحقيقي."""
        lines = []
        for video in self.queue:
            state = self._states.get(video, filestate.DONE)
            if state == filestate.DONE:
                continue
            line = tr("file_state") % (os.path.basename(video), self._state_label(state))
            reason = self._reasons.get(video) or ""
            if reason:
                # سبب الفشل الحقيقي، مش «التفاصيل في السجل»
                line += ": " + reason
            lines.append(line)
        return lines

    def _fit_result_text(self):
        """ارتفاع سطر النتيجة بيتحسب من عرضه.

        QLabel بيلف النص، بس الـlayout بياخد sizeHint مش heightForWidth، فآخر
        سطر طويل (زي سطر الحالات) كان بيتقص. بنحسبه بعد كل تغيير للنص.
        """
        width = self.result_text.width()
        if width <= 0:
            return
        needed = self.result_text.heightForWidth(width)
        if needed > 0 and self.result_text.minimumHeight() != needed:
            self.result_text.setMinimumHeight(needed)

    def _counts_line(self):
        counts = filestate.summarize(self._states.get(video, filestate.DONE)
                                     for video in self.queue)
        return tr("state_counts") % (counts[filestate.DONE],
                                     counts[filestate.DONE_WITHOUT_TRANSLATION],
                                     counts[filestate.DONE_WITHOUT_BURN],
                                     counts[filestate.DONE_WITHOUT_TRANSLATION_AND_BURN],
                                     counts[filestate.DONE_CHECK_TAIL],
                                     counts[filestate.FAILED],
                                     len(self._partial_failed))

    def _partial_count(self):
        return sum(1 for video in self.queue
                   if filestate.is_partial(self._states.get(video, filestate.DONE)))

    def _review_count(self):
        """ملفات اتكتبت بس التفريغ محتاج مراجعة."""
        return sum(1 for video in self.queue
                   if filestate.is_review(self._states.get(video, filestate.DONE)))

    def _on_all_done(self, cancelled, failures, successes):
        self.busy = False
        self.bar.setRange(0, 100)
        self.bar.setValue(0 if cancelled or not successes else 100)
        self.eta.setText("")
        if cancelled:
            text = tr("cancelled")
        elif successes and failures:
            text = tr("done_some_failed") % (successes, failures)
        elif successes:
            text = tr("done_text") % successes
        else:
            text = tr("all_failed")
        partial = self._partial_count()
        review = self._review_count()
        if not cancelled and partial and not failures:
            # مفيش «خلصنا» وملف ناقص: العنوان بيقول، والتفاصيل تحته بالسطر
            text = tr("done_partial") % successes
        counts = (self._counts_line()
                  if not cancelled and (partial or failures or review) else "")
        if counts:
            text = text + "\n" + counts
        for line in self._state_lines():
            text = text + "\n" + line
        extra = self._extra_lines()
        if extra:
            text = text + "\n" + "\n".join(extra)
        self.result_text.setText(text)
        self._fit_result_text()
        has = bool(self.last_result) and os.path.isfile(self.last_result)
        self.open_file_btn.setVisible(has)
        self.go_translate_btn.setVisible(has)
        self.go_burn_btn.setVisible(has and bool(self.last_video))
        self.result_card.show()
        # الارتفاع بيتحسب بعد ما الكارت يظهر، لأن عرضه قبل كده مش عرضه الحقيقي
        self._fit_result_text()
        QtCore.QTimer.singleShot(0, self._fit_result_text)
        if cancelled:
            self.status.setText(text)
        elif partial or failures:
            self.status.setText(tr("done_incomplete"))
        elif review:
            # اتكتب، بس التفريغ مش مضمون: العنوان نفسه بيطلب المراجعة
            self.status.setText(tr("state_check_tail"))
        else:
            self.status.setText(tr("done_title") if successes else text)
        if not cancelled:
            self.engine.save_last_run(self._burned)
        self._refresh_last_run()
        if successes and not cancelled and self.open_after_cb.isChecked():
            self.engine.open_folder(self.engine.output_dir())
        self._sync_buttons()
        self.busyChanged.emit(False)
        self.engine.save_settings(self.settings)

    def _cleanup_thread(self, thread, worker):
        try:
            worker.deleteLater()
        except RuntimeError:
            pass
        release_thread(thread)      # يستنى الخيط يخلص فعلاً قبل ما نفلته (وإلا Qt بيعمل abort)
        if self.thread is thread:   # لو اتبدّل بخيط أحدث، ما نلمسوش
            self.worker = None
            self.thread = None

    def wait_for_thread(self, timeout_ms=8000):
        """بيستنى الخيط يخلص. False لو لسه شغال (ما ينفعش نقفل النافذة عليه: Qt بيكرّش)."""
        thread = self.thread
        if thread is None:
            return True
        finished = thread.wait(timeout_ms)
        # إشارات التنظيف بتتنفّذ في خيط الواجهة، فلازم نسيبها تشتغل بعد الانتظار
        QtCore.QCoreApplication.processEvents()
        return bool(finished)


class LogPage(QtWidgets.QWidget):
    MAX_BYTES = 200_000

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        inner = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(inner)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        self.title = label("", "H1")
        layout.addWidget(self.title)
        self.view = QtWidgets.QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLayoutDirection(QtCore.Qt.LeftToRight)   # اللوج أغلبه إنجليزي وأسطر تقنية
        layout.addWidget(self.view, 1)
        row = QtWidgets.QHBoxLayout()
        self.refresh_btn = button("")
        self.folder_btn = button("")
        self.refresh_btn.clicked.connect(self.refresh)
        self.folder_btn.clicked.connect(lambda: self.engine.open_folder(self.engine.logs_dir()))
        row.addWidget(self.refresh_btn)
        row.addWidget(self.folder_btn)
        row.addStretch(1)
        layout.addLayout(row)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(_scroll(inner))
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)
        self.retranslate()

    def retranslate(self):
        self.title.setText(tr("nav_log"))
        self.refresh_btn.setText(tr("log_refresh"))
        self.folder_btn.setText(tr("log_folder"))

    def refresh(self):
        path = self.engine.run_log_path()
        text = ""
        try:
            if path and os.path.exists(path):
                with open(path, "rb") as handle:
                    handle.seek(0, os.SEEK_END)
                    size = handle.tell()
                    handle.seek(max(0, size - self.MAX_BYTES))
                    text = handle.read().decode("utf-8", "replace")
        except OSError:
            text = ""
        self.view.setPlainText(text or tr("log_empty"))
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def showEvent(self, event):
        self.refresh()
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)


class ImportPairDialog(QtWidgets.QDialog):
    """CSV/TSV ما بيقولوش لغة الملف، فبنسأل قبل ما نستورد.

    الزوج بيروح في اسم المحرك المستورد، فالصفوف دي بتخدم المشروع اللي بلغتها
    بس. «مش متأكد» مسموحة: الصف بيتستورد مستني، والمستخدم يحدد لغته وقت
    المراجعة.
    """

    def __init__(self, languages, source_lang="", target_lang="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("import_pair_title"))
        layout = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(label(tr("import_pair_from")))
        self.source_box = QtWidgets.QComboBox()
        row.addWidget(self.source_box, 1)
        row.addWidget(label(tr("import_pair_to")))
        self.target_box = QtWidgets.QComboBox()
        row.addWidget(self.target_box, 1)
        layout.addLayout(row)
        for code in languages or []:
            self.source_box.addItem(str(code), str(code))
            self.target_box.addItem(str(code), str(code))
        self._select(self.source_box, source_lang)
        self._select(self.target_box, target_lang)
        self.unknown_cb = QtWidgets.QCheckBox(tr("import_pair_unknown"))
        layout.addWidget(self.unknown_cb)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    @staticmethod
    def _select(box, code):
        index = box.findData(str(code or ""))
        if index >= 0:
            box.setCurrentIndex(index)

    def choice(self):
        if self.unknown_cb.isChecked():
            return "", ""
        return (str(self.source_box.currentData() or ""),
                str(self.target_box.currentData() or ""))


class ImportReviewDialog(QtWidgets.QDialog):
    """مراجعة الذاكرة المستوردة قبل ما تشتغل في الترجمة."""

    def __init__(self, engine, languages, source_lang="", target_lang="", parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle(tr("review_title"))
        self.resize(820, 520)
        layout = QtWidgets.QVBoxLayout(self)
        hint = label(tr("review_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            [tr("review_now"), tr("review_source"), tr("review_target"),
             tr("review_pair")])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        layout.addWidget(self.table, 1)

        pair_row = QtWidgets.QHBoxLayout()
        pair_row.addWidget(label(tr("review_unknown_pair")))
        self.source_box = QtWidgets.QComboBox()
        self.target_box = QtWidgets.QComboBox()
        for code in languages or []:
            self.source_box.addItem(str(code), str(code))
            self.target_box.addItem(str(code), str(code))
        index = self.source_box.findData(str(source_lang or ""))
        if index >= 0:
            self.source_box.setCurrentIndex(index)
        index = self.target_box.findData(str(target_lang or ""))
        if index >= 0:
            self.target_box.setCurrentIndex(index)
        # الصندوقين ما يبدأوش على نفس اللغة: الموافقة بكده بتكتب زوج بلغة
        # واحدة، وده صف ما بيتخدمش في أي ترجمة.
        if (self.source_box.currentData() == self.target_box.currentData()
                and self.target_box.count() > 1):
            for index in range(self.target_box.count()):
                if self.target_box.itemData(index) != self.source_box.currentData():
                    self.target_box.setCurrentIndex(index)
                    break
        pair_row.addWidget(self.source_box)
        pair_row.addWidget(self.target_box)
        pair_row.addStretch(1)
        layout.addLayout(pair_row)

        buttons = QtWidgets.QHBoxLayout()
        self.approve_btn = button(tr("review_approve_selected"))
        self.approve_all_btn = button(tr("review_approve_all"))
        self.discard_btn = button(tr("review_discard"))
        self.close_btn = button(tr("review_close"))
        self.approve_btn.clicked.connect(self.approve_selected)
        self.approve_all_btn.clicked.connect(self.approve_all)
        self.discard_btn.clicked.connect(self.discard_selected)
        self.close_btn.clicked.connect(self.accept)
        for widget in (self.approve_btn, self.approve_all_btn,
                       self.discard_btn, self.close_btn):
            buttons.addWidget(widget)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.reload()

    def reload(self):
        rows = self.engine.tm_pending_imports() or []
        self.table.setRowCount(0)
        for row in rows:
            index = self.table.rowCount()
            self.table.insertRow(index)
            check = QtWidgets.QTableWidgetItem("")
            check.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
            check.setCheckState(QtCore.Qt.Checked)
            check.setData(QtCore.Qt.UserRole, row.get("key"))
            self.table.setItem(index, 0, check)
            for column, value in ((1, row.get("source", "")),
                                  (2, row.get("target", "")),
                                  (3, self.pair_text(row.get("pair", "")))):
                item = QtWidgets.QTableWidgetItem(str(value))
                item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                self.table.setItem(index, column, item)
        for widget in (self.approve_btn, self.approve_all_btn, self.discard_btn):
            widget.setEnabled(bool(rows))

    @staticmethod
    def pair_text(pair):
        text = str(pair or "")
        if not text or text == "?-?":
            return "? → ?"
        source, _, target = text.partition("-")
        return "%s → %s" % (source or "?", target or "?")

    def _checked_keys(self):
        keys = []
        for index in range(self.table.rowCount()):
            item = self.table.item(index, 0)
            if item is not None and item.checkState() == QtCore.Qt.Checked:
                keys.append(item.data(QtCore.Qt.UserRole))
        return [key for key in keys if key]

    def _unknown_keys(self):
        return set(str(row.get("key")) for row in (self.engine.tm_pending_imports() or [])
                   if str(row.get("pair") or "") in ("", "?-?"))

    def _approve(self, keys):
        unknown = self._unknown_keys()
        chosen = [key for key in keys if key]
        with_pair = [key for key in chosen if str(key) in unknown]
        without = [key for key in chosen if str(key) not in unknown]
        moved = 0
        if without:
            moved += int(self.engine.tm_approve_imports(without) or 0)
        if with_pair:
            source = str(self.source_box.currentData() or "")
            target = str(self.target_box.currentData() or "")
            if not source or not target or source == target:
                # بلغة واحدة ما فيهاش ترجمة: بنقولها للمستخدم بدل ما نكتب صف
                # بيتحول لزوج ما بيتقريش أبدًا.
                QtWidgets.QMessageBox.warning(self, tr("review_title"),
                                              tr("review_same_pair"))
                return moved
            moved += int(self.engine.tm_approve_imports(with_pair, source, target) or 0)
        self.reload()
        return moved

    def approve_selected(self):
        return self._approve(self._checked_keys())

    def approve_all(self):
        return self._approve([row.get("key") for row in (self.engine.tm_pending_imports() or [])])

    def discard_selected(self):
        removed = int(self.engine.tm_discard_imports(self._checked_keys()) or 0)
        self.reload()
        return removed


class SettingsPage(QtWidgets.QWidget):
    darkChanged = QtCore.Signal(bool)
    languageChanged = QtCore.Signal(str)
    fontScaleChanged = QtCore.Signal(int)
    keysChanged = QtCore.Signal()

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        # خيط استيراد/تصدير الذاكرة: واحد بس في المرة، والأزرار بتتقفل وهو شغال
        self._memory_thread = None
        self._memory_worker = None
        inner = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(inner)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        self.title = label("", "H1")
        layout.addWidget(self.title)
        # عدّاد المستورد المستني: لازم يبان للمستخدم بعد الاستيراد على طول،
        # مش مدفون في كارت الذاكرة.
        self.review_banner = QtWidgets.QWidget()
        banner_row = QtWidgets.QHBoxLayout(self.review_banner)
        banner_row.setContentsMargins(0, 0, 0, 0)
        self.review_label = label()
        self.review_label.setWordWrap(True)
        self.review_btn = button(tr("review_now"))
        self.review_btn.clicked.connect(self._review_imports)
        banner_row.addWidget(self.review_label, 1)
        banner_row.addWidget(self.review_btn)
        self.review_banner.hide()
        layout.addWidget(self.review_banner)

        self.look_card, ll = card()
        self.look_title = label("", "H2")
        ll.addWidget(self.look_title)
        self.dark_cb = QtWidgets.QCheckBox()
        self.dark_cb.setChecked(bool(settings.get("dark")))
        self.dark_cb.toggled.connect(self.darkChanged.emit)
        ll.addWidget(self.dark_cb)
        row = QtWidgets.QHBoxLayout()
        self.lang_label = label()
        self.lang_box = QtWidgets.QComboBox()
        self.lang_box.addItem("العربية", "ar")
        self.lang_box.addItem("English", "en")
        self.lang_box.setCurrentIndex(0 if str(settings.get("ui_language", "ar")) == "ar" else 1)
        self.lang_box.currentIndexChanged.connect(
            lambda _i: self.languageChanged.emit(self.lang_box.currentData()))
        row.addWidget(self.lang_label)
        row.addWidget(self.lang_box, 1)
        ll.addLayout(row)
        frow = QtWidgets.QHBoxLayout()
        self.font_label = label()
        self.font_box = QtWidgets.QComboBox()
        for value in (90, 100, 110, 125, 140):
            self.font_box.addItem("%d%%" % value, value)
        try:
            current = int(settings.get("font_scale", 100))
        except (TypeError, ValueError):
            current = 100
        index = self.font_box.findData(current)
        self.font_box.setCurrentIndex(index if index >= 0 else 1)
        self.font_box.currentIndexChanged.connect(self._save_font_scale)
        frow.addWidget(self.font_label)
        frow.addWidget(self.font_box, 1)
        ll.addLayout(frow)
        layout.addWidget(self.look_card)

        self.keys_card, kl = card()
        self.keys_title = label("", "H2")
        self.keys_note = label("", "Muted", wrap=True)
        self.deepl_label, self.gcloud_label = label(), label()
        self.deepl_edit, self.gcloud_edit = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        for edit, key in ((self.deepl_edit, "deepl_key"), (self.gcloud_edit, "google_cloud_key")):
            edit.setEchoMode(QtWidgets.QLineEdit.Password)
            edit.setLayoutDirection(QtCore.Qt.LeftToRight)
            edit.setText(str(settings.get(key) or ""))
            edit.editingFinished.connect(self._save_keys)
        kl.addWidget(self.keys_title)
        kl.addWidget(self.keys_note)
        # قرار المستخدم وحده: المحركات الأونلاين (MyMemory/Google) مقفولة
        # افتراضيًا، وتفعيلها بيوسّع قايمة المحركات في صفحة الترجمة.
        self.online_cb = QtWidgets.QCheckBox()
        self.online_hint = label("", "Muted", wrap=True)
        self.online_cb.setChecked(bool(settings.get("online_engines")))
        self.online_cb.toggled.connect(self._save_online)
        kl.addWidget(self.online_cb)
        kl.addWidget(self.online_hint)
        kl.addWidget(self.deepl_label)
        kl.addWidget(self.deepl_edit)
        kl.addWidget(self.gcloud_label)
        kl.addWidget(self.gcloud_edit)
        layout.addWidget(self.keys_card)

        self.glossary_card, gl = card()
        self.glossary_title = label("", "H2")
        self.glossary_hint = label("", "Muted", wrap=True)
        self.glossary_edit = QtWidgets.QPlainTextEdit()
        self.glossary_edit.setPlainText(str(settings.get("glossary_text") or ""))
        self.glossary_edit.setMinimumHeight(110)
        self.glossary_edit.setLayoutDirection(QtCore.Qt.LeftToRight)
        # حفظ بعد توقف الكتابة: focusOutEvent مضمونش إنه بيتنفّذ من بايثون في PySide6
        self._glossary_timer = QtCore.QTimer(self)
        self._glossary_timer.setSingleShot(True)
        self._glossary_timer.setInterval(700)
        self._glossary_timer.timeout.connect(self._save_glossary)
        self.glossary_edit.textChanged.connect(lambda: self._glossary_timer.start())
        gl.addWidget(self.glossary_title)
        gl.addWidget(self.glossary_hint)
        gl.addWidget(self.glossary_edit)
        # القاموس كان نص محبوس في الخانة دي: مفيش استيراد ولا تصدير
        gio_row = QtWidgets.QHBoxLayout()
        self.glossary_import_btn = button("")
        self.glossary_export_btn = button("")
        self.glossary_import_btn.clicked.connect(self._import_glossary)
        self.glossary_export_btn.clicked.connect(self._export_glossary)
        gio_row.addWidget(self.glossary_import_btn)
        gio_row.addWidget(self.glossary_export_btn)
        gio_row.addStretch(1)
        gl.addLayout(gio_row)
        self.corrections_title = label("", "H2")
        self.corrections_hint = label("", "Muted", wrap=True)
        self.corrections_edit = QtWidgets.QPlainTextEdit()
        self.corrections_edit.setPlainText(str(settings.get("corrections_text") or ""))
        self.corrections_edit.setMinimumHeight(90)
        self.corrections_edit.setLayoutDirection(QtCore.Qt.LeftToRight)
        self._corrections_timer = QtCore.QTimer(self)
        self._corrections_timer.setSingleShot(True)
        self._corrections_timer.setInterval(700)
        self._corrections_timer.timeout.connect(self._save_corrections)
        self.corrections_edit.textChanged.connect(lambda: self._corrections_timer.start())
        gl.addWidget(self.corrections_title)
        gl.addWidget(self.corrections_hint)
        gl.addWidget(self.corrections_edit)
        tm_row = QtWidgets.QHBoxLayout()
        self.tm_label = label("", "Muted")
        self.tm_import_btn = button("")
        self.tm_export_btn = button("")
        self.tm_clear_btn = button("")
        self.tm_import_btn.clicked.connect(self._import_memory)
        self.tm_export_btn.clicked.connect(self._export_memory)
        self.tm_clear_btn.clicked.connect(self._clear_memory)
        tm_row.addWidget(self.tm_label, 1)
        tm_row.addWidget(self.tm_import_btn)
        tm_row.addWidget(self.tm_export_btn)
        tm_row.addWidget(self.tm_clear_btn)
        gl.addLayout(tm_row)
        layout.addWidget(self.glossary_card)

        self.lab_card, lab = card()
        self.lab_title = label("", "H2")
        self.lab_hint = label("", "Muted", wrap=True)
        lab.addWidget(self.lab_title)
        lab.addWidget(self.lab_hint)
        # مفاتيح تجريبية: الافتراضي مقفول، والسلوك القديم هو اللي بيحصل
        self.reading_pass_cb = QtWidgets.QCheckBox()
        self.skip_silence_cb = QtWidgets.QCheckBox()
        self.model_by_language_cb = QtWidgets.QCheckBox()
        for box, key in ((self.reading_pass_cb, "reading_pass"),
                         (self.skip_silence_cb, "skip_silence"),
                         (self.model_by_language_cb, "model_by_language")):
            box.setChecked(bool(settings.get(key)))
            box.toggled.connect(lambda checked, name=key: self._save_flag(name, checked))
            lab.addWidget(box)
        layout.addWidget(self.lab_card)

        self.about_card, al = card()
        self.about_title = label("", "H2")
        self.about_text = label("", "Muted", wrap=True)
        al.addWidget(self.about_title)
        al.addWidget(self.about_text)
        layout.addWidget(self.about_card)
        layout.addStretch(1)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(_scroll(inner))
        self.retranslate()

    def _save_flag(self, key, checked):
        if bool(self.settings.get(key)) == bool(checked):
            return
        self.settings[key] = bool(checked)
        self.engine.save_settings(self.settings)

    def _save_online(self, checked):
        """تفعيل/إيقاف المحركات الأونلاين: بيتحفظ، وبيوصل للمحرك، والقايمة بتتحدّث."""
        checked = bool(checked)
        if bool(self.settings.get("online_engines")) == checked:
            return
        self.settings["online_engines"] = checked
        self.engine.save_settings(self.settings)
        try:
            self.engine.configure_keys(self.settings)
        except Exception:
            self.engine.log_exception("configure_keys after the online switch failed")
        self.keysChanged.emit()

    def _save_corrections(self):
        text = self.corrections_edit.toPlainText()
        if text == str(self.settings.get("corrections_text") or ""):
            return
        self.settings["corrections_text"] = text
        self.engine.save_settings(self.settings)

    def _clear_memory(self):
        answer = QtWidgets.QMessageBox.question(
            self, tr("tm_clear"), tr("tm_clear_confirm"))
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            import tm
            memory = tm.open_memory(self.engine.memory_path())
            memory.conn.execute("DELETE FROM tm")
            memory.conn.commit()
            memory.close()
        except Exception as error:
            self.tm_label.setText(tr("tm_clear_failed") % str(error)[:120])
            return
        self._refresh_memory_label()

    def _memory_filter(self):
        return tr("memory_files")

    def _memory_job(self, job, done, failed):
        """بيشغّل استيراد أو تصدير في خيط، والواجهة تفضل تستجيب.

        قبل كده الأربعة أزرار كانت بتنفّذ القراءة والكتابة على خيط الواجهة،
        فملف كبير كان بيسيب النافذة بيضاء وWindows بيقول «لا يستجيب». القفل
        هنا بيمنع ضغطتين متداخلتين على نفس الذاكرة.
        """
        if self._memory_thread is not None:
            return False
        thread = track_thread(QtCore.QThread())
        worker = MemoryIOWorker(job)
        self._memory_thread, self._memory_worker = thread, worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(done)
        worker.failed.connect(failed)
        # مباشر (مش queued): لو الواجهة بتستنى الخيط، الـqueued ما كانش هيتنفّذ
        worker.finished.connect(thread.quit, QtCore.Qt.DirectConnection)
        worker.failed.connect(thread.quit, QtCore.Qt.DirectConnection)
        thread.finished.connect(lambda t=thread, w=worker: self._memory_cleanup(t, w))
        self._set_memory_buttons(False)
        thread.start()
        return True

    def _memory_cleanup(self, thread, worker):
        try:
            worker.deleteLater()
        except RuntimeError:
            pass
        release_thread(thread)      # يستنى الخيط يخلص فعلاً قبل ما نفلته
        if self._memory_thread is thread:
            self._memory_worker = None
            self._memory_thread = None
            self._set_memory_buttons(True)

    def is_busy(self):
        """فيه استيراد أو تصدير شغال دلوقتي؟ النافذة بتسأل ده وقت القفل."""
        return self._memory_thread is not None

    def wait_for_thread(self, timeout_ms=8000):
        """بيستنى خيط الذاكرة يخلص قبل ما النافذة تقفل، وإلا Qt بيعمل abort."""
        thread = self._memory_thread
        if thread is None:
            return True
        finished = thread.wait(timeout_ms)
        QtCore.QCoreApplication.processEvents()
        return bool(finished)

    def _set_memory_buttons(self, enabled):
        for name in ("glossary_import_btn", "glossary_export_btn",
                     "tm_import_btn", "tm_export_btn", "tm_clear_btn"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setEnabled(bool(enabled))

    def _import_glossary(self):
        path, _chosen = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("glossary_import"), "", self._memory_filter())
        if not path:
            return
        self.glossary_hint.setText(tr("memory_working"))
        self._memory_job(
            lambda: self.engine.import_glossary(path, self.settings),
            self._glossary_imported,
            lambda message: self.glossary_hint.setText(
                tr("memory_io_failed") % message))

    def _glossary_imported(self, result):
        # الخانة بتعرض النص المدمج، والحفظ التلقائي بيتوقف عن الكتابة فوقه
        self._glossary_timer.stop()
        self.glossary_edit.blockSignals(True)
        self.glossary_edit.setPlainText(str(self.settings.get("glossary_text") or ""))
        self.glossary_edit.blockSignals(False)
        self.engine.save_settings(self.settings)
        self.glossary_hint.setText(
            tr("glossary_imported") % (int(result.get("added", 0)),
                                       int(result.get("total", 0))))

    def _export_glossary(self):
        path, _chosen = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("glossary_export"), "glossary.csv", self._memory_filter())
        if not path:
            return
        self.glossary_hint.setText(tr("memory_working"))
        self._memory_job(
            lambda: int(self.engine.export_glossary(path, self.settings) or 0),
            lambda count: self.glossary_hint.setText(tr("glossary_exported") % count),
            lambda message: self.glossary_hint.setText(
                tr("memory_io_failed") % message))

    def _memory_languages(self):
        """أكواد اللغات بس: translate_languages بترجّع (الاسم، الكود).

        أول نسخة من الدالة دي كانت بتاخد العناصر زي ما هي، فقوايم الأسماء
        والأكواد اللي بتتبني من العنصر نفسه بقت حروف فردية - ('en','ar') بقت
        ('n','r') - وده اللي كسر تسع اختبارات.
        """
        codes = []
        try:
            for item in (self.engine.translate_languages() or []):
                if isinstance(item, (tuple, list)) and len(item) >= 2:
                    codes.append(str(item[1]))
                else:
                    codes.append(str(item))
        except Exception:
            return []
        return codes

    def _import_memory(self):
        path, _chosen = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("tm_import"), "", self._memory_filter())
        if not path:
            return
        source_lang = target_lang = ""
        if os.path.splitext(str(path))[1].lower() != ".tmx":
            # TMX بيقول لغته في الهيدر، CSV/TSV لأ - فبنسأل قبل الاستيراد
            picker = ImportPairDialog(self._memory_languages(), parent=self)
            if picker.exec() != QtWidgets.QDialog.Accepted:
                return
            source_lang, target_lang = picker.choice()
        self.tm_label.setText(tr("memory_working"))
        self._memory_job(
            lambda: self.engine.import_tm(path, source_lang, target_lang),
            self._memory_imported,
            lambda message: self.tm_label.setText(
                tr("memory_io_failed") % message))

    def _memory_imported(self, result):
        added = int(result.get("added", 0))
        pending = int(result.get("pending", 0))
        if pending:
            self.tm_label.setText(tr("tm_imported_review") % (added, pending))
        else:
            self.tm_label.setText(tr("tm_imported") % (added,
                                                       int(result.get("total", 0))))
        self._refresh_review_banner()

    def _review_imports(self):
        # الزوج الافتراضي من إعدادات المشروع، عشان الصندوقين ما يبدأوش على نفس
        # اللغة والموافقة تكتب زوج بلغة واحدة ما بتقريشه أي ترجمة.
        source_lang = str(self.settings.get("language") or "")
        target_lang = str(self.settings.get("auto_translate_to") or "")
        if target_lang in ("off", "auto"):
            target_lang = ""
        dialog = ImportReviewDialog(self.engine, self._memory_languages(),
                                    source_lang, target_lang, parent=self)
        dialog.exec()
        self._refresh_memory_label()

    def _refresh_review_banner(self):
        try:
            waiting = int(self.engine.tm_pending_count() or 0)
        except Exception:
            waiting = 0
        if waiting:
            self.review_label.setText(tr("imports_waiting") % waiting)
            self.review_banner.show()
        else:
            self.review_banner.hide()

    def _export_memory(self):
        path, _chosen = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("tm_export"), "translation-memory.tmx", self._memory_filter())
        if not path:
            return
        self.tm_label.setText(tr("memory_working"))
        # زوج اللغات اللي المشروع شغال عليه: من غيره الملف بيتكتب und-und،
        # واللي بيستورد الملف بعدين ما يعرفش هو لأي زوج.
        source = str(self.settings.get("translate_from") or "")
        target = str(self.settings.get("translate_to") or "")
        # الملف الواحد بيشيل زوج واحد: لو الذاكرة فيها أكتر من زوج، اللي بره
        # بيتقال للمستخدم. تصدير صامت لزوج واحد معناه نسخة ناقصة من غير ما حد يعرف.
        disclosure = {}

        def finished(count):
            text = tr("tm_exported") % count
            skipped = disclosure.get("skipped_pairs") or {}
            if skipped:
                pairs = ", ".join("%s: %d" % (name or "?", amount)
                                  for name, amount in sorted(skipped.items()))
                text += "\n" + tr("tm_export_left_out") % pairs
            self.tm_label.setText(text)

        self._memory_job(
            lambda: int(self.engine.export_tm(path, source, target,
                                             disclosure=disclosure) or 0),
            finished,
            lambda message: self.tm_label.setText(
                tr("memory_io_failed") % message))

    def _refresh_memory_label(self):
        # مرة واحدة: صفوف اتستوردت قبل التحديث ده (محركها فاضي) بتتحوّل
        # لمستنية مراجعة، عشان ما تفضلش تجاوب بلغة غلط من غير علامة.
        try:
            self.engine.tag_old_imports(self.settings)
        except Exception:
            pass
        try:
            count = int(self.engine.tm_stats().get("entries", 0))
        except Exception:
            count = 0
        self.tm_label.setText(tr("tm_entries") % count)
        self._refresh_review_banner()

    def _save_glossary(self):
        text = self.glossary_edit.toPlainText()
        if text == str(self.settings.get("glossary_text") or ""):
            return
        self.settings["glossary_text"] = text
        self.engine.save_settings(self.settings)

    def _save_font_scale(self, _index):
        value = int(self.font_box.currentData() or 100)
        if int(self.settings.get("font_scale", 100) or 100) == value:
            return
        self.settings["font_scale"] = value
        self.engine.save_settings(self.settings)
        self.fontScaleChanged.emit(value)

    def _save_keys(self):
        new = {"deepl_key": self.deepl_edit.text().strip(),
               "google_cloud_key": self.gcloud_edit.text().strip()}
        if not any(str(self.settings.get(k) or "") != v for k, v in new.items()):
            return
        plain = False
        for field, value in new.items():
            # المفتاح بيتحفظ في Windows Credential Manager، وملف الإعدادات بيفضل من غيره
            if self.engine.save_key(field, value):
                self.settings[field] = ""
            else:
                self.settings[field] = value
                plain = True
        self.engine.configure_keys(new)
        self.engine.save_settings(self.settings)
        self.keys_note.setText(tr("keys_plain_note") if plain else tr("keys_note"))
        self.keysChanged.emit()

    def retranslate(self):
        self.title.setText(tr("nav_settings"))
        self.look_title.setText(tr("appearance"))
        self.dark_cb.setText(tr("dark_mode"))
        self.lang_label.setText(tr("ui_language"))
        self.font_label.setText(tr("font_size"))
        self.glossary_title.setText(tr("glossary"))
        self.glossary_hint.setText(tr("glossary_hint"))
        self.lab_title.setText(tr("lab_title"))
        self.lab_hint.setText(tr("lab_hint"))
        self.reading_pass_cb.setText(tr("reading_pass"))
        self.skip_silence_cb.setText(tr("skip_silence"))
        self.model_by_language_cb.setText(tr("model_by_language"))
        self.corrections_title.setText(tr("corrections"))
        self.corrections_hint.setText(tr("corrections_hint"))
        self.glossary_import_btn.setText(tr("glossary_import"))
        self.glossary_export_btn.setText(tr("glossary_export"))
        self.tm_import_btn.setText(tr("tm_import"))
        self.tm_export_btn.setText(tr("tm_export"))
        self.tm_clear_btn.setText(tr("tm_clear"))
        self.review_btn.setText(tr("review_now"))
        self._refresh_memory_label()
        self.keys_title.setText(tr("keys"))
        self.keys_note.setText(tr("keys_note"))
        self.online_cb.setText(tr("online_engines"))
        self.online_hint.setText(tr("online_engines_hint"))
        self.deepl_label.setText(tr("key_deepl"))
        self.gcloud_label.setText(tr("key_google"))
        self.about_title.setText(tr("about"))
        self.about_text.setText("SubFlow v%s\n%s" % (self.engine.APP_VERSION, self.engine.output_dir()))
