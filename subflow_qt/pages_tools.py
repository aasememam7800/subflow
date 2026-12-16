# -*- coding: utf-8 -*-
"""صفحتا الترجمة والحرق (المرحلة 2). كل واحدة بتشغّل شغلها في TaskRunner لوحده."""
import os

from PySide6 import QtCore, QtWidgets

import i18n
from .icons import icon
from .pages import _scroll
from .strings import tr
from .widgets import PathPicker, SliderField, StylePreview, button, card, label
from .worker import TaskRunner


def _fill(box, pairs, code):
    box.blockSignals(True)
    box.clear()
    index = 0
    for position, (key, value) in enumerate(pairs):
        box.addItem(i18n.t(key), value)
        if value == code:
            index = position
    box.setCurrentIndex(index)
    box.blockSignals(False)


class _ToolPage(QtWidgets.QWidget):
    """أساس مشترك: حالة الانشغال والقفل العام (شغل واحد في المرة) وبطاقة التشغيل الثابتة."""

    busyChanged = QtCore.Signal(bool)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.locked = False
        self.busy = False
        self.runner = TaskRunner(self)
        self.runner.status.connect(self._on_status)
        self.runner.progress.connect(self._on_progress)
        self.runner.result.connect(self._on_result)
        self.runner.failed.connect(self._on_failed)
        self.runner.cancelled.connect(self._on_cancelled)
        self.runner.finished.connect(self._on_finished)
        self._mode = ""

        self.inner = QtWidgets.QWidget()
        self.root = QtWidgets.QVBoxLayout(self.inner)
        self.root.setContentsMargins(28, 24, 28, 24)
        self.root.setSpacing(16)
        self.title = label("", "H1")
        self.root.addWidget(self.title)

        self.run_card, rl = card()
        self.status = label("", "Status", wrap=True)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        rl.addWidget(self.status)
        rl.addWidget(self.bar)
        row = QtWidgets.QHBoxLayout()
        self.start_btn = button("", "Primary")
        self.cancel_btn = button("", "Danger")
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn.clicked.connect(self.cancel)
        row.addWidget(self.start_btn)
        row.addWidget(self.cancel_btn)
        row.addStretch(1)
        rl.addLayout(row)

        self.result_card, resl = card()
        self.result_text = label("", "Ok", wrap=True)
        resl.addWidget(self.result_text)
        self.result_row = QtWidgets.QHBoxLayout()
        resl.addLayout(self.result_row)
        self.result_row.addStretch(1)
        self.result_card.hide()

    def finish_layout(self):
        self.root.addStretch(1)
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
        outer.addWidget(_scroll(self.inner), 1)
        outer.addWidget(footer)

    # ---- حالة ----
    def is_busy(self):
        return self.busy

    def set_locked(self, locked):
        self.locked = bool(locked)
        self._sync()

    def can_start(self):
        return True

    def _controls(self):
        return []

    def _sync(self):
        for widget in self._controls():
            widget.setEnabled(not self.busy)
        self.start_btn.setEnabled(not self.busy and not self.locked and self.can_start())
        self.cancel_btn.setVisible(self.busy)
        self.cancel_btn.setEnabled(self.busy)
        if self.locked and not self.busy:
            self.status.setText(tr("locked_hint"))

    def _begin(self, mode, status_text, busy_bar=False):
        self._mode = mode
        self.busy = True
        self.result_card.hide()
        if busy_bar:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(0)
        self.status.setText(status_text)
        self._sync()
        self.busyChanged.emit(True)

    def cancel(self):
        if self.busy:
            self.runner.cancel()
            self.status.setText(tr("stopping"))
            self.cancel_btn.setEnabled(False)

    def wait_for_thread(self, timeout_ms=8000):
        return self.runner.wait(timeout_ms)

    # ---- إشارات الشغل ----
    def _on_status(self, text):
        self.status.setText(text)

    def _on_progress(self, percent, note, busy):
        if busy:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(max(0, min(100, percent)))

    def _download_local_model(self, name):
        """تنزيل موديل محلي (Hy-MT3 / Index-Translate) والتأكد من بصمته."""
        if self.busy or self.locked:
            return
        try:
            size_mb = int(self.engine.local_model_mb(name))
        except Exception:
            size_mb = 0
        self._begin("download", tr("translating"))
        if size_mb:
            self.status.setText(tr("downloading_size") % size_mb)

        def work(ctx):
            def progress(read, total):
                percent = int(read * 100 / total) if total else 0
                ctx.progress(percent)
                if percent:
                    ctx.status(tr("downloading") % (name, percent))
                elif size_mb:
                    ctx.status(tr("downloading_size") % size_mb)
                else:
                    ctx.status(name)
            self.engine.download_local_model(name, progress, ctx.cancel)
            return name

        self.runner.start(work, on_error=lambda error: self.engine.download_reason(error))

    def _on_result(self, value):
        raise NotImplementedError

    def _on_failed(self, message):
        self._show_result(message, ok=False)

    def _on_cancelled(self):
        self._show_result(tr("cancelled"), ok=False)

    def _on_finished(self):
        self.busy = False
        self.bar.setRange(0, 100)
        self._sync()
        self.busyChanged.emit(False)
        self.engine.save_settings(self.settings)

    def _show_result(self, text, ok=True):
        self.result_text.setObjectName("Ok" if ok else "Warn")
        self.result_text.style().unpolish(self.result_text)
        self.result_text.style().polish(self.result_text)
        self.result_text.setText(text)
        self.result_card.show()
        self.status.setText(tr("done_title") if ok else text)


class TranslatePage(_ToolPage):
    translated = QtCore.Signal(str)
    burnRequested = QtCore.Signal(str)

    def __init__(self, engine, settings):
        super().__init__(engine, settings)
        self.missing = []
        self.last_output = ""

        self.file_card, fl = card()
        self.file_title = label("", "H2")
        self.picker = PathPicker((".srt",))
        self.picker.pathChanged.connect(lambda _p: self._after_change())
        self.use_last_btn = button("")
        self.use_last_btn.clicked.connect(self._use_last)
        self.use_last_btn.hide()
        fl.addWidget(self.file_title)
        fl.addWidget(self.picker)
        fl.addWidget(self.use_last_btn, 0, QtCore.Qt.AlignLeading)
        self.root.addWidget(self.file_card)

        self.opt_card, ol = card()
        self.from_label, self.to_label, self.engine_label = label("", "H2"), label("", "H2"), label("", "H2")
        self.from_box, self.to_box, self.engine_box = (QtWidgets.QComboBox(), QtWidgets.QComboBox(),
                                                       QtWidgets.QComboBox())
        self.swap_btn = button("")
        self.swap_btn.setToolTip("⇄")
        self.swap_btn.setFixedWidth(46)
        self.swap_btn.setIconSize(QtCore.QSize(18, 18))
        self.swap_btn.clicked.connect(self._swap)
        langs = QtWidgets.QGridLayout()
        langs.setHorizontalSpacing(12)
        langs.addWidget(self.from_label, 0, 0)
        langs.addWidget(self.to_label, 0, 2)
        langs.addWidget(self.from_box, 1, 0)
        langs.addWidget(self.swap_btn, 1, 1)
        langs.addWidget(self.to_box, 1, 2)
        langs.setColumnStretch(0, 1)
        langs.setColumnStretch(2, 1)
        ol.addLayout(langs)
        ol.addWidget(self.engine_label)
        ol.addWidget(self.engine_box)
        # اختيار صريح لمحرك جوجل غير الرسمي: نص الترجمة بيتبعت لجوجل، فالافتراضي مقفول.
        self.unofficial_box = QtWidgets.QCheckBox()
        self.unofficial_box.toggled.connect(self._on_unofficial)
        ol.addWidget(self.unofficial_box)
        self.content_label, self.dialect_label = label("", "H2"), label("", "H2")
        self.content_box = QtWidgets.QComboBox()
        self.dialect_box = QtWidgets.QComboBox()
        shape = QtWidgets.QGridLayout()
        shape.setHorizontalSpacing(12)
        shape.addWidget(self.content_label, 0, 0)
        shape.addWidget(self.dialect_label, 0, 2)
        shape.addWidget(self.content_box, 1, 0)
        shape.addWidget(self.dialect_box, 1, 2)
        shape.setColumnStretch(0, 1)
        shape.setColumnStretch(2, 1)
        ol.addLayout(shape)
        self.shape_note = label("", "Muted", wrap=True)
        ol.addWidget(self.shape_note)
        # اختياري ومقفول افتراضيًا: تقصير السطور اللي أسرع من حد القراءة
        self.tighten_box = QtWidgets.QCheckBox()
        self.tighten_box.toggled.connect(self._on_tighten)
        ol.addWidget(self.tighten_box)
        self._filling = False
        self.note = label("", "Muted", wrap=True)
        self.download_btn = button("")
        self.download_btn.clicked.connect(self.download_model)
        ol.addWidget(self.note)
        ol.addWidget(self.download_btn, 0, QtCore.Qt.AlignLeading)
        self.root.addWidget(self.opt_card)

        self.go_burn_btn = button("", "Primary")
        self.go_burn_btn.clicked.connect(lambda: self.last_output and self.burnRequested.emit(self.last_output))
        self.open_btn = button("")
        self.open_btn.clicked.connect(lambda: self.last_output and self.engine.reveal(self.last_output))
        self.result_row.insertWidget(0, self.go_burn_btn)
        self.result_row.insertWidget(1, self.open_btn)
        self.finish_layout()

        self._fill_all()
        self._fill_content()
        self._fill_dialect()
        for box in (self.from_box, self.to_box, self.engine_box):
            box.currentIndexChanged.connect(lambda _i: self._after_change())
        self.content_box.currentIndexChanged.connect(self._on_shape_changed)
        self.dialect_box.currentIndexChanged.connect(self._on_shape_changed)
        self.tighten_box.blockSignals(True)
        self.tighten_box.setChecked(bool(self.settings.get("tighten_lines")))
        self.tighten_box.blockSignals(False)
        self.retranslate()
        self._sync()

    # ---- تعبئة ----
    def set_icon_colors(self, colors):
        self.swap_btn.setIcon(icon("swap", colors["muted"]))

    def _fill_all(self, keep=None):
        langs = self.engine.translate_languages()
        codes = [c for _k, c in langs]
        src = (keep or {}).get("src") or self.settings.get("translate_from") or (
            self.settings.get("language") if self.settings.get("language") in codes else "en")
        dst = (keep or {}).get("dst") or self.settings.get("translate_to") or ("ar" if src != "ar" else "en")
        eng = (keep or {}).get("engine") or self.settings.get("translate_engine") or self.engine.default_engine()
        _fill(self.from_box, langs, src)
        _fill(self.to_box, langs, dst)
        _fill(self.engine_box, self._engine_pairs(), eng)
        self.unofficial_box.blockSignals(True)
        self.unofficial_box.setChecked(bool(self.settings.get("allow_unofficial_engines")))
        self.unofficial_box.blockSignals(False)

    def _fill_content(self):
        """أنواع المحتوى: بتغيّر شكل السطر (طول السطر وسرعة القراءة)."""
        self._filling = True
        try:
            self.content_box.clear()
            for code, _text in self.engine.content_types():
                self.content_box.addItem(tr("content_" + code), code)
            index = self.content_box.findData(self.settings.get("content_type") or "")
            self.content_box.setCurrentIndex(index if index >= 0 else 0)
        finally:
            self._filling = False

    def _fill_dialect(self):
        """لهجات اللغة الهدف. اللغة اللي مالهاش لهجات بيظهر لها اختيار محايد واحد."""
        self._filling = True
        try:
            target = self.to_box.currentData() or ""
            keep = self.settings.get("dialect") or ""
            self.dialect_box.clear()
            for code, _text in self.engine.dialects_for(target):
                self.dialect_box.addItem(tr("dialect_" + code), code)
            index = self.dialect_box.findData(keep)
            if index < 0:
                index = self.dialect_box.findData(self.engine.default_dialect(target))
            self.dialect_box.setCurrentIndex(max(0, index))
        finally:
            self._filling = False

    def _on_tighten(self, checked):
        self.settings["tighten_lines"] = bool(checked)
        self.engine.save_settings(self.settings)

    def _on_shape_changed(self, _index=None):
        if self._filling:
            return
        self.settings["content_type"] = self.content_box.currentData() or ""
        self.settings["dialect"] = self.dialect_box.currentData() or ""
        self.engine.save_settings(self.settings)
        self._refresh_shape_note()

    def _refresh_shape_note(self):
        """لو المحرك المختار مش بياخد سياق، بنقول إن اللهجة هتطلع فصحى."""
        src = self.from_box.currentData() or ""
        dst = self.to_box.currentData() or ""
        name = self.engine_box.currentData() or ""
        try:
            plan = self.engine.language_plan(src, dst, self.content_box.currentData() or "",
                                             self.dialect_box.currentData() or "", name)
        except Exception:
            self.engine.log_exception("language_plan failed")
            self.shape_note.setText("")
            return
        if plan.get("dialect_supported", True):
            self.shape_note.setText("")
            return
        self.shape_note.setText(tr("dialect_unavailable") % (
            self.engine_box.currentText(), tr("dialect_" + str(plan.get("dialect") or "")),
            tr("dialect_" + self.engine.default_dialect(dst))))

    def _engine_pairs(self):
        """(الاسم, الكود) لكل محرك، والمدفوع بيتعلّم إنه اختياري ومدفوع."""
        pairs = []
        marker = tr("optional_paid")
        for text, name in self.engine.translate_engines(self.settings):
            try:
                paid = self.engine.translate_engine_paid(name)
            except Exception:
                paid = False
            pairs.append(("%s (%s)" % (text, marker) if paid else text, name))
        return pairs

    def _on_unofficial(self, checked):
        """اختيار صريح لمحرك جوجل غير الرسمي: بيتحفظ ويحدّث قايمة المحركات."""
        allowed = bool(checked)
        self.engine.set_unofficial_allowed(allowed)
        self.settings["allow_unofficial_engines"] = allowed
        if not allowed and self.engine_box.currentData() == "google":
            self.settings["translate_engine"] = self.engine.default_engine()
        self.engine.save_settings(self.settings)
        self.refresh_engines()

    def refresh_engines(self):
        """بعد تغيير مفاتيح الـAPI في الإعدادات."""
        keep = {"src": self.from_box.currentData(), "dst": self.to_box.currentData(),
                "engine": self.engine_box.currentData()}
        self._fill_all(keep)
        self._after_change()

    def retranslate(self):
        keep = {"src": self.from_box.currentData(), "dst": self.to_box.currentData(),
                "engine": self.engine_box.currentData()}
        self.title.setText(tr("nav_translate"))
        self.file_title.setText(tr("srt_file"))
        self.picker.set_texts(tr("srt_drop"), tr("choose"), tr("pick_srt"))
        self.use_last_btn.setText(tr("use_last"))
        self.from_label.setText(tr("from_lang"))
        self.to_label.setText(tr("to_lang"))
        self.engine_label.setText(tr("engine"))
        self.content_label.setText(tr("content_type"))
        self.dialect_label.setText(tr("dialect"))
        self.tighten_box.setText(tr("tighten_lines"))
        self.unofficial_box.setText(tr("allow_google"))
        self.download_btn.setText(tr("download_model"))
        self.start_btn.setText(tr("translate_start"))
        self.cancel_btn.setText(tr("cancel"))
        self.go_burn_btn.setText(tr("go_burn"))
        self.open_btn.setText(tr("open_file"))
        self._fill_all(keep)
        self._fill_content()
        self._fill_dialect()
        if not self.busy and not self.result_card.isVisible():
            self.status.setText(tr("idle"))
        self._after_change()

    # ---- منطق ----
    def set_srt(self, path):
        return self.picker.set_path(path)

    def offer_last(self, path):
        self._last_offer = path if path and os.path.isfile(path) else ""
        self.use_last_btn.setVisible(bool(self._last_offer) and not self.picker.path())

    def _use_last(self):
        if getattr(self, "_last_offer", ""):
            self.picker.set_path(self._last_offer)

    def _swap(self):
        if self.busy:
            return
        a, b = self.from_box.currentIndex(), self.to_box.currentIndex()
        self.from_box.setCurrentIndex(b)
        self.to_box.setCurrentIndex(a)

    def _controls(self):
        return [self.picker, self.from_box, self.to_box, self.engine_box, self.swap_btn,
                self.download_btn, self.use_last_btn, self.content_box, self.dialect_box,
                self.tighten_box]

    def can_start(self):
        return bool(self.picker.path())

    def _after_change(self):
        self.use_last_btn.setVisible(bool(getattr(self, "_last_offer", "")) and not self.picker.path())
        src, dst, name = self.from_box.currentData(), self.to_box.currentData(), self.engine_box.currentData()
        if dst != getattr(self, "_last_target", None):
            self._last_target = dst
            self._fill_dialect()
        self._refresh_shape_note()
        self.missing = []
        self.download_btn.hide()
        status = ""
        try:
            status, _note = self.engine.translate_coverage(name, src, dst)
        except Exception:
            self.engine.log_exception("translate_coverage failed")
        if status == "no" and src and dst and src != dst:
            # بنقولها قبل البدء بدل ما الترجمة تفشل بعد ما المستخدم استنى
            self.note.setText(tr("engine_not_covering") % (self.from_box.currentText(),
                                                           self.to_box.currentText()))
        elif name in ("hymt", "index"):
            # موديل محلي على سيرفر llama.cpp: بنقول الناقص بالظبط
            try:
                ready = self.engine.local_model_ready(name)
                running = self.engine.local_server_ready()
                size_mb = int(self.engine.local_model_mb(name))
            except Exception:
                self.engine.log_exception("local model state failed")
                ready, running, size_mb = True, True, 0
            if not ready:
                self.note.setText(tr("model_needed") % size_mb)
                self.download_btn.show()
            elif not running:
                self.note.setText(tr("local_server_needed"))
            else:
                self.note.setText(tr("model_ready"))
        elif name == "argos":
            if src and dst and src != dst:
                try:
                    self.missing = self.engine.translate_missing(src, dst)
                except Exception:
                    self.engine.log_exception("translate_missing failed")
                    self.missing = []
                if not self.engine.translate_offline_available(src, dst):
                    # الأوفلاين بيغطي زوجات محدودة، فبنقولها بدل ما نقول «جاهز» ونفشل
                    self.missing = []
                    self.note.setText(tr("offline_pair_missing"))
                    self.download_btn.hide()
                elif self.missing:
                    self.note.setText(tr("model_needed") % int(self.engine.translate_model_mb(self.missing)))
                    self.download_btn.show()
                else:
                    self.note.setText(tr("model_ready"))
            else:
                self.note.setText("")
        elif name == "auto":
            # السلسلة بتجرّب Argos الأول، ولو الموديل ناقص بتكمّل أونلاين، فمفيش حاجة ناقصة تمنع.
            self.note.setText(tr("auto_note"))
        else:
            self.note.setText(tr("online_note"))
        if not self.busy:
            self._sync()

    def _remember(self):
        self.settings["translate_from"] = self.from_box.currentData()
        self.settings["translate_to"] = self.to_box.currentData()
        self.settings["translate_engine"] = self.engine_box.currentData()
        self.settings["content_type"] = self.content_box.currentData() or ""
        self.settings["dialect"] = self.dialect_box.currentData() or ""

    def start(self):
        if self.busy or self.locked:
            return
        path = self.picker.path()
        src, dst, name = self.from_box.currentData(), self.to_box.currentData(), self.engine_box.currentData()
        if not path or not os.path.isfile(path):
            self.status.setText(tr("pick_srt"))
            return
        if src == dst:
            self.status.setText(tr("same_lang"))
            return
        if name == "argos" and self.missing:
            self.status.setText(tr("need_model"))
            return
        if name in ("hymt", "index"):
            try:
                if not self.engine.local_model_ready(name):
                    self.status.setText(tr("need_model"))
                    return
                if not self.engine.local_server_ready():
                    self.status.setText(tr("local_server_needed"))
                    return
            except Exception:
                self.engine.log_exception("local model state failed")
        self._remember()
        self.engine.configure_keys(self.settings)
        self.engine.save_settings(self.settings)
        self._begin("translate", tr("translating"))

        def work(ctx):
            def progress(step, steps, done, total):
                ctx.progress(int(100 * (step + done / float(max(1, total))) / max(1, steps)))
            glossary = self.engine.parse_glossary(self.settings.get("glossary_text"))
            corrections = self.engine.parse_corrections(self.settings.get("corrections_text"))
            content = self.content_box.currentData() or ""
            dialect = self.dialect_box.currentData() or ""
            plan = self.engine.language_plan(src, dst, content, dialect, name)
            return self.engine.translate_file(path, src, dst, name, progress, ctx.cancel,
                                              glossary=glossary, corrections=corrections,
                                              quality=bool(self.settings.get("reading_pass")),
                                              content=content,
                                              instruction=self.engine.dialect_instruction(plan),
                                              tighten=bool(self.tighten_box.isChecked()))

        self.runner.start(work, on_error=lambda error: self.engine.friendly_engine_error(name, error))

    def download_model(self):
        name = self.engine_box.currentData()
        if name in ("hymt", "index"):
            self._download_local_model(name)
            return
        if self.busy or self.locked or not self.missing:
            return
        pairs = list(self.missing)
        try:
            size_mb = int(self.engine.translate_model_mb(pairs))
        except Exception:
            size_mb = 0
        self._begin("download", tr("translating"))
        # الحجم معروف قبل التنزيل، فبنقوله بدل شريط بيلف من غير رقم
        self.status.setText(tr("downloading_size") % size_mb if size_mb else pairs[0])

        def work(ctx):
            for pair in pairs:
                def progress(read, total, pair=pair):
                    percent = int(read * 100 / total) if total else 0
                    ctx.progress(percent)
                    if percent:
                        ctx.status(tr("downloading") % (pair, percent))
                    elif size_mb:
                        ctx.status(tr("downloading_size") % size_mb)
                    else:
                        ctx.status(pair)
                self.engine.install_model(pair, progress, ctx.cancel)
            return pairs

        self.runner.start(work, on_error=lambda error: self.engine.download_reason(error))

    def _on_result(self, value):
        if self._mode == "download":
            self._show_result(tr("download_done"), ok=True)
            self.go_burn_btn.hide()
            self.open_btn.hide()
            return
        target, count = value
        self.last_output = target
        self._show_result(tr("translate_done") % count + "\n" + os.path.basename(target), ok=True)
        self.go_burn_btn.show()
        self.open_btn.show()
        self.translated.emit(target)

    def _on_failed(self, message):
        key = "download_failed" if self._mode == "download" else "translate_failed"
        self.go_burn_btn.hide()
        self.open_btn.hide()
        self._show_result(tr(key) % message, ok=False)

    def _on_cancelled(self):
        self.go_burn_btn.hide()
        self.open_btn.hide()
        super()._on_cancelled()

    def _on_finished(self):
        super()._on_finished()
        self._after_change()


class BurnPage(_ToolPage):
    def __init__(self, engine, settings):
        super().__init__(engine, settings)
        self.last_output = ""

        self.in_card, il = card()
        self.video_title, self.srt_title = label("", "H2"), label("", "H2")
        self.video_picker = PathPicker(tuple(engine.INPUT_EXTS))
        self.srt_picker = PathPicker((".srt",))
        for picker in (self.video_picker, self.srt_picker):
            picker.pathChanged.connect(lambda _p: self._sync())
        self.srt_picker.pathChanged.connect(lambda _p: self._update_preview())
        il.addWidget(self.video_title)
        il.addWidget(self.video_picker)
        il.addWidget(self.srt_title)
        il.addWidget(self.srt_picker)
        self.root.addWidget(self.in_card)

        self.style_card, sl = card()
        self.style_title = label("", "H2")
        sl.addWidget(self.style_title)

        # قوالب الشكل: نفس مفاتيح Tk (settings["presets"] = {الاسم: ستايل})
        self.preset_row = QtWidgets.QHBoxLayout()
        self.preset_row.setSpacing(8)
        self.preset_label = label("", "Muted")
        self.preset_box = QtWidgets.QComboBox()
        self.preset_box.setMinimumWidth(160)
        self.preset_save_btn = button("")
        self.preset_delete_btn = button("")
        self.preset_box.currentIndexChanged.connect(lambda _i: self.apply_preset())
        self.preset_save_btn.clicked.connect(self.save_preset)
        self.preset_delete_btn.clicked.connect(self.delete_preset)
        self.preset_row.addWidget(self.preset_label)
        self.preset_row.addWidget(self.preset_box)
        self.preset_row.addWidget(self.preset_save_btn)
        self.preset_row.addWidget(self.preset_delete_btn)
        self.preset_row.addStretch(1)
        sl.addLayout(self.preset_row)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.size_label, self.color_label, self.pos_label, self.outline_label, self.font_label = (
            label(), label(), label(), label(), label())
        self.size_box = SliderField(10, 60)
        self.outline_box = SliderField(0, 6)
        self.color_box, self.pos_box, self.font_box = (QtWidgets.QComboBox(), QtWidgets.QComboBox(),
                                                       QtWidgets.QComboBox())
        rows = ((self.size_label, self.size_box), (self.color_label, self.color_box),
                (self.pos_label, self.pos_box), (self.outline_label, self.outline_box),
                (self.font_label, self.font_box))
        for r, (lab, box) in enumerate(rows):
            grid.addWidget(lab, r, 0)
            grid.addWidget(box, r, 1)
        grid.setColumnStretch(1, 1)
        # عمودين: الإعدادات + المعاينة جنبها، عشان المعاينة تبان من غير سكرول
        columns = QtWidgets.QHBoxLayout()
        columns.setSpacing(18)
        columns.addLayout(grid, 5)
        side = QtWidgets.QVBoxLayout()
        self.preview_title = label("", "H2")
        self.preview = StylePreview()
        side.addWidget(self.preview_title)
        side.addWidget(self.preview)
        side.addStretch(1)
        columns.addLayout(side, 4)
        sl.addLayout(columns)
        self.root.addWidget(self.style_card)

        self.open_dir_btn = button("")
        self.open_dir_btn.clicked.connect(lambda: self.engine.open_folder(self.engine.output_dir()))
        self.open_btn = button("")
        self.open_btn.clicked.connect(lambda: self.last_output and self.engine.reveal(self.last_output))
        self.result_row.insertWidget(0, self.open_dir_btn)
        self.result_row.insertWidget(1, self.open_btn)
        self.finish_layout()

        s = settings
        self.size_box.setValue(int(s.get("font_size", 22) or 22))
        self.outline_box.setValue(int(s.get("outline", 2) if s.get("outline") is not None else 2))
        self._fill_style(s.get("font_color", "White"), s.get("position", "Bottom"), s.get("font_name", ""))
        for widget in (self.size_box, self.outline_box):
            widget.valueChanged.connect(lambda _v: self._update_preview())
        for widget in (self.color_box, self.pos_box, self.font_box):
            widget.currentIndexChanged.connect(lambda _i: self._update_preview())
        self.retranslate()
        self._sync()

    def _fill_style(self, color, position, font):
        _fill(self.color_box, [(name, name) for name, _hex in self.engine.burn_colors()], color)
        _fill(self.pos_box, self.engine.burn_positions(), position)
        self.font_box.blockSignals(True)
        self.font_box.clear()
        self.font_box.addItem(tr("auto_font"), "")
        for name in self.engine.burn_fonts():
            self.font_box.addItem(name, name)
        index = self.font_box.findData(font or "")
        self.font_box.setCurrentIndex(max(0, index))
        self.font_box.blockSignals(False)

    def retranslate(self):
        keep = (self.color_box.currentData() or self.settings.get("font_color", "White"),
                self.pos_box.currentData() or self.settings.get("position", "Bottom"),
                self.font_box.currentData() or "")
        self.title.setText(tr("nav_burn"))
        self.video_title.setText(tr("video_file"))
        self.srt_title.setText(tr("srt_file"))
        self.video_picker.set_texts(tr("video_drop"), tr("choose"), tr("pick_video"))
        self.srt_picker.set_texts(tr("srt_drop"), tr("choose"), tr("pick_srt"))
        self.style_title.setText(tr("style"))
        self.preset_label.setText(tr("preset"))
        self.preset_save_btn.setText(tr("preset_save"))
        self.preset_delete_btn.setText(tr("preset_delete"))
        self._fill_presets(self.preset_box.currentData() or "")
        self.size_label.setText(tr("font_size"))
        self.color_label.setText(tr("color"))
        self.pos_label.setText(tr("position"))
        self.outline_label.setText(tr("outline"))
        self.font_label.setText(tr("font"))
        self.preview_title.setText(tr("preview"))
        self.start_btn.setText(tr("burn_start"))
        self.cancel_btn.setText(tr("cancel"))
        self.open_dir_btn.setText(tr("open_folder"))
        self.open_btn.setText(tr("open_file"))
        self._fill_style(*keep)
        if not self.busy and not self.result_card.isVisible():
            self.status.setText(tr("idle"))
        self._update_preview()

    def set_inputs(self, video="", srt=""):
        if video:
            self.video_picker.set_path(video)
        if srt:
            self.srt_picker.set_path(srt)

    def _controls(self):
        return [self.video_picker, self.srt_picker, self.size_box, self.outline_box,
                self.color_box, self.pos_box, self.font_box, self.preset_box,
                self.preset_save_btn, self.preset_delete_btn]

    def can_start(self):
        return bool(self.video_picker.path() and self.srt_picker.path())

    def _family(self):
        chosen = self.font_box.currentData()
        if chosen:
            return chosen
        path = self.srt_picker.path()
        return self.engine.font_for_srt(path) if path else "Segoe UI"

    def _update_preview(self):
        hex_color = dict(self.engine.burn_colors()).get(self.color_box.currentData(), "#FFFFFF")
        self.preview.set_style(self.size_box.value(), hex_color, self.pos_box.currentData() or "Bottom",
                               self.outline_box.value(), self._family(), tr("preview_text"))

    # ---- القوالب ----
    def _presets(self):
        return dict(self.settings.get("presets") or {})

    def _fill_presets(self, select=""):
        names = sorted(self._presets().keys())
        self.preset_box.blockSignals(True)
        self.preset_box.clear()
        self.preset_box.addItem(tr("preset_none"), "")
        for name in names:
            self.preset_box.addItem(name, name)
        index = self.preset_box.findData(select) if select else 0
        self.preset_box.setCurrentIndex(max(0, index))
        self.preset_box.blockSignals(False)
        self.preset_delete_btn.setEnabled(bool(select) and select in names)

    def current_style(self):
        """نفس شكل قاموس القالب في Tk بالظبط."""
        return {"font_size": self.size_box.value(),
                "font_color": self.color_box.currentData(),
                "position": self.pos_box.currentData(),
                "outline": self.outline_box.value(),
                "font_name": self.font_box.currentData() or ""}

    def _save_style(self):
        style = self.current_style()
        s = self.settings
        s["font_size"], s["outline"] = style["font_size"], style["outline"]
        s["font_color"], s["position"] = style["font_color"], style["position"]
        s["font_name"] = style["font_name"]
        self.engine.save_settings(s)

    def apply_preset(self):
        name = self.preset_box.currentData()
        presets = self._presets()
        if name in presets:
            style = presets[name]
            self.size_box.setValue(int(style.get("font_size", 22) or 22))
            outline = style.get("outline", 2)
            self.outline_box.setValue(int(2 if outline is None else outline))
            self._fill_style(style.get("font_color", "White"),
                             style.get("position", "Bottom"), style.get("font_name", ""))
            self._update_preview()
            self._save_style()
        self.preset_delete_btn.setEnabled(name in presets)

    def save_preset(self):
        if self.busy:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, tr("preset"), tr("preset_name"))
        name = str(name or "").strip()
        if not ok or not name:
            return
        presets = self._presets()
        presets[name] = self.current_style()
        self.settings["presets"] = presets
        self.engine.save_settings(self.settings)
        self._fill_presets(name)
        self.status.setText(tr("preset_saved"))

    def delete_preset(self):
        if self.busy:
            return
        name = self.preset_box.currentData()
        presets = self._presets()
        if name in presets:
            presets.pop(name, None)
            self.settings["presets"] = presets
            self.engine.save_settings(self.settings)
            self._fill_presets("")
            self.status.setText(tr("preset_deleted"))

    def start(self):
        if self.busy or self.locked:
            return
        video, srt = self.video_picker.path(), self.srt_picker.path()
        if not video or not os.path.isfile(video):
            self.status.setText(tr("pick_video"))
            return
        if not srt or not os.path.isfile(srt):
            self.status.setText(tr("pick_srt"))
            return
        family = self._family()
        style = self.engine.burn_style(self.size_box.value(), self.color_box.currentData(),
                                       self.pos_box.currentData() or "Bottom", self.outline_box.value(), family)
        self._save_style()
        self._begin("burn", tr("burn_running"), busy_bar=True)

        top = str(self.pos_box.currentData() or "Bottom").lower() == "top"

        def work(ctx):
            job = self.engine.new_job()
            job["cancel"] = ctx.cancel
            return self.engine.burn(video, srt, job, ctx.status, style, top)

        self.runner.start(work, on_error=lambda error: self.engine.friendly_error(error))

    def _on_result(self, target):
        self.last_output = target
        self._show_result(tr("burn_done") + "\n" + os.path.basename(target), ok=True)

    def _on_failed(self, message):
        self._show_result(tr("burn_failed") % message, ok=False)
