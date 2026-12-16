# -*- coding: utf-8 -*-
"""Bounded event pumping for the Qt tests.

`app.processEvents()` with no argument drains the queue until it is empty. On a real
Windows Qt build that can block on a paint or a native event that never drains, which
is how the theme test hung the CI job twice.

This helper used to run a nested `QEventLoop.exec()` and quit it from a
`QTimer.singleShot`. That was worse: on Windows the timer never fired, so `exec()`
waited forever - the same unbounded wait in a different shape. There is no nested
loop now. `processEvents(flags, maxtime)` returns after at most `maxtime`
milliseconds whatever is still queued, so it cannot hang.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

DEFAULT_MILLISECONDS = 10


def pump(app=None, milliseconds=DEFAULT_MILLISECONDS):
    """Process pending Qt events for at most `milliseconds`, then return."""
    try:
        from PySide6 import QtCore, QtWidgets
    except Exception:          # من غير PySide6 مفيش أحداث تتفضّى
        return
    app = app or QtWidgets.QApplication.instance()
    if app is None:
        return
    app.processEvents(QtCore.QEventLoop.AllEvents, int(milliseconds))
