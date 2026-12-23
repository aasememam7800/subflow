# -*- coding: utf-8 -*-
"""الغياب مش صفر: اللي البانل بيقوله هو اللي المعاينة بترسمه فعلًا.

الاختبار بيمشي على المسار الحقيقي: البانل بيقول القيمة اللي عنده، والـworkspace
بيدفع الستايل للمعاينة زي ما بيعمل لما المستخدم يغيّر حاجة، وdrawForeground
بيرسم. الراسم بقى `burn_text.draw`، فالأداة بتقرا اللي الراسم شافه: الستايل اللي
وصله، وسُمك الحافة اللي حسبها - مش نص في الملف.

وسُمك الحافة بيتحجّم مع السطح (٣ على grid الـ288 مش ٣ بكسل على شاشة صغيرة)،
فالاختبار بيثبت تلاتة: القيمة بتوصل للراسم، والحافة اللي بيحسبها هي القيمة على
مقياس السطح، وأي قيمة مش صفر بتطلع حافة باينة - مش صفر.
"""
import unittest

from subtitles import DEFAULT_OUTLINE
from test_qt import HAVE_QT, FakeEngine, WorkspaceFixture

# نفس ثوابت الراسم، مكتوبة هنا عشان الاختبار يقول القاعدة بنفسه.
GRID_HEIGHT = 288.0
FLOOR = 0.35


def ring_for(outline, height):
    """اللي المفروض الراسم يحسبه: القيمة على مقياس السطح، وأقل حافة باينة = ١."""
    scale = max(FLOOR, float(height) / GRID_HEIGHT)
    width = int(round(int(outline) * scale))
    return max(1, width) if outline else 0


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class OutlineDefaultTest(WorkspaceFixture, unittest.TestCase):
    def _drawn(self, surface):
        """(المستطيل اللي الراسم اترسم فيه، الستايل اللي وصله، سُمك الحافة)."""
        from PySide6 import QtCore, QtGui
        from subflow_qt import burn_text

        seen = []
        rings = []
        real_draw, real_ring = burn_text.draw, burn_text._ring

        def recording_draw(painter, rect, text, style=None, anchor=None):
            seen.append((QtCore.QRectF(rect), dict(style or {})))
            return real_draw(painter, rect, text, style, anchor)

        def recording_ring(width):
            rings.append(width)
            return real_ring(width)

        burn_text.draw = recording_draw
        burn_text._ring = recording_ring
        image = QtGui.QImage(320, 180, QtGui.QImage.Format_ARGB32)
        image.fill(QtCore.Qt.black)
        painter = QtGui.QPainter(image)
        try:
            surface.set_text("سطر تجريبي")
            surface.drawForeground(painter, QtCore.QRectF(0, 0, 320, 180))
        finally:
            burn_text.draw = real_draw
            burn_text._ring = real_ring
            painter.end()
        if not seen:
            return None, None, None
        rect, style = seen[-1]
        return rect, style, (rings[-1] if rings else None)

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
        rect, style, ring = self._drawn(workspace.player.surface)
        self.assertEqual(shown, expected,
                         "the panel showed %r for outline=%r" % (shown, outline))
        self.assertIsNotNone(style, "the preview never reached the renderer")
        # القيمة اللي البانل بيقولها هي اللي وصلت للراسم، صريحة أو بالافتراضي
        self.assertEqual(int(style.get("outline", DEFAULT_OUTLINE)), shown,
                         "the renderer was given %r while the panel showed %r "
                         "(outline=%r)" % (style.get("outline"), shown, outline))
        # والحافة اللي الراسم بيحسبها هي القيمة على مقياس السطح
        self.assertEqual(ring, ring_for(shown, rect.height()) or None,
                         "the renderer drew a %r ring for %r on a %rpx surface"
                         % (ring, shown, rect.height()))
        # وأي قيمة مش صفر لازم تطلع حافة باينة
        if shown:
            self.assertGreaterEqual(ring, 1,
                                    "outline=%r rendered as no outline at all" % (shown,))

    def test_no_outline_key_means_the_one_default(self):
        self._check(None, DEFAULT_OUTLINE)

    def test_a_stored_zero_is_still_no_outline(self):
        self._check(0, 0)

    def test_a_stored_value_is_left_alone(self):
        self._check(5, 5)

    def test_a_non_zero_outline_is_never_invisible_on_the_smallest_surface(self):
        """أصغر سطح بيرسم عليه التطبيق ٤٨ بكسل (ارتفاع المعاينة الأدنى).

        القيمة ١ مش في الليستة اللي البانل بيعرضها، لكنها بتوصل من ملف إعدادات
        أو من ستايل قديم. على ٤٨ بكسل كان التقريب بيحوّلها لصفر، فالحافة تختفي
        والقيمة تفضل في الإعدادات من غير أثر.
        """
        from PySide6 import QtCore, QtGui
        from subflow_qt import burn_text

        rings = []
        real_ring = burn_text._ring

        def recording_ring(width):
            rings.append(width)
            return real_ring(width)

        burn_text._ring = recording_ring
        image = QtGui.QImage(200, 48, QtGui.QImage.Format_ARGB32)
        image.fill(QtCore.Qt.black)
        painter = QtGui.QPainter(image)
        try:
            rows = burn_text.draw(painter, QtCore.QRectF(0, 0, 200, 48), "سطر",
                                  {"outline": 1, "color": "#FFFFFF"}, "Bottom")
        finally:
            burn_text._ring = real_ring
            painter.end()
        self.assertTrue(rows, "the renderer drew nothing at all")
        self.assertTrue(rings, "outline=1 on the 48px preview drew no outline at all")
        self.assertGreaterEqual(rings[-1], 1, "outline=1 drew a %r ring" % (rings[-1],))

    def test_a_surface_with_no_style_pushed_still_draws_the_default(self):
        """الحالة الأولى للسطح قبل ما البانل يبعت أي ستايل - وستايل فاضي."""
        from PySide6 import QtCore, QtGui
        from subflow_qt.media import VideoSurface

        for label, prepare in (("no style pushed", lambda s: None),
                               ("an empty style", lambda s: s.set_style({}))):
            surface = VideoSurface()
            prepare(surface)
            rect, style, ring = self._drawn(surface)
            self.assertIsNotNone(style, "%s: the surface never reached the renderer" % label)
            self.assertEqual(ring, ring_for(DEFAULT_OUTLINE, rect.height()),
                             "%s drew a %r ring on a %rpx surface"
                             % (label, ring, rect.height()))
            self.assertGreaterEqual(ring, 1, "%s drew no outline at all" % label)


if __name__ == "__main__":
    unittest.main()
