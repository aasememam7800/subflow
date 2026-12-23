# -*- coding: utf-8 -*-
"""صفحتا الترجمة والحرق (المرحلة 2). كل واحدة بتشغّل شغلها في TaskRunner لوحده."""
import os

from PySide6 import QtCore, QtWidgets

from subtitles import DEFAULT_OUTLINE, SUBTITLE_FORMATS

import documents
import i18n
import editor_document
import delivery_qa
import langs
import vertical_output

from . import frozen
from .icons import icon
from .pages import _scroll
from .strings import tr
from .widgets import PathPicker, SubtitlePathPicker, SliderField, StylePreview, button, card, label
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


# نص كل حالة محرك: السبب لما مش قادر يشتغل، والإفصاح لما شغال.
ENGINE_NOTES = {"online_off": "online_engine_off",
                "key_missing": "engine_key_missing",
                "key_vault_failed": "engine_key_vault_failed",
                "keyed": "engine_keyed_note",
                "online": "online_note"}


class _ToolPage(QtWidgets.QWidget):
    """أساس مشترك: حالة الانشغال والقفل العام (شغل واحد في المرة) وبطاقة التشغيل الثابتة."""

    busyChanged = QtCore.Signal(bool)

    def __init__(self, engine, settings):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.locked = False
        self.busy = False
        self._status_before_lock = ""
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
        was = self.locked
        self.locked = bool(locked)
        self._sync()
        if self.locked and not was and not self.busy:
            # الرسالة بتتكتب مرة واحدة، والنص اللي كان قبلها محفوظ عشان يرجع
            self._status_before_lock = self.status.text()
            self.status.setText(tr("locked_hint"))
        elif was and not self.locked and self.status.text() == tr("locked_hint"):
            # بعد ما الشغل يخلص أو يتلغي القفل بيفك، فالرسالة القديمة لازم تتشال
            self.status.setText(self._status_before_lock or tr("idle"))
            self._status_before_lock = ""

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
        self._blocked_cues = 0

        self.file_card, fl = card()
        self.file_title = label("", "H2")
        # الملف النصي مسموح: بيتترجم سطر بسطر، والناتج نص مش ترجمة
        self.picker = SubtitlePathPicker(tuple(SUBTITLE_FORMATS) + (".txt",) + tuple(documents.SUPPORTED))
        self.picker.pathChanged.connect(lambda _p: self._after_change())
        self.use_last_btn = button("")
        self.use_last_btn.clicked.connect(self._use_last)
        self.use_last_btn.hide()
        fl.addWidget(self.file_title)
        fl.addWidget(self.picker)
        self.text_note = label("", "Muted", wrap=True)
        self.text_note.hide()
        fl.addWidget(self.text_note)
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
        self.note = label("", "Muted", wrap=True)
        self.download_btn = button("")
        self.download_btn.clicked.connect(self.download_model)
        ol.addWidget(self.note)
        ol.addWidget(self.download_btn, 0, QtCore.Qt.AlignLeading)
        # إعادة الترجمة بتحمي اللي المستخدم عدّله. الخيار ده هو الطريق الصريح
        # الوحيد لتجاهل الحماية، وما بيفضلش متعّلّم بعد التشغيل (مش إعداد
        # ثابت) عشان ما يبقاش قرار قديم بيمسح شغل جديد من غير ما حد ياخد باله.
        self.keep_edited_box = QtWidgets.QCheckBox()
        ol.addWidget(self.keep_edited_box, 0, QtCore.Qt.AlignLeading)
        self.edit_note = label("", "Muted", wrap=True)
        ol.addWidget(self.edit_note)
        self._merge_document = None
        self._translate_edited = False
        self.root.addWidget(self.opt_card)

        self.go_burn_btn = button("", "Primary")
        self.go_burn_btn.clicked.connect(lambda: self.last_output and self.burnRequested.emit(self.last_output))
        self.open_btn = button("")
        self.open_btn.clicked.connect(lambda: self.last_output and self.engine.reveal(self.last_output))
        self.result_row.insertWidget(0, self.go_burn_btn)
        self.result_row.insertWidget(1, self.open_btn)
        self.finish_layout()

        self._fill_all()
        for box in (self.from_box, self.to_box, self.engine_box):
            box.currentIndexChanged.connect(lambda _i: self._after_change())
        self.retranslate()
        self._sync()

    # ---- تعبئة ----
    def set_icon_colors(self, colors):
        self.swap_btn.setIcon(icon("swap", colors["muted"]))

    def text_mode(self):
        """الملف المختار نص أو مستند: مالوش توقيتات، فالناتج نص ومفيش حرق."""
        extension = os.path.splitext(str(self.picker.path() or ""))[1].lower()
        return extension == ".txt" or extension in documents.SUPPORTED

    def document_mode(self):
        extension = os.path.splitext(str(self.picker.path() or ""))[1].lower()
        return extension in documents.SUPPORTED

    def _fill_all(self, keep=None):
        choices = self.engine.translate_languages()
        codes = [c for _k, c in choices]
        # الاتجاه من القالب وبس: صفحة الترجمة مش بتحفظ زوج تاني ممكن يخالفه
        src, dst = langs.translate_pair(self.settings, codes)
        src = (keep or {}).get("src") or src
        dst = (keep or {}).get("dst") or dst
        eng = (keep or {}).get("engine") or self.settings.get("translate_engine") or self.engine.default_engine()
        _fill(self.from_box, choices, src)
        _fill(self.to_box, choices, dst)
        _fill(self.engine_box, self.engine.translate_engines(self.settings), eng)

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
        self.download_btn.setText(tr("download_model"))
        self.start_btn.setText(tr("translate_start"))
        self.keep_edited_box.setText(tr("translate_edited_too"))
        self.keep_edited_box.setToolTip(tr("translate_edited_too_tip"))
        self.cancel_btn.setText(tr("cancel"))
        self.go_burn_btn.setText(tr("go_burn"))
        self.open_btn.setText(tr("open_file"))
        self._fill_all(keep)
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
                self.download_btn, self.use_last_btn, self.keep_edited_box]

    def can_start(self):
        return bool(self.picker.path())

    _REASON_KEYS = {"no_route": "engine_no_route",
                    "online_off": "engine_online_off",
                    "key_missing": "engine_key_missing",
                    "key_vault_failed": "engine_key_vault_failed",
                    "keyed": "engine_keyed",
                    "online": "engine_online"}

    def _engine_reason(self, src="", dst="", name=""):
        """السبب أو الإفصاح اللي بيتكتب جنب المحرك المختار، أو "" لو مفيش.

        الكود بييجي من المحرك (engine_note) والنص من هنا، عشان السبب يبقى
        واحد في المكانين: جنب الاختيار وقبل التشغيل.
        """
        src = src or self.from_box.currentData()
        dst = dst or self.to_box.currentData()
        name = name or self.engine_box.currentData()
        ask = getattr(self.engine, "engine_note", None)
        if not callable(ask):
            return ""
        try:
            code = ask(name, self.settings, src, dst)
        except Exception:
            self.engine.log_exception("engine_note failed")
            return ""
        key = self._REASON_KEYS.get(str(code or ""))
        if not key:
            return ""
        text = tr(key)
        if "%s" in text:
            # الرسالة بتسمّي الزوج بدل ما تقول «فيه مشكلة» (قرار: رسالة واحدة
            # لكل حالة، وجواها اللي main كان بيقوله في رسالة تانية)
            text = text % (src, dst)
        return text

    def _engine_blocker_text(self, src="", dst="", name=""):
        """نص الرفض بس (مش إفصاح)، أو "" لو المحرك قادر يشتغل."""
        ask = getattr(self.engine, "engine_blocker", None)
        if not callable(ask):
            return ""
        try:
            code = ask(name or self.engine_box.currentData(), self.settings,
                       src or self.from_box.currentData(), dst or self.to_box.currentData())
        except Exception:
            self.engine.log_exception("engine_blocker failed")
            return ""
        key = self._REASON_KEYS.get(str(code or ""))
        if not key:
            return ""
        text = tr(key)
        if "%s" in text:
            # الرسالة بتسمّي الزوج بدل ما تقول «فيه مشكلة» (قرار: رسالة واحدة
            # لكل حالة، وجواها اللي main كان بيقوله في رسالة تانية)
            text = text % (src, dst)
        return text

    def _after_change(self):
        self.use_last_btn.setVisible(bool(getattr(self, "_last_offer", "")) and not self.picker.path())
        src, dst, name = self.from_box.currentData(), self.to_box.currentData(), self.engine_box.currentData()
        self.missing = []
        self.download_btn.hide()
        reason = self._engine_reason(src, dst, name)
        if reason:
            # السبب الأول والأهم: المحرك ده مش قادر يشتغل، أو بيطلع حاجة برة
            self.note.setText(reason)
            if name == "argos" and src and dst and src != dst:
                try:
                    self.missing = self.engine.translate_missing(src, dst)
                except Exception:
                    self.engine.log_exception("translate_missing failed")
                    self.missing = []
                if self.missing:
                    self.download_btn.show()
            self._show_edits()
            if not self.busy:
                self._sync()
            return
        if name == "argos":
            if src and dst and src != dst:
                try:
                    # مفيش طريق للزوج حاجة تانية خالص من «مفيش حزمة ناقصة»:
                    # القايمة الفاضية كانت بتتقري «جاهز»، والمستخدم يكتشف
                    # بعد التشغيل إن الأنجن مالوش طريق.
                    if not self.engine.translate_has_route(src, dst):
                        self.missing = []
                        self.note.setText(tr("no_route") % (src, dst))
                        self.download_btn.hide()
                        return
                    self.missing = self.engine.translate_missing(src, dst)
                except Exception:
                    self.engine.log_exception("translate_missing failed")
                    self.missing = []
                if self.missing:
                    self.note.setText(tr("model_needed") % int(self.engine.translate_model_mb(self.missing)))
                    self.download_btn.show()
                else:
                    self.note.setText(tr("model_ready"))
            else:
                self.note.setText("")
        elif name == "auto":
            # السلسلة محلية بالكامل: Hy-MT3 ثم Argos. مفيش تحويل أونلاين خالص،
            # ولو مفيش محرك محلي جاهز الترجمة بتفشل برسالة واضحة.
            self.note.setText(tr("auto_note"))
        elif name and self.engine.online_engine(name):
            # المحرك الأونلاين موجود في القايمة دايماً. اللي بيتغيّر إنه مش قادر
            # يشتغل، والسبب (أو الإفصاح عن اللي بيطلع من الجهاز) بيتكتب جنبه
            # هنا بدل ما الاختيار يختفي من القايمة.
            try:
                note_key = str(self.engine.engine_note(name, self.settings) or "")
            except Exception:
                self.engine.log_exception("engine_note failed")
                note_key = "online"
            self.note.setText(tr(ENGINE_NOTES.get(note_key, "online_note")))
        else:
            self.note.setText("")
        # وضع النص بيقول نفسه صريح، مش يبان كأنه ترجمة ضاعت توقيتاتها
        text_mode = self.text_mode()
        self.text_note.setVisible(text_mode)
        if text_mode:
            self.text_note.setText(tr("text_mode_note"))
        self._show_edits()
        if not self.busy:
            self._sync()

    def _edited_document(self):
        """الترجمة القديمة المعدّلة لنفس الملف ونفس اللغة الهدف، لو موجودة.

        الملف الجانبي (editor_document) هو اللي بيقول إن الملف ده فيه سطور
        المستخدم كتبها بإيده، ومين الملف الأصلي اللي اترجمت منه.
        """
        path = self.picker.path()
        dst = self.to_box.currentData()
        if not path or not dst:
            return "", None
        try:
            folder = self.engine.output_dir()
        except Exception:
            return "", None
        try:
            found = editor_document.find_document(folder, path, dst)
        except Exception:
            self.engine.log_exception("could not look for an edited translation")
            return "", None
        if not found:
            return "", None
        try:
            document = editor_document.attach(found, self.engine.read_subs(found))
        except Exception:
            self.engine.log_exception("could not read the edited translation")
            return "", None
        if not document.protected():
            return "", None
        return found, document

    def _show_edits(self):
        """قبل التشغيل: المستخدم يعرف إن فيه ملف معدّل هيتحمى."""
        found, document = self._edited_document()
        self.keep_edited_box.setVisible(bool(found))
        if found:
            self.edit_note.setText(tr("translate_keep_edits") % (os.path.basename(found),
                                                                len(document.protected())))
        else:
            self.edit_note.setText("")

    def _remember(self):
        """بتحفظ المحرك بس. الزوج مكانه القالب، فمفيش نسخة تانية تتفرّق عنه.

        لو المستخدم غيّر الزوج هنا، التغيير بيسري على التشغيل ده زي ما هو في
        القايمة، وبيتحسب من القالب تاني المرة الجاية.
        """
        self.settings["translate_engine"] = self.engine_box.currentData()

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
        blocker = self._engine_blocker_text(src, dst, name)
        if blocker:
            # نفس الجملة اللي جنب الاختيار: مفيش سببين لحالة واحدة
            self.status.setText(blocker)
            self.note.setText(blocker)
            return
        if name == "argos" and self.missing:
            self.status.setText(tr("need_model"))
            return
        # المحرك اللي مش قادر يشتغل بيترفض هنا، قبل قراءة الملف وقبل أي شغل:
        # النص اللي جنب القايمة هو نفسه اللي بيتقال في الحالة، فما فيش سببين
        # مختلفين لنفس الحالة.
        try:
            blocker = str(self.engine.engine_blocker(name, self.settings) or "")
        except Exception:
            self.engine.log_exception("engine_blocker failed at start")
            blocker = ""
        if blocker:
            reason = tr(ENGINE_NOTES.get(blocker, "online_note"))
            self.note.setText(reason)
            self.status.setText(reason)
            return
        self._remember()
        self.engine.configure_keys(self.settings)
        self.engine.save_settings(self.settings)
        if self.text_mode():
            # وضع النص: مفيش توقيتات، فمفيش حماية تعديلات ومفيش حرق
            self._begin("text", tr("text_translating"))

            def text_work(ctx):
                def report(done, total):
                    ctx.progress(int(100 * done / max(1, total)))

                if self.document_mode():
                    target, count = self.engine.translate_document(path, src, dst, name,
                                                                  report, ctx.cancel)
                else:
                    target, count = self.engine.translate_text_file(path, src, dst, name,
                                                                    report, ctx.cancel)
                return target, count, None, None

            self.runner.start(text_work,
                              on_error=lambda error: self.engine.friendly_engine_error(name, error))
            return
        # القرار بيتقرا هنا (خيط الواجهة) قبل ما الشغل يبدأ في خيط تاني
        found, document = self._edited_document()
        self._merge_document = document
        self._translate_edited = bool(self.keep_edited_box.isChecked())
        self._begin("translate", tr("translating"))
        if document is not None:
            self.status.setText(tr("translate_keep_edits") % (os.path.basename(found),
                                                             len(document.protected())))

        def work(ctx):
            def progress(step, steps, done, total):
                ctx.progress(int(100 * (step + done / float(max(1, total))) / max(1, steps)))
            glossary = self.engine.parse_glossary(self.settings.get("glossary_text"))
            corrections = self.engine.parse_corrections(self.settings.get("corrections_text"))
            # المحرك بيرجّع كمان عدد السطور المحجوبة: سطر محتاج تصليح، مش فشل
            target, count, blocked = self.engine.translate_file(
                path, src, dst, name, progress, ctx.cancel,
                glossary=glossary, corrections=corrections,
                quality=bool(self.settings.get("reading_pass")))
            merged = self._merge_edits(target, count, path, dst)
            return tuple(merged) + (blocked,)

        self.runner.start(work, on_error=lambda error: self.engine.friendly_engine_error(name, error))

    def download_model(self):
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
        if self._mode == "text":
            target, count = value[0], value[1]
            self.last_output = target
            self._show_result(tr("text_translate_done") % (count, os.path.basename(target)), ok=True)
            # مفيش توقيتات، فمفيش حرق: زرار الحرق مش بيظهر في وضع النص
            self.go_burn_btn.hide()
            self.open_btn.show()
            self.translated.emit(target)
            return
        # أربعة من _merge_edits، وخامس لو المحرك رجّع عدد المحجوب
        target, count, merged, report = value[:4]
        self._blocked_cues = int(value[4]) if len(value) > 4 else 0
        self.last_output = target
        lines = [tr("translate_done") % count + "\n" + os.path.basename(target)]
        if getattr(self, "_blocked_cues", 0):
            # سطر محتاج تصليح، مش ملف فشل: العدد والخطوة اللي بعدها
            lines.append(tr("translate_blocked_cues") % self._blocked_cues)
        lines.extend(self._merge_lines(report))
        self._show_result("\n".join(lines), ok=True)
        self.go_burn_btn.show()
        self.open_btn.show()
        self.translated.emit(target)

    def _merge_lines(self, report):
        """جملة صريحة عن اللي حصل لتعديلات المستخدم: محفوظة، قديمة، أو مش قادرين نطابق."""
        if report is None:
            return []
        if not report.aligned:
            return [tr("translate_merge_unaligned")]
        lines = []
        if report.kept or report.refreshed or report.stale:
            lines.append(tr("translate_merge_report") % (report.kept, report.refreshed, report.stale))
        if report.translated:
            lines.append(tr("translate_merge_translated") % report.translated)
        if report.stale:
            lines.append(tr("translate_merge_stale"))
        if report.unverified:
            lines.append(tr("translate_merge_unverified") % report.unverified)
        return lines

    def _merge_edits(self, machine, count, source, dst):
        """بيدمج ترجمة المحرك الجديدة مع تعديلات المستخدم في نفس الملف.

        بيشتغل في خيط الشغل (ملفات، مش واجهة). بيرجّع (المسار، عدد السطور،
        الملف المدموج أو ""، تقرير الدمج أو None).
        """
        document = self._merge_document
        if document is None:
            # أول ترجمة للملف ده: بنسجّل الأصل والمصدر، عشان التشغيل الجاي يعرف
            # إيه اللي من حق المحرك يحدّثه وإيه اللي المستخدم عدّله.
            self._record_provenance(machine, source, dst)
            return machine, count, "", None
        try:
            machine_rows = self.engine.read_subs(machine)
            source_rows = self.engine.read_subs(source)
        except Exception:
            self.engine.log_exception("could not read the translation before merging")
            return machine, count, "", None
        report = editor_document.merge_translation(
            document, machine_rows, source_rows,
            write=lambda rows: self.engine.save_subs(document.target_file, rows),
            translate_edited=self._translate_edited,
            source_file=source, target_lang=dst)
        if not report.aligned:
            # مش بنخمّن مين يقابل مين: ملف المستخدم زي ما هو، والترجمة الجديدة
            # بتفضل في ملف لوحدها، والمستخدم بيتقال له كده.
            return machine, count, "", report
        merged = document.target_file
        self._carry_blocks(machine, document)
        if os.path.abspath(str(merged)) != os.path.abspath(str(machine)):
            try:
                os.remove(machine)      # نسخة المحرك الخام اتدمجت، مالهاش لازمة
            except OSError:
                pass
        return merged, len(document), merged, report

    def _carry_blocks(self, machine, document):
        """حجب الترجمة الجديدة بيسافر للمستند المدموج، على سطور المحرك بس.

        من غير كده إعادة الترجمة بتمسح حكم البوابة: المستند القديم مالوش فكرة
        عن السطور اللي الترجمة الجديدة فشلت فيها، فالسطر كان هيطلع للنار بنص
        مش مقروء. سطور المستخدم ما بتتحجبش من ملف ترجمة تاني: النص اللي هو
        شايفه هو اللي بيتحرق.
        """
        try:
            fresh = editor_document.load_sidecar(machine)
            if fresh is None or len(fresh.cues) != len(document.cues):
                return
            wanted = set(fresh.blocked())
            for index, cue in enumerate(document.cues):
                if cue.origin == editor_document.MACHINE:
                    cue.blocked = index in wanted
            editor_document.save_sidecar(document, document.target_file)
        except Exception:
            self.engine.log_exception("could not carry the blocked set into the merged file")

    def _record_provenance(self, target, source, dst):
        """بيسجّل مين كتب كل سطر في ترجمة جديدة (كلها محرك لحد دلوقتي)."""
        try:
            rows = self.engine.read_subs(target)
            source_rows = self.engine.read_subs(source)
        except Exception:
            return
        document = editor_document.record_translation(
            rows, source_rows, source_file=source, target_lang=dst, target_file=target)
        editor_document.save_sidecar(document, target)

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
        # الخيار مش إعداد ثابت: كل تشغيل بيبدأ من «التعديلات محمية»
        self.keep_edited_box.setChecked(False)
        self._merge_document = None
        self._after_change()


class BurnPage(_ToolPage):
    def __init__(self, engine, settings):
        super().__init__(engine, settings)
        self.last_output = ""

        self.in_card, il = card()
        self.video_title, self.srt_title = label("", "H2"), label("", "H2")
        self.video_picker = PathPicker(tuple(engine.INPUT_EXTS))
        self.srt_picker = SubtitlePathPicker(SUBTITLE_FORMATS)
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
        # الخرج الرأسي وقوالبه مقفولين لحد قرار الفتح: الصف نفسه مش بيتحط
        # في الصفحة، فمفيش قايمة قوالب يوصلهاش المستخدم من الكيبورد ولا
        # من تخطيط محفوظ. الودجت موجود في الشجرة، والمكان اللي بيتعرض فيه لأ.
        self.presets_offered = frozen.enabled("vertical_output")
        if self.presets_offered:
            sl.addLayout(self.preset_row)
        self.crop_warning = label("", "Muted", wrap=True)
        self.crop_warning.hide()
        self.run_card.layout().insertWidget(0, self.crop_warning)
        self._vertical_platform = ""
        self._horizontal_style = None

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
        self.line_label = label()
        self.line_box = SliderField(8, 32)
        self.line_label.hide()
        self.line_box.hide()
        grid.addWidget(self.line_label, len(rows), 0)
        grid.addWidget(self.line_box, len(rows), 1)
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
        # فحص التسليم: بيتشغّل تلقائيًا بعد كل حرق، والزرار بيعيده لو المستخدم
        # عدّل الترجمة بعد الحرق.
        self.check_btn = button("")
        self.check_btn.clicked.connect(self.check_delivery)
        self.check_btn.hide()
        self.result_row.insertWidget(2, self.check_btn)
        self._last_burn = None
        self._vertical_delivery = None
        self.finish_layout()

        s = settings
        self.size_box.setValue(int(s.get("font_size", 22) or 22))
        self.outline_box.setValue(int(s.get("outline", DEFAULT_OUTLINE)
                                      if s.get("outline") is not None else DEFAULT_OUTLINE))
        self._fill_style(s.get("font_color", "White"), s.get("position", "Bottom"), s.get("font_name", ""))
        for widget in (self.size_box, self.outline_box, self.line_box):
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
        self.line_label.setText(tr("vertical_line_length"))
        self.line_label.setToolTip(tr("vertical_line_length_help"))
        self.line_box.setToolTip(tr("vertical_line_length_help"))
        self.crop_warning.setText(tr("vertical_crop_warning"))
        self._show_output_mode()
        self.cancel_btn.setText(tr("cancel"))
        self.open_dir_btn.setText(tr("open_folder"))
        self.open_btn.setText(tr("open_file"))
        self.check_btn.setText(tr("dc_check_btn"))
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
                self.preset_save_btn, self.preset_delete_btn, self.line_box]

    def _sync(self):
        super()._sync()
        if self._vertical_platform:
            key = self.preset_box.currentData()
            self.preset_delete_btn.setEnabled(not self.busy and key in self._custom_vertical_keys())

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
        layout = (vertical_output.caption_layout(self.current_style())
                  if self._vertical_platform else None)
        self.preview.set_style(self.size_box.value(), hex_color, self.pos_box.currentData() or "Bottom",
                               self.outline_box.value(), self._family(),
                               tr("vertical_preview_sample" if layout else "preview_text"),
                               vertical=layout)

    # ---- القوالب ----
    def _presets(self):
        return dict(self.settings.get("presets") or {})

    def _vertical_presets(self):
        return {name: style for name, style in (self.settings.get("vertical_presets") or {}).items()
                if isinstance(style, dict) and style.get("vertical_platform") in vertical_output.PLATFORMS}

    def _custom_vertical_keys(self):
        return {("custom_vertical", name): style for name, style in self._vertical_presets().items()}

    def _preset_index(self, key):
        # QVariant's matching does not compare Python tuple values, even
        # though itemData returns them intact. Keep tuple keys to avoid any
        # collision with names stored by the horizontal/Tk preset picker.
        if isinstance(key, tuple):
            return next((i for i in range(self.preset_box.count())
                         if self.preset_box.itemData(i) == key), -1)
        return self.preset_box.findData(key)

    def _fill_presets(self, select=""):
        names = sorted(self._presets().keys())
        custom = self._custom_vertical_keys()
        self.preset_box.blockSignals(True)
        self.preset_box.clear()
        self.preset_box.addItem(tr("preset_none"), "")
        for name in names:
            self.preset_box.addItem(name, name)
        self.preset_box.insertSeparator(self.preset_box.count())
        if frozen.enabled("vertical_output"):
            for key, platform in vertical_output.PLATFORMS.items():
                self.preset_box.addItem(tr("vertical_preset") % platform.name, ("vertical", key))
            for key in sorted(custom):
                self.preset_box.addItem(tr("vertical_preset") % key[1], key)
        index = self._preset_index(select) if select else 0
        self.preset_box.setCurrentIndex(max(0, index))
        self.preset_box.blockSignals(False)
        self.preset_delete_btn.setEnabled(bool(select) and (select in names or select in custom))

    def current_style(self):
        style = {"font_size": self.size_box.value(),
                 "font_color": self.color_box.currentData(),
                 "position": self.pos_box.currentData(),
                 "outline": self.outline_box.value(),
                 "font_name": self.font_box.currentData() or ""}
        if self._vertical_platform:
            style.update(vertical_platform=self._vertical_platform, line_length=self.line_box.value())
        return style

    def _save_style(self):
        style = self.current_style()
        s = self.settings
        s["font_size"], s["outline"] = style["font_size"], style["outline"]
        s["font_color"], s["position"] = style["font_color"], style["position"]
        s["font_name"] = style["font_name"]
        self.engine.save_settings(s)

    def _set_style(self, style):
        self.size_box.setValue(int(style.get("font_size", 22) or 22))
        outline = style.get("outline", DEFAULT_OUTLINE)
        self.outline_box.setValue(int(DEFAULT_OUTLINE if outline is None else outline))
        self._fill_style(style.get("font_color", "White"), style.get("position", "Bottom"),
                         style.get("font_name", ""))
        self._update_preview()

    def _show_output_mode(self):
        is_vertical = bool(self._vertical_platform)
        for widget in (self.crop_warning, self.line_label, self.line_box):
            widget.setVisible(is_vertical)
        self.preview_title.setText(tr("vertical_preview_label" if is_vertical else "preview"))
        self.start_btn.setText(tr("vertical_export" if is_vertical else "burn_start"))

    def apply_preset(self):
        key = self.preset_box.currentData()
        if key is None:
            return
        if isinstance(key, tuple) and key[0] == "vertical":
            style = vertical_output.preset(key[1])
        else:
            style = self._custom_vertical_keys().get(key)
        if style:
            if not self._vertical_platform:
                self._horizontal_style = self.current_style()
            self._vertical_platform = style["vertical_platform"]
            self.line_box.setValue(style["line_length"])
            self._set_style(style)
            self._show_output_mode()
            self.preset_delete_btn.setEnabled(key in self._custom_vertical_keys())
            return
        if self._vertical_platform:
            self._vertical_platform = ""
            self._set_style(self._horizontal_style)
            self._horizontal_style = None
            self._show_output_mode()
        presets = self._presets()
        if key in presets:
            self._set_style(presets[key])
            self._save_style()
        self.preset_delete_btn.setEnabled(key in presets)

    def save_preset(self):
        if self.busy:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, tr("preset"), tr("preset_name"))
        name = str(name or "").strip()
        if not ok or not name:
            return
        if self._vertical_platform:
            presets = self._vertical_presets()
            presets[name] = self.current_style()
            self.settings["vertical_presets"] = presets
            key = ("custom_vertical", name)
        else:
            presets = self._presets()
            presets[name] = self.current_style()
            self.settings["presets"] = presets
            key = name
        self.engine.save_settings(self.settings)
        self._fill_presets(key)
        self.status.setText(tr("preset_saved"))

    def delete_preset(self):
        if self.busy:
            return
        key = self.preset_box.currentData()
        if key in self._custom_vertical_keys():
            presets = self._vertical_presets()
            presets.pop(key[1])
            self.settings["vertical_presets"] = presets
            self._fill_presets(("vertical", self._vertical_platform))
            self.apply_preset()
        elif key in self._presets():
            presets = self._presets()
            presets.pop(key)
            self.settings["presets"] = presets
            self._fill_presets("")
        else:
            return
        self.engine.save_settings(self.settings)
        self.status.setText(tr("preset_deleted"))

    def current_burn(self):
        """الستايل والمكان اللي «ابدأ الحرق» بيستخدمهم دلوقتي.

        المحرر بيسأل الدالة دي عشان معاينة الكادر تبقى بنفس الستايل اللي
        هيتحرق فعلًا، مش ستايل محفوظ من مرة قديمة في الإعدادات.
        """
        # The editor preview remains a source-frame preview. The social
        # layout preview is on this page; don't leak its style into the editor.
        selected = self._horizontal_style if self._vertical_platform else self.current_style()
        font = selected["font_name"]
        if not font:
            path = self.srt_picker.path()
            font = self.engine.font_for_srt(path) if path else "Segoe UI"
        position = selected["position"] or "Bottom"
        style = self.engine.burn_style(selected["font_size"], selected["font_color"], position,
                                       selected["outline"], font)
        return {"style": style, "top": str(position).lower() == "top"}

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
        if self._vertical_platform:
            self._start_vertical(video, srt)
            return
        burn = self.current_burn()
        style, top = burn["style"], burn["top"]
        self._save_style()
        self._begin("burn", tr("burn_running"), busy_bar=True)

        self._last_burn = (video, srt, style, top)

        def work(ctx):
            job = self.engine.new_job()
            job["cancel"] = ctx.cancel
            target = self.engine.burn(video, srt, job, ctx.status, style, top)
            ctx.status(tr("dc_checking"))
            return target, self._delivery(target, srt, style, top)

        self.runner.start(work, on_error=lambda error: self.engine.friendly_error(error))

    def _start_vertical(self, video, srt):
        style = self.current_style()
        style["font_name"] = self._family()
        self._begin("vertical", tr("vertical_checking_layout"), busy_bar=True)

        def work(ctx):
            job = self.engine.new_job()
            job["cancel"] = ctx.cancel
            target, rows, measured = self.engine.burn_vertical(video, srt, job, ctx.status, style)
            ctx.status(tr("dc_checking"))
            details = (srt, style, rows, measured)
            return target, self._vertical_report(target, *details), details

        def show_error(error):
            key = "vertical_not_started" if isinstance(error, vertical_output.CaptionFitError) else "burn_failed"
            return tr(key) % self.engine.friendly_error(error)

        self.runner.start(work, on_error=show_error)

    def _vertical_report(self, target, srt, style, rows, measured):
        # The glyph probe uses a compact test canvas, not the 1920px ASS style.
        glyph_style = self.engine.burn_style(22, "White", "Bottom", 2, style["font_name"])
        return self._delivery(target, srt, glyph_style, False, rendered_rows=rows,
                              preset=style, measured=measured)

    def _on_result(self, value):
        if self._mode == "check":
            self._show_report(value)
            return
        if self._mode == "vertical":
            target, report, self._vertical_delivery = value
        else:
            target, report = value if isinstance(value, tuple) else (value, None)
            self._vertical_delivery = None
        self.last_output = target
        lines = [tr("burn_done") + "\n" + os.path.basename(target)]
        lines.extend(self._report_lines(report))
        self._show_result("\n".join(lines),
                          ok=bool(report and report.get("verdict") == delivery_qa.VERDICT_PASS))
        for widget in (self.open_dir_btn, self.open_btn, self.check_btn):
            widget.show()

    # ---- فحص التسليم ----
    def check_delivery(self):
        """إعادة الفحص على آخر ملف محروق (بعد تعديل الترجمة مثلًا)."""
        if self.busy or self.locked or not (self._last_burn or self._vertical_delivery):
            return
        burned = self.last_output
        if not burned or not os.path.isfile(burned):
            self._show_result(tr("dc_note_missing_file"), ok=False)
            return
        self._begin("check", tr("dc_checking"), busy_bar=True)

        def work(ctx):
            if self._vertical_delivery:
                return self._vertical_report(burned, *self._vertical_delivery)
            _video, srt, style, top = self._last_burn
            return self._delivery(burned, srt, style, top)

        self.runner.start(work, on_error=lambda error: str(error)[:200])

    def _delivery(self, burned, srt, style, top, *, rendered_rows=None, preset=None, measured=None):
        """الفحص نفسه. بيشتغل في خيط الشغل، وما بيرفعش استثناء للواجهة.

        أي عطل في الفحص نفسه بيطلع «ما اتأكدش» مش «عدّى»: الفحص اللي مش قادر
        يشتغل مش دليل على إن الملف سليم.
        """
        try:
            family = self.engine.current_family(self.settings, srt)
        except Exception:
            family = "arabic"
        try:
            profile = langs.delivery_profile(family)
            # التخطيط اللي الملف اتحرق بيه هو نفسه اللي بيتفحص بيه: عدد السطور
            # وعرض السطر وسرعة القراءة بتيجي منه، مش من نسخة تانية هنا.
            layout = (vertical_output.caption_layout(preset, family) if preset
                      else langs.caption_layout(family))
            options = {}
            if rendered_rows is not None:
                options["rendered_rows"] = rendered_rows
                options["rendered_rails"] = (layout.left, vertical_output.WIDTH - layout.right, measured)
            return delivery_qa.check_delivery(burned, srt, profile=profile, layout=layout,
                                              top=top, style=style, **options)
        except Exception as error:
            try:
                self.engine.log_exception("delivery check failed")
            except Exception:
                pass
            return {"verdict": delivery_qa.VERDICT_UNVERIFIED, "checks": [],
                    "cues": 0, "error": str(error)[:200]}

    def _show_report(self, report):
        self._show_result("\n".join(self._report_lines(report)),
                          ok=bool(report and report.get("verdict") == delivery_qa.VERDICT_PASS))

    def _report_lines(self, report):
        """سطور التقرير اللي المستخدم بيقراها: الحكم، وبعده كل فحص بنتيجته."""
        if not report:
            return []
        lines = [tr("dc_verdict_%s" % str(report.get("verdict") or "unverified"))]
        if report.get("error"):
            lines.append(tr("dc_unverified") % str(report["error"]))
        checks = list(report.get("checks") or [])
        order = {delivery_qa.FAIL: 0, delivery_qa.UNVERIFIED: 1,
                 delivery_qa.PASS: 2, delivery_qa.SKIPPED: 3}
        checks.sort(key=lambda check: order.get(check.get("status"), 4))
        for check in checks:
            title = self._label("dc_%s" % check.get("id"))
            lines.append("• %s: %s" % (title, self._check_text(check)))
        return lines

    def _check_text(self, check):
        status = check.get("status")
        count = int(check.get("count") or 0)
        cues = self._cues(check.get("cues") or [])
        limit = check.get("limit")
        value = check.get("value")
        if status == delivery_qa.SKIPPED:
            return tr("dc_skipped")
        if status == delivery_qa.UNVERIFIED:
            return tr("dc_unverified") % self._note(check.get("note"))
        if status == delivery_qa.FAIL:
            if check.get("note") == "tidied":
                # فاصل من ترتيب التطبيق نفسه: معلومة، مش طلب تعديل
                return tr("dc_gap_by_design") % (count, cues)
            if limit is not None and value is not None:
                return tr("dc_fail_over") % (count, self._number(value),
                                             self._number(limit), cues)
            return tr("dc_fail_cues") % (count, cues)
        if limit is not None and value is not None:
            return tr("dc_pass_over") % (self._number(value), self._number(limit))
        return tr("dc_ok")

    def _cues(self, numbers):
        shown = [str(number) for number in numbers[:12]]
        if len(numbers) > len(shown):
            shown.append(tr("dc_more") % (len(numbers) - len(shown)))
        return ", ".join(shown) or "-"

    @staticmethod
    def _number(value):
        if isinstance(value, float):
            return ("%.2f" % value).rstrip("0").rstrip(".")
        return str(value)

    @staticmethod
    def _label(key):
        try:
            return tr(key)
        except KeyError:
            return key

    def _note(self, note):
        return self._label("dc_note_%s" % (note or "unknown"))

    def _on_failed(self, message):
        if self._mode != "vertical":
            self._show_result(tr("burn_failed") % message, ok=False)
            return
        self._show_result(message, ok=False)
        # On a refused export there is no new file to reveal or recheck. Keep
        # the reason in one place, and leave the crop warning by the action.
        self.status.clear()
        for widget in (self.open_dir_btn, self.open_btn, self.check_btn):
            widget.hide()
