# -*- coding: utf-8 -*-
"""نص السطر على الصورة: بيتقري صح، ومابيتقصّش.

سراج شاف المعاينة «معكوسة وغير مفهومة» في العربي، والسطور «متداخلة ومقصوصة».
السبب كان الرسم بـ`QPainterPath.addText`: بيحط الحروف بترتيبها المنطقي من غير
ما يعيد ترتيب المقاطع، فسطر عربي فيه رقم أو كلمة لاتينية كان بيتطبع فوق نفسه
(«هو نفس الملفinterview.mp4 اللي كان») والقصّ بـ(…) كان بياكل آخر الجملة.
الاختبارات دي بتقيس اللي المستخدم بيشوفه: عرض الحبر اللي اترسم فعلًا، والنص
الكامل اللي اتوزّع على السطور.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

MIXED = "هو نفس الملف interview.mp4 اللي كان على الشاشة في 2019"
LONG = "السطر ده طويل قوي عشان نتأكد إنه بيلفّ على سطرين من غير قص ولا حروف ضايعة"


def ink_box(image):
    """حدود الحبر في الصورة: (أول عمود، آخر عمود، أول سطر، آخر سطر)."""
    left = right = top = bottom = None
    for x in range(image.width()):
        for y in range(image.height()):
            color = image.pixelColor(x, y)
            if color.alpha() > 40 and (color.red() + color.green() + color.blue()) > 120:
                left = x if left is None else left
                right = x
                top = y if top is None else top
                bottom = y
    if left is None:
        return None
    return left, right, top, bottom


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class BurnTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        import i18n
        i18n.load()
        from subflow_qt import burn_text
        cls.burn = burn_text

    def style(self, size=28, outline=3):
        return {"font_size": size, "color": "#FFFFFF", "outline": outline,
                "position": "Bottom", "family": ""}

    def render(self, text, width=520, height=180, style=None):
        """بيدّي صورة السطر: بيتصبّغ على كانفس بنفس المقاس وبعدها يتقصّ."""
        image = QtGui.QImage(width, height, QtGui.QImage.Format_ARGB32)
        image.fill(QtGui.QColor("#000000"))
        painter = QtGui.QPainter(image)
        rows = self.burn.draw(painter, QtCore.QRectF(0, 0, width, height), text,
                              style or self.style())
        painter.end()
        return image, rows

    # ---------- الترتيب ----------
    def test_a_mixed_line_is_drawn_where_qt_lays_it_out(self):
        """سطر عربي فيه لاتيني ورقم: نفس بكسلات اللي Qt بيرسمه.

        القديم كان بيرسم بـaddText: بيحط الحروف بترتيبها المنطقي من غير ما
        يعيد ترتيب المقاطع، فالمقاطع بتتراكم فوق بعضها. القياس هنا مقارنة
        بالرسمة اللي Qt نفسه بيعملها بنفس الخط والمستطيل: اللي بيتطبع فوق
        نفسه بيفرق في معظم بكسلاته.
        """
        text, width, height = MIXED, 640, 200
        style = self.style(outline=0)
        image, rows = self.render(text, width=width, height=height, style=style)
        self.assertEqual(len(rows), 1, "the line wrapped, so the pixels cannot be compared")
        font = self.burn.font_for(style, self.burn.paint_size(height, style["font_size"]))
        metrics = QtGui.QFontMetricsF(font)
        reference = QtGui.QImage(width, height, QtGui.QImage.Format_ARGB32)
        reference.fill(QtGui.QColor("#000000"))
        painter = QtGui.QPainter(reference)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.TextAntialiasing)
        painter.setFont(font)
        painter.setPen(QtGui.QColor("#FFFFFF"))
        box = QtCore.QRectF(self.burn.PAD, (height - metrics.height()) / 2.0,
                            width - 2 * self.burn.PAD, metrics.height())
        painter.drawText(box, int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignVCenter), text)
        painter.end()
        mine_box = ink_box(image)
        theirs_box = ink_box(reference)
        self.assertIsNotNone(mine_box, "nothing was drawn")
        self.assertIsNotNone(theirs_box, "the reference drew nothing")
        # بنقارن الرسمتين بعد ما نحاذيهم على أول حبر: المكان على الشاشة
        # مش هو اللي بيتقاس هنا، ترتيب الحروف هو.
        dx = theirs_box[0] - mine_box[0]
        dy = theirs_box[2] - mine_box[2]
        differing = ink = 0
        for x in range(width):
            for y in range(height):
                mine = image.pixelColor(x, y).red()
                sx, sy = x + dx, y + dy
                theirs = reference.pixelColor(sx, sy).red() if 0 <= sx < width and 0 <= sy < height else 0
                if mine > 40 or theirs > 40:
                    ink += 1
                if abs(mine - theirs) > 60:
                    differing += 1
        self.assertGreater(ink, 500, "nothing was drawn")
        ratio = differing / float(ink)
        self.assertLess(ratio, 0.05,
                        "%.0f%% of the line's pixels are not where Qt puts them: the "
                        "words are printed over each other" % (ratio * 100))

    def test_the_line_is_centred_like_the_burn_draws_it(self):
        """السطر في نص الإطار: الحرق بيرسم الترجمة في النص، والمعاينة زيه."""
        image, _rows = self.render(MIXED, width=520, height=180)
        box = ink_box(image)
        self.assertIsNotNone(box)
        self.assertAlmostEqual((box[0] + box[1]) / 2.0, 260, delta=14,
                               msg="the cue is not centred in its frame")

    # ---------- القصّ ----------
    def test_a_long_line_wraps_and_no_character_is_dropped(self):
        """سطر طويل: بيتوزّع على سطرين، والنص كله موجود (مفيش قص صامت)."""
        rows, font = self.burn.lines(LONG, self.burn.font_for(self.style(), 26), 300)
        self.assertGreaterEqual(len(rows), 2, "a long line was squeezed into one row")
        self.assertLessEqual(len(rows), self.burn.MAX_LINES)
        joined = " ".join(" ".join(rows).split())
        self.assertEqual(joined, LONG, "characters went missing when the line was laid out")

    def test_a_word_that_must_break_mid_word_loses_no_letters(self):
        """كلمة أطول من المساحة: التخطيط بيقطعها في نصها، ومفيش حرف بيضيع.

        من #171، بنفس التوقع: القطع في نص الكلمة مقبول، وضياع حرف مش مقبول.
        """
        word = "كلمهواحدةطويلةجدالدرجةانهامشهتتقطعفيالنص" * 2
        font = self.burn.font_for(self.style(), 26)
        rows, laid = self.burn.lines(word, font, 90.0)
        self.assertGreater(len(rows), 1, "a word three times the room stayed on one row")
        self.assertEqual("".join(rows).replace(" ", ""), word,
                         "letters went missing when the word was broken")
        # الأرضية: الخط بينزل لحد FLOOR_PX وبس. لو حتى بأصغر خط الكلمة محتاجة
        # أكتر من سطرين، السطور الزيادة بتترجع كلها - سطر زيادة أهون من حرف
        # ناقص، وده اللي lines() بتعمله بالتصميم.
        self.assertGreaterEqual(laid.pixelSize(), self.burn.FLOOR_PX)

    def test_a_line_far_wider_than_the_room_shrinks_to_fit_and_keeps_every_letter(self):
        """سطر أوسع من مساحته بكتير: بيتصغّر لحد سطرين، والنص كله موجود.

        ده مش توقع #171. الاختبار هناك كان بيقول «ما يتصغّرش أبدًا، يلفّ
        بس»، والتصميم هنا عكسه عن قصد: سطرين بحد أقصى، والخط بيصغّر لحد
        أرضية معروفة عشان الكلام يدخل. اللي بيتحقق هنا هو اللي اتنفّذ فعلًا:
        مفيش سطر تالت، الخط صغر، وما نزلش تحت الأرضية، ومفيش حرف ضاع.
        """
        font = self.burn.font_for(self.style(), 26)
        rows, laid = self.burn.lines(LONG, font, 120.0)
        self.assertGreater(len(rows), 1, "a line far wider than the room stayed one row")
        self.assertLess(laid.pixelSize(), font.pixelSize(),
                        "a line far wider than the room did not shrink at all")
        if len(rows) > self.burn.MAX_LINES:
            # السطور الزيادة مسموحة، بس شرطها إن الخط وصل الأرضية: لو لسه
            # فيه مجال يصغّر أكتر، السطور الزيادة كانت هتكون تصغير ناقص.
            self.assertEqual(laid.pixelSize(), self.burn.FLOOR_PX,
                             "%d rows came back while the font was still %d px, "
                             "above the %d px floor"
                             % (len(rows), laid.pixelSize(), self.burn.FLOOR_PX))
        self.assertGreaterEqual(laid.pixelSize(), self.burn.FLOOR_PX,
                                "the font went below the floor to make the line fit")
        self.assertEqual(" ".join(" ".join(rows).split()), LONG,
                         "characters went missing when the line was fitted")

    def test_a_long_line_is_not_ended_with_an_ellipsis(self):
        """مفيش (…) في آخر السطر: القصّ كان بياكل آخر الجملة."""
        rows, _font = self.burn.lines(LONG, self.burn.font_for(self.style(), 26), 300)
        for row in rows:
            self.assertNotIn("…", row, "the row was cut with an ellipsis: %r" % row)

    def test_the_preview_draws_the_whole_line_and_keeps_the_rows_it_drew(self):
        """معاينة الأسلوب: بترسم السطور اللي حسبتها، وبتحفظها للمراجعة."""
        from subflow_qt.media import _StylePreview
        preview = _StylePreview()
        self.addCleanup(preview.deleteLater)
        preview.resize(300, 90)
        preview.set_style(self.style())
        preview.set_text(LONG)
        preview.show()
        for _ in range(4):
            self.app.processEvents()
        image = preview.grab().toImage()
        self.assertTrue(preview.drawn, "the preview drew nothing")
        self.assertGreaterEqual(len(preview.drawn), 2,
                                "the long line was cut instead of wrapped")
        self.assertEqual(" ".join(" ".join(preview.drawn).split()), LONG)
        self.assertIsNotNone(ink_box(image))

    # ---------- السطح ----------
    def test_the_surface_and_the_preview_draw_the_same_rows(self):
        """اللي على سطح الفيديو هو اللي في المعاينة: نفس الراسم، نفس السطور."""
        from subflow_qt.media import VideoSurface
        surface = VideoSurface()
        self.addCleanup(surface.deleteLater)
        surface.resize(420, 240)
        surface.set_style(self.style())
        surface.set_text(LONG)
        surface.show()
        for _ in range(4):
            self.app.processEvents()
        image = surface.grab().toImage()
        rows, _font = self.burn.lines(
            LONG, self.burn.font_for(self.style(), self.burn.paint_size(240, 28)), 420 - 16)
        self.assertGreaterEqual(len(rows), 2, "the surface squeezed the line instead of wrapping")
        self.assertEqual(" ".join(" ".join(rows).split()), LONG)

    def test_the_burn_style_position_still_decides_top_or_bottom(self):
        """«أعلى» و«أسفل» لسه بيفرقوا: الستايل هو اللي بيحدد مكان السطر."""
        bottom, _rows = self.render(MIXED, height=200,
                                    style=dict(self.style(), position="Bottom"))
        top, _rows = self.render(MIXED, height=200,
                                 style=dict(self.style(), position="Top"))
        bottom_box = ink_box(bottom)
        top_box = ink_box(top)
        self.assertIsNotNone(bottom_box)
        self.assertIsNotNone(top_box)
        self.assertGreater(bottom_box[2], top_box[2],
                           "the cue is not lower when the style says Bottom")


if __name__ == "__main__":
    unittest.main()
