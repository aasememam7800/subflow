# -*- coding: utf-8 -*-
"""Throwaway: does this runner give Qt a real Windows surface to paint into?"""
import os, sys
print("QT_QPA_PLATFORM env:", repr(os.environ.get("QT_QPA_PLATFORM")))
try:
    from PySide6 import QtCore, QtGui, QtWidgets
except Exception as error:
    print("no PySide6:", error); raise SystemExit(1)
app = QtWidgets.QApplication([])
print("platformName:", app.platformName())
screen = app.primaryScreen()
print("screens:", len(app.screens()))
if screen is not None:
    print("screen geometry:", screen.geometry().width(), "x", screen.geometry().height())
    print("screen dpi:", screen.logicalDotsPerInch())
    print("refresh rate:", screen.refreshRate())
print("session:", os.environ.get("SESSIONNAME"))
box = QtWidgets.QWidget()
box.resize(320, 180)
box.setStyleSheet("background: #3366cc;")
label = QtWidgets.QLabel("SubFlow display probe", box)
label.move(20, 70)
box.show()
app.processEvents()
QtCore.QThread.msleep(600)
app.processEvents()
handle = box.windowHandle()
print("windowHandle:", handle is not None)
print("visible:", box.isVisible())
print("exposed:", bool(handle is not None and handle.isExposed()))
pix = box.grab()
print("grab size:", pix.width(), "x", pix.height())
image = pix.toImage()
if image.isNull():
    print("grab image is null: no real surface")
    raise SystemExit(2)
colors = {}
for x in range(0, image.width(), 7):
    for y in range(0, image.height(), 7):
        colors[image.pixelColor(x, y).name()] = colors.get(image.pixelColor(x, y).name(), 0) + 1
top = sorted(colors.items(), key=lambda kv: -kv[1])[:4]
print("distinct sampled colours:", len(colors))
print("top colours:", top)
pix.save("probe-frame.png", "PNG")
print("saved probe-frame.png:", os.path.getsize("probe-frame.png"), "bytes")
real = len(colors) > 1 and top[0][0].lower() != "#000000"
print("REAL SURFACE:", "yes" if real else "no")
