# -*- coding: utf-8 -*-
"""شريط التصدير بيفضل جوه النافذة، في المقاس الصغير كمان."""
import unittest

from test_qt import HAVE_QT, WorkspaceFixture, wait_until

if HAVE_QT:
    from test_qt import QtCore, QtWidgets


def outside_controls(window, bar):
    """كل زرار ظاهر في الشريط ومكانه برّه مستطيل النافذة."""
    outside = []
    for child in bar.findChildren(QtWidgets.QWidget):
        if not child.isVisible() or child.width() <= 0 or child.height() <= 0:
            continue
        top_left = child.mapTo(window, QtCore.QPoint(0, 0))
        rect = QtCore.QRect(top_left, child.size())
        if not window.rect().contains(rect):
            outside.append((child.objectName() or child.__class__.__name__, rect))
    return outside


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class BottomBarTest(WorkspaceFixture, unittest.TestCase):
    def _window_at(self, width, height):
        _engine, window = self.make()
        window.show()
        self.assertTrue(wait_until(self.app, lambda: window.isVisible()))
        window.resize(width, height)
        for _ in range(20):
            self.app.processEvents()
        return window

    def test_every_control_in_the_bar_is_inside_the_window_at_1366x700(self):
        # ١٣٦٦×٧٠٠ هو المقاس اللي الصف انقاس عنده: الشريط كان آخِر عنصر في
        # تخطيط المساحة، والسكرول كان بيحرّكه لتحت حرف النافذة (زر التصدير
        # كان بيتحسب على y=718 في نافذة 700). الشريط دلوقتي برّه السكرول.
        window = self._window_at(1366, 700)
        bar = window.workspace.export_bar
        self.assertEqual(window.size(), QtCore.QSize(1366, 700))
        self.assertEqual(outside_controls(window, bar), [])
        self.assertLessEqual(bar.mapTo(window, QtCore.QPoint(0, bar.height())).y(),
                             window.height())

    def test_every_control_in_the_bar_is_inside_the_window_at_its_minimum(self):
        # وعند أصغر مقاس النافذة نفسها: ده اللي الشريط الثابت بيكسب فيه،
        # لأن المحتوى بيسكرول والشريط لازم يفضل مكانه.
        window = self._window_at(1366, 700)
        minimum = window.minimumSize()
        self.assertGreater(minimum.width(), 0)
        window.resize(minimum)
        for _ in range(20):
            self.app.processEvents()
        # النافذة فعلاً نزلت للمقاس الأدنى: ده اللي الشرط اللي بعده بيفترضه،
        # و`height() <= max(minimum, height())` كان بيعبّر عن نفسه.
        self.assertLessEqual(window.height(), minimum.height(),
                             "the window did not take its minimum size: %dx%d "
                             "against a %dx%d minimum"
                             % (window.width(), window.height(),
                                minimum.width(), minimum.height()))
        bar = window.workspace.export_bar
        self.assertEqual(outside_controls(window, bar), [])
        # ومش راكب على المحتوى: الشريط تحت منطقة السكرول، مش فوقها
        scroll_bottom = window.scroll.mapTo(window, QtCore.QPoint(0, window.scroll.height())).y()
        bar_top = bar.mapTo(window, QtCore.QPoint(0, 0)).y()
        self.assertGreaterEqual(bar_top, scroll_bottom - 1)
