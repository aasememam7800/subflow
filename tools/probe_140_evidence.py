# -*- coding: utf-8 -*-
"""دليل نافذي لـ#140: أرتفاع قائمة السطور وعدد صفوف الخرج على كارت الطابور.

بيشتغل على الشاشة الحقيقية (QT_QPA_PLATFORM=windows) وبيطبع أرقام، مش أحكام.
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")):
    sys.path.insert(0, path)

from PySide6 import QtCore, QtWidgets          # noqa: E402

try:                                            # Windows console is cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import i18n                                     # noqa: E402
from test_qt import FakeEngine, make_srt, make_video   # noqa: E402
from subflow_qt import theme                    # noqa: E402
from subflow_qt.state import MODE_TRANSCRIBE    # noqa: E402
from subflow_qt.window import MainWindow        # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
print("EVIDENCE platformName:", app.platformName())
for screen in app.screens():
    print("EVIDENCE screen: %dx%d dpi=%s" % (screen.size().width(), screen.size().height(),
                                             screen.logicalDotsPerInch()))
i18n.load()


def shown(widget):
    return widget is not None and widget.isVisible() and not widget.isHidden()


def build(lang):
    i18n.set_language(lang)
    engine = FakeEngine()
    values = engine.load_settings()
    values["ui_language"] = lang
    theme.apply(app, True, 100)
    window = MainWindow(engine, values)
    window.apply_direction()
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    return engine, window


def text_of(widget):
    for attr in ("text", "toPlainText"):
        getter = getattr(widget, attr, None)
        if callable(getter):
            try:
                value = getter()
            except Exception:
                continue
            if isinstance(value, str) and value:
                return value
    return ""


print("EVIDENCE --- toolbar rows and line-list height")
for lang in ("en", "ar"):
    engine, window = build(lang)
    panel = window.workspace.lines
    tops = {widget.mapTo(panel, QtCore.QPoint(0, 0)).y()
            for widget, _key in panel.tool_buttons.values() if shown(widget)}
    more = getattr(panel, "more_btn", None)
    if shown(more):
        tops.add(more.mapTo(panel, QtCore.QPoint(0, 0)).y())
    toolbar_rows = sorted(tops)
    print("EVIDENCE %s opening: toolbar_rows=%d line_list_height=%d" %
          (lang, len(toolbar_rows), panel.view.height()))
    window.workspace._toggle_burn_panel(True)
    for _ in range(3):
        app.processEvents()
    print("EVIDENCE %s burn_bar_open: line_list_height=%d" % (lang, panel.view.height()))
    window.workspace._toggle_burn_panel(False)
    app.processEvents()
    window.close()
    window.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)

print("EVIDENCE --- outputs row on the queue card")
i18n.set_language("ar")
engine, window = build("ar")
folder = tempfile.mkdtemp()
window.add_paths([make_video(folder, "clip.mp4")])
entry = window.batch.files[0]
entry.plan({"denoise": True}, MODE_TRANSCRIBE)
entry.outputs = [{"kind": "srt", "path": make_srt(folder, "clip.srt", lines=1)}]
window.workspace.refresh_pipeline(entry)
app.processEvents()
row = window.workspace.queue.rows[0]
row.toggle_expanded()
app.processEvents()

needle = "clip.srt"
from subflow_qt.strings import tr as _tr
needle_title = _tr("outputs_word")


def count(scope, label):
    hits = []
    for widget in scope.findChildren(QtWidgets.QWidget):
        if not widget.isVisible():
            continue
        text = text_of(widget)
        if needle in text:
            hits.append(widget)
    print("EVIDENCE %s: widgets_showing_%s=%d" % (label, needle, len(hits)))
    for widget in hits:
        owner = widget.parent()
        where = []
        for name, part in (("strip", getattr(row, "strip", None)),
                           ("stage_list", getattr(row, "stage_list", None))):
            if part is not None and hasattr(part, "isAncestorOf") and part.isAncestorOf(widget):
                where.append(name)
        print("EVIDENCE   hit: %s objectName=%r inside=%s parent=%s" %
              (type(widget).__name__, widget.objectName(), where or ["card"], type(owner).__name__))


count(window.workspace.queue, "queue")
count(row, "queue_card")
count(window.workspace, "workspace")
print("EVIDENCE outputs_title=%r" % needle_title)
titles = [w for w in row.findChildren(QtWidgets.QWidget)
          if w.isVisible() and needle_title.strip() and text_of(w).strip() == needle_title.strip()]
print("EVIDENCE outputs_title_widgets_in_card=%d" % len(titles))
print("EVIDENCE card_height=%d" % row.height())
window.close()
