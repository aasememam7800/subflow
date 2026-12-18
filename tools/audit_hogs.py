# -*- coding: utf-8 -*-
"""Print what drives the workspace's minimum size (which column, which widget)."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import audit_shots as A  # noqa: E402

from PySide6 import QtWidgets  # noqa: E402


def walk(w, depth=0, maxdepth=3):
    hint = w.minimumSizeHint()
    if hint.height() >= 40 or hint.width() >= 180 or depth <= 1:
        print("%s%-20s %-20s min=%dx%d hint=%dx%d" % (
            "  " * depth, type(w).__name__, w.objectName(),
            hint.width(), hint.height(), w.sizeHint().width(), w.sizeHint().height()))
    if depth < maxdepth:
        for c in w.findChildren(QtWidgets.QWidget, options=__import__("PySide6").QtCore.Qt.FindDirectChildrenOnly):
            walk(c, depth + 1, maxdepth)


def main():
    A.FOLDER = tempfile.mkdtemp(prefix="subflow-hogs-")
    A.SRT = A.shots.build_demo(A.FOLDER)
    A.LONG_SRT = A.build_long_srt(A.FOLDER)
    A.APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    A.i18n.load()
    print("surfaces:", [n for n, _b in A.WORKSPACE_SURFACES])
    for lang in ("ar", "en"):
        name, builder = A.WORKSPACE_SURFACES[0]
        window, engine = A.new_window(lang)
        builder(window, engine, lang)
        window.resize(1342, 708)
        window.show()
        for _ in range(10):
            A.APP.processEvents()
        ws = window.workspace
        hint = ws.minimumSizeHint()
        print("== lang %s surface %s ws_min=%dx%d" % (lang, name, hint.width(), hint.height()))
        walk(ws, 0, 3)
        window.deleteLater()


if __name__ == "__main__":
    main()
