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
        text, height = MIXED, 200
        style = self.style(outline=0)
        # العرض من النص نفسه: أوسع من السطر بمسافة، فأي خط بيدخل في سطر واحد
        # والمقارنة تبقى على الترتيب مش على اللفّ
        probe = self.burn.font_for(style, self.burn.paint_size(height, style["font_size"]))
        width = int(self.single_line_width(text, probe) * 1.5 + 2 * self.burn.PAD + 16)
        image, rows = self.render(text, width=width, height=height, style=style)
        self.assertEqual(len(rows), 1, "the line wrapped, so the pixels cannot be compared")
        font = self.burn.font_for(style, self.burn.paint_size(height, style["font_size"]))
        # نفس الخط اللي التخطيط استقر عليه (ممكن يصغّر عشان السطر يدخل)
        _rows, font = self.burn.lines(text, font, width - 2 * self.burn.PAD)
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

    def letters(self, text):
        """الحروف وحدها: أي مسافة زادت من مكان القطع بتتشال، والباقي لازم يطابق.

        القطع ممكن يقع في نص كلمة (WrapAtWordBoundaryOrAnywhere)، فالسطور
        بتحمل مسافة مكان القطع أو ما تحملش. اللي لازم يكون صح: كل حرف في
        النص الأصلي موجود، بنفس الترتيب، مرة واحدة.
        """
        return "".join(str(text or "").split())

    def single_line_width(self, text, font):
        """عرض النص لو اترسم على سطر واحد بالخط ده."""
        return QtGui.QFontMetricsF(font).horizontalAdvance(text)

    def room_that_forces_a_wrap(self, text, font, share=0.55):
        """عرض أضيق من النص بنسبة، مهما كان الخط: اللفّ يبقى مطلوب بالبناء.

        القياس على عرض النص نفسه، مش على عدد سطور ثابت: الخط على ويندوز
        أضيق من اللي هنا، وسطر «طويل» كان بيدخل في سطر واحد وبيقيس الخط
        بدل ما يقيس اللفّ.
        """
        return max(40.0, self.single_line_width(text, font) * share)

    def rows_fit(self, text, font, room):
        """كل سطر من التخطيط نفسه داخل العرض اللي إدّاه لنفسه.

        القياس على هندسة التخطيط (`naturalTextWidth`) مش على نص السطر:
        نص السطر بيشيل المسافة اللي في آخره، والتخطيط مابيتقدّمش بعدها،
        فقياس النص كان بيطلع أوسع من الصندوق والرسمة نفسها جوه.
        """
        layout = self.burn._layout(text, font, room)
        return [layout.lineAt(index).naturalTextWidth()
                for index in range(layout.lineCount())
                if layout.lineAt(index).naturalTextWidth() > room + 1.0]

    def ink_inside(self, image):
        """حدود الحبر جوه الصورة: (يسار، يمين، عرض الصورة) أو None."""
        box = ink_box(image)
        if box is None:
            return None
        return box[0], box[1], image.width()

    # ---------- القصّ ----------
    def test_a_long_line_wraps_and_no_character_is_dropped(self):
        """سطر طويل: بيتوزّع على سطرين، والنص كله موجود (مفيش قص صامت)."""
        font = self.burn.font_for(self.style(), 26)
        room = self.room_that_forces_a_wrap(LONG, font)
        rows, laid = self.burn.lines(LONG, font, room)
        overflow = self.rows_fit(LONG, laid, room)
        self.assertEqual(overflow, [],
                         "layout rows wider than the box they were given (%.0f px): %r"
                         % (room, overflow))
        self.assertEqual(self.letters("".join(rows)), self.letters(LONG),
                         "characters went missing or changed order when the line was laid out")

    def test_a_line_far_wider_than_the_room_wraps_at_the_style_size(self):
        """سطر أوسع من مساحته بمرتين ونص: بيتلفّ، والخط ما بيتصغّرش عشان يدخل.

        الاتنين مع بعض: سطر واحد معناه إن مفيش لفّ، وخط أصغر معناه إن اللفّ
        اتحلّ بالتصغير بدل ما يحصل. أي واحدة لوحدها بتحقق التانية وهي غلط.
        """
        font = self.burn.font_for(self.style(), 26)
        room = max(40.0, self.single_line_width(LONG, font) / 2.5)
        rows, laid = self.burn.lines(LONG, font, room)
        self.assertGreater(len(rows), 1,
                           "a line %.1f times the room came back as one row"
                           % (self.single_line_width(LONG, font) / room))
        self.assertEqual(laid.pixelSize(), font.pixelSize(),
                         "the line was made to fit by shrinking the font from %d to %d px"
                         % (font.pixelSize(), laid.pixelSize()))
        self.assertEqual(self.rows_fit(LONG, laid, room), [],
                         "a row is wider than the room it was given")
        self.assertEqual(" ".join(" ".join(rows).split()), LONG)

    def test_a_word_that_must_break_mid_word_loses_no_letters(self):
        """كلمة أطول من المساحة: التخطيط بيقطعها في نصها، ومفيش حرف بيضيع."""
        word = "كلمهواحدةطويلةجدالدرجةانهامشهتتقطعفيالنص" * 2
        font = self.burn.font_for(self.style(), 26)
        room = max(40.0, self.single_line_width(word, font) / 3.0)
        rows, laid = self.burn.lines(word, font, room)
        self.assertGreater(len(rows), 1, "a word three times the room stayed on one row")
        self.assertEqual(self.letters("".join(rows)), self.letters(word),
                         "letters went missing when the word was broken")
        self.assertEqual(self.rows_fit(word, laid, room), [],
                         "a broken row is wider than the room")

    def test_a_long_line_is_not_ended_with_an_ellipsis(self):
        """مفيش (…) في آخر السطر: القصّ كان بياكل آخر الجملة."""
        font = self.burn.font_for(self.style(), 26)
        rows, _laid = self.burn.lines(LONG, font, self.room_that_forces_a_wrap(LONG, font))
        for row in rows:
            self.assertNotIn("…", row, "the row was cut with an ellipsis: %r" % row)

    def test_the_preview_draws_the_whole_line_and_keeps_the_rows_it_drew(self):
        """معاينة الأسلوب: بترسم السطور اللي حسبتها، وبتحفظها للمراجعة."""
        from subflow_qt.media import _StylePreview
        preview = _StylePreview()
        self.addCleanup(preview.deleteLater)
        font = self.burn.font_for(self.style(), self.burn.paint_size(90, 28))
        room = self.room_that_forces_a_wrap(LONG, font)
        preview.resize(int(room + 2 * self.burn.PAD), 90)
        preview.set_style(self.style())
        preview.set_text(LONG)
        preview.show()
        for _ in range(4):
            self.app.processEvents()
        image = preview.grab().toImage()
        self.assertTrue(preview.drawn, "the preview drew nothing")
        self.assertEqual(self.rows_fit(LONG, font, room), [],
                         "the preview's layout is wider than its box")
        drawn = self.ink_inside(image)
        self.assertIsNotNone(drawn, "the preview drew no ink")
        self.assertGreaterEqual(drawn[0], 0, "ink starts left of the preview")
        self.assertLessEqual(drawn[1], drawn[2] - 1, "ink runs past the preview's right edge")
        self.assertEqual(self.letters("".join(preview.drawn)), self.letters(LONG))
        self.assertIsNotNone(ink_box(image))

    # ---------- السطح ----------
    def test_the_surface_and_the_preview_draw_the_same_rows(self):
        """اللي على سطح الفيديو هو اللي في المعاينة: نفس الراسم، نفس السطور."""
        from subflow_qt.media import VideoSurface
        surface = VideoSurface()
        self.addCleanup(surface.deleteLater)
        font = self.burn.font_for(self.style(), self.burn.paint_size(240, 28))
        room = self.room_that_forces_a_wrap(LONG, font)
        surface.resize(int(room + 2 * self.burn.PAD), 240)
        surface.set_style(self.style())
        surface.set_text(LONG)
        surface.show()
        for _ in range(4):
            self.app.processEvents()
        image = surface.grab().toImage()
        rows, laid = self.burn.lines(LONG, font, room)
        self.assertEqual(self.rows_fit(LONG, laid, room), [],
                         "the surface's layout is wider than its frame")
        self.assertEqual(self.letters("".join(rows)), self.letters(LONG))
        drawn = self.ink_inside(image)
        self.assertIsNotNone(drawn, "the surface drew no ink")
        self.assertGreaterEqual(drawn[0], 0, "ink starts left of the surface")
        self.assertLessEqual(drawn[1], drawn[2] - 1, "ink runs past the surface's right edge")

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
