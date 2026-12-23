# -*- coding: utf-8 -*-
"""الغياب مش صفر: اللي البانل بيقوله هو اللي المعاينة بترسمه فعلًا.

الاختبار بيمشي على المسار الحقيقي: البانل بيقول القيمة اللي عنده، والـworkspace
بيدفع الستايل للمعاينة زي ما بيعمل لما المستخدم يغيّر حاجة، وdrawForeground
بيرسم، والاختبار بيقرا سمك القلم اللي الرسم استخدمه - مش نص في الملف.
"""
import unittest

from test_qt import HAVE_QT, FakeEngine, WorkspaceFixture


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class OutlineDefaultTest(WorkspaceFixture, unittest.TestCase):
    def _drawn_width(self, surface):
        """سمك القلم اللي drawForeground رسم بيه، أو None لو مفيش رسم حدود."""
        from PySide6 import QtCore, QtGui
        from subflow_qt import media

        recorded = []
        real_pen = QtGui.QPen

        def recording_pen(*args, **kwargs):
            pen = real_pen(*args, **kwargs)
            recorded.append(pen.width())
            return pen

        class Shim(object):
            def __getattr__(self, name):
                return getattr(QtGui, name)

        shim = Shim()
        shim.QPen = recording_pen

        image = QtGui.QImage(320, 180, QtGui.QImage.Format_ARGB32)
        image.fill(QtCore.Qt.black)
        painter = QtGui.QPainter(image)
        real = media.QtGui
        media.QtGui = shim
        try:
            surface.set_text("سطر تجريبي")
            surface.drawForeground(painter, QtCore.QRectF(0, 0, 320, 180))
        finally:
            media.QtGui = real
            painter.end()
        return recorded[-1] if recorded else None

    def _check(self, outline, expected):
        values = FakeEngine().load_settings()
        values.pop("outline", None)
        if outline is not None:
            values["outline"] = outline
        engine, window = self.make(settings=values)
        workspace = window.workspace
        shown = int(workspace.burn_panel.outline.currentData())
        # نفس المسار اللي البانل بيرسله لما القيمة بتتغير
        workspace._style_changed({})
        drawn = self._drawn_width(workspace.player.surface)
        self.assertEqual(shown, expected,
                         "the panel showed %r for outline=%r" % (shown, outline))
        # صفر معناه مفيش حدود، فمفيش قلم يتسجّل
        expected_drawn = expected if expected else None
        self.assertEqual(drawn, expected_drawn,
                         "the preview drew with %r while the panel showed %r (outline=%r)"
                         % (drawn, shown, outline))

    def test_no_outline_key_means_the_one_default(self):
        self._check(None, 2)

    def test_a_stored_zero_is_still_no_outline(self):
        self._check(0, 0)

    def test_a_stored_value_is_left_alone(self):
        self._check(5, 5)

    def test_a_surface_with_no_style_pushed_still_draws_the_default(self):
        """الحالة الأولى للسطح قبل ما البانل يبعت أي ستايل - وستايل فاضي."""
        from PySide6 import QtCore, QtGui
        from subflow_qt.media import VideoSurface

        for label, prepare in (("no style pushed", lambda s: None),
                               ("an empty style", lambda s: s.set_style({}))):
            surface = VideoSurface()
            prepare(surface)
            image = QtGui.QImage(320, 180, QtGui.QImage.Format_ARGB32)
            image.fill(QtCore.Qt.black)
            painter = QtGui.QPainter(image)
            try:
                surface.set_text("سطر تجريبي")
                recorded = []
                real_pen = QtGui.QPen

                def recording_pen(*args, **kwargs):
                    pen = real_pen(*args, **kwargs)
                    recorded.append(pen.width())
                    return pen

                class Shim(object):
                    def __getattr__(self, name):
                        return getattr(QtGui, name)

                shim = Shim()
                shim.QPen = recording_pen
                from subflow_qt import media
                real = media.QtGui
                media.QtGui = shim
                try:
                    surface.drawForeground(painter, QtCore.QRectF(0, 0, 320, 180))
                finally:
                    media.QtGui = real
            finally:
                painter.end()
            self.assertEqual(recorded[-1] if recorded else None,
                             __import__("subtitles").DEFAULT_OUTLINE,
                             "%s drew with %r" % (label, recorded[-1] if recorded else None))


if __name__ == "__main__":
    unittest.main()
