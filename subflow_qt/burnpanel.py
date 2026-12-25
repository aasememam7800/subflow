# -*- coding: utf-8 -*-
"""أسلوب الحرق: بانل صغير تحت منطقة التصدير (مش تاب).

نفس اللي كان في تاب الحرق القديم: حجم الخط، الموضع، اللون، سُمك الحافة،
خط بيتغيّر حسب اللغة، وقوالب تتسمّى وتتمسح — بس مضغوط في بانل بيفتح ويقفل.
"""
from PySide6 import QtCore, QtWidgets

import subtitles
from subtitles import DEFAULT_OUTLINE

from . import bidi
from .strings import tr
from . import frozen
from .widgets import button, label

# الستايل بيتكتب بمفاتيحه (color_label، family)، والإعدادات بتتخزن بمفاتيحها
# (font_color، font_name). الخريطة دي هي المكان الوحيد اللي الاتنين بيتقابلوا
# فيه: من غيرها color_label كان بيتحسب على STYLE_KEYS فمايتخزنش خالص، واللون
# اللي المستخدم اختاره كان بيرجع للقيمة القديمة بعد ما يقفل البرنامج ويفتحه.
# STYLE_KEYS مش مكتوبة بالإيد: هي قيم الخريطة، فأي مفتاح جديد في style()
# من غير سطر في الخريطة بيبان في الاختبار بدل ما يتشال في صمت
STYLE_SETTINGS = {"font_size": "font_size", "color_label": "font_color",
                  "position": "position", "outline": "outline",
                  "family": "font_name"}
STYLE_KEYS = tuple(STYLE_SETTINGS.values())
# نفس الخريطة، ونفس الاتجاه، بس من غير الأسماء اللي الاسم فيها هو المفتاح
# (font_size، position، outline): اللي فاضل هو الأسماء اللي القوالب القديمة
# اتخزنت بمفاتيحها، color_label←font_color و family←font_name. دي مش خريطة
# تانية ولا اتجاه تاني، فهي مش محتاجة تتكتب بالإيد تاني.
PRESET_LEGACY = {name: key for name, key in STYLE_SETTINGS.items() if name != key}

# الحقول اللي الفاضي فيها قيمة حقيقية مش غياب: family فاضية معناها خط تلقائي،
# ودي قيمة المستخدم ممكن يختارها. أي حقل تاني، وجود الاسم بقيمة فاضية أو None
# معناه إن القالب مش حامل قيمة، فبيرجع للاسم القديم. من غير التفريق ده، قالب
# فيه color_label: "" وجنبه font_color حقيقي كان بيقرا الفاضي، البانل يرجع
# White، و_changed يكتب White فوق اللون اللي الشخص حفظه.
EMPTY_IS_A_VALUE = ("family",)


def preset_field(style, name, default):
    """حقل من قالب محفوظ: الاسم الحالي لو حامل قيمة، وإلا الاسم القديم.

    "الاسم موجود" مش زي "الاسم حامل قيمة": اللون والفونت بيقبلوا الفاضي على
    إنه غياب، وfamily بتقبله على إنه خط تلقائي.
    """
    style = style or {}
    if name in style and (name in EMPTY_IS_A_VALUE or style[name] not in ("", None)):
        return style[name]
    return style.get(PRESET_LEGACY.get(name, name), default)


class BurnSettings(QtWidgets.QFrame):
    """البانل: كل خيار بيحدّث الأسلوب الحالي على طول."""

    styleChanged = QtCore.Signal(dict)
    previewRequested = QtCore.Signal()
    recheckRequested = QtCore.Signal()
    subtitleEditRequested = QtCore.Signal()
    burnRequested = QtCore.Signal()

    def __init__(self, engine, settings, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.settings = settings
        self.setObjectName("BurnCard")
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        head = QtWidgets.QHBoxLayout()
        self.title = label("", "DetailTitle")
        self.auto_font = QtWidgets.QCheckBox()
        self.auto_font.setObjectName("ExportCheck")
        self.auto_font.toggled.connect(self._on_auto_font)
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(self.auto_font)
        root.addLayout(head)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        self.size_label = label("", "BurnLabel")
        self.size = QtWidgets.QComboBox()
        self.size.setObjectName("Small")
        for value in (18, 22, 26, 28, 32, 36, 42, 48, 56):
            self.size.addItem(bidi.number(value, "px"), value)
        self.color_label = label("", "BurnLabel")
        self.color = QtWidgets.QComboBox()
        self.color.setObjectName("Small")
        self.pos_label = label("", "BurnLabel")
        self.pos = QtWidgets.QComboBox()
        self.pos.setObjectName("Small")
        self.outline_label = label("", "BurnLabel")
        self.outline = QtWidgets.QComboBox()
        self.outline.setObjectName("Small")
        for value in (0, 2, 3, 4, 5, 6):
            self.outline.addItem(bidi.percent(value), value)
        self.font_label = label("", "BurnLabel")
        self.font = QtWidgets.QComboBox()
        self.font.setObjectName("Small")
        for widget in (self.size_label, self.size, self.color_label, self.color,
                       self.pos_label, self.pos, self.outline_label, self.outline,
                       self.font_label, self.font):
            row.addWidget(widget)
        row.addStretch(1)
        root.addLayout(row)

        row2 = QtWidgets.QHBoxLayout()
        row2.setSpacing(8)
        self.preset_label = label("", "BurnLabel")
        self.preset = QtWidgets.QComboBox()
        self.preset.setObjectName("Small")
        self.preset_save = button("", "Mini")
        self.preset_delete = button("", "Mini")
        self.preset_save.clicked.connect(self.save_preset)
        self.preset_delete.clicked.connect(self.delete_preset)
        self.preset.currentIndexChanged.connect(self._apply_preset)
        self.recheck_btn = button("", "Mini")
        self.recheck_btn.clicked.connect(self.recheckRequested.emit)
        self.subtitle_edit_btn = button("", "Mini")
        self.subtitle_edit_btn.clicked.connect(self.subtitleEditRequested.emit)
        self.preview_btn = button("", "Mini")
        self.preview_btn.clicked.connect(self.previewRequested.emit)
        self.burn_btn = button("", "Mini")
        self.burn_btn.clicked.connect(self.burnRequested.emit)
        # قوالب الشكل والخرج الرأسي مقفولين لحد قرار الفتح: الصف مش بيتحط
        # في البانل، فمفيش قايمة قوالب يوصلهاش المستخدم - لا بالماوس ولا
        # بالكيبورد ولا بتخطيط محفوظ.
        self.presets_offered = frozen.enabled("vertical_output")
        if self.presets_offered:
            row2.addWidget(self.preset_label)
            row2.addWidget(self.preset)
            row2.addWidget(self.preset_save)
            row2.addWidget(self.preset_delete)
        row2.addStretch(1)
        row2.addWidget(self.recheck_btn)
        row2.addWidget(self.subtitle_edit_btn)
        row2.addWidget(self.preview_btn)
        row2.addWidget(self.burn_btn)
        root.addLayout(row2)

        self._fill()
        for widget in (self.size, self.color, self.pos, self.outline, self.font):
            widget.currentIndexChanged.connect(lambda _i: self._changed())
        self.retranslate()

    # ---------- نصوص ----------
    def retranslate(self):
        self.title.setText(tr("burn_style"))
        self.recheck_btn.setText(tr("recheck_last"))
        self.subtitle_edit_btn.setText(tr("open_subtitle_edit"))
        self.auto_font.setText(tr("font_auto"))
        self.size_label.setText(tr("font_size"))
        self.color_label.setText(tr("color"))
        self.pos_label.setText(tr("position"))
        self.outline_label.setText(tr("outline"))
        self.font_label.setText(tr("font"))
        self.preset_label.setText(tr("preset"))
        self.preset_save.setText(tr("preset_save"))
        self.preset_delete.setText(tr("preset_delete"))
        self.preview_btn.setText(tr("preview_30"))
        self.burn_btn.setText(tr("burn_now"))
        self._fill_positions()
        self._fill_fonts()
        self._fill_presets()

    # ---------- تعبئة ----------
    def _fill(self):
        self.size.blockSignals(True)
        index = self.size.findData(int(self.settings.get("font_size", subtitles.DEFAULT_FONT_SIZE)
                                 or subtitles.DEFAULT_FONT_SIZE))
        self.size.setCurrentIndex(max(0, index))
        self.size.blockSignals(False)
        self._fill_positions()
        self._fill_fonts()
        self._fill_presets()
        self.outline.blockSignals(True)
        # نفس المُحلّل اللي الحرق والتصدير بيستخدموه: "" = غياب = الافتراضي،
        # مش 0. البانل كان بيعرض 0 والملف المحروق بيطلع بـ2 لنفس الإعداد.
        self.outline.setCurrentIndex(
            max(0, self.outline.findData(subtitles.outline_width(self.settings.get("outline")))))
        self.outline.blockSignals(False)
        self.auto_font.setChecked(not bool(self.settings.get("font_name")))

    def _fill_positions(self):
        self.pos.blockSignals(True)
        self.pos.clear()
        current = self.settings.get("position", "Bottom")
        try:
            positions = list(self.engine.burn_positions())
        except Exception:
            positions = [("Bottom", "Bottom"), ("Top", "Top")]
        index = 0
        for position, (name, code) in enumerate(positions):
            self.pos.addItem(tr(code.lower()) if code.lower() in ("top", "bottom") else name, code)
            if code == current:
                index = position
        self.pos.setCurrentIndex(index)
        self.pos.blockSignals(False)
        self._fill_colors()

    def _fill_colors(self):
        self.color.blockSignals(True)
        self.color.clear()
        current = self.settings.get("font_color", "White")
        try:
            colors = list(self.engine.burn_colors())
        except Exception:
            colors = [("White", "#FFFFFF")]
        index = 0
        for position, (name, code) in enumerate(colors):
            self.color.addItem(tr(name.lower()) if name.lower() in ("white", "yellow", "black") else name, name)
            if name == current:
                index = position
        self.color.setCurrentIndex(index)
        self.color.blockSignals(False)

    def _fill_fonts(self):
        self.font.blockSignals(True)
        self.font.clear()
        self.font.addItem(tr("font_auto"), "")
        current = self.settings.get("font_name", "")
        try:
            fonts = list(self.engine.burn_fonts())
        except Exception:
            fonts = []
        index = 0
        for position, name in enumerate(fonts, 1):
            self.font.addItem(name, name)
            if name == current:
                index = position
        self.font.setCurrentIndex(index)
        self.font.blockSignals(False)

    def _fill_presets(self, select=""):
        self.preset.blockSignals(True)
        self.preset.clear()
        self.preset.addItem(tr("preset_none"), "")
        for name in sorted(dict(self.settings.get("presets") or {})):
            self.preset.addItem(name, name)
        index = self.preset.findData(select) if select else 0
        self.preset.setCurrentIndex(max(0, index))
        self.preset.blockSignals(False)
        self.preset_delete.setEnabled(bool(select))

    # ---------- الحالة ----------
    def style(self):
        family = "" if self.auto_font.isChecked() else (self.font.currentData() or "")
        return {"font_size": int(self.size.currentData() or subtitles.DEFAULT_FONT_SIZE),
                "color_label": self.color.currentData() or "White",
                "position": self.pos.currentData() or "Bottom",
                "outline": int(self.outline.currentData() or 0),
                "family": family}

    def _changed(self):
        style = self.style()
        for name, key in STYLE_SETTINGS.items():
            if name in style:
                self.settings[key] = style[name]
        try:
            self.engine.save_settings(self.settings)
        except Exception:
            self.engine.log_exception("saving the burn style failed")
        self.styleChanged.emit(style)

    def _sync_font_enabled(self):
        self.font.setEnabled(not self.auto_font.isChecked())

    def _on_auto_font(self, checked):
        self._sync_font_enabled()
        self._changed()

    # ---------- القوالب ----------
    def _apply_preset(self):
        name = self.preset.currentData()
        presets = dict(self.settings.get("presets") or {})
        self.preset_delete.setEnabled(bool(name) and name in presets)
        if name in presets:
            style = presets[name]
            # الإشارات مقفولة والقالب بيتطبق: كل خيار بيغيّر كان بيحفظ نسخة
            # بالافتراضي في النص، فأول حفظين كانوا بيحملوا White و''. الحفظ
            # واحد، بعد ما القالب كله يبقى على الشاشة.
            widgets = (self.size, self.outline, self.color, self.pos, self.font, self.auto_font)
            for widget in widgets:
                widget.blockSignals(True)
            try:
                self.size.setCurrentIndex(max(0, self.size.findData(int(style.get("font_size", subtitles.DEFAULT_FONT_SIZE)
                                                                       or subtitles.DEFAULT_FONT_SIZE))))
                self.outline.setCurrentIndex(max(0, self.outline.findData(int(style.get("outline", DEFAULT_OUTLINE) or 0))))
                # القراءة بأسماء style() نفسها، مش بأسماء تانية بتتشابه معاها
                self.color.setCurrentIndex(max(0, self.color.findData(
                    preset_field(style, "color_label", "White"))))
                self.pos.setCurrentIndex(max(0, self.pos.findData(style.get("position", "Bottom"))))
                family = preset_field(style, "family", "") or ""
                self.auto_font.setChecked(not family)
                self.font.setCurrentIndex(max(0, self.font.findData(family)))
            finally:
                for widget in widgets:
                    widget.blockSignals(False)
            # الإشارات المقفولة بتقفل _on_auto_font كمان، وهو المكان الوحيد اللي
            # بيفعّل/بيعطّل صندوق الخط. من غير السطر ده، قالب بخط حقيقي بيتطبق
            # وصندوق الخط بيفضل مقفول، وقالب بخط تلقائي بيسيبه مفتوح.
            self._sync_font_enabled()
            self._changed()

    def save_preset(self):
        name, ok = QtWidgets.QInputDialog.getText(self, tr("preset"), tr("preset_name"))
        name = str(name or "").strip()
        if not ok or not name:
            return
        presets = dict(self.settings.get("presets") or {})
        presets[name] = self.style()
        self.settings["presets"] = presets
        try:
            self.engine.save_settings(self.settings)
        except Exception:
            self.engine.log_exception("saving a burn preset failed")
        self._fill_presets(name)

    def delete_preset(self):
        name = self.preset.currentData()
        presets = dict(self.settings.get("presets") or {})
        if name in presets:
            presets.pop(name, None)
            self.settings["presets"] = presets
            try:
                self.engine.save_settings(self.settings)
            except Exception:
                self.engine.log_exception("deleting a burn preset failed")
            self._fill_presets("")
