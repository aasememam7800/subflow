# -*- coding: utf-8 -*-
import brand
import os

from PySide6 import QtCore, QtWidgets
from shiboken6 import isValid

import filestate
import i18n
import memory_io
from . import motion
from .strings import tr
from .widgets import button, card, label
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


def _save_with_notice(page, engine, settings):
    """بيحفظ الإعدادات، ولو الحفظ اترفض بيقول السبب في الصفحة اللي المستخدم فيها.

    الرفض بيحصل لما ملف الإعدادات موجود وما اتقراش في التشغيل ده، وكتابته فوقه
    بتمسح إعدادات المستخدم. القرار في video_clean.save_settings؛ اللي هنا إن
    المستخدم يشوف النتيجة، لأن الرفض الصامت معناه إنه بيفكر إن اختياره اتحفظ.
    """
    ok = engine.save_settings(settings)
    # الرفض هو False صريحة: محرك قديم أو مزيّف بيرجّع None، وده مش رفض
    status = getattr(page, "save_status", None)
    if status is not None:
        if ok is False:
            status.setText(tr("settings_not_saved"))
            status.show()
        else:
            status.hide()
    elif ok is False:
        engine.log_exception("settings not saved from %s" % type(page).__name__)
    return ok


class TranscribePage(QtWidgets.QWidget):
    busyChanged = QtCore.Signal(bool)
    translateRequested = QtCore.Signal(str)
    burnRequested = QtCore.Signal(str, str)
    watchedOutcome = QtCore.Signal(str, str, str, str, str)
    watchedDeferred = QtCore.Signal(str, str)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.queue = []
        self._watched_path = ""
        self._watch_reported = self._watch_waiting = False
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

        self._content_layout = root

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
        for position, box in enumerate((self.precise_cb, self.denoise_cb,
                                        self.clean_cb, self.audio_cb)):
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
        self.save_status = label("", "Warn", wrap=True)
        self.save_status.hide()
        rl.addWidget(self.save_status)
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

    def install_watch_panel(self, panel):
        self._content_layout.insertWidget(1, panel)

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
        self.queue_title.setText(tr("queue"))
        self.choose_btn.setText(tr("choose_files"))
        self.clear_btn.setText(tr("clear"))
        self.opt_title.setText(tr("options"))
        self.q_label.setText(tr("quality"))
        self.l_label.setText(tr("language"))
        self.d_label.setText(tr("device"))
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
            self.set_status(tr("idle"))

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
    def set_status(self, text, tone=""):
        """نص الحالة مع لونه، وبيظهر مش بيقفز.

        اللون هو اللي بيقول نجح ولا فشل من غير ما المستخدم يقرا السطر كله:
        أخضر لما حاجة تمت، أحمر لما حاجة اترفضت أو فشلت، ولون عادي غير كده.
        """
        self.status.setText(text)
        self._set_tone(self.status, tone)
        motion.fade_in(self.status, motion.FAST)

    @staticmethod
    def _set_tone(widget, tone):
        if widget.property("tone") == tone:
            return
        widget.setProperty("tone", tone)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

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
        # اللي مش فيديو ولا صوت مش «ملف غلط» بالضرورة: الترجمة والقاموس ليهم
        # مكان تاني في التطبيق، والنافذة هي اللي بتعرف توّديهم فين.
        others = [os.path.abspath(path) for path in paths
                  if os.path.isfile(path) and not path.lower().endswith(exts)]
        routed = ""
        if others and callable(getattr(self, "router", None)):
            routed = self.router(others) or ""
        self._update_count()
        self._update_precheck()
        self._sync_buttons()
        if added:
            self.result_card.hide()
            self.set_status(tr("added") % added + (("  \u00b7  " + routed) if routed else ""), "ok")
            # العدد اللي اتغيّر هو اللي بيلمع، مش القايمة كلها: المستخدم عينه
            # على المكان اللي ضاف فيه
            motion.fade_in(self.queue_count, motion.BASE)
        elif routed:
            self.set_status(routed)
        else:
            self.set_status(tr("no_valid"), "warn")
            # الملف اترفض: كارت القايمة هو اللي المستخدم رمى عليه، فهو مكان
            # الرفض. منطقة السحب بقت على مستوى النافذة، فمفيش مربع جوه الصفحة.
            motion.settle(self.queue_card, 10)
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
        if busy:
            self.start_btn.setToolTip(tr("why_start_busy"))
        elif self.locked:
            self.start_btn.setToolTip(tr("why_start_locked"))
        elif not self.queue:
            self.start_btn.setToolTip(tr("why_start_empty"))
        else:
            self.start_btn.setToolTip("")
        if hasattr(self, "last_run_btn"):
            self._refresh_last_run()
        self.cancel_btn.setEnabled(busy)
        for widget in (self.choose_btn, self.clear_btn, self.q_box, self.l_box,
                       self.d_box, self.precise_cb, self.denoise_cb,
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
        # الزر معطّل لحد ما يبقى فيه ملف محروق: بنقولها بدل ما يفضل صامت
        self.last_run_btn.setToolTip("" if (kind != "none" and not self.busy)
                                     else tr("why_last_run_disabled"))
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
            # فحص فشل = مساحة مش معروفة، مش مساحة كفاية (نفس الإصلاح في
            # نافذة الشاشة الواحدة؛ نفس العيب كان في الاتنين).
            self.engine.log_exception("preflight failed")
            self.status.setText(tr("space_check_failed"))
            return False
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
        if not self.busy and not self.locked:
            self._start_run(self.queue, settings)

    def start_watched(self, path, signature):
        if self.busy or self.locked:
            raise RuntimeError("The conversion engine is busy")
        settings = dict(self._collect(), open_output_after=False)
        self._start_run([path], settings, watch_signature=signature)

    def _start_run(self, paths, settings, *, watch_signature=None):
        # Create the worker before locking the UI, so setup failures don't
        # leave the run page busy. The worker gets its own copy of the inputs.
        worker = TranscribeWorker(self.engine, paths, settings, watch_signature=watch_signature)
        self._watched_path = paths[0] if watch_signature is not None else ""
        self._watch_reported = self._watch_waiting = False
        if not self._watched_path:
            _save_with_notice(self, self.engine, self.settings)
        self.busy = True
        if not self._watched_path:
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
        self.thread, self.worker = thread, worker
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.status.connect(self.status.setText)
        worker.progress.connect(self._on_progress)
        worker.file_started.connect(self._on_file_started)
        worker.file_done.connect(self._on_file_done)
        worker.file_failed.connect(self._on_file_failed)
        worker.watch_deferred.connect(self._on_watch_deferred)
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
            motion.progress(self.bar, max(0, min(100, percent)))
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
        info = dict(info or {})
        auto = info.get("auto") or {}
        burned = auto.get("burned")
        state = info.get("state") or filestate.DONE
        tail_reason = self._tail_reason(info)
        if self._watched_path == video:
            errors = [str(error.get("message")) for error in info.get("errors") or ()
                      if error and error.get("message")]
            details = list(dict.fromkeys(filter(None, [tail_reason, *errors])))
            outputs = list(dict.fromkeys(filter(None, [srt, auto.get("translated"), burned])))
            self._watch_reported = True
            self.watchedOutcome.emit(video, state, "", "\n".join(details), "\n".join(outputs))
            return
        if state == filestate.NO_SPEECH:
            self._set_state(video, state)
            self.status.setText(tr("state_no_speech"))
            return
        self._done += 1
        self.last_result = srt
        self.last_video = video
        self.last_info = info
        if burned:
            self._burned.append(burned)
        # سبب الترجمة بيتقال في الصف: «وقعت» ولا «ما اشتغلتش»، والاتنين معناها
        # إن اللي اتحرق هو نص المصدر - وده اللي اللي بيقرا محتاج يعرفه.
        translation = str(auto.get("translation") or "")
        why = {"failed": tr("translation_failed"),
               "skipped": tr("translation_skipped")}.get(translation, "")
        self._set_state(video, state, info.get("errors") or [],
                        reason=" ".join(part for part in (tail_reason, why) if part))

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
            name_only = state == filestate.DONE or (state == filestate.NO_SPEECH and len(self.queue) == 1)
            text = name if name_only else "%s — %s" % (name, self._state_label(state))
            self.list.item(row).setText(text)
            self.list.item(row).setToolTip(reason or text)

    def _state_label(self, state):
        return tr({filestate.DONE: "state_done",
                   filestate.DONE_WITHOUT_TRANSLATION: "state_without_translation",
                   filestate.DONE_WITHOUT_BURN: "state_without_burn",
                   filestate.DONE_WITHOUT_TRANSLATION_AND_BURN: "state_without_translation_and_burn",
                   filestate.DONE_CHECK_TAIL: "state_check_tail",
                   filestate.NO_SPEECH: "state_no_speech",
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
        partial_srt = (info or {}).get("partial_srt", "")
        self.set_status(tr("failed_file") % (os.path.basename(video), message), "warn")
        if self._watched_path == video:
            self._watch_reported = True
            self.watchedOutcome.emit(video, filestate.FAILED, "", message, partial_srt)
            return
        self._failed += 1
        if partial_srt:
            # فشل بس الترجمة الجزئية اتحفظت: السطر بيقول السبب، والملخص
            # بيقول إن فيه ناتج على الجهاز مش إن مفيش حاجة خالص
            self._partial_failed.append(video)
        self._set_state(video, filestate.FAILED, [{"message": message}])

    @QtCore.Slot(str, str)
    def _on_watch_deferred(self, path, detail):
        self._watch_waiting = True
        self.watchedDeferred.emit(path, detail)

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
        # A queued fit can outlive the QLabel during window teardown.
        text = getattr(self, "result_text", None)
        if text is None or not isValid(text):
            return
        width = text.width()
        if width <= 0:
            return
        needed = text.heightForWidth(width)
        if needed > 0 and text.minimumHeight() != needed:
            text.setMinimumHeight(needed)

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

    def _first_failure(self):
        """مين فشل وليه، لسطر الحالة اللي المستخدم شايفه جنب الزرار.

        سطر الحالة كان بيقول «التفاصيل تحت» والتفاصيل في كارت فوق الشاشة.
        الكارت نفسه بيعرض كل ملف بسطر، فالسطر ده بيسمّي أول فشل بس، ومش
        بيكرر التفاصيل اللي تحته.
        """
        for video in self.queue:
            if self._states.get(video) == filestate.FAILED:
                name = os.path.basename(video)
                reason = (self._reasons.get(video) or "").strip()
                return (" · " + (tr("counts_first_failure") % (name, reason) if reason
                                 else tr("counts_first_failure_bare") % name))
        return ""

    def _partial_count(self):
        return sum(1 for video in self.queue
                   if filestate.is_partial(self._states.get(video, filestate.DONE)))

    def _review_count(self):
        """ملفات اتكتبت بس التفريغ محتاج مراجعة."""
        return sum(1 for video in self.queue
                   if filestate.is_review(self._states.get(video, filestate.DONE)))

    def _on_all_done(self, cancelled, failures, successes):
        watched = self._watched_path
        if watched and not self._watch_reported and not self._watch_waiting:
            self.watchedOutcome.emit(watched, "cancelled" if cancelled else filestate.FAILED,
                                     "watch_cancel_reason" if cancelled else "watch_no_outcome", "", "")
        self.busy = False
        self.bar.setRange(0, 100)
        no_speech = 0 if watched else sum(state == filestate.NO_SPEECH for state in self._states.values())
        self.bar.setValue(0 if cancelled or not (successes or no_speech) else 100)
        self.eta.setText("")
        if watched:
            # The permanent watch activity is the result view for automatic
            # jobs. Don't replace manual results or their Translate/Burn buttons.
            status = "watch_read_retry" if self._watch_waiting else "watch_see_activity"
            self.status.setText(tr(status))
            self._watched_path = ""
            self._watch_waiting = False
            self._sync_buttons()
            self.busyChanged.emit(False)
            return
        if cancelled:
            text = tr("cancelled")
        elif successes and failures:
            text = tr("done_some_failed") % (successes, failures)
        elif successes:
            text = tr("done_text") % successes
        elif no_speech and not failures:
            text = tr("state_no_speech") if no_speech == 1 else tr("no_speech_files") % no_speech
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
        single_no_speech = (len(self.queue) == 1 and no_speech and not failures and not cancelled)
        if not single_no_speech:
            for line in self._state_lines():
                text = text + "\n" + line
        extra = self._extra_lines()
        if extra:
            text = text + "\n" + "\n".join(extra)
        self.result_text.setText(i18n.t("No subtitle files were created.") if single_no_speech else text)
        self._fit_result_text()
        has = bool(self.last_result) and os.path.isfile(self.last_result)
        self.open_file_btn.setVisible(has)
        self.go_translate_btn.setVisible(has)
        self.go_burn_btn.setVisible(has and bool(self.last_video))
        self.result_card.show()
        # الارتفاع بيتحسب بعد ما الكارت يظهر، لأن عرضه قبل كده مش عرضه الحقيقي
        self._fit_result_text()
        QtCore.QTimer.singleShot(0, self, self._fit_result_text)
        # كارت النتيجة بيظهر بالحركة: ده اللي المستخدم مستني يشوفه
        motion.fade_in(self.result_card, motion.BASE)
        if cancelled:
            self.set_status(text)
        elif partial or failures:
            self.set_status(tr("done_incomplete") + self._first_failure(), "warn")
        elif review:
            # اتكتب، بس التفريغ مش مضمون: العنوان نفسه بيطلب المراجعة
            self.set_status(tr("state_check_tail"), "warn")
        elif successes and no_speech:
            self.set_status(tr("done_with_no_speech") % no_speech, "warn")
        else:
            self.set_status(tr("done_title") if successes else text.split("\n", 1)[0],
                            "ok" if successes else "warn")
        if not cancelled:
            self.engine.save_last_run(self._burned)
        self._refresh_last_run()
        if successes and not cancelled and self.open_after_cb.isChecked():
            self.engine.open_folder(self.engine.output_dir())
        self._sync_buttons()
        self.busyChanged.emit(False)
        _save_with_notice(self, self.engine, self.settings)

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


class EncodingDialog(QtWidgets.QDialog):
    """الملف بيتقرا بترميزين: القراءتين جنب بعض، والمستخدم يختار.

    السؤال هنا بديل التخمين: قبل كده الحالة دي كانت تترفض (ملف سليم زي «Ø,x»
    ما يتستوردش) أو تتحسم بالتخمين (حروف عربية مكان لاتينية). اللي بيختار
    بيتحفظ للملف ده، فما بيتسألش عنه تاني.
    """

    def __init__(self, error, parent=None):
        super().__init__(parent)
        self.choice = ""
        self.setWindowTitle(tr("encoding_pick_title"))
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(label(tr("encoding_pick_hint"), "Muted", wrap=True))
        row = QtWidgets.QHBoxLayout()
        for candidate in error.candidates:
            column = QtWidgets.QVBoxLayout()
            column.addWidget(label(candidate, "H2"))
            preview = QtWidgets.QPlainTextEdit()
            preview.setReadOnly(True)
            preview.setLayoutDirection(QtCore.Qt.LeftToRight)
            preview.setPlainText("\n".join(error.previews.get(candidate, [])))
            preview.setMinimumWidth(300)
            column.addWidget(preview)
            pick = button(tr("encoding_use_this"), "Primary")
            pick.clicked.connect(lambda _checked=False, code=candidate: self.choose(code))
            column.addWidget(pick)
            row.addLayout(column)
        layout.addLayout(row)
        cancel = button(tr("cancel"))
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel, 0, QtCore.Qt.AlignLeading)

    def choose(self, code):
        self.choice = str(code)
        self.accept()


class SettingsPage(QtWidgets.QWidget):
    darkChanged = QtCore.Signal(bool)
    languageChanged = QtCore.Signal(str)
    fontScaleChanged = QtCore.Signal(int)
    keysChanged = QtCore.Signal()
    updateCheckChanged = QtCore.Signal(bool)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        # خيط استيراد/تصدير الذاكرة: واحد بس في المرة، والأزرار بتتقفل وهو شغال
        self._memory_thread = None
        self._memory_worker = None
        self._memory_outcome = None
        self._memory_callbacks = None
        inner = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(inner)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        self.title = label("", "H1")
        layout.addWidget(self.title)
        # رفض الحفظ بيتقال هنا: اللي في الشاشة شغال، والملف ما اتغيّرش
        self.save_status = label("", "Warn", wrap=True)
        self.save_status.hide()
        layout.addWidget(self.save_status)

        self.look_card, ll = card()
        self.look_title = label("", "H2")
        ll.addWidget(self.look_title)
        self.dark_cb = QtWidgets.QCheckBox()
        self.dark_cb.setChecked(bool(settings.get("dark")))
        self.dark_cb.toggled.connect(self.darkChanged.emit)
        ll.addWidget(self.dark_cb)
        # Automatic update check: on by default, and off means the app makes no
        # request at all - not that the offer is hidden.
        self.update_cb = QtWidgets.QCheckBox()
        self.update_cb.setChecked(bool(settings.get("update_check_enabled", True)))
        self.update_cb.toggled.connect(self._save_update_check)
        ll.addWidget(self.update_cb)
        row = QtWidgets.QHBoxLayout()
        self.lang_label = label()
        self.lang_box = QtWidgets.QComboBox()
        self.lang_box.addItem("العربية", "ar")
        self.lang_box.addItem("English", "en")
        self.lang_box.setCurrentIndex(0 if str(settings.get("ui_language", "ar")) == "ar" else 1)
        self.lang_box.currentIndexChanged.connect(
            lambda _i: self.languageChanged.emit(self.lang_box.currentData()))
        row.addWidget(self.lang_label)
        # الكومبو بياخد عرضه الطبيعي والقيمة جنب السهم: كان بيتمدّد على
        # عرض الصف فيسيب السهم بعيد عن القيمة.
        self.lang_box.setMaximumWidth(200)
        row.addWidget(self.lang_box, 0)
        row.addStretch(1)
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
        self.font_box.setMaximumWidth(200)
        frow.addWidget(self.font_box, 0)
        frow.addStretch(1)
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
        # افتراضيًا. القايمة بتعرض كل المحركات على طول، فالتفعيل ده إذن الإرسال
        # بس، والمحرك المقفول أو اللي مفتاحه ناقص بيقول السبب جنبه في صفحة الترجمة.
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

        # الإعداد اللي بيتحكم في اللي بيحصل بعد التشغيل. كان على صفحة التفريغ
        # القديمة، فالشاشة الجديدة ما كانش فيها مكان بيوصله.
        self.run_card, rl = card()
        self.run_title = label("", "H2")
        self.open_after_cb = QtWidgets.QCheckBox()
        self.open_after_cb.setChecked(bool(settings.get("open_output_after")))
        self.open_after_cb.toggled.connect(self._save_open_after)
        rl.addWidget(self.run_title)
        rl.addWidget(self.open_after_cb)
        layout.addWidget(self.run_card)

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

        # إعدادات التفريغ: كانت كلها على صفحة التفريغ القديمة، فالشاشة الواحدة
        # ما كانش فيها مكان تتغيّر منه الجودة ولا الموديل ولا التنضيف.
        self.trans_card, tl = card()
        self.trans_title = label("", "H2")
        self.trans_hint = label("", "Muted", wrap=True)
        tl.addWidget(self.trans_title)
        tl.addWidget(self.trans_hint)
        qrow = QtWidgets.QHBoxLayout()
        self.quality_label = label()
        self.quality_box = QtWidgets.QComboBox()
        for label_text, value in list(getattr(self.engine, "QUALITIES", []) or []):
            self.quality_box.addItem(str(label_text), value)
        current = str(settings.get("quality", "small"))
        index = self.quality_box.findData(current)
        self.quality_box.setCurrentIndex(index if index >= 0 else 0)
        self.quality_box.currentIndexChanged.connect(self._save_quality)
        qrow.addWidget(self.quality_label)
        qrow.addWidget(self.quality_box, 1)
        tl.addLayout(qrow)
        self.precise_cb = QtWidgets.QCheckBox()
        self.denoise_cb = QtWidgets.QCheckBox()
        self.clean_cb = QtWidgets.QCheckBox()
        self.audio_cb = QtWidgets.QCheckBox()
        for box, key in ((self.denoise_cb, "denoise"),
                         (self.clean_cb, "clean_video"),
                         (self.audio_cb, "audio_only")):
            box.setChecked(bool(settings.get(key, False)))
            box.toggled.connect(lambda checked, name=key: self._save_flag(name, checked))
            tl.addWidget(box)
        # «دقيق» مقابل «سريع»: مفتاح واحد في الإعدادات (timing)
        self.precise_cb.setChecked(str(settings.get("timing", "fast")) == "precise")
        self.precise_cb.toggled.connect(self._save_timing)
        tl.addWidget(self.precise_cb)
        layout.addWidget(self.trans_card)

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

    def _save_quality(self, _index=None):
        value = self.quality_box.currentData()
        if not value or str(self.settings.get("quality")) == str(value):
            return
        self.settings["quality"] = str(value)
        self._persist_settings()

    def _save_timing(self, precise):
        value = "precise" if precise else "fast"
        if str(self.settings.get("timing", "fast")) == value:
            return
        self.settings["timing"] = value
        self._persist_settings()

    def _save_flag(self, key, checked):
        # مفتاح مش موجود معناه «لسه ما اتقررش»، مش False: بنكتبه أول مرة
        # حتى لو القيمة زي الافتراضي، عشان الاختيار يفضل بعد إعادة التشغيل
        if key in self.settings and bool(self.settings.get(key)) == bool(checked):
            return
        self.settings[key] = bool(checked)
        self._persist_settings()

    def _save_open_after(self, checked):
        """«افتح مجلد الإخراج لما يخلص»: بيتحفظ فورًا زي باقي إعدادات النافذة."""
        checked = bool(checked)
        if bool(self.settings.get("open_output_after")) == checked:
            return
        self.settings["open_output_after"] = checked
        if checked:
            # علامة إن ده اختياره هو مش القيمة الافتراضية القديمة (نفس Tk)
            self.settings["open_output_after_user"] = True
        self._persist_settings()

    def _persist_settings(self, settings=None):
        """حفظ الإعدادات من الصفحة، والرفض بيتقال هنا بدل ما يتبلع."""
        return _save_with_notice(self, self.engine, self.settings if settings is None else settings)

    def _save_online(self, checked):
        """تفعيل/إيقاف المحركات الأونلاين: بيتحفظ، وبيوصل للمحرك، والقايمة بتتحدّث."""
        checked = bool(checked)
        if bool(self.settings.get("online_engines")) == checked:
            return
        self.settings["online_engines"] = checked
        self._persist_settings()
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
        self._persist_settings()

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
        self._memory_outcome = None
        self._memory_callbacks = (done, failed)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        # A closure connected directly to the worker signal can run on its
        # thread. Only these queued page slots may hand results to the UI.
        worker.finished.connect(self._remember_memory_result, QtCore.Qt.QueuedConnection)
        worker.failed.connect(self._remember_memory_error, QtCore.Qt.QueuedConnection)
        worker.finished.connect(thread.quit, QtCore.Qt.DirectConnection)
        worker.failed.connect(thread.quit, QtCore.Qt.DirectConnection)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._memory_cleanup, QtCore.Qt.QueuedConnection)
        self._set_memory_buttons(False)
        thread.start()
        return True

    @QtCore.Slot(object)
    def _remember_memory_result(self, payload):
        self._memory_outcome = (0, payload)

    @QtCore.Slot(str)
    def _remember_memory_error(self, message):
        self._memory_outcome = (1, message)

    @QtCore.Slot()
    def _memory_cleanup(self):
        thread = self._memory_thread
        outcome, callbacks = self._memory_outcome, self._memory_callbacks
        release_thread(thread)
        self._memory_worker = self._memory_thread = None
        self._memory_outcome = self._memory_callbacks = None
        self._set_memory_buttons(True)
        if outcome is not None:
            receiver, payload = outcome
            callbacks[receiver](payload)

    def is_busy(self):
        """فيه استيراد أو تصدير شغال دلوقتي؟ النافذة بتسأل ده وقت القفل."""
        return self._memory_thread is not None

    def has_cancel_control(self):
        """مفيش زرار إلغاء هنا، ومش ناقص: الاستيراد معاملة واحدة.

        `Memory.put_many` بيكتب الدفعة كلها في معاملة واحدة، إما كلها أو ولا
        صف. زرار بيوقفها في النص إما ما بيعملش حاجة أو بيسيب الذاكرة نص نص،
        والاتنين أسوأ من إن الشخص يستنى. فالنص اللي بيوعد بطريق للخروج ما
        يوعدش بواحد مش موجود.
        """
        return False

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

    def offer_glossary(self, path):
        """ملف قاموس اتسحب على صفحة التفريغ: بنجهّزه هنا بدل ما المستخدم يدوّر عليه.

        مش بنستورد من غير ضغطة: الملف اللي اتسحب ممكن يكون قاموس وممكن يكون
        نص عادي، والقرار قراره هو، بس الملف بيفضل جاهز.
        """
        self._pending_glossary = str(path or "")
        if self._pending_glossary:
            self.glossary_hint.setText(
                tr("glossary_ready") % os.path.basename(self._pending_glossary))

    def _import_glossary(self):
        path = getattr(self, "_pending_glossary", "")
        self._pending_glossary = ""
        if not path:
            path, _chosen = QtWidgets.QFileDialog.getOpenFileName(
                self, tr("glossary_import"), "", self._memory_filter())
        if not path:
            return
        self.glossary_hint.setText(tr("memory_working"))
        self._import_with_encoding(
            "glossary", path, self._glossary_imported,
            lambda message: self.glossary_hint.setText(tr("memory_io_failed") % message))

    def _import_with_encoding(self, kind, path, done, failed):
        """استيراد بيسأل عن الترميز لما يلزم، وبيكمّل بعد ما المستخدم يختار.

        الاختيار بيتحفظ للملف، فالمرة الجاية بيمشي على طول. النتيجة بتوصل
        بعد ما يتحرر الخيط، فإعادة المحاولة تقدر تبدأ على طول.
        """
        encoding = self.engine.remembered_encoding(self.settings, path)
        candidate = dict(self.settings)

        def job():
            try:
                if kind == "glossary":
                    result = self.engine.import_glossary(path, candidate, encoding=encoding)
                    return {"result": result, "glossary": candidate["glossary_text"]}
                return {"result": self.engine.import_tm(path, encoding=encoding)}
            except memory_io.EncodingNeeded as error:
                return {"needs": error}

        def finished(payload):
            error = payload.get("needs")
            if error is None:
                if kind == "glossary":
                    done(payload["result"], payload["glossary"])
                else:
                    done(payload["result"])
                return
            dialog = EncodingDialog(error, self)
            if dialog.exec() != QtWidgets.QDialog.Accepted or not dialog.choice:
                failed(tr("encoding_not_chosen"))
                return
            updated = dict(self.settings)
            self.engine.remember_encoding(updated, path, dialog.choice)
            if self._persist_settings(updated) is not True:
                failed(tr("settings_not_saved"))
                return
            self.settings["file_encodings"] = updated["file_encodings"]
            self._import_with_encoding(kind, path, done, failed)

        self._memory_job(job, finished, failed)

    def _glossary_imported(self, result, glossary):
        # Do not change the active glossary or report a saved import until the
        # shared write guard confirms the settings file was actually replaced.
        updated = dict(self.settings, glossary_text=glossary)
        if self._persist_settings(updated) is not True:
            self.glossary_hint.setText(tr("settings_not_saved"))
            return
        self.settings["glossary_text"] = glossary
        self._glossary_timer.stop()
        self.glossary_edit.blockSignals(True)
        self.glossary_edit.setPlainText(str(glossary or ""))
        self.glossary_edit.blockSignals(False)
        self._persist_settings()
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

    def _import_memory(self):
        path, _chosen = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("tm_import"), "", self._memory_filter())
        if not path:
            return
        self.tm_label.setText(tr("memory_working"))
        self._import_with_encoding(
            "tm", path,
            lambda result: self.tm_label.setText(
                tr("tm_imported") % (int(result.get("added", 0)),
                                     int(result.get("total", 0)))),
            lambda message: self.tm_label.setText(tr("memory_io_failed") % message))

    def _export_memory(self):
        path, _chosen = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("tm_export"), "translation-memory.tmx", self._memory_filter())
        if not path:
            return
        self.tm_label.setText(tr("memory_working"))
        self._memory_job(
            lambda: int(self.engine.export_tm(path) or 0),
            lambda count: self.tm_label.setText(tr("tm_exported") % count),
            lambda message: self.tm_label.setText(
                tr("memory_io_failed") % message))

    def _refresh_memory_label(self):
        try:
            count = int(self.engine.tm_stats().get("entries", 0))
        except Exception:
            count = 0
        self.tm_label.setText(tr("tm_entries") % count)

    def _save_glossary(self):
        text = self.glossary_edit.toPlainText()
        if text == str(self.settings.get("glossary_text") or ""):
            return
        self.settings["glossary_text"] = text
        self._persist_settings()

    def _save_font_scale(self, _index):
        value = int(self.font_box.currentData() or 100)
        if int(self.settings.get("font_scale", 100) or 100) == value:
            return
        self.settings["font_scale"] = value
        self._persist_settings()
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
        self._persist_settings()
        self.keys_note.setText(tr("keys_plain_note") if plain else tr("keys_note"))
        self.keysChanged.emit()

    def _save_update_check(self, checked):
        self.settings["update_check_enabled"] = bool(checked)
        self.updateCheckChanged.emit(bool(checked))
        try:
            saved = self.engine.save_settings(self.settings)
        except Exception:
            saved = False
        if saved is False:
            QtWidgets.QMessageBox.warning(self, tr("update_title"), tr("update_check_save_failed"))

    def retranslate(self):
        self.title.setText(tr("nav_settings"))
        self.look_title.setText(tr("appearance"))
        self.dark_cb.setText(tr("dark_mode"))
        self.update_cb.setText(tr("update_check_toggle"))
        self.lang_label.setText(tr("ui_language"))
        self.font_label.setText(tr("font_size"))
        self.glossary_title.setText(tr("glossary"))
        self.glossary_hint.setText(tr("glossary_hint"))
        self.lab_title.setText(tr("lab_title"))
        self.lab_hint.setText(tr("lab_hint"))
        self.trans_title.setText(tr("transcribe_options"))
        self.trans_hint.setText(tr("transcribe_options_hint"))
        self.quality_label.setText(tr("quality"))
        self.precise_cb.setText(tr("precise"))
        self.denoise_cb.setText(tr("denoise"))
        self.clean_cb.setText(tr("clean_video"))
        self.audio_cb.setText(tr("audio_only"))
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
        self._refresh_memory_label()
        self.run_title.setText(tr("run_after_title"))
        self.open_after_cb.setText(tr("open_after"))
        self.keys_title.setText(tr("keys"))
        self.keys_note.setText(tr("keys_note"))
        self.online_cb.setText(tr("online_engines"))
        self.online_hint.setText(tr("online_engines_hint"))
        self.deepl_label.setText(tr("key_deepl"))
        self.gcloud_label.setText(tr("key_google"))
        self.about_title.setText(tr("about"))
        self.about_text.setText(brand.say("{product} v%s\n%s") % (self.engine.APP_VERSION, self.engine.output_dir()))
