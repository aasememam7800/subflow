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
QFrame#Card { background: $card; border: 1px solid $border; border-radius: 14px; }
QFrame#DropZone { background: $card; border: 2px dashed $border; border-radius: 16px; }
QFrame#DropZone[hover="true"] { border-color: $accent; background: $soft; }
QLabel#DropTitle { font-size: 17px; font-weight: 600; }
QPushButton#Nav { background: transparent; border: none; border-radius: 10px;
                  padding: 10px 14px; text-align: start; font-size: 14px; }
QPushButton#Nav:hover { background: $soft; }
QPushButton#Nav:checked { background: $selection; color: $accent; font-weight: 600; }
QPushButton#Primary { background: $accent; color: $accent_text; border: none;
                      border-radius: 10px; padding: 10px 22px; font-size: 14px; font-weight: 600; }
QPushButton#Primary:hover { background: $accent_hover; }
QPushButton#Primary:disabled { background: $soft; color: $muted; }
QPushButton#Danger { background: transparent; color: $danger; border: 1px solid $danger;
                     border-radius: 10px; padding: 9px 20px; font-size: 14px; }
QPushButton#Danger:hover { background: $danger; color: $accent_text; }
QPushButton#Danger:disabled { color: $muted; border-color: $border; }
QPushButton#Ghost { background: transparent; border: 1px solid $border; border-radius: 10px;
                    padding: 8px 16px; }
QPushButton#Ghost:hover { background: $soft; }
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
    """سهم القوائم: ملف SVG صغير بلون الثيم (QSS مش بيقبل SVG inline)."""
    color = palette(dark)["muted"]
    folder = os.path.join(tempfile.gettempdir(), "subflow_qt_assets")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "chevron_%s.svg" % ("dark" if dark else "light"))
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" '
           'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>'
           % color)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(svg)
    return path.replace("\\", "/")


def stylesheet(dark):
    values = dict(palette(dark))
    values["arrow"] = _chevron(dark)
    return _QSS.substitute(values)


def apply(app, dark):
    app.setStyle("Fusion")
    font = QtGui.QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(10)
    app.setFont(font)
    p = palette(dark)
    pal = QtGui.QPalette()
    for role, key in ((QtGui.QPalette.Window, "bg"), (QtGui.QPalette.Base, "input_bg"),
                      (QtGui.QPalette.Button, "card"), (QtGui.QPalette.Text, "text"),
                      (QtGui.QPalette.WindowText, "text"), (QtGui.QPalette.ButtonText, "text"),
                      (QtGui.QPalette.Highlight, "accent"), (QtGui.QPalette.HighlightedText, "accent_text")):
        pal.setColor(role, QtGui.QColor(p[key]))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(dark))
