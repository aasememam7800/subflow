# -*- coding: utf-8 -*-
"""نافذة «قبل البدء»: بديل خطوة «التالي» في المعالج القديم.

مش خطوة في ويزارد: جدول قصير بالملفات ومدتها ولغتها والوقت المتوقع لكل ملف،
والإجمالي في العنوان، والوقت المتوقع للدفعة في الفوتر، ووضع الدفعة، وقالب
العميل كله جوّه نفس النافذة. الضغط على «ابدأ النسخ» هو اللي بيقفلها.
"""
import os

import i18n

from PySide6 import QtCore, QtGui, QtWidgets

from . import bidi
from .state import (MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE, MODE_TRANSLATE,
                    MODE_TRANSCRIBE_TRANSLATE_BURN, MIXED_SOURCE)
from .strings import tr
from .widgets import button, label

MODES = (MODE_TRANSCRIBE, MODE_TRANSCRIBE_TRANSLATE, MODE_TRANSCRIBE_TRANSLATE_BURN,
         MODE_TRANSLATE)


class ModeRow(QtWidgets.QWidget):
    """وضع الدفعة: تلات حالات، وشرح صغير بيقول ليه فرع الترجمة مقفول."""

    changed = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = MODE_TRANSCRIBE
        self.blocked_reason = ""
        # الأوضاع في سطر، والشرح تحتها مش جنبها: الشرح الملفوف جنب الشيبس كان
        # بياخد عمود ضيق (١٣٠ بكسل عرض و٣٤٢ طول عند ١٤٠٪) وبيزوّد ارتفاع
        # السطر، والشيبس نفسها بتتقصّ لأنها بتتقسم معاه على نفس العرض.
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.title = label("", "Hint")
        self.buttons = {}
        row.addWidget(self.title)
        for key in MODES:
            chip = QtWidgets.QPushButton()
            chip.setObjectName("ModeChip")
            chip.setCheckable(True)
            chip.setCursor(QtCore.Qt.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, k=key: self.select(k))
            row.addWidget(chip)
            self.buttons[key] = chip
        row.addStretch(1)
        layout.addLayout(row)
        self.hint = label("", "Hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.buttons[MODE_TRANSCRIBE].setChecked(True)

    def select(self, mode):
        if mode in self.buttons and not self.buttons[mode].isEnabled():
            return
        self.mode = mode
        for key, chip in self.buttons.items():
            chip.setChecked(key == mode)
        self._refresh_hint()
        self.changed.emit(mode)

    def retranslate(self):
        self.title.setText(tr("batch_mode"))
        self.buttons[MODE_TRANSCRIBE].setText(tr("mode_transcribe"))
        self.buttons[MODE_TRANSCRIBE_TRANSLATE].setText(tr("mode_transcribe_translate"))
        self.buttons[MODE_TRANSCRIBE_TRANSLATE_BURN].setText(tr("mode_transcribe_translate_burn"))
        self.buttons[MODE_TRANSLATE].setText(tr("mode_translate"))
        self._refresh_hint()

    def _refresh_hint(self):
        """الشرح تحت الشيبس بيتغيّر مع الوضع: مقفول، نسخ فقط، ولا محركات مجانية."""
        if self.blocked_reason:
            self.hint.setText(self.blocked_reason)
        elif self.mode == MODE_TRANSCRIBE:
            self.hint.setText(tr("mode_note_copy_only"))
        else:
            self.hint.setText(tr("mode_note_free"))

    def set_blocked(self, reason):
        """فرع الترجمة مقفول (عربي ← عربي): الشيبس بتتقفل والسبب بيظهر."""
        self.blocked_reason = reason
        for key in (MODE_TRANSCRIBE_TRANSLATE, MODE_TRANSCRIBE_TRANSLATE_BURN, MODE_TRANSLATE):
            self.buttons[key].setEnabled(not reason)
        if reason and self.mode != MODE_TRANSCRIBE:
            self.select(MODE_TRANSCRIBE)
        self.retranslate()


class PresetCard(QtWidgets.QFrame):
    """قالب العميل في نفس النافذة: الاسم، زوج اللغات، المحرك، الإخراج، التسمية."""

    changed = QtCore.Signal()
    musicRequested = QtCore.Signal()
    downloadRequested = QtCore.Signal(list)

    def __init__(self, batch, parent=None):
        super().__init__(parent)
        self.batch = batch
        self.setObjectName("BurnCard")
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 10)
        root.setSpacing(6)

        head = QtWidgets.QHBoxLayout()
        self.title = label("", "DetailTitle")
        self.badge = label("", "Hint")
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(self.badge)
        root.addLayout(head)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        self.name_label = label("", "BurnLabel")
        self.pair_label = label("", "BurnLabel")
        self.engine_label = label("", "BurnLabel")
        self.out_label = label("", "BurnLabel")
        self.naming_label = label("", "BurnLabel")
        self.style_label = label("", "BurnLabel")

        self.name = QtWidgets.QLineEdit()
        self.name.setObjectName("Field")
        self.src = QtWidgets.QComboBox()
        self.src.setObjectName("Small")
        self.dst = QtWidgets.QComboBox()
        self.dst.setObjectName("Small")
        self.engine = QtWidgets.QComboBox()
        self.engine.setObjectName("Small")
        self.out = QtWidgets.QLineEdit()
        self.out.setObjectName("Field")
        self.naming = QtWidgets.QLineEdit()
        self.naming.setObjectName("Field")
        self.style = QtWidgets.QComboBox()
        self.style.setObjectName("Small")
        self.device_label = label("", "BurnLabel")
        self.device = QtWidgets.QComboBox()
        self.device.setObjectName("Small")
        self.music_btn = button("", "Mini")
        self.music_btn.clicked.connect(self.musicRequested.emit)
        self.download_btn = button("", "Mini")
        self.download_btn.hide()
        self.download_btn.clicked.connect(self._ask_download)
        # جودة التفريغ: كانت في الصفحة القديمة وضاعت في الشل، والشرح اللي
        # جنبها (quality_note) كذلك. الاتنين راجعين هنا.
        self.quality_label = label("", "BurnLabel")
        self.quality = QtWidgets.QComboBox()
        self.quality.setObjectName("Small")
        self.quality.currentIndexChanged.connect(lambda _i: self._quality_changed())
        self.quality_note = label("", "Hint", wrap=True)
        # بيتلفّ: الجملة اللي بتقول إن الكارت مش موجود أطول من عمودها، وكانت
        # بتتقصّ عند كل المقاسات ("No usable NVIDIA GPU on tr…")
        self.device_hint = label("", "Hint", wrap=True)
        self.device.currentIndexChanged.connect(lambda _i: self._device_changed())
        for box in (self.src, self.dst, self.engine):
            box.currentIndexChanged.connect(lambda _i: self._refresh_engine_reason())
        self.src.currentIndexChanged.connect(self._source_chosen)

        for box in (self.name, self.out, self.naming):
            box.editingFinished.connect(self._collect)

        pair = QtWidgets.QHBoxLayout()
        pair.setSpacing(6)
        self.arrow = label("", "Hint")
        pair.addWidget(self.src, 1)
        pair.addWidget(self.arrow)
        pair.addWidget(self.dst, 1)
        pair_widget = QtWidgets.QWidget()
        pair_widget.setLayout(pair)
        pair.setContentsMargins(0, 0, 0, 0)

        engine_row = QtWidgets.QHBoxLayout()
        engine_row.setSpacing(6)
        self.local_chip = QtWidgets.QPushButton()
        self.local_chip.setObjectName("Toggle")
        self.local_chip.setCheckable(True)
        self.local_chip.setChecked(True)
        self.cloud_chip = QtWidgets.QPushButton()
        self.cloud_chip.setObjectName("Toggle")
        self.cloud_chip.setCheckable(True)
        self.local_chip.clicked.connect(lambda: self._pick_side("local"))
        self.cloud_chip.clicked.connect(lambda: self._pick_side("cloud"))
        # اختيار محرك من القايمة بيغيّر الشريحتين على طول: من غير الربط ده
        # الشريحة بتفضل على حالها لحد ما حد يضغط عليها، فتقول «محلي» عن محرك
        # أونلاين. و«_fill_engines» بيقفل الإشارات وقت التعبئة، فمفيش نداء زايد.
        self.engine.currentIndexChanged.connect(self._sync_side)
        engine_row.addWidget(self.engine, 1)
        engine_row.addWidget(self.local_chip)
        engine_row.addWidget(self.cloud_chip)
        engine_widget = QtWidgets.QWidget()
        engine_widget.setLayout(engine_row)
        engine_row.setContentsMargins(0, 0, 0, 0)

        grid.addWidget(self.name_label, 0, 0)
        grid.addWidget(self.name, 0, 1)
        grid.addWidget(self.pair_label, 0, 2)
        grid.addWidget(pair_widget, 0, 3)
        grid.addWidget(self.engine_label, 0, 4)
        grid.addWidget(engine_widget, 0, 5)
        grid.addWidget(self.out_label, 1, 0)
        grid.addWidget(self.out, 1, 1)
        grid.addWidget(self.naming_label, 1, 2)
        grid.addWidget(self.naming, 1, 3)
        grid.addWidget(self.style_label, 1, 4)
        grid.addWidget(self.style, 1, 5)
        grid.addWidget(self.device_label, 2, 0)
        grid.addWidget(self.device, 2, 1, 1, 2)
        grid.addWidget(self.music_btn, 2, 3)
        grid.addWidget(self.download_btn, 2, 5)
        grid.addWidget(self.device_hint, 2, 4, 1, 2)
        grid.addWidget(self.quality_label, 3, 0)
        grid.addWidget(self.quality, 3, 1, 1, 2)
        grid.addWidget(self.quality_note, 4, 0, 1, 6)
        for column in (1, 3, 5):
            grid.setColumnStretch(column, 1)
        root.addLayout(grid)
        self._fill_quality()

        self.note = label("", "Hint")
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        # سبب اختيار المحرك: بيظهر جنبه وقبل التشغيل، ومش بيتحوّل لرسالة تانية
        self.engine_reason = label("", "Hint")
        self.engine_reason.setWordWrap(True)
        self.engine_reason.hide()
        root.addWidget(self.engine_reason)

        self.retranslate()
        self.refresh()

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("preset_card"))
        self.badge.setText(tr("autosaved"))
        self.name_label.setText(tr("preset_name_label"))
        self.pair_label.setText(tr("language_pair"))
        self.engine_label.setText(tr("engine_word"))
        self.out_label.setText(tr("out_dir"))
        self.naming_label.setText(tr("naming"))
        self.style_label.setText(tr("style_word"))
        self.arrow.setText("\u2190")
        self.local_chip.setText(tr("engine_local"))
        self.cloud_chip.setText(tr("engine_cloud"))
        self.note.setText(tr("engine_note"))
        self.device_label.setText(tr("device"))
        self.quality_label.setText(tr("quality"))
        self.music_btn.setText(tr("nav_music"))
        self.download_btn.setText(tr("download_model"))
        self._fill_device()
        self._device_hint()

    # ---------- تعبئة ----------
    def refresh(self):
        preset = self.batch.preset
        self.name.setText(preset.name)
        self.refresh_source()
        # لغة الهدف: الأربعة اللي main كان بيعرضها (ar, en, ko, ja). القايمة
        # الأوسع ادعاء لسه مش مقاس، فمش بنوسّعها في دمج.
        _fill_target_languages(self.dst, preset.dst)
        _fill_engines(self.engine, self.batch, preset.engine_name)
        self.out.setText(preset.out_dir)
        self.naming.setText(preset.naming)
        _fill_styles(self.style, self.batch, preset.style)
        self._sync_side()
        self._refresh_engine_reason()

    def refresh_source(self):
        """المصدر اللي في البطاقة هو اللي هيتنفّذ، مش اللي في القالب.

        الملف اللي لغته «تلقائي» بيتفرّغ باللغة اللي الموديل بيكتشفها، فالقالب
        مش بيحكمه. البطاقة كانت بتعرض مصدر القالب (عربي افتراضي) والتشغيل
        بيمشي بـAutomatic، فيبان زوج عربي/إنجليزي وانت أصلًا بتترجم إنجليزي
        لإنجليزي.
        """
        fallback = self.batch.preset.src or "auto"
        code = _effective_source(self.batch.files)
        if code is None:
            code = fallback
        _fill_languages(self.src, fallback if code == MIXED_SOURCE else code)
        if code == MIXED_SOURCE:
            # ملفات بلغات مختلفة: مفيش لغة واحدة تصف التشغيل، فبنقول كده
            self.src.blockSignals(True)
            self.src.addItem(tr("pair_mixed"), MIXED_SOURCE)
            self.src.setCurrentIndex(self.src.count() - 1)
            model = self.src.model()
            item = model.item(self.src.count() - 1) if hasattr(model, "item") else None
            if item is not None:
                item.setEnabled(False)          # عرض مش اختيار
            self.src.blockSignals(False)

    def _source_chosen(self, _index):
        """اختيار المصدر في البطاقة بيتطبّق على الطابور، وإلا البطاقة بتوعد بحاجة مش هتحصل."""
        code = self.src.currentData() or ""
        if not code or code == MIXED_SOURCE:
            return
        self.batch.preset.src = code
        for entry in self.batch.files:
            if str(entry.language or "auto") in ("auto", code):
                entry.language = code
        self.batch.changed.emit()
        self.changed.emit()
        # لو فيه ملف بلغة تانية متختارة بنفسه، البطاقة تقول «مختلف» بدل ما
        # تفضل معلقة على اختيار مش بيوصف الطابور كله
        self.refresh_source()

    _REASON_KEYS = {"no_route": "engine_no_route",
                    "online_off": "engine_online_off",
                    "key_missing": "engine_key_missing",
                    "key_vault_failed": "engine_key_vault_failed",
                    "keyed": "engine_keyed",
                    "online": "engine_online"}

    def _reason_text(self, which="note"):
        """النص من المحرك: السبب (blocker) أو الإفصاح (note)، أو "" لو مفيش."""
        ask = getattr(self.batch.engine, "engine_" + which, None)
        if not callable(ask):
            return ""
        try:
            code = ask(self.engine.currentData() or "", self.batch.settings,
                       self.src.currentData() or "", self.dst.currentData() or "")
        except Exception:
            self.batch.engine.log_exception("engine %s failed" % which)
            return ""
        key = self._REASON_KEYS.get(str(code or ""))
        return tr(key) if key else ""

    def _refresh_engine_reason(self):
        text = self._reason_text("note")
        if not text and str(self.engine.currentData() or "") == "auto":
            # «تلقائي» بيشرح نفسه: السلسلة محلية، ومش بتكمّل أونلاين
            text = tr("auto_note")
        self.engine_reason.setText(text)
        self.engine_reason.setVisible(bool(text))

    def _blocked_pairs(self):
        """حزم الترجمة الناقصة للزوج المختار، لو المحرك محلي."""
        preset = self.batch.preset
        if not preset.src or not preset.dst or preset.src == preset.dst:
            return []
        try:
            return list(self.batch.engine.translate_missing(preset.src, preset.dst))
        except Exception:
            return []

    def refresh_download(self):
        """المستخدم مش قادر يكمل قبل ما الموديل ينزل: الزرار بيبان وبيكمّل التنزيل."""
        pairs = self._blocked_pairs()
        if not pairs:
            self.download_btn.hide()
            return
        size = 0
        try:
            size = int(self.batch.engine.translate_model_mb(pairs))
        except Exception:
            size = 0
        self.download_btn.setText(tr("download_model_size") % size if size else tr("download_model"))
        self.download_btn.show()

    def _ask_download(self):
        pairs = self._blocked_pairs()
        if not pairs:
            return
        self.downloadRequested.emit(pairs)

    def _fill_device(self):
        """التلات حالات: تلقائي / معالج / كارت، واللي بيتحفظ هو الكود."""
        import i18n as _i18n
        try:
            choices = list(self.batch.engine.DEVICES)
        except Exception:
            choices = [("Automatic (GPU if it works, otherwise CPU)", "auto"),
                       ("CPU only", "cpu"), ("GPU (CUDA)", "cuda")]
        current = str((self.batch.settings or {}).get("device", "auto"))
        self.device.blockSignals(True)
        self.device.clear()
        for text, code in choices:
            self.device.addItem(_i18n.t(text), code)
        index = self.device.findData(current)
        self.device.setCurrentIndex(max(0, index))
        self.device.blockSignals(False)

    def _device_changed(self):
        code = str(self.device.currentData() or "auto")
        try:
            self.batch.settings["device"] = code
            self.batch.engine.save_settings(self.batch.settings)
        except Exception:
            self.batch.engine.log_exception("saving the device choice failed")
        self._device_hint()

    def _device_hint(self):
        """بيقول اللي اتكشف فعلاً، ولو الكارت مطلوب ومش موجود بيطمّن إن الشغل على المعالج."""
        import i18n as _i18n
        try:
            card = bool(self.batch.engine.cuda_available())
        except Exception:
            card = False
        code = str(self.device.currentData() or "auto")
        if code == "cuda" and not card:
            self.device_hint.setText(_i18n.t(
                "No usable NVIDIA GPU found, so the CPU will be used. To use a GPU, "
                "install the CUDA 12 runtime and cuDNN libraries first."))
        elif card:
            self.device_hint.setText(tr("device_gpu_here"))
        else:
            self.device_hint.setText(tr("device_no_gpu"))

    def _online(self, name):
        """المحرك ده بيبعت النص بره الجهاز؟ السؤال اللي الشريحتين بيسألوه.

        بيتسأل من `engine.online_engine` اللي بيقرا قوايم المحركات في
        translate.py، مش من نسخة تانية من القوايم هنا. والسؤال مش «مدفوع»:
        MyMemory أونلاين ومجاني، فالاتنين مش نفس الحاجة.

        "auto" مش محرك: سلسلة على المحركين المحليين (translate.py:869-870،
        «Hy-MT3 عند الجاهزية وArgos fallback فقط، بلا أونلاين صامت»)، فمكانها
        مع المحلي.
        """
        if str(name or "") == "auto":
            return False
        try:
            return bool(self.batch.engine.online_engine(name))
        except Exception:
            return False

    def _sync_side(self):
        online = self._online(self.engine.currentData() or "")
        self.cloud_chip.setChecked(online)
        self.local_chip.setChecked(not online)

    def _pick_side(self, side):
        """«محلي» بتختار أول محرك محلي (مش auto)، و«أونلاين» أول محرك أونلاين."""
        want_online = side == "cloud"
        for index in range(self.engine.count()):
            data = str(self.engine.itemData(index) or "")
            if not want_online and data == "auto":
                continue
            if self._online(data) == want_online:
                self.engine.setCurrentIndex(index)
                break
        self._sync_side()
        self._collect()

    # ---------- قراءة ----------
    def _fill_quality(self):
        box = self.quality
        box.blockSignals(True)
        box.clear()
        current = str(self.batch.settings.get("quality", "small"))
        for name, code in (("tiny", "tiny"), ("base", "base"), ("small", "small"),
                           ("medium", "medium"), ("large", "large")):
            box.addItem(name, code)
        index = box.findData(current)
        box.setCurrentIndex(index if index >= 0 else box.findData("small"))
        box.blockSignals(False)
        self._quality_changed()

    def _quality_changed(self):
        value = self.quality.currentData() or "small"
        self.batch.settings["quality"] = value
        note = ""
        try:
            note = str(self.batch.engine.quality_note(value) or "")
        except Exception:
            self.batch.engine.log_exception("quality note failed")
        self.quality_note.setText(note)
        self.quality_note.setVisible(bool(note))
        self.changed.emit()   # البطاقة بتقول للنافذة تحسب الإجمالي من جديد

    def _collect(self):
        preset = self.batch.preset
        preset.name = self.name.text().strip()
        # «مختلف» عرض مش اختيار: النص بتاعه حقيقي، فلو اتقرا هنا كان بيتحفظ في
        # القالب والإعدادات ويوصل للمحرك كلغة مصدر، والترجمة تتخطى للأبد.
        chosen = self.src.currentData() or ""
        if chosen and chosen != MIXED_SOURCE:
            preset.src = chosen
        preset.dst = self.dst.currentData() or preset.dst
        preset.engine_name = self.engine.currentData() or preset.engine_name
        preset.out_dir = self.out.text().strip()
        preset.naming = self.naming.text().strip() or "{name}_{lang}"
        preset.style = self.style.currentData() or preset.style
        self.batch.save_preset()
        self.changed.emit()

    def apply_to_batch(self):
        self._collect()
        return self.batch.preset


def _fill_target_languages(box, code):
    """لغة الترجمة: نفس الأربعة اللي في translate_languages، مش كل لغات المحرك."""
    box.blockSignals(True)
    box.clear()
    pairs = []
    try:
        import engine as _engine
        pairs = [(i18n.t_raw(name), value) for name, value in _engine.translate_languages()]
    except Exception:
        pairs = [("Arabic", "ar"), ("English", "en")]
    for name, value in pairs:
        box.addItem(name, value)
    index = box.findData(code)
    box.setCurrentIndex(index if index >= 0 else 0)
    box.blockSignals(False)


def _effective_source(files):
    """لغة المصدر اللي هتتنفّذ فعلًا: من الملفات نفسها، مش من القالب.

    بترجع None لو مفيش ملفات (مفيش حاجة هتتنفّذ)، وMIXED_SOURCE لو الملفات
    مش على لغة واحدة، وغير كده اللغة المشتركة.
    """
    codes = []
    for entry in files or ():
        code = str(getattr(entry, "language", "") or "auto")
        if code not in codes:
            codes.append(code)
    if not codes:
        return None
    return codes[0] if len(codes) == 1 else MIXED_SOURCE


def _fill_languages(box, code):
    box.blockSignals(True)
    box.clear()
    try:
        from .strings import language_pairs
        pairs = language_pairs()
    except Exception:
        pairs = [("Arabic", "ar"), ("English", "en")]
    index = 0
    for position, (name, value) in enumerate(pairs):
        box.addItem(name, value)
        if value == code:
            index = position
    box.setCurrentIndex(index)
    box.blockSignals(False)


def _fill_engines(box, batch, current):
    box.blockSignals(True)
    box.clear()
    try:
        engines = list(batch.engine.translate_engines(batch.settings) or [])
    except Exception:
        engines = []
    if not engines:
        try:
            engines = [(str(batch.engine.default_engine()), str(batch.engine.default_engine()))]
        except Exception:
            engines = []
    index = 0
    for position, (name, value) in enumerate(engines):
        # مفيش علامة «مدفوع» هنا: مصدرها الوحيد اللي كان موجود كان دالة مش في
        # المنتج، وعلامة غلط أسوأ من مفيش علامة. اللي بيفرق في الشاشة دي هو
        # فين بيتعالج النص، وده اللي الشريحتين بيقولوه.
        clean = str(name).replace(" (offline)", "").replace(" (online)", "")
        label_text = clean
        box.addItem(label_text, value)
        if value == current:
            index = position
    box.setCurrentIndex(index)
    box.blockSignals(False)


def _fill_styles(box, batch, current):
    box.blockSignals(True)
    box.clear()
    saved = dict(batch.settings.get("presets") or {})
    current_style = dict(batch.settings.get("style_now") or _settings_style(batch.settings))
    box.addItem(tr("style_current"), current_style)
    for name, style in sorted(saved.items()):
        box.addItem(name, dict(style))
    box.setCurrentIndex(0)
    box.blockSignals(False)


def _settings_style(settings):
    return {"font_size": settings.get("font_size", 28),
            "color": settings.get("font_color", "White"),
            "position": settings.get("position", "Bottom"),
            "outline": settings.get("outline", 3),
            "family": settings.get("font_name", "")}


class PreflightDialog(QtWidgets.QDialog):
    """النافذة نفسها. بترجّع الوضع والقالب لما المستخدم يضغط «ابدأ النسخ»."""

    startRequested = QtCore.Signal()
    musicRequested = QtCore.Signal()
    downloadRequested = QtCore.Signal(list)

    def __init__(self, batch, parent=None):
        super().__init__(parent)
        self.batch = batch
        self.setObjectName("Preflight")
        self.setModal(True)
        self.setWindowFlags(QtCore.Qt.Dialog | QtCore.Qt.FramelessWindowHint)
        self.setMinimumWidth(760)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.title = label("", "PanelTitle")
        self.total = label("", "PanelCount")
        self.close_btn = button("\u00d7", "Mini")
        self.close_btn.clicked.connect(self.reject)
        head.addWidget(self.close_btn)
        head.addWidget(self.title)
        head.addWidget(self.total)
        head.addStretch(1)
        # العنوان وسطر الأزرار برّه المساحة اللي بتسكرول: النافذة بلا إطار،
        # فلو المحتوى طلب أكتر من الشاشة لازم يبقى فيه حاجة ثابتة توصل.
        self.head = QtWidgets.QWidget()
        self.head.setObjectName("PreflightHead")
        self.head.setLayout(head)
        root.addWidget(self.head)

        self.body = QtWidgets.QWidget()
        self.body.setObjectName("PreflightBody")
        # العرض زي ما كان بالظبط: الجسم بيتضغط على عرض النافذة. سياسة Ignored
        # بتمنع عرضه الأدنى من إنه يفرض سكرول أفقي على شاشة عادية (بطاقة
        # القالب بتطلب ١٥٠٠ بكسل عند ١٤٠٪)، واللي بيتحدد بالشاشة هو الارتفاع.
        self.body.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                QtWidgets.QSizePolicy.Preferred)
        body = QtWidgets.QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)

        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setObjectName("PreflightTable")
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        # أقل عرض للعمود: الافتراضي بيتحسب من الخط (١٣١ عند ١٠٠٪ و١٩٠ عند ١٤٠٪)،
        # فالعمود الممدود ما يقدرش ينزل تحته ويسيب فرق بكسل واحد بين عرض
        # الأعمدة والـviewport — والفرق ده بيفتح شريطين: أفقي بياخد ١٤ بكسل من
        # الارتفاع، فرأسي بيطلع معاه على صفوف مش محتاجاه.
        self.table.horizontalHeader().setMinimumSectionSize(40)
        # أعمدة ثابتة: ResizeToContents مش بيحسب ويدجت الخلية (قايمة اللغة)،
        # فكانت بتطلع بره عمودها وتغطي الوقت المتوقع
        # عمود اللغة: ١١٨ كانت أقل من العنوان الإنجليزي، فالعنوان كان
        # بيتقص من الطرفين. العرض دلوقتي بياخد أوسع عنوان + هامش.
        for column, width in ((1, 96), (2, 152), (3, 122)):
            self.table.horizontalHeader().setSectionResizeMode(column, QtWidgets.QHeaderView.Fixed)
            self.table.setColumnWidth(column, width)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setFixedHeight(26)
        # الشريط مسموح: الطابور الأطول من سبع صفوف كان بيتقصّ في ارتفاع ثابت
        # ومفيش شريط، فمحدش يقدر يشوف اللي بعده. والارتفاع بيتبع الصفوف
        # لحد السبعة (_fit_table)، فالصف اللي مش موجود مش بيسيب فراغ.
        self.table.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self._fit_table()
        body.addWidget(self.table)

        self.modes = ModeRow()
        self.modes.changed.connect(self._on_mode)
        body.addWidget(self.modes)

        # قبل ما الترجمة تبدأ: لو الترجمة المفتوحة فيها سطور معدّلة، المستخدم
        # لازم يعرف إنها بتتحمي — قبل التشغيل مش بعده
        self.kept_note = label("", "Hint", wrap=True)
        self.kept_note.hide()
        self.protected_lines = (0, "")
        body.addWidget(self.kept_note)

        # سطر المساحة: بيبان لما يكون فيه ملفات في الطابور، وبس
        self.space_line = label("", "Muted")
        self.space_line.hide()
        body.addWidget(self.space_line)

        self.preset_card = PresetCard(batch)
        self.preset_card.changed.connect(self._refresh_totals)
        self.preset_card.musicRequested.connect(self.musicRequested.emit)
        self.preset_card.downloadRequested.connect(self.downloadRequested.emit)
        body.addWidget(self.preset_card)

        # الجسم كله بيسكرول جوه مساحة ارتفاعها الأصغر من طلبه ومن المساحة
        # اللي الشاشة بتديها. النافذة بلا إطار ومش بتتحرك ولا بتتكبر، فقبل كده
        # كان سطر «إلغاء / ابدأ النسخ» بيطلع من الشاشة على 140% ومفيش طريق ليه.
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setObjectName("PreflightScroll")
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.scroll.setWidget(self.body)
        root.addWidget(self.scroll, 1)
        # التركيز بيجيب السكرول معاه: QScrollArea بتعمل ده لأولادها المباشرين،
        # وخانات بطاقة القالب أعمق من كده، فاللي بيتمرر بالـTab لخانة تحت كان
        # بياخد التركيز وهو بره المساحة — مفيش فرق بين «مقصوص» و«مش موجود».
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._scroll_to_focus)

        foot = QtWidgets.QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        self.start_btn = button("", "PrimaryBlue")
        self.cancel_btn = button("", "Mini")
        self.start_btn.clicked.connect(self._start)
        self.cancel_btn.clicked.connect(self.reject)
        self.foot_note = label("", "Hint")
        foot.addWidget(self.cancel_btn)
        foot.addWidget(self.start_btn)
        foot.addStretch(1)
        foot.addWidget(self.foot_note)
        self.foot = QtWidgets.QWidget()
        self.foot.setObjectName("PreflightFoot")
        self.foot.setLayout(foot)
        root.addWidget(self.foot)

        self.retranslate()
        self.refresh()
        self._fit_to_screen()

    # ---------- المقاس ----------
    # أقصى عدد صفوف في الجدول: سبعة، وهو اللي كان ارتفاعه الثابت ٢٣٨ بكسل
    # بيعرضه بالظبط عند ١٠٠٪. الأقل من كده بيسيب فراغ، والأكتر بيسكرول.
    TABLE_ROWS = 7
    # اللي بيفضل من الشاشة حوالين النافذة، عشان ما تبقاش ملزوقة في الحرف
    SCREEN_MARGIN = 24

    @staticmethod
    def _available():
        """المساحة المتاحة على الشاشة، أو None لما مفيش شاشة نقيس عليها."""
        screen = QtWidgets.QApplication.primaryScreen()
        if screen is None:
            return None
        try:
            return screen.availableGeometry()
        except Exception:
            return None

    def _scroll_to_focus(self, _old, now):
        """العنصر اللي خد التركيز جوه الجسم بيتسحب له السكرول.

        `ensureWidgetVisible` مش بتنفع هنا: العنصر اللي واخد التركيز بترجّع
        السكرول زي ما كان (الجدول بيفضل ٢٢ بكسل فوق الـviewport)، فالحساب
        مكتوب هنا من مكان العنصر نفسه.
        """
        if now is None or now is self.scroll or not self.scroll.isAncestorOf(now):
            return
        port = self.scroll.viewport()
        top = now.mapTo(self.body, QtCore.QPoint(0, 0)).y()
        bottom = top + now.height()
        bar = self.scroll.verticalScrollBar()
        if top - 8 < bar.value():
            bar.setValue(max(bar.minimum(), top - 8))
        elif bottom + 8 > bar.value() + port.height():
            bar.setValue(min(bar.maximum(), bottom + 8 - port.height()))

    def _chrome_height(self):
        """اللي حوالين الجسم: هامش النافذة والعنوان وسطر الأزرار."""
        root = self.layout()
        if root is None:
            return 0
        margins = root.contentsMargins()
        return (margins.top() + margins.bottom()
                + self.head.sizeHint().height()
                + self.foot.sizeHint().height()
                + 2 * root.spacing())

    def _fit_table(self):
        """الجدول بارتفاع صفوفه لحد سبعة، وشريط للباقي.

        الارتفاع الثابت ٢٣٨ مع شريط مقفول كان بيسيب الطابور الطويل مقصوص:
        عشرين ملف بيسيبوا تلاتاشر صف مش باينين ومفيش حاجة بتقول إنهم موجودين.
        """
        rows = min(max(1, self.table.rowCount()), self.TABLE_ROWS)
        row = self.table.verticalHeader().defaultSectionSize() or 30
        header = self.table.horizontalHeader().height() or 26
        # +2 هو إطار الجدول بكسل من كل ناحية: نفس اللي كان في ٢٣٨ = ٢٦ + ٧×٣٠ + ٢
        self.table.setFixedHeight(header + rows * row + 2)

    def _body_height(self):
        """اللي الجسم محتاجه فعلًا عند العرض اللي هو هياخده.

        `sizeHint` لوحده مش كفاية: بيرجّع ٤٧٦ بكسل والجسم بياخد ٥٦٠ عند نفس
        العرض، لأن صفوف القالب بتتلفّ مع العرض. الحاجة الحقيقية بتتسأل من
        التخطيط نفسه بـ`totalHeightForWidth` عند العرض المتاح، وسمك الشريط
        بيتشال منه عشان الرقم يفضل صح لو الشريط ظهر.
        """
        layout = self.body.layout()
        if layout is None:
            return self.body.sizeHint().height()
        root = self.layout()
        margins = root.contentsMargins() if root is not None else QtCore.QMargins()
        width = self.width() - margins.left() - margins.right()
        if layout.hasHeightForWidth():
            width -= self.scroll.style().pixelMetric(
                QtWidgets.QStyle.PM_ScrollBarExtent, None, self.scroll)
            return layout.totalHeightForWidth(max(1, width))
        return max(layout.totalSizeHint().height(),
                   layout.totalMinimumSize().height())

    def _fit_to_screen(self):
        """النافذة بتاخد اللي المحتوى بيطلبه، أو اللي الشاشة بتديه، الأصغر.

        النافذة بلا إطار: مفيش سحب ولا تصغير، فالجسم اللي بيطلب أكتر من
        الشاشة كان بيطلّع سطر «إلغاء / ابدأ النسخ» منها من غير أي طريق ليه.

        والعرض كمان: Qt بتفتح النافذة على تلتي الشاشة، فكانت ٩١٠ على شاشة
        ١٣٦٦ والمحتوى بيطلب ١١٤٩ — وعناوين أوضاع الدفعة كانت بتتقصّ عند كل
        المقاسات مش عند ١٤٠٪ بس. العرض بقى طلب المحتوى بسقف الشاشة.
        """
        self._fit_table()
        rect = self._available()
        if rect is None:
            self.scroll.setFixedHeight(self._body_height())
            return
        width = min(self.sizeHint().width(), rect.width() - self.SCREEN_MARGIN)
        if width > self.width():
            self.resize(width, self.height())
        hint = self._body_height()
        room = rect.height() - self._chrome_height() - self.SCREEN_MARGIN
        self.scroll.setFixedHeight(max(1, min(hint, room)))

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_to_screen()
        # أمان أخير: لو النافذة طلعت أوسع من الشاشة (محتوى أوسع من المساحة)
        # بتتقصّر على الشاشة، والباقي بيتسكرول جوه الجسم.
        rect = self._available()
        if rect is not None and (self.width() > rect.width()
                                 or self.height() > rect.height()):
            self.resize(min(self.width(), rect.width()),
                        min(self.height(), rect.height()))

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("preflight_title"))
        self.start_btn.setText(tr("start_transcribe"))
        self.cancel_btn.setText(tr("cancel"))
        self.table.setHorizontalHeaderLabels([tr("file_word"), tr("duration_word"),
                                              tr("language"), tr("expected_word")])
        # عرض الأعمدة الثابت اتظبط عند ١٠٠٪، وعند ١٤٠٪ عنوان «Spoken language»
        # أطول منه فكان بيتقصّ في رأس الجدول. العمود بياخد الأوسع: الرقم
        # القديم أو عنوانه + هامش — وعند ١٠٠٪ الرقم القديم هو الأوسع، فمفيش
        # تغيير في الحالة اللي أكثر الناس بتشوفها.
        metrics = self.table.horizontalHeader().fontMetrics()
        for column, width in ((1, 96), (2, 152), (3, 122)):
            header = self.table.horizontalHeaderItem(column)
            title = header.text() if header is not None else ""
            self.table.setColumnWidth(column, max(width, metrics.horizontalAdvance(title) + 28))
        self.modes.retranslate()
        self.preset_card.retranslate()
        self.refresh()
        self._sync_start_state()

    # ---------- بيانات ----------
    def refresh(self):
        self._sync_start_state()
        files = self.batch.files
        self.table.setRowCount(len(files))
        try:
            languages = list(self.batch.engine.LANGUAGES)
        except Exception:
            languages = [("Automatic", "auto")]
        for row, entry in enumerate(files):
            item = QtWidgets.QTableWidgetItem(bidi.filename(entry.name))
            item.setToolTip(entry.path)
            self.table.setItem(row, 0, item)
            # مدة مش معروفة (المحرك ما قدرش يقرا الملف) بتتقال بالكلام، مش صفر
            duration = QtWidgets.QTableWidgetItem(
                bidi.duration(entry.duration) if entry.duration > 0 else tr("unknown_word"))
            duration.setTextAlignment(QtCore.Qt.AlignCenter)
            self.table.setItem(row, 1, duration)
            # القايمة بتتعاد استخدامها، مش بتتعمل من جديد كل تحديث: عمل قايمة
            # جديدة كل مرة بيسيب القديمة معلّقة في الـ viewport عند (0,0) وبتترسم
            # فوق عمود «الوقت المتوقع»
            box = self.table.cellWidget(row, 2)
            if not isinstance(box, QtWidgets.QComboBox):
                box = QtWidgets.QComboBox()
                box.setObjectName("Small")
                box.setFixedHeight(24)
                # عرض ثابت للقايمة: من غير سقف بتتمدّ بره عمودها وتغطي
                # «الوقت المتوقع»، ومن غير حد أدنى العمود بيسحقها
                box.setMinimumWidth(88)
                # سقف القايمة عرض عمودها مش ١١٢ ثابتة: عند ١٤٠٪ «Automatic»
                # أطول من ١١٢ فكانت بتظهر «Automa…» في كل صف
                box.setMaximumWidth(max(112, self.table.columnWidth(2) - 10))
                box.setLayoutDirection(QtCore.Qt.RightToLeft)
                box.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed,
                                  QtWidgets.QSizePolicy.Policy.Fixed)
                box.currentIndexChanged.connect(
                    lambda _i, b=box: self._language_changed(b))
                self.table.setCellWidget(row, 2, box)
            if box.count() != len(languages):
                box.blockSignals(True)
                box.clear()
                for name, code in languages:
                    box.addItem(_language_label(name), code)
                box.blockSignals(False)
            box.blockSignals(True)
            box.setCurrentIndex(max(0, box.findData(entry.language or "auto")))
            box.blockSignals(False)
            box.setProperty("entry_index", row)
            expected = QtWidgets.QTableWidgetItem(
                bidi.duration(entry.expected) if entry.expected > 0 else tr("unknown_word"))
            expected.setTextAlignment(QtCore.Qt.AlignCenter)
            self.table.setItem(row, 3, expected)
        self._drop_orphan_combos()
        self._refresh_totals()
        self._sync_modes()
        # عدد الصفوف اتغيّر: ارتفاع الجدول والجسم بيتحسبوا من جديد، وإلا
        # طابور طويل بيوصل بعد ما النافذة ظهرت بيفضل على مقاس الطابور القديم
        self._fit_to_screen()

    def _language_changed(self, box):
        row = box.property("entry_index")
        if row is None or not (0 <= int(row) < len(self.batch.files)):
            return
        self.batch.files[int(row)].language = box.currentData()
        self._refresh_totals()
        # لغة الملف جزء من الزوج اللي هيظهر في البطاقة
        self.preset_card.refresh_source()

    def _drop_orphan_combos(self):
        """قوايم قديمة اتعلّقت في الـ viewport من غير خلية بتترسم فوق الجدول."""
        live = {self.table.cellWidget(row, 2) for row in range(self.table.rowCount())}
        for child in self.table.viewport().findChildren(QtWidgets.QComboBox):
            if child not in live:
                child.hide()
                child.setParent(None)
                child.deleteLater()

    def set_space(self, needed_gb=None, free_gb=None, enough=True):
        """المساحة المطلوبة والمتاحة. من غير أرقام مفيش سطر، مش صفر."""
        if needed_gb is None or free_gb is None or not self.batch.files:
            self.space_line.hide()
            self.space_line.setText("")
            return
        self.space_line.setText(tr("space_line") % (float(needed_gb), float(free_gb)))
        self.space_line.setVisible(True)

    def _refresh_totals(self):
        files = self.batch.files
        total_seconds = sum(entry.duration for entry in files)
        expected = sum(entry.expected for entry in files)
        self.total.setText(tr("preflight_total") % (len(files), bidi.duration(total_seconds)))
        # الفوتر بيقول الموديل اللي بيعمل الشغل (التفريغ)، مش محرك الترجمة
        quality = str(self.batch.settings.get("quality", "small"))
        model = "Whisper %s" % quality
        if expected <= 0:
            self.foot_note.setText(tr("batch_eta_unknown") % (model, tr("on_device")))
            return
        self.foot_note.setText(tr("batch_eta") % (bidi.duration(expected), model, tr("on_device")))

    def _sync_modes(self):
        preset = self.batch.preset
        if preset.src and preset.src == preset.dst:
            self.modes.set_blocked(tr("mode_blocked_same"))
        else:
            self.modes.set_blocked("")

    def _on_mode(self, mode):
        self.batch.mode = mode
        self._refresh_kept_note()

    def set_protected_lines(self, count, name=""):
        """كام سطر معدّل في الترجمة المفتوحة، واسمها."""
        self.protected_lines = (int(count or 0), str(name or ""))
        self._refresh_kept_note()

    def _refresh_kept_note(self):
        count, name = self.protected_lines
        translating = self.batch.mode in (MODE_TRANSCRIBE_TRANSLATE,
                                          MODE_TRANSCRIBE_TRANSLATE_BURN,
                                          MODE_TRANSLATE)
        if not count or not translating:
            self.kept_note.hide()
            self.kept_note.setText("")
            return
        self.kept_note.setText(tr("translate_keep_edits") % (name or tr("this_file"), count))
        self.kept_note.show()

    def _sync_start_state(self):
        """زرار البدء المقفول بيقول ليه: تلميحه هو السبب، مش صمت."""
        reason = ""
        if not self.batch.files:
            reason = tr("start_no_files")
        else:
            try:
                reason = self.preset_card._reason_text("blocker") or ""
            except Exception:
                reason = ""
        self.start_btn.setEnabled(not reason)
        self.start_btn.setToolTip(reason)
        return not reason

    def _start(self):
        blocker = self.preset_card._reason_text("blocker")
        if blocker:
            # نفس الجملة اللي جنب المحرك: مفيش سببين لحالة واحدة، ومفيش
            # تشغيل بيقرا الملف وبعدين يعتذر
            self.preset_card.engine_reason.setText(blocker)
            self.preset_card.engine_reason.show()
            return
        self.preset_card.apply_to_batch()
        self.batch.mode = self.modes.mode
        self.startRequested.emit()
        self.accept()


def _language_label(name):
    """اسم اللغة من المحرك بالإنجليزي → نفس الاسم اللي في جدول الترجمة."""
    try:
        import i18n
        return i18n.t_raw(name)
    except Exception:
        return name
