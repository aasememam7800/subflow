# -*- coding: utf-8 -*-
"""جملتان وسهم بيقولوا حاجة مش موجودة أو في المكان الغلط.

«كل السطور تمام» كانت بتظهر على طابور فاضي: جملة طمأنة على حاجة مش موجودة.
وسهم «المزيد» كان بيتحسب من اليمين دايمًا، ففي العربي - اللي النص بيبدأ من
اليمين - كان بيقعد فوق أول حرف.
"""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture

if HAVE_QT:
    from PySide6 import QtCore, QtGui, QtWidgets


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TheInterfaceDoesNotLie(WorkspaceFixture, unittest.TestCase):
    def test_an_empty_queue_says_nothing_about_its_lines(self):
        _engine, window = self.make(lang="en")
        bar = window.workspace.export_bar
        bar.set_counts(0, 0)
        self.assertEqual(bar.count.text(), "",
                         "an empty queue still claims something about its lines: %r"
                         % (bar.count.text(),))
        bar.set_counts(0, 5)
        self.assertTrue(bar.count.text(),
                        "a queue with five clean lines says nothing at all")
        bar.set_counts(2, 5)
        self.assertIn("2", bar.count.text())

    def test_the_more_arrow_sits_where_the_text_starts(self):
        from subflow_qt.lines import MoreButton
        for direction, expected in ((QtCore.Qt.RightToLeft, "padding-left"),
                                    (QtCore.Qt.LeftToRight, "padding-right")):
            button = MoreButton("more")
            self.addCleanup(button.deleteLater)
            button.setLayoutDirection(direction)
            button._place_the_arrow()
            self.assertIn(expected, button.styleSheet(),
                          "in %s the arrow's space is not reserved on the side the "
                          "text starts from: %r"
                          % (direction, button.styleSheet()))

    def test_the_arrow_is_drawn_on_the_side_the_text_starts(self):
        """القياس على الإحداثي اللي الرسم بيستخدمه، مش على الستايل شيت.

        السهم بيتحسب في paintEvent، فالحارس لازم يشوف الرسم نفسه: بنسجّل
        النقاط اللي painter بيرسمها ونقيس منها.
        """
        from unittest import mock
        from subflow_qt.lines import MoreButton
        for direction, side in ((QtCore.Qt.RightToLeft, "left"),
                                (QtCore.Qt.LeftToRight, "right")):
            button = MoreButton("more")
            self.addCleanup(button.deleteLater)
            button.setLayoutDirection(direction)
            button.resize(120, 30)
            drawn = []
            original = QtGui.QPainter.drawPolyline

            def record(painter, *args, _drawn=drawn, _original=original):
                points = args[-1]
                _drawn.append([(point.x(), point.y()) for point in points])
                return _original(painter, *args)

            with mock.patch.object(QtGui.QPainter, "drawPolyline", record):
                button.grab()
            self.assertTrue(drawn, "the arrow was not drawn at all in %s" % (direction,))
            arrow_x = drawn[0][1][0]      # نقطة السهم الوسطى
            width = button.width()
            if side == "left":
                self.assertLess(arrow_x, width / 2.0,
                                "in %s the arrow is drawn on the right (x=%s of %s)"
                                % (direction, arrow_x, width))
            else:
                self.assertGreater(arrow_x, width / 2.0,
                                   "in %s the arrow is drawn on the left (x=%s of %s)"
                                   % (direction, arrow_x, width))



    def test_a_dialog_never_opens_bigger_than_the_screen(self):
        """حد أدنى ثابت أكبر من الشاشة بيحط أزرار النافذة بره الشاشة."""
        from subflow_qt import widgets

        class Screen(object):
            def __init__(self, width, height):
                self._rect = QtCore.QRect(0, 0, width, height)

            def availableGeometry(self):
                return self._rect

        dialog = QtWidgets.QDialog()
        self.addCleanup(dialog.deleteLater)
        dialog.screen = lambda: Screen(1024, 600)
        widgets.cap_to_screen(dialog, 760, 620)
        self.assertLessEqual(dialog.minimumSize().height(), 600 - 40,
                             "the dialog still asks for %d pixels of height on a "
                             "600-pixel screen" % dialog.minimumSize().height())
        self.assertLessEqual(dialog.minimumSize().width(), 1024 - 40)

        roomy = QtWidgets.QDialog()
        self.addCleanup(roomy.deleteLater)
        roomy.screen = lambda: Screen(1920, 1080)
        widgets.cap_to_screen(roomy, 760, 620)
        self.assertEqual(roomy.minimumSize().height(), 620,
                         "a roomy screen lost its intended minimum")


if __name__ == "__main__":
    unittest.main(verbosity=2)
