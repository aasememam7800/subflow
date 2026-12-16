# -*- coding: utf-8 -*-
"""Bounded event pumping for the Qt tests.

`app.processEvents()` with no argument drains the queue until it is empty. On a real
Windows Qt build that can block on a paint or a native event that never drains, which
is exactly how the theme test hung the CI job twice. `pump()` runs a nested event loop
with a timer that quits it after a few milliseconds, so it always returns.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

DEFAULT_MILLISECONDS = 10


def pump(app=None, milliseconds=DEFAULT_MILLISECONDS):
    """Process pending Qt events for a bounded time, then return."""
    try:
        from PySide6 import QtCore, QtWidgets
    except Exception:
        return
    app = app or QtWidgets.QApplication.instance()
    if app is None:
        return
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(milliseconds), loop.quit)
    loop.exec()
