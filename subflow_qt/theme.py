# -*- coding: utf-8 -*-
"""الألوان والخطوط والـQSS. نفس هوية SubFlow (الأخضر الداكن) بس بشكل أحدث."""
import os
import tempfile
from string import Template

from PySide6 import QtGui

LIGHT = dict(bg="#f5f3f1", card="#ffffff", border="#e3ded9", text="#201e1d", muted="#6b655f",
             accent="#1f7a64", accent_hover="#186553", accent_text="#ffffff",
             danger="#c93a3a", danger_hover="#a92f2f", soft="#ece8e4", input_bg="#ffffff",
             selection="#cfe9e1", side="#ffffff")
DARK = dict(bg="#151617", card="#1e2022", border="#2d3033", text="#eceae8", muted="#9b9792",
            accent="#35a085", accent_hover="#2b8970", accent_text="#0d1512",
            danger="#e05a5a", danger_hover="#c94a4a", soft="#272a2d", input_bg="#181a1c",
            selection="#24483f", side="#1a1b1d")

# ويندوز: Segoe UI فيه عربي. الباقي احتياطي لو الخط مش موجود.
FONT_FAMILIES = ["Segoe UI", "Noto Sans Arabic UI", "Noto Naskh Arabic UI", "Tahoma", "Arial"]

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
QFrame#DropZone { background: $card; border: 2px dashed $border; border-radius: 16px; }
QFrame#DropZone[hover="true"] { border-color: $accent; background: $soft; }
QLabel#DropTitle { font-size: 17px; font-weight: 600; }
QPushButton#Nav { background: transparent; border: none; border-radius: 10px;
                  padding: 10px 14px; text-align: start; font-size: 14px; }
QPushButton#Nav:hover { background: $soft; }
QPushButton#Nav:pressed { background: $selection; }
QPushButton#Nav:checked { background: $selection; color: $accent; font-weight: 600; }
QPushButton#Primary { background: $accent; color: $accent_text; border: none;
                      border-radius: 10px; padding: 10px 22px; font-size: 14px; font-weight: 600; }
QPushButton#Primary:hover { background: $accent_hover; }
QPushButton#Primary:pressed { background: $accent_hover; padding-top: 11px; padding-bottom: 9px; }
QPushButton#Primary:disabled { background: $soft; color: $muted; }
QPushButton#Danger { background: transparent; color: $danger; border: 1px solid $danger;
                     border-radius: 10px; padding: 9px 20px; font-size: 14px; }
QPushButton#Danger:hover { background: $danger; color: $accent_text; }
QPushButton#Danger:pressed { background: $danger_hover; color: $accent_text; }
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
                 padding: 8px; font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 12px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: $card; color: $text; border: 1px solid $border; }
""")


def palette(dark):
    return DARK if dark else LIGHT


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
    text = _QSS.substitute(values)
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
    app.setStyle("Fusion")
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
