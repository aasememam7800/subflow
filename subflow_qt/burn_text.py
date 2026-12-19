# -*- coding: utf-8 -*-
"""نص السطر بنفس شكل الحرق: لفّ، تصغير لو ما دخلش، ومن غير قصّ صامت.

ده المكان الوحيد اللي بيرسم نص الترجمة على صورة (سطح الفيديو ومعاينة الأسلوب).
قبل كده كل واحد فيهم كان بيرسم لوحده بـ`QPainterPath.addText`، وده بيحط الحروف
بترتيبها المنطقي من غير ما يعيد ترتيب المقاطع: سطر عربي فيه رقم أو كلمة لاتينية
كان بيتطبع فوق نفسه ("والمشروعوالمشروع ده بدأ في 2019")، فالمعاينة تطلع معكوسة
وغير مفهومة. `QTextLayout` هو محرك النص بتاع Qt نفسه: بيعمل الترتيب (bidi)
والتوصيل، وبيقع على خط تاني لو الخط الحالي مالوش الحرف — وده اللي بيخلي السطر
يتقري زي ما الحرق بيرسمه.

واللفّ: الحرق بيلفّ السطر على سطرين. المعاينة كانت بتقصّه بـ(…) من ناحية
وبتسيب اللي وراها، فالنص اللي المستخدم شايفه مش النص اللي هيتحرق. هنا النص
كله بيتلفّ، ولو ما دخلش بنصغّر الخط لحد ما يدخل، وبعد كده بنسيب اللي فاضل
ظاهر على سطور زيادة بدل ما نرمي حروف.
"""
import math

from PySide6 import QtCore, QtGui

from . import bidi

# أصغر حجم خط نقبل نوصل له وإحنا بنصغّر عشان السطر يدخل.
FLOOR_PX = 10
# مسافة أمان من جناب الإطار، زي اللي الحرق بيسيبها.
PAD = 8.0
# ارتفاع الـgrid اللي libass بيحسب عليه حجم الخط.
GRID_HEIGHT = 288.0


def font_for(style, pixel_size):
    """خط الحرق: العيلة من الستايل، وDemiBold زي اللي الحرق بيرسمه."""
    family = str((style or {}).get("family") or "")
    font = QtGui.QFont(family) if family else QtGui.QFont()
    font.setPixelSize(max(FLOOR_PX, int(pixel_size)))
    font.setWeight(QtGui.QFont.DemiBold)
    return font


def _rtl(text):
    return bool(bidi.is_rtl(text))


def _layout(text, font, width):
    """سطور النص بعرض معيّن، بترتيب النص نفسه (مش ترتيب الواجهة)."""
    option = QtGui.QTextOption()
    option.setWrapMode(QtGui.QTextOption.WrapAtWordBoundaryOrAnywhere)
    option.setAlignment(QtCore.Qt.AlignHCenter)
    option.setTextDirection(QtCore.Qt.RightToLeft if _rtl(text) else QtCore.Qt.LeftToRight)
    layout = QtGui.QTextLayout(str(text), font)
    layout.setTextOption(option)
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(1.0, width))
    layout.endLayout()
    return layout


def _line_texts(layout):
    """نص كل سطر من التخطيط، بالترتيب المنطقي."""
    out = []
    whole = layout.text()
    for index in range(layout.lineCount()):
        line = layout.lineAt(index)
        out.append(whole[line.textStart():line.textStart() + line.textLength()])
    return out


def lines(text, font, width):
    """(سطور, خط) — النص كله موزّع على سطور بعرض المساحة، بنفس حجم الخط.

    اللفّ هو اللي بيمنع القصّ، مش تصغير الخط: لو صغّرنا الخط عشان السطر
    يدخل، المعاينة بتكذب على الحرق (الحرق بيرسم بالحجم ده ويلفّ). فبيرجّع
    السطور اللي التخطيط طلعها، ومهما كان عددها النص كله موجود.
    """
    text = "" if text is None else str(text)
    if not text.strip():
        return [], font
    room = max(1.0, float(width))
    layout = _layout(text, font, room)
    return _line_texts(layout), font


def paint_size(rect_height, font_size):
    """حجم الخط على الشاشة: نفس مقياس libass (الخط معرّف على ارتفاع 288)."""
    scale = max(0.35, float(rect_height) / GRID_HEIGHT)
    return max(FLOOR_PX, int(float(font_size) * scale))


def draw(painter, rect, text, style=None, anchor=None):
    """بيرسم السطر جوّه `rect` زي الحرق، وبيرجّع السطور اللي اترسمت.

    الحافة (outline) بتترسم بإزاحة النص حوالين نفسه بدل ما نرسم مسار الحروف:
    المسار هو اللي كان بيطبع المقاطع فوق بعضها. الرسمة النهائية (اللون) فوق
    الإزاحات، فالسطر بيتقري عادي.
    """
    style = dict(style or {})
    if anchor is None:
        anchor = style.get("position", "Bottom")
    rect = QtCore.QRectF(rect)
    if not str(text or "").strip() or rect.width() <= 2 or rect.height() <= 2:
        return []
    font = font_for(style, paint_size(rect.height(), style.get("font_size", 28)))
    room = max(1.0, rect.width() - 2 * PAD)
    rows, font = lines(text, font, room)
    if not rows:
        return []
    metrics = QtGui.QFontMetricsF(font)
    step = metrics.height() * 1.08
    total = step * (len(rows) - 1) + metrics.ascent() + metrics.descent()
    # الكتلة أطول من الإطار: بنصغّر الرسم كله (الخط والسطور مع بعض) عشان
    # كل سطر يبان. التصغير ده في الرسم، مش في `lines`: العقد بتاع التخطيط
    # إنه يلفّ بنفس الحجم، والرسم مسؤول إن اللي اتخطّط يبان كامل.
    if total > rect.height() * 0.92:
        share = max(0.45, rect.height() * 0.92 / total)
        font = font_for(style, max(FLOOR_PX, int(font.pixelSize() * share)))
        rows, font = lines(text, font, room)
        metrics = QtGui.QFontMetricsF(font)
        step = metrics.height() * 1.08
        total = step * (len(rows) - 1) + metrics.ascent() + metrics.descent()
    if str(anchor).lower() == "top":
        top = rect.top() + rect.height() * 0.14
    else:
        top = rect.bottom() - rect.height() * 0.08 - total
    # سُمك الحافة بيتحجّم مع الخط: ٣ على grid الـ288 مش ٣ بكسل على شاشة صغيرة
    scale = max(0.35, rect.height() / GRID_HEIGHT)
    outline = int(round(int(style.get("outline", 3) or 0) * scale))
    color = QtGui.QColor(str(style.get("color") or "#FFFFFF"))
    painter.save()
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setRenderHint(QtGui.QPainter.TextAntialiasing)
    painter.setFont(font)
    for index, row in enumerate(rows):
        baseline = top + metrics.ascent() + index * step
        box = QtCore.QRectF(rect.left() + PAD, baseline - metrics.ascent(),
                            room, metrics.height())
        if outline:
            # الحافة: نفس السطر مزحزح حوالين نفسه، وبعدها اللون فوقه.
            painter.setPen(QtGui.QColor("#000000"))
            for dx, dy in _ring(outline):
                painter.drawText(box.translated(dx, dy),
                                 int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignVCenter), row)
        painter.setPen(color)
        painter.drawText(box, int(QtCore.Qt.AlignHCenter | QtCore.Qt.AlignVCenter), row)
    painter.restore()
    return rows


def _ring(width):
    """إزاحات الحافة: تمانية اتجاهات على بُعد `width` بكسل."""
    step = max(1.0, float(width))
    offsets = []
    for angle in range(0, 360, 45):
        radians = angle * math.pi / 180.0
        offsets.append((step * math.cos(radians), step * math.sin(radians)))
    return offsets
