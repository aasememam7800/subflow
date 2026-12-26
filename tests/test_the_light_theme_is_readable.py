# -*- coding: utf-8 -*-
"""الثيم الفاتح بيتقاس بالبكسل، مش بوجود قاعدة في الـstylesheet.

العيوب اللي الملف ده اتكتب عشانها: السطر المحدد وخانتي التوقيت وكارت الملف
الفاشل كانوا بيرسموا خلفية غامقة مكتوبة بالرقم، والنص بياخد لون الـpalette
الفاتح - فالنص الغامق على الغامق بيطلع 1.04:1 و1.12:1. اختبار بيقول «القاعدة
موجودة» كان بيعدّي على التلاتة.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6 import QtWidgets, QtCore  # noqa: E402

import subflow_qt.theme as theme  # noqa: E402

AA_NORMAL = 4.5


def _luminance(rgb):
    def channel(value):
        value = value / 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(first, second):
    a, b = _luminance(first), _luminance(second)
    high, low = max(a, b), min(a, b)
    return (high + 0.05) / (low + 0.05)


def _colours(image, rect=None):
    counts = {}
    if rect is None:
        rect = (0, 0, image.width(), image.height())
    left, top, width, height = rect
    for y in range(top, min(top + height, image.height())):
        for x in range(left, min(left + width, image.width())):
            colour = image.pixelColor(x, y)
            key = (colour.red(), colour.green(), colour.blue())
            counts[key] = counts.get(key, 0) + 1
    return counts


def _text_and_background(image, rect=None):
    """الخلفية = اللون الأكتر، والنص = اللون اللي بيبعد عنها وأكتر من 5 بكسل.

    القياس جوه مستطيل العنصر نفسه: على مستوى النافذة كلها أكبر لون مش الخلفية
    بيبقى عنصر تاني، والقياس يعدّي وهو بيقيس حاجة تانية خالص.
    """
    counts = _colours(image, rect)
    background = max(counts, key=counts.get)
    others = [c for c, n in counts.items() if n >= 5 and c != background]
    if not others:
        return None, background
    text = max(others, key=lambda c: abs(_luminance(c) - _luminance(background)))
    return text, background


class TheLightThemeIsReadable(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def render(self, build, dark):
        theme.apply(self.app, dark)
        self.app.processEvents()
        widget = build()
        widget.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
        widget.resize(360, 90)
        widget.show()
        self.app.processEvents()
        image = widget.grab().toImage()
        widget.hide()
        return image

    def assert_readable(self, image, what, rect=None):
        text, background = _text_and_background(image, rect)
        self.assertIsNotNone(text, "%s: the render has no text pixels" % what)
        ratio = contrast(text, background)
        self.assertGreaterEqual(
            ratio, AA_NORMAL,
            "%s: %s on %s is %.2f:1, below AA (%.1f)"
            % (what, text, background, ratio, AA_NORMAL))

    def time_box(self):
        box = QtWidgets.QFrame()
        box.setObjectName("TimeBox")
        layout = QtWidgets.QVBoxLayout(box)
        caption = QtWidgets.QLabel("Time")
        caption.setObjectName("TimeCaption")
        field = QtWidgets.QLineEdit("00:00:12,340")
        field.setObjectName("TimeField")
        layout.addWidget(caption)
        layout.addWidget(field)
        return box

    def failed_row(self):
        row = QtWidgets.QFrame()
        row.setObjectName("QueueRow")
        row.setProperty("state", "failed")
        layout = QtWidgets.QVBoxLayout(row)
        name = QtWidgets.QLabel("clip.mp4")
        name.setObjectName("QueueName")
        meta = QtWidgets.QLabel("the engine stopped")
        meta.setObjectName("QueueMeta")
        layout.addWidget(name)
        layout.addWidget(meta)
        return row

    def _region(self, widget, child):
        point = child.mapTo(widget, QtCore.QPoint(0, 0))
        return (point.x(), point.y(), child.width(), child.height())

    def test_the_time_field_is_readable_in_both_themes(self):
        for dark in (True, False):
            widget = self.time_box()
            image = self.render(lambda: widget, dark)
            for child in widget.findChildren(QtWidgets.QWidget):
                if child.objectName() in ("TimeCaption", "TimeField"):
                    self.assert_readable(image, "%s (%s)" % (child.objectName(),
                                                             "dark" if dark else "light"),
                                         self._region(widget, child))

    def test_the_failed_row_is_readable_in_both_themes(self):
        for dark in (True, False):
            widget = self.failed_row()
            image = self.render(lambda: widget, dark)
            for child in widget.findChildren(QtWidgets.QWidget):
                if child.objectName() in ("QueueName", "QueueMeta"):
                    self.assert_readable(image, "%s (%s)" % (child.objectName(),
                                                             "dark" if dark else "light"),
                                         self._region(widget, child))
