# -*- coding: utf-8 -*-
"""Render surfaces at their natural size, and report size hints.

The forced-size audit (audit_shots.py) can clip a widget below its own
minimum, which is only fair for the main window (it has a real default
size). Dialogs must be measured at the size they open at.

    QT_QPA_PLATFORM=offscreen python3 tools/audit_natural.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import audit_shots as A  # noqa: E402

from PySide6 import QtWidgets  # noqa: E402

OUT = A.OUT


def grab_natural(widget, path, cap_w=1600, cap_h=1100):
    """Show the widget at the size it asks for, then grab it."""
    widget.show()
    for _ in range(8):
        A.APP.processEvents()
    hint = widget.sizeHint()
    w = min(cap_w, max(widget.minimumSizeHint().width(), hint.width()))
    h = min(cap_h, max(widget.minimumSizeHint().height(), hint.height()))
    widget.resize(w, h)
    for _ in range(8):
        A.APP.processEvents()
    widget.repaint()
    for _ in range(4):
        A.APP.processEvents()
    image = widget.grab()
    image.save(path, "PNG")
    print("  natural %-26s hint=%dx%d min=%dx%d actual=%dx%d"
          % (os.path.basename(path), hint.width(), hint.height(),
             widget.minimumSizeHint().width(), widget.minimumSizeHint().height(),
             widget.width(), widget.height()))


def main():
    A.FOLDER = tempfile.mkdtemp(prefix="subflow-nat-")
    A.SRT = A.shots.build_demo(A.FOLDER)
    A.LONG_SRT = A.build_long_srt(A.FOLDER)
    A.APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    A.i18n.load()
    os.makedirs(OUT, exist_ok=True)

    for lang in ("ar", "en"):
        print("== lang", lang)

        # --- the real default size on a 1366x768 laptop: 1342 x 708
        for name, builder in A.WORKSPACE_SURFACES:
            window, engine = A.new_window(lang)
            builder(window, engine, lang)
            window.resize(1342, 708)
            window.show()
            for _ in range(10):
                A.APP.processEvents()
            window.repaint()
            for _ in range(4):
                A.APP.processEvents()
            path = os.path.join(OUT, "%s_default_%s.png" % (name, lang))
            window.grab().save(path, "PNG")
            ws = window.workspace
            print("  default %-28s window=%dx%d ws_min=%dx%d"
                  % (name, window.width(), window.height(),
                     ws.minimumSizeHint().width(), ws.minimumSizeHint().height()))
            window.deleteLater()

        # --- dialogs at their own natural size
        for name, builder in A.DIALOG_SURFACES:
            missing = ("faster_whisper",) if name == "dlg_setup" else ()
            window, engine = A.new_window(lang, missing)
            result = builder(window, engine, lang)
            grab_natural(result, os.path.join(OUT, "nat_%s_%s.png" % (name, lang)))
            window.deleteLater()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
