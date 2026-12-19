# -*- coding: utf-8 -*-
"""دليل نافذي لـ#140: أرتفاع قائمة السطور وعدد صفوف الخرج في الشجرة كلها.

بيشتغل على الشاشة الحقيقية (QT_QPA_PLATFORM=windows) وبيطبع أرقام، مش أحكام.
بيبحث في النافذة كلها، مش في الـworkspace بس، وبيسجّل المخفي مع الظاهر،
وبيطبع سلسلة الأب لكل نتيجة لحد النافذة.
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


def chain_of(widget, top):
    parts = []
    node = widget
    seen = 0
    while node is not None and seen < 40:
        name = type(node).__name__
        on = node.objectName()
        parts.append(name + ("#" + on if on else ""))
        if node is top:
            break
        node = node.parentWidget()
        seen += 1
    return " <- ".join(parts)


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

print("EVIDENCE --- outputs row, searched in the whole window")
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
workspace = window.workspace


def region_of(widget):
    if row.isAncestorOf(widget):
        return "card"
    if workspace.isAncestorOf(widget):
        return "workspace_outside_card"
    if widget is workspace:
        return "workspace_itself"
    return "outside_workspace"


hits = []
for widget in window.findChildren(QtWidgets.QWidget):
    if needle in text_of(widget):
        hits.append(widget)

visible_hits = [w for w in hits if w.isVisible() and not w.isHidden()]
hidden_hits = [w for w in hits if w not in visible_hits]
print("EVIDENCE window: widgets_showing_clip.srt=%d (visible=%d hidden=%d)" %
      (len(hits), len(visible_hits), len(hidden_hits)))
for region in ("card", "workspace_outside_card", "workspace_itself", "outside_workspace"):
    in_region = [w for w in hits if region_of(w) == region]
    print("EVIDENCE region %s: widgets_showing_clip.srt=%d" % (region, len(in_region)))

for widget in hits:
    state = "visible" if (widget.isVisible() and not widget.isHidden()) else "hidden"
    print("EVIDENCE hit: class=%s objectName=%r state=%s region=%s chain=%s" %
          (type(widget).__name__, widget.objectName(), state, region_of(widget),
           chain_of(widget, window)))

# النطاقات القديمة زي ما هي، عشان الفرق بينها وبين النافذة كلها يبان
for label, scope in (("queue", window.workspace.queue), ("queue_card", row), ("workspace", workspace)):
    scoped = [w for w in scope.findChildren(QtWidgets.QWidget)
              if w.isVisible() and needle in text_of(w)]
    print("EVIDENCE scoped %s: widgets_showing_clip.srt=%d" % (label, len(scoped)))

from subflow_qt.strings import tr as _tr
needle_title = _tr("outputs_word")
title_hits = [w for w in window.findChildren(QtWidgets.QWidget)
              if needle_title.strip() and text_of(w).strip() == needle_title.strip()]
print("EVIDENCE outputs_title=%r widgets_in_window=%d" %
      (needle_title, len(title_hits)))
for widget in title_hits:
    state = "visible" if (widget.isVisible() and not widget.isHidden()) else "hidden"
    print("EVIDENCE title hit: class=%s objectName=%r state=%s region=%s chain=%s" %
          (type(widget).__name__, widget.objectName(), state, region_of(widget),
           chain_of(widget, window)))
print("EVIDENCE --- every widget that mentions .srt, whole window")
for widget in window.findChildren(QtWidgets.QWidget):
    text = text_of(widget)
    if ".srt" in text.lower():
        state = "visible" if (widget.isVisible() and not widget.isHidden()) else "hidden"
        print("EVIDENCE srt mention: class=%s objectName=%r state=%s region=%s text=%r chain=%s" %
              (type(widget).__name__, widget.objectName(), state, region_of(widget),
               text[:160], chain_of(widget, window)))

print("EVIDENCE card_height=%d" % row.height())
window.close()
