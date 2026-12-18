# -*- coding: utf-8 -*-
"""Before/after renders for the layout fix: 1060x760 and 1342x708, ar+en."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import audit_shots as A  # noqa: E402

from PySide6 import QtWidgets  # noqa: E402

SIZES = ((1060, 760), (1342, 708))
PICK = ("ws_empty", "ws_queued", "ws_running", "ws_failed", "lines_longcue", "video_burn")


def main():
    A.FOLDER = tempfile.mkdtemp(prefix="subflow-after-")
    A.SRT = A.shots.build_demo(A.FOLDER)
    A.LONG_SRT = A.build_long_srt(A.FOLDER)
    A.APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    A.i18n.load()
    os.makedirs(A.OUT, exist_ok=True)
    for lang in ("ar", "en"):
        for size in SIZES:
            for name, builder in A.WORKSPACE_SURFACES:
                if name not in PICK:
                    continue
                window, engine = A.new_window(lang)
                builder(window, engine, lang)
                window.resize(*size)
                window.show()
                for _ in range(8):
                    A.APP.processEvents()
                window.repaint()
                for _ in range(3):
                    A.APP.processEvents()
                out = os.path.join(A.OUT, "after_%s_%dx%d_%s.png" % (name, size[0], size[1], lang))
                window.grab().save(out, "PNG")
                print("  %-40s %dx%d" % (os.path.basename(out), window.width(), window.height()))
                window.deleteLater()


if __name__ == "__main__":
    main()
