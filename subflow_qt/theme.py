# -*- coding: utf-8 -*-
"""الألوان والخطوط والـQSS. نفس هوية SubFlow (الأخضر الداكن) بس بشكل أحدث."""
import os
import sys
import tempfile
from string import Template

from PySide6 import QtGui

LIGHT = dict(bg="#f5f3f1", card="#ffffff", border="#e3ded9", text="#201e1d", muted="#6b655f",
             accent="#1f7a64", accent_hover="#186553", accent_text="#ffffff",
             danger="#b32f2f", danger_hover="#962626", soft="#ece8e4", input_bg="#ffffff",
             selection="#cfe9e1", side="#ffffff",
             deep="#eeeae6", panel="#ffffff", row="#f7f5f3", row_hover="#efece8",
             border_soft="#e6e1dc", blue="#1f6feb", blue_hover="#1a5fd0",
             amber="#7a5210", green="#1f7a64", chip_text="#4a453f",
             reason="#a3261f",
             danger_soft="#fbecec", danger_border="#e7c3c3",
             row_selected="#cfe9e1", row_selected_border="#1f6feb",
             row_hover_row="#efece8", field_bg="#ffffff")
DARK = dict(bg="#151617", card="#1e2022", border="#2d3033", text="#eceae8", muted="#9b9792",
            accent="#35a085", accent_hover="#2b8970", accent_text="#0d1512",
            danger="#ef7070", danger_hover="#d95a5a", soft="#272a2d", input_bg="#181a1c",
            selection="#24483f", side="#1a1b1d",
            deep="#0d0f11", panel="#14171a", row="#191d21", row_hover="#1d2227",
            border_soft="#23282d", blue="#2f6fed", blue_hover="#3b7bf5",
            amber="#d9a13b", green="#35a085", chip_text="#8b9299",
            reason="#f2a29c",
            danger_soft="#1c1315", danger_border="#3a1a1a",
            row_selected="#131c26", row_selected_border="#2f6fed",
            row_hover_row="#161b20", field_bg="#0f1418")

# ويندوز: Segoe UI فيه عربي. الباقي احتياطي لو الخط مش موجود.
# الخط بيتبعت مع البرنامج (fonts/) ومش معتمد على اللي على جهاز المستخدم: خط
# رفيع أو ناقص على ويندوز بيخلي العربي مش مقروء، والخط اللي بييجي متأخر أسوأ من
# اللي موجود. Noto Sans Arabic بيغطي العربي واللاتيني والأرقام، فالسطر المخلوط
# مايقلبش خط في نصه.
FONT_FAMILIES = ["Noto Sans Arabic", "Segoe UI", "Noto Naskh Arabic UI", "Tahoma", "Arial"]
FONT_FILES = ("NotoSansArabic-Regular.ttf", "NotoSansArabic-Medium.ttf", "NotoSansArabic-Bold.ttf")
_LOADED_FONTS = []


def font_folder():
    """مجلد الخطوط: جوّه الحزمة لو البرنامج متجمّع، وجنب الكود في التشغيل العادي."""
    base = getattr(sys, "_MEIPASS", "")
    if base:
        return os.path.join(base, "fonts")
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")


def load_fonts():
    """بيسجّل خط الواجهة مرة واحدة. بيرجّع أسماء العائلات اللي اتسجلت."""
    if _LOADED_FONTS:
        return list(_LOADED_FONTS)
    folder = font_folder()
    for name in FONT_FILES:
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            continue
        try:
            index = QtGui.QFontDatabase.addApplicationFont(path)
            families = QtGui.QFontDatabase.applicationFontFamilies(index) if index >= 0 else []
            for family in families:
                if family not in _LOADED_FONTS:
                    _LOADED_FONTS.append(family)
        except Exception:
            continue
    return list(_LOADED_FONTS)

_QSS = Template("""
* { color: $text; }
QMainWindow, QWidget#Root, QStackedWidget, QWidget#Page { background: $bg; }
QWidget#Sidebar { background: $side; border: none; }
QScrollArea#ScrollArea { border: none; border-bottom: 1px solid $border; background: $bg; }
QLabel#Brand { font-size: 19px; font-weight: 700; color: $accent; }
QLabel#Version, QLabel#Muted { color: $muted; }
QLabel#H1 { font-size: 20px; font-weight: 700; }
QLabel#H2 { font-size: 13px; font-weight: 600; color: $muted; }
QLabel#Status { font-size: 14px; }
QLabel#Status[tone="ok"] { color: $accent; font-weight: 600; }
QLabel#Status[tone="warn"] { color: $danger; }
QLabel#FramePreview { background: $bg; border: 1px solid $border; border-radius: 10px;
                      color: $muted; }
QFrame#Card { background: $card; border: 1px solid $border; border-radius: 14px; }

/* سحب على النافذة كلها: إطار خفيف حول المحتوى، من غير ما يتحرك أي حاجة */
QFrame#WindowDropFrame { background: transparent; border: 3px solid $accent; }
QPushButton#Nav { background: transparent; border: none; border-radius: 10px;
                  padding: 10px 14px; text-align: start; font-size: 14px; }
QPushButton#Nav:hover { background: $soft; }
QPushButton#Nav:pressed { background: $selection; }
QPushButton#Nav:checked { background: $selection; color: $text; font-weight: 600; }
QPushButton#Primary { background: $accent; color: $accent_text; border: none;
                      border-radius: 10px; padding: 10px 22px; font-size: 14px; font-weight: 600; }
QPushButton#Primary:hover { background: $accent_hover; }
QPushButton#Primary:pressed { background: $accent_hover; padding-top: 11px; padding-bottom: 9px; }
QPushButton#Primary:disabled { background: $soft; color: $muted; }
QPushButton#Danger { background: transparent; color: $danger; border: 1px solid $danger;
                     border-radius: 10px; padding: 9px 20px; font-size: 14px; }
QPushButton#Danger:hover { background: $danger; color: $accent_text; }
QPushButton#Danger:pressed { background: $danger; color: $deep; }
QPushButton#Danger:disabled { color: $muted; border-color: $border; }
QPushButton#Ghost { background: transparent; border: 1px solid $border; border-radius: 10px;
                    padding: 8px 16px; }
QPushButton#Ghost:hover { background: $soft; }
QPushButton#Ghost:pressed { background: $selection; padding-top: 9px; padding-bottom: 7px; }
QPushButton#Ghost:disabled { color: $muted; }
QComboBox { background: $input_bg; border: 1px solid $border; border-radius: 8px;
            padding: 6px 10px; min-height: 22px; }
QComboBox:disabled { color: $muted; }
QComboBox::drop-down { border: none; width: 30px; }
QComboBox::down-arrow { image: url("$arrow"); width: 12px; height: 12px; }
QSlider::groove:horizontal { height: 6px; background: $soft; border-radius: 3px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 3px; }
QSlider::handle:horizontal { background: $accent; width: 18px; height: 18px; margin: -6px 0;
                             border-radius: 9px; border: 2px solid $card; }
QSlider::handle:horizontal:disabled { background: $muted; }
QComboBox QAbstractItemView { background: $card; border: 1px solid $border;
                              selection-background-color: $selection; selection-color: $text; }
QFrame#Picker { background: $card; border: 2px dashed $border; border-radius: 12px; }
QFrame#Picker[hover="true"] { border-color: $accent; background: $soft; }
QFrame#Picker[filled="true"] { border: 1px solid $border; }
QLineEdit, QSpinBox { background: $input_bg; border: 1px solid $border; border-radius: 8px;
                      padding: 6px 10px; min-height: 22px; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: $accent; }
QPushButton#Nav[busy="true"] { color: $accent; font-weight: 600; }
QLabel#Ok { color: $accent; font-size: 14px; }
QLabel#Warn { color: $danger; font-size: 14px; }
QCheckBox { spacing: 8px; }
QCheckBox:disabled { color: $muted; }
QListWidget { background: $input_bg; border: 1px solid $border; border-radius: 10px; padding: 4px; }
QListWidget::item { padding: 6px 8px; border-radius: 6px; }
QListWidget::item:selected { background: $selection; color: $text; }
QProgressBar { background: $soft; border: none; border-radius: 6px; height: 12px;
               text-align: center; font-size: 1px; color: transparent; }
QProgressBar::chunk { background: $accent; border-radius: 6px; }
QPlainTextEdit { background: $input_bg; border: 1px solid $border; border-radius: 10px;
                 padding: 8px; font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 13px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: $card; color: $text; border: 1px solid $border; }
""")


_DARK = [True]



_QSS_WORKSPACE = Template("""
QMainWindow, QWidget#Root { background: $deep; }
QWidget#Header { background: $deep; border-bottom: 1px solid $border_soft; }
QPushButton#HeaderChip { background: $panel; border: 1px solid $border_soft; border-radius: 8px;
                         padding: 4px 10px; font-size: 13px; color: $text; text-align: center; }
QPushButton#HeaderChip:hover { background: $row_hover; }
QPushButton#HeaderChip:pressed { background: $selection; }
QPushButton#HeaderChip[mode="true"] { color: $green; }
QWidget#QueuePanel, QWidget#LinesPanel, QWidget#MediaPanel { background: $panel;
    border: 1px solid $border_soft; border-radius: 12px; }
QLabel#PanelTitle { font-size: 15px; font-weight: 700; }
QLabel#PanelCount { color: $chip_text; font-size: 13px; }
QLabel#PanelFooter { color: $chip_text; font-size: 13px; }
QFrame#Summary { background: $row; border: 1px solid $border_soft; border-radius: 8px; }
QLabel#SummaryLine { font-size: 13px; }
QLabel#SummaryMode { color: $green; font-size: 13px; }
QScrollArea#QueueScroll, QWidget#QueueHolder { background: transparent; border: none; }
QFrame#QueueRow { background: $row; border: 1px solid transparent; border-radius: 10px; }
QFrame#QueueRow:hover { background: $row_hover; }
QFrame#QueueRow[state="failed"] { background: $danger_soft; border-color: $danger_border; }
QFrame#QueueRow[selected="true"] { border-color: $blue; }
QLabel#QueueName { font-size: 13px; font-weight: 600; }
QLabel#QueueMeta { color: $chip_text; font-size: 13px; }
QLabel#QueueReason { color: $reason; font-size: 13px; }
QPushButton#Mini { background: transparent; border: 1px solid $border_soft; border-radius: 7px;
                   padding: 3px 9px; font-size: 13px; color: $text; }
QPushButton#Mini:hover { background: $row_hover; }
QPushButton#Mini:pressed { background: $selection; padding-top: 4px; padding-bottom: 2px; }
QPushButton#Mini:disabled { color: $chip_text; border-color: $border_soft; }
QToolButton#Mini { background: transparent; border: 1px solid $border_soft; border-radius: 7px;
                   padding: 3px 9px; font-size: 13px; color: $text; }
QToolButton#Mini:hover { background: $row_hover; }
QToolButton#Mini:pressed { background: $selection; padding-top: 4px; padding-bottom: 2px; }
QToolButton#Mini:disabled { color: $chip_text; border-color: $border_soft; }
QPushButton#Mini[role="undo"]:disabled { color: $chip_text; border-color: transparent; background: transparent; }
QProgressBar#RowProgress { background: #101418; border: 1px solid #2f363d; border-radius: 3px;
                           height: 6px; font-size: 1px; color: transparent; }
QProgressBar#RowProgress::chunk { background: $blue; border-radius: 2px; }
QListView#LinesView { background: transparent; border: none; outline: 0; }
QPushButton#FilterChip { background: transparent; border: 1px solid $border_soft; border-radius: 8px;
                         padding: 4px 10px; font-size: 13px; color: $chip_text; }
QPushButton#FilterChip:hover { background: $row_hover; }
QPushButton#FilterChip:pressed { background: $selection; }
QPushButton#FilterChip:checked { background: $row_hover; color: $text; border-color: #3d464f; }
QFrame#UndoStrip { background: $row; border: 1px solid $border_soft; border-radius: 8px; }
QLabel#UndoText { color: $chip_text; font-size: 13px; }
QLineEdit#InlineEdit { background: #0f1418; border: 1px solid $blue; border-radius: 6px;
                       padding: 2px 8px; font-size: 14px; }
QPushButton#PrimaryBlue { background: $blue; color: #ffffff; border: none; border-radius: 10px;
                          padding: 9px 20px; font-size: 14px; font-weight: 600; }
QPushButton#PrimaryBlue:hover { background: $blue_hover; }
QPushButton#PrimaryBlue:pressed { background: $blue_hover; padding-top: 10px; padding-bottom: 8px; }
QPushButton#PrimaryBlue:disabled { background: $row; color: $chip_text; }
QFrame#Player { background: #0a0c0e; border: 1px solid $border_soft; border-radius: 10px; }
QLabel#PlayerBadge { background: #1a2027; color: #9fb3c8; border-radius: 6px;
                     padding: 2px 8px; font-size: 13px; }
QLabel#PlayerTime { font-size: 13px; color: $text; }
QPushButton#PlayButton { background: #1a2027; border: none; border-radius: 15px; color: #ffffff;
                         font-size: 14px; }
QPushButton#PlayButton:hover { background: #232b34; }
QPushButton#PlayButton:pressed { background: #2b3540; }
QCheckBox#ExportCheck { font-size: 13px; spacing: 6px; }
QCheckBox#ExportCheck::indicator { width: 14px; height: 14px; border-radius: 4px;
                                   border: 1px solid #3d464f; background: #0f1418; }
QCheckBox#ExportCheck::indicator:checked { background: $blue; border-color: $blue; }
QLabel#ExportCount { color: $amber; font-size: 13px; }
QLabel#ExportPath { color: $chip_text; font-size: 13px; }
QFrame#StatusStrip { background: #1a1508; border: 1px solid #3a2e12; border-radius: 8px; }
QLabel#StatusText { color: $amber; font-size: 13px; }
QFrame#DetailCard { background: $row; border: 1px solid $border_soft; border-radius: 10px; }
QLabel#DetailTitle { font-size: 14px; font-weight: 600; }
QLabel#DetailMeta { color: $chip_text; font-size: 13px; }
QLineEdit#TimeField { background: $field_bg; border: 1px solid $border_soft; border-radius: 6px;
                      padding: 3px 8px; font-size: 13px; }
QWidget#StageList, QWidget#PipelineStrip { background: transparent; }
QLabel#StageTitle { color: $chip_text; font-size: 13px; font-weight: 600; }
QLabel#StageLine { font-size: 13px; }
QLabel#OutputName { color: $chip_text; font-size: 13px; }
QFrame#TimeBox { background: $field_bg; border: 1px solid $border_soft; border-radius: 7px; }
QLabel#TimeCaption { color: $chip_text; font-size: 13px; }
QLineEdit#TimeField { background: transparent; border: none; padding: 0px 2px; }
QFrame#Preflight { background: $panel; border: 1px solid $border; border-radius: 14px; }
QTableWidget#PreflightTable { background: transparent; border: none; gridline-color: transparent;
                              font-size: 13px; }
QTableWidget#PreflightTable::item { padding: 3px 8px; border-bottom: 1px solid $border_soft; }
QHeaderView::section { background: transparent; color: $chip_text; border: none;
                       font-size: 13px; padding: 3px 8px; }
QPushButton#ModeChip { background: transparent; border: 1px solid $border_soft; border-radius: 8px;
                       padding: 5px 12px; font-size: 13px; color: $chip_text; }
QPushButton#ModeChip:checked { background: #16302a; color: #4ade9b; border-color: #1e6b4c; }
QPushButton#ModeChip:pressed { background: $selection; }
QLabel#Hint { color: $chip_text; font-size: 13px; }
QComboBox#Small { font-size: 13px; padding: 1px 6px; min-height: 0px; border-radius: 6px; }
QComboBox#Small::drop-down { width: 18px; }
QComboBox#Small::down-arrow { width: 9px; height: 9px; }
QLineEdit#Field { font-size: 13px; padding: 2px 8px; min-height: 0px; }
QFrame#BurnCard { background: $row; border: 1px solid $border_soft; border-radius: 10px; }
QLabel#BurnLabel { color: $chip_text; font-size: 13px; }
QPushButton#Toggle { background: transparent; border: 1px solid $border_soft; border-radius: 7px;
                     padding: 3px 8px; font-size: 13px; color: $chip_text; }
QPushButton#Toggle:checked { background: #16302a; color: #4ade9b; border-color: #1e6b4c; }
QPushButton#Toggle:pressed { background: $selection; }
""")

def palette(dark):
    return DARK if dark else LIGHT


def current_dark():
    """آخر ثيم اتطبّق. الرسم اليدوي (المدف والموجة) بيقرا منه بدل ما يخمّن."""
    return bool(_DARK[0])


def _chevron(dark):
    """سهم القوائم: ملف SVG صغير بلون الثيم (QSS مش بيقبل SVG inline).

    بيرجع "" لو مجلد المؤقت مقفول أو مش موجود: من غير كده أي مشكلة في %TEMP%
    كانت بتوقع `apply` وتمنع التطبيق من الفتح. الستايل بيشيل الخاصية وقتها.
    """
    color = palette(dark)["muted"]
    try:
        folder = os.path.join(tempfile.gettempdir(), "subflow_qt_assets")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "chevron_%s.svg" % ("dark" if dark else "light"))
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" '
               'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>'
               % color)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(svg)
        return path.replace("\\", "/")
    except Exception:
        return ""


_SIZE_RE = None


def scale_css(text, font_scale=100):
    """بيضرب كل المقاسات المكتوبة بالبكسل في الستايل بنسبة المستخدم.

    من غير كده حجم الخط في الإعدادات بيأثر على الخط الأساسي بس، والعناوين
    والأزرار والقايمة الجانبية تفضل بنفس الحجم لأنها متعرّفة بـpx في الـQSS.
    """
    global _SIZE_RE
    import re
    if _SIZE_RE is None:
        # (?<![\w-]) عشان ما نصطادش border-width وmax-width وline-height
        _SIZE_RE = re.compile(r"(?<![\w-])(-?font-size|-?min-height|-?min-width|width|height|"
                              r"border-radius):\s*(-?[\d.]+)px")
    try:
        # 200% مسموح: ده تفضيل المستخدم لحجم الخط، مش تكبير الشاشة (اللي Qt بيتولاه).
        factor = max(0.8, min(2.0, float(font_scale) / 100.0))
    except (TypeError, ValueError):
        factor = 1.0

    def one(match):
        prop, number = match.group(1), float(match.group(2))
        if number == 0:
            return match.group(0)
        # int(x + 0.5) مش round(): بايثون بتقرّب 12.5 لـ12، والفرق بيكسر التناسب مع الخط
        return "%s: %dpx" % (prop, max(1, int(number * factor + 0.5)))

    # padding/margin ممكن يكونوا "10px 14px" — بنعالج كل رقم لوحده
    def shorthand(match):
        prop, values = match.group(1), match.group(2)
        parts = []
        for token in values.split():
            if token.endswith("px"):
                try:
                    parts.append("%dpx" % max(1, int(float(token[:-2]) * factor + 0.5)))
                    continue
                except ValueError:
                    pass
            parts.append(token)
        # الفاصلة المنقوطة جزء من الـmatch، فلازم ترجع في الناتج: من غيرها
        # الخاصية اللي بعدها بتتلزق فيها والـQSS كله ما يبقاش صالح، وQt بيرمي
        # «Could not parse application stylesheet» والتطبيق كله بيبقى من غير ستايل
        return "%s: %s;" % (prop, " ".join(parts))

    # (?<![\w-]) زي الـregex التاني: عشان ما نصطادش scroll-padding ولا -qt-padding
    text = re.sub(r"(?<![\w-])(padding|margin):\s*([^;]+);", shorthand, text)
    return _SIZE_RE.sub(one, text)


def stylesheet(dark, font_scale=100):
    values = dict(palette(dark))
    values["arrow"] = _chevron(dark)
    text = _QSS.substitute(values) + _QSS_WORKSPACE.substitute(values)
    if not values["arrow"]:
        # مفيش ملف سهم: نشيل الخاصية بدل ما نبعت url("") والستايل يبقى غلط
        text = text.replace('image: url("");', "")
    return scale_css(text, font_scale)


def font_point_size(font_scale=100):
    """حجم الخط الأساسي بعد نسبة المستخدم (90–140%)، وبحد أدنى 8 نقط."""
    try:
        scale = float(font_scale)
    except (TypeError, ValueError):
        scale = 100.0
    scale = max(80.0, min(200.0, scale))
    return max(8, int(10 * scale / 100.0 + 0.5))


def apply(app, dark, font_scale=100):
    _DARK[0] = bool(dark)
    app.setStyle("Fusion")
    load_fonts()
    font = QtGui.QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(font_point_size(font_scale))
    app.setFont(font)
    p = palette(dark)
    pal = QtGui.QPalette()
    for role, key in ((QtGui.QPalette.Window, "bg"), (QtGui.QPalette.Base, "input_bg"),
                      (QtGui.QPalette.Button, "card"), (QtGui.QPalette.Text, "text"),
                      (QtGui.QPalette.WindowText, "text"), (QtGui.QPalette.ButtonText, "text"),
                      (QtGui.QPalette.Highlight, "accent"), (QtGui.QPalette.HighlightedText, "accent_text")):
        pal.setColor(role, QtGui.QColor(p[key]))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(dark, font_scale))
