# -*- coding: utf-8 -*-
"""Measure the rendered surfaces: clipping, overflow, overlap, sub-minimum widgets.

    QT_QPA_PLATFORM=offscreen python3 tools/audit_probe.py > audit/probe.txt
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import audit_shots as A  # noqa: E402

from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

import i18n  # noqa: E402
from subflow_qt import theme  # noqa: E402

SKIP = (QtWidgets.QScrollBar, QtWidgets.QAbstractScrollArea,
        QtWidgets.QCheckBox)


def path_of(widget):
    parts = []
    node = widget
    while node is not None and len(parts) < 6:
        name = node.objectName()
        cls = node.__class__.__name__
        parts.append("%s%s" % (cls, "#" + name if name else ""))
        node = node.parentWidget()
    return " < ".join(parts)


def text_of(widget):
    if hasattr(widget, "text") and callable(widget.text):
        try:
            return str(widget.text())
        except Exception:
            return ""
    return ""


def visible_children(widget):
    out = []
    for child in widget.findChildren(QtWidgets.QWidget):
        if child.isVisible() and child.width() > 0 and child.height() > 0:
            out.append(child)
    return out


def rect_in(widget, ancestor):
    """widget geometry mapped into ancestor coordinates."""
    point = widget.mapTo(ancestor, QtCore.QPoint(0, 0))
    return QtCore.QRect(point, widget.size())


def measure(root, label):
    findings = []
    widgets = [root] + visible_children(root)

    for widget in widgets:
        if isinstance(widget, SKIP):
            continue
        hint = widget.sizeHint()
        minimum = widget.minimumSizeHint()
        w, h = widget.width(), widget.height()
        text = text_of(widget)
        is_label = isinstance(widget, QtWidgets.QLabel)
        is_button = isinstance(widget, QtWidgets.QAbstractButton)
        wraps = is_label and widget.wordWrap()
        if widget.minimumWidth() == w and widget.maximumWidth() == w:
            continue  # deliberately fixed width, judged by text check below

        # 1. control below its usable minimum
        if minimum.width() > w + 1 and not wraps:
            findings.append({"kind": "below-min-width", "widget": path_of(widget),
                             "text": text[:60], "width": w, "min_width": minimum.width(),
                             "text_px": widget.fontMetrics().horizontalAdvance(text) if text else 0})
        if minimum.height() > h + 1:
            findings.append({"kind": "below-min-height", "widget": path_of(widget),
                             "text": text[:60], "height": h, "min_height": minimum.height()})

        # 2. text wider than the control that shows it
        if text and (is_label or is_button):
            need = widget.fontMetrics().horizontalAdvance(text)
            pad = 6 if is_button else 2
            if need > w - pad and not wraps:
                findings.append({"kind": "text-overflow", "widget": path_of(widget),
                                 "text": text[:60], "text_px": need, "width": w})

    # 3. sibling overlap
    for parent in widgets:
        kids = [k for k in parent.children()
                if isinstance(k, QtWidgets.QWidget) and k.isVisible()
                and not isinstance(k, QtWidgets.QAbstractScrollArea)
                and k.width() > 0 and k.height() > 0]
        for index, left in enumerate(kids):
            for right in kids[index + 1:]:
                a = left.geometry()
                b = right.geometry()
                inter = a.intersected(b)
                if inter.width() > 2 and inter.height() > 2:
                    area = inter.width() * inter.height()
                    if area > 0.25 * min(a.width() * a.height(), b.width() * b.height()):
                        findings.append({"kind": "overlap",
                                         "widget": path_of(left) + "  ><  " + path_of(right),
                                         "box": [inter.x(), inter.y(), inter.width(), inter.height()]})

    # 4. child drawn outside its parent
    for parent in widgets:
        bounds = parent.rect()
        for child in parent.children():
            if not isinstance(child, QtWidgets.QWidget) or not child.isVisible():
                continue
            if child.width() == 0 or child.height() == 0:
                continue
            box = child.geometry()
            if not bounds.contains(box) and box.width() > 8 and box.height() > 8:
                findings.append({"kind": "outside-parent", "widget": path_of(child),
                                 "child": [box.x(), box.y(), box.width(), box.height()],
                                 "parent": [bounds.width(), bounds.height()]})

    print("### %s  (%d findings)" % (label, len(findings)))
    for item in findings:
        print(json.dumps(item, ensure_ascii=False))
    print()
    return findings


def main():
    A.FOLDER = tempfile.mkdtemp(prefix="subflow-probe-")
    A.SRT = A.shots.build_demo(A.FOLDER)
    A.LONG_SRT = A.build_long_srt(A.FOLDER)
    A.APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    i18n.load()
    os.makedirs(A.OUT, exist_ok=True)

    only = [a for a in sys.argv[1:] if not a.isdigit()]
    sizes = [int(a) for a in sys.argv[1:] if a.isdigit()] or [1060, 1366]
    langs = ["ar", "en"]

    for lang in langs:
        for width in sizes:
            height = 760 if width == 1060 else 768
            for name, builder in A.WORKSPACE_SURFACES:
                if only and name not in only:
                    continue
                window, engine = A.new_window(lang)
                result = builder(window, engine, lang)
                target = result if result is not None else window
                target.setParent(None)
                target.setFixedSize(width, height)
                target.show()
                for _ in range(8):
                    A.APP.processEvents()
                measure(target, "%s_%d_%s" % (name, width, lang))
                window.deleteLater()
            for name, builder in A.DIALOG_SURFACES:
                if only and name not in only:
                    continue
                missing = ("faster_whisper",) if name == "dlg_setup" else ()
                window, engine = A.new_window(lang, missing)
                result = builder(window, engine, lang)
                result.setParent(None)
                result.setFixedSize(width - 60, height - 60)
                result.show()
                for _ in range(8):
                    A.APP.processEvents()
                measure(result, "%s_%d_%s" % (name, width, lang))
                window.deleteLater()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
