# -*- coding: utf-8 -*-
"""تصدير الترجمة لصيغ زيادة: vtt و txt و ssa و docx و pdf.

الـsrt بيتكتب في التطبيق نفسه، والـass في subtitles.write_ass. هنا الباقي.
الـPDF بيستخدم fpdf2 ومكتبات تشكيل العربي؛ HarfBuzz اختياري للضبط الأدق.
"""

import brand
import os
import re
import unicodedata
import atomic_write as _atomic
import zipfile
from functools import lru_cache
from xml.sax.saxutils import escape

import subtitles

from atomic_write import atomic_write


# ---------------------------------------------------------------- vtt
def vtt_time(seconds):
    seconds = max(0.0, float(seconds))
    total = int(round(seconds * 1000))
    hours, total = divmod(total, 3600000)
    minutes, total = divmod(total, 60000)
    secs, millis = divmod(total, 1000)
    return "%02d:%02d:%02d.%03d" % (hours, minutes, secs, millis)


# حروف WebVTT: النص ما بيتكتبش زي ما هو. & بتبدأ مرجع حرف (&amp;)، و< بتبدأ
# وسم (<b>، <c>، <v>)، واللي بعدها بيتشال من النص لو ما كانش وسم صالح — قياس
# فعلي بمحلل ffmpeg: "a & b < c" رجعت "a & b " وباقي السطر اختفى. و> كمان
# بتتقفل، وده اللي بيحل --> : السطر "one --> two" بيتكتب "one --&gt; two"
# فبيتعرض زي ما هو، وما بقاش فيه --> في النص اللي المواصفة بتمنعه
# (WebVTT 1، بلوك الكارت، البند 5: النص «must not contain the substring -->»).
_VTT_ESCAPES = (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"))


# وسوم التأكيد اللي WebVTT نفسه بيعرفها (المواصفة، الوسوم الداخلية).
_VTT_INLINE = re.compile(r"(</?[ibu]>)", re.IGNORECASE)


def vtt_text(text):
    """نص الكارت سطر سطر: وسوم التأكيد بتفضل وسم، وأي حرف تاني بيتقفل.

    `<i>` في WebVTT مايل حقيقي؛ اللي كان بيحصل إن `<` اتقفلت، فالمشاهد كان
    بيقرا `&lt;i&gt;` حوالين الكلمة بدل ما يقراها مايلة.

    الوسوم اللي بتتكتب هي اللي `subtitles.markup_runs` قررها، مش اللي شكلها
    وسم: القرار واحد في المكان الواحد. والقسمة على السطور من
    `subtitles.markup_lines`: الوسم اللي بيفتح في سطر ويقفل في اللي بعده بيتكتب
    مقفول في كل سطر، لأن WebVTT بيقرا السطر وحده - والوسم اللي ما اتقفلش في
    سطر بيسري على اللي بعده.
    """
    out = []
    for runs in subtitles.markup_lines(str(text or "")):
        pieces = []
        for segment, bold, italic, underline in runs:
            escaped = segment
            for raw, replacement in _VTT_ESCAPES:
                escaped = escaped.replace(raw, replacement)
            for flag, tag in ((italic, "i"), (bold, "b"), (underline, "u")):
                if flag:
                    escaped = "<%s>%s</%s>" % (tag, escaped, tag)
            pieces.append(escaped)
        out.append("".join(pieces))
    # السطر الفاضي في WebVTT فاصل، مش سطر: لو طلع سطر فاضي جوه الكارت، الكارت
    # بيتقفل عنده والباقي بيبقى بره. فالسطور اللي مافيهاش حاجة بتتشال.
    return "\n".join(line for line in out if line.strip())



def write_vtt(path, rows):
    lines = ["WEBVTT", ""]
    for index, row in enumerate(rows, 1):
        body = str(row[2]).replace("\r\n", "\n").replace("\r", "\n")
        lines.append(str(index))
        lines.append("%s --> %s" % (vtt_time(row[0]), vtt_time(row[1])))
        # الكارت بيتقري مرة واحدة: القسمة على السطور جوه vtt_text، فوسم بيفتح
        # في سطر ويقفل في اللي بعده بيتكتب مقفول في كل سطر بدل ما يطلع نص.
        lines.extend(vtt_text(body).split("\n"))
        lines.append("")
    with atomic_write(path, encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines))


# ---------------------------------------------------------------- txt
def txt_lines(rows):
    """سطور ملف TXT: سطر لكل كارت من غير توقيتات.

    العربي اللي بينتهي بحاجة محايدة (رقم أو قوس أو كلمة لاتينية) بياخد علامة
    RLM في آخره، بنفس قاعدة الحرق (subtitles.needs_rtl_mark)، عشان الترتيب
    ما يتقلبش في أي عارض نص.
    """
    lines = []
    for row in rows:
        if subtitles.is_blank(row):
            # مفيش كلام في الكارت، فمفيش سطر في ملف نصي. القرار بيتاخد هنا
            # بالسؤال، مش باختبار النص بعد ما يتنضف.
            continue
        value = " ".join(str(row[2] or "").replace("\r\n", "\n").replace("\r", "\n").split())
        if subtitles.needs_rtl_mark(value) and not value.endswith(subtitles.RLM):
            value += subtitles.RLM
        lines.append(value)
    return lines


def write_txt(path, rows):
    """ملف نصي عادي: سطر لكل كارت، من غير أرقام ولا توقيتات."""
    lines = txt_lines(rows)
    # newline="" عشان السطر ينتهي بـCRLF مرة واحدة بالظبط، مش مرتين
    with atomic_write(path, encoding="utf-8", newline="") as handle:
        handle.write("\r\n".join(lines) + ("\r\n" if lines else ""))


# ---------------------------------------------------------------- ssa
_LITERAL_TAG = re.compile(r"</?[ibu]>", re.IGNORECASE)


def _ssa_body(text):
    r"""نص الـDialogue: كل مقطع بيكتب حالته لما تتغير، ومفيش حالة بتفضل شغالة بعده.

    ASS ما بيعرفش `<i>`؛ اللي بيعرفه `{\\i1}`، والحالة دي بتفضل شغالة لحد ما
    حاجة تقفلها - مش لحد آخر المقطع. المقطع العادي كان بيتكتب من غير بلوك،
    فالميل اللي قبله كان بيفضل شغال على الكلمات اللي بين المقاطع: `<i>a</i> b`
    كان بيطلع `a` و`b` مايلين. البلوك بقى بيتكتب لما الحالة تتغير بس، فالسطر
    العادي اللي مافيهوش وسم بيفضل زي ما هو، والمقطع اللي بعد ميل بيتقفل.

    و`\N` مش قفلة: ASS بيكمّل الحالة على السطر اللي بعده، فكل سطر بيقفل حالته
    قبل القطع، والسطر اللي بعده بيفتحها تاني من `markup_lines` - الوسم اللي
    بيفتح في سطر ويقفل في اللي بعده بيكمل مايل في الاتنين، وبينتهي مع السطر.

    الوسم اللي مالوش قفلة بيفضل نص، زي كل صيغة تانية، وبيتكتب `<{}i>` مش
    `<i>`: بلوك الأوامر الفاضي مش بيتطبع، فاللي بيتعرض `<i>`، والقارئ اللي
    بيفسّر وسوم HTML (libass) ما بيلاقيش وسم يتفسّره.
    """
    pieces = []
    current = (False, False, False)
    for index, runs in enumerate(subtitles.markup_lines(str(text))):
        if index:
            if current != (False, False, False):
                pieces.append("{\\b0\\i0\\u0}")
                current = (False, False, False)
            pieces.append("\\N")
        for segment, bold, italic, underline in runs:
            escaped = _LITERAL_TAG.sub(lambda match: "<{}" + match.group(0)[1:],
                                       subtitles.ass_literal(segment))
            state = (bool(bold), bool(italic), bool(underline))
            if state != current:
                escaped = "{\\b%d\\i%d\\u%d}%s" % (
                    1 if bold else 0, 1 if italic else 0, 1 if underline else 0, escaped)
                current = state
            pieces.append(escaped)
    return "".join(pieces)


def write_ssa(path, rows, font="Arial", size=None, color="#FFFFFF",
              outline=2, position="Bottom"):
    """يكتب SSA (v4.00): نفس ستايل الحرق، بصيغة أقدم من ASS.

    الفرق الحقيقي عن ASS: ScriptType v4.00، وقسم [V4 Styles]، ومصفوفة الستايل
    فيها TertiaryColour وAlphaLevel، وDialogue بيبدأ بـMarked، وأرقام المحاذاة
    في v4 مختلفة (6 = فوق، مش 8).
    """
    if size is None:
        size = subtitles.DEFAULT_FONT_SIZE
    value = str(color).lstrip("#")
    if len(value) != 6:
        value = "FFFFFF"
    primary = "&H00%s%s%s" % (value[4:6], value[2:4], value[0:2])
    # سُمك الحافة من نفس المُحلّل اللي ASS والحرق بيستخدموه: "" = غياب = الافتراضي
    outline = subtitles.outline_width(outline)
    align = 6 if str(position).lower() in ("top",) else 2
    style = ("Style: Default,%s,%d,%s,&H00FFFFFF,&H00000000,&H00000000,"
             "0,0,1,%d,0,%d,30,30,30,0,1"
             % (font or "Arial", int(size), primary, int(outline), align))
    lines = [
        "[Script Info]",
        "ScriptType: v4.00",
        "Collisions: Normal",
        "PlayResX: 384",
        "PlayResY: 288",
        "Timer: 100.0000",
        "",
        "[V4 Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "TertiaryColour, BackColour, Bold, Italic, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, AlphaLevel, Encoding",
        style,
        "",
        "[Events]",
        "Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for start, end, text in rows:
        # SSA نصه زي ASS: {..} بلوك أوامر و\\N قطع سطر و\\h مسافة صلبة، فالنص
        # بيتقفل بنفس القاعدة اللي الحرق وwrite_ass بيستخدموها (subtitles.ass_literal)
        # قبل تحويل الأسطر لـ\\N، عشان الـ\\N اللي بنكتبه إحنا ما يتقفلش.
        body = _ssa_body(str(text))
        lines.append("Dialogue: Marked=0,%s,%s,Default,,0,0,0,,%s" % (
            subtitles.ass_time(start), subtitles.ass_time(end), body))
    with atomic_write(path, encoding="utf-8-sig", newline="\r\n") as handle:
        handle.write("\n".join(lines))


# --------------------------------------------------------------- docx
_DOCX_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '</Types>'
)

_DOCX_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    '</Relationships>'
)

_DOCX_DOC_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    '</Relationships>'
)

_DOCX_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
    '<w:sz w:val="24"/><w:szCs w:val="24"/>'
    '</w:rPr></w:rPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
    '<w:name w:val="Normal"/></w:style>'
    '</w:styles>'
)

_BORDERS = (
    '<w:tblBorders>'
    '<w:top w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    '<w:left w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    '<w:right w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    '</w:tblBorders>'
)


def _docx_run_props(bold=False, italic=False, underline=False, size=None):
    props = "<w:rtl/>"
    if bold:
        props += "<w:b/>"
    if italic:
        props += "<w:i/>"
    if underline:
        props += '<w:u w:val="single"/>'
    if size:
        props += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (size, size)
    return props


def _docx_paragraph(text="", bold=False, size=None, align="right", runs=None):
    """فقرة واحدة: وسم المستخدم بيتحوّل تشكيل على الـrun، مش حروف.

    `<i>` في Word مش وسم - الميل على الـrun نفسه (`<w:i/>`). السطر كان بيتكتب
    كـrun واحد بنصه الخام، فالوسم كان بيطلع في الملف حروفًا.
    """
    pieces = []
    for segment, run_bold, run_italic, run_underline in (
            runs if runs is not None else subtitles.markup_runs(str(text))):
        pieces.append(
            '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r>'
            % (_docx_run_props(bold=bold or run_bold, italic=run_italic,
                               underline=run_underline, size=size), escape(segment)))
    if not pieces:
        pieces.append('<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve"></w:t></w:r>'
                      % _docx_run_props(bold=bold, size=size))
    return ('<w:p><w:pPr><w:bidi/><w:jc w:val="%s"/></w:pPr>%s</w:p>'
            % (align, "".join(pieces)))


def _docx_cell(text, width, bold=False, shade=None):
    shading = ('<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % shade) if shade else ""
    return (
        '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>'
        % (width, shading, _docx_paragraph(text, bold=bold))
    )


# مقاسات جدول Word بالتويبس: صفحة A4 (11906) ناقص هامشين 1134 = 9638.
# الخانات بتتجمّع من الرقم ده بدل ما تتكتب بالإيد في تلات أماكن: كانت الصفوف
# بتحط 900+3000+6200 = 10100 والترويسة والـgrid بيقولوا 9700، والصفحة كلها
# 9638، فالجدول كان بيخرج بره الهامش وعمود الوقت كان بيتقسم على سطرين رغم
# المسافات غير الفاصلة اللي مكتوبة عشان ما يتقسمش.
_DOCX_PAGE_WIDTH = 11906
_DOCX_PAGE_HEIGHT = 16838
_DOCX_MARGIN = 1134
_DOCX_COLUMNS = (900, 3400, _DOCX_PAGE_WIDTH - 2 * _DOCX_MARGIN - 900 - 3400)


def write_docx(path, rows, title=""):
    """ملف Word: عنوان + جدول (# / الوقت / النص) بالعربي من اليمين للشمال."""
    body = []
    if title:
        body.append(_docx_paragraph(title, bold=True, size=32))
    number_w, time_w, text_w = _DOCX_COLUMNS
    header = (
        "<w:tr>"
        + _docx_cell("#", number_w, bold=True, shade="EFEFEF")
        + _docx_cell("Time", time_w, bold=True, shade="EFEFEF")
        + _docx_cell("Text", text_w, bold=True, shade="EFEFEF")
        + "</w:tr>"
    )
    lines = [
        # tblLayout fixed: العرض اللي مكتوب هو العرض اللي بيتنفّذ. من غيره
        # (autofit، وهو الافتراضي في OOXML) عارض ممكن يوسّع عمود عشان كلمة
        # طويلة ويرجّع الجدول بره الهامش تاني.
        "<w:tbl><w:tblPr><w:bidiVisual/><w:tblLayout w:type=\"fixed\"/>"
        "<w:tblW w:w=\"%d\" w:type=\"dxa\"/>" % (
            sum(_DOCX_COLUMNS))
        + _BORDERS + "</w:tblPr>"
        "<w:tblGrid>" + "".join('<w:gridCol w:w="%d"/>' % width for width in _DOCX_COLUMNS)
        + "</w:tblGrid>",
        header,
    ]
    for index, row in enumerate(rows, 1):
        start = vtt_time(row[0]).replace(".", ",")
        end = vtt_time(row[1]).replace(".", ",")
        text = str(row[2]).replace("\r\n", "\n").replace("\r", "\n")
        text_cell = (
            '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/></w:tcPr>' % text_w
            + "".join(_docx_paragraph(runs=runs) for runs in subtitles.markup_lines(text))
            + "</w:tc>"
        )
        lines.append("<w:tr>"
                     + _docx_cell(str(index), number_w)
                     # الخانة جوّه فقرة RTL، والفواصل والشرطة بتاخد اتجاه الفقرة،
                     # فالمدى كان بيتعرض مقلوب: 00:00:01,500 - 00:00:00,000.
                     # LRE/PDF بتحط المدى كله في مقطع LTR واحد جوّه الفقرة
                     # (نفس اللي write_pdf بيستخدمه حوالين رقم السطر)،
                     # والمسافة غير الفاصلة بتمنع القطع عند الشرطة.
                     + _docx_cell("\u202a%s\u00a0-\u00a0%s\u202c" % (start, end), time_w)
                     + text_cell
                     + "</w:tr>")
    lines.append("</w:tbl>")
    body.extend(lines)
    body.append(
        '<w:p><w:pPr><w:bidi/></w:pPr></w:p>'
        # نفس الأرقام اللي الخانات بتتجمّع منها، من نفس المكان: لو الهامش
        # اتغيّر هنا بس، الجدول يفضل على عرض الصفحة القديمة وما حدش ياخد باله.
        '<w:sectPr><w:pgSz w:w="%d" w:h="%d"/>'
        '<w:pgMar w:top="%d" w:right="%d" w:bottom="%d" w:left="%d" '
        'w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>'
        % (_DOCX_PAGE_WIDTH, _DOCX_PAGE_HEIGHT, _DOCX_MARGIN, _DOCX_MARGIN,
           _DOCX_MARGIN, _DOCX_MARGIN)
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>" + "".join(body) + "</w:body></w:document>"
    )
    # الأرشيف بيتكتب في ملف جانب الهدف وبعدين بيتحط مكانه: ZipFile(path, "w")
    # بيفضّي الهدف قبل ما يكتب، فقفل في النص كان بيسيب ملف Word مقطوع مكان
    # الملف القديم
    with _atomic.atomic_path(path) as temp:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("[Content_Types].xml", _DOCX_TYPES)
            bundle.writestr("_rels/.rels", _DOCX_RELS)
            bundle.writestr("word/_rels/document.xml.rels", _DOCX_DOC_RELS)
            bundle.writestr("word/document.xml", document)
            bundle.writestr("word/styles.xml", _DOCX_STYLES)


# ---------------------------------------------------------------- pdf
_FONT_CANDIDATES = (
    ("C:/Windows/Fonts/arial.ttf", "Arial"),
    ("C:/Windows/Fonts/tahoma.ttf", "Tahoma"),
    ("C:/Windows/Fonts/segoeui.ttf", "Segoe UI"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVu"),
    ("/usr/share/fonts/truetype/freefont/FreeSans.ttf", "FreeSans"),
)


def _find_font():
    for path, name in _FONT_CANDIDATES:
        if os.path.exists(path):
            return path, name
    return None, None


# A PDF carries one font, and a font draws only the characters its own cmap
# holds. FPDF does not treat the rest as an error: it draws nothing, so a line
# in a script the font has no glyphs for disappears from the page while the
# export still reports success. The export therefore asks the font what it can
# actually draw before it writes anything.
#
# Ranges are the blocks a subtitle file realistically carries. A character
# outside every range is still reported, under its own code point, so an
# unusual script is named rather than dropped.
_SCRIPT_RANGES = (
    ("Latin", ((0x0000, 0x024F), (0x1E00, 0x1EFF), (0x2C60, 0x2C7F),
               (0xA720, 0xA7FF), (0xAB30, 0xAB6F))),
    ("Greek", ((0x0370, 0x03FF), (0x1F00, 0x1FFF))),
    ("Cyrillic", ((0x0400, 0x052F), (0x2DE0, 0x2DFF), (0xA640, 0xA69F))),
    ("Armenian", ((0x0530, 0x058F),)),
    ("Hebrew", ((0x0590, 0x05FF),)),
    ("Arabic", ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF),
                (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))),
    ("Devanagari", ((0x0900, 0x097F), (0xA8E0, 0xA8FF))),
    ("Bengali", ((0x0980, 0x09FF),)),
    ("Gurmukhi", ((0x0A00, 0x0A7F),)),
    ("Gujarati", ((0x0A80, 0x0AFF),)),
    ("Oriya", ((0x0B00, 0x0B7F),)),
    ("Tamil", ((0x0B80, 0x0BFF),)),
    ("Telugu", ((0x0C00, 0x0C7F),)),
    ("Kannada", ((0x0C80, 0x0CFF),)),
    ("Malayalam", ((0x0D00, 0x0D7F),)),
    ("Sinhala", ((0x0D80, 0x0DFF),)),
    ("Thai", ((0x0E00, 0x0E7F),)),
    ("Lao", ((0x0E80, 0x0EFF),)),
    ("Tibetan", ((0x0F00, 0x0FFF),)),
    ("Myanmar", ((0x1000, 0x109F),)),
    ("Ethiopic", ((0x1200, 0x139F),)),
    ("Khmer", ((0x1780, 0x17FF),)),
    ("CJK", ((0x2E80, 0x2FDF), (0x3000, 0x303F), (0x3040, 0x30FF),
             (0x3100, 0x312F), (0x3130, 0x318F), (0x31A0, 0x31FF),
             (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xAC00, 0xD7AF),
             (0xF900, 0xFAFF), (0xFF00, 0xFFEF), (0x20000, 0x2FA1F))),
)


class PdfFontCoverageError(RuntimeError):
    """The export font cannot draw every script in the text."""

    def __init__(self, font_name, font_path, scripts):
        self.scripts = tuple(scripts)
        self.font_name = font_name
        self.font_path = font_path
        listed = _join_names(self.scripts)
        super().__init__(
            brand.say("PDF not written: %s has no %s glyphs, so those lines would be "
            "missing from the page. No font {product} can use on this PC covers %s.")
            % (font_name, listed, listed))


def _join_names(names):
    names = list(names)
    if len(names) <= 1:
        return names[0] if names else ""
    return ", ".join(names[:-1]) + " and " + names[-1]


def script_of(char):
    """The script a character belongs to, or None when no range claims it."""
    code = ord(char)
    for name, ranges in _SCRIPT_RANGES:
        for low, high in ranges:
            if low <= code <= high:
                return name
    return None


def scripts_in_text(text):
    """Every non-Latin script present in the text."""
    found = set()
    for char in str(text or ""):
        name = script_of(char)
        if name and name != "Latin":
            found.add(name)
    return found


@lru_cache(maxsize=8)
def _font_codepoints(font_path):
    """The code points this font can draw, or None when the file cannot be read."""
    try:
        from fontTools.ttLib import TTFont
    except Exception:
        return None
    try:
        font = TTFont(str(font_path), fontNumber=0, lazy=True)
        try:
            cmap = font.getBestCmap() or {}
        finally:
            font.close()
    except Exception:
        return None
    return frozenset(cmap)


def unrenderable_scripts(text, font_path):
    """Scripts in the text whose characters the font has no glyph for."""
    covered = _font_codepoints(font_path)
    if not covered:
        # A font we cannot read is not a font we can accuse.
        return []
    missing = {}
    for char in str(text or ""):
        if char.isspace() or unicodedata.category(char) in ("Cc", "Cf", "Cs"):
            continue
        if ord(char) in covered:
            continue
        name = script_of(char) or ("U+%04X" % ord(char))
        missing.setdefault(name, char)
    return sorted(missing)


def _pdf_check_coverage(rows, title, font_path, font_name):
    """Refuse before writing when the font cannot draw every script in the text."""
    text = "\n".join([str(title or "")] + [str(row[2]) for row in rows])
    missing = unrenderable_scripts(text, font_path)
    if missing:
        raise PdfFontCoverageError(font_name, font_path, missing)


def pdf_available():
    try:
        import fpdf  # noqa: F401
        import arabic_reshaper  # noqa: F401
        from bidi.algorithm import get_display  # noqa: F401
    except Exception:
        return False
    return _find_font()[0] is not None


@lru_cache(maxsize=1)
def _pdf_reshaper():
    from arabic_reshaper import ArabicReshaper

    # python-bidi reverses the marks along with the letters. Shift them first
    # so they follow their own glyph again after that reversal. The Allah
    # ligature would collapse several independently marked letters to one.
    return ArabicReshaper(configuration={
        "delete_harakat": False,
        "shift_harakat_position": True,
        "ARABIC LIGATURE ALLAH": False,
    })


def _shape(text, base_dir=None):
    """Return one display line in the order FPDF draws it."""
    try:
        from bidi.algorithm import get_display

        return get_display(_pdf_reshaper().reshape(str(text)), base_dir=base_dir)
    except Exception:
        return str(text)


def _pdf_wrap_line(line, fits):
    """Wrap in logical order; fits() measures the glyphs that will be drawn."""
    current = ""
    for token in re.findall(r"\s*\S+", line.rstrip()):
        candidate = current + token if current else token.lstrip()
        if fits(candidate):
            current = candidate
            continue
        if current:
            yield current
        current = token.lstrip()
        if fits(current):
            continue

        # A long unbroken word (for example a URL) still has to fit. Keep
        # combining marks with their base text when breaking such a word.
        clusters = []
        for char in current:
            if clusters and unicodedata.category(char).startswith("M"):
                clusters[-1] += char
            else:
                clusters.append(char)
        current = ""
        for cluster in clusters:
            if current and not fits(current + cluster):
                yield current
                current = ""
            current += cluster
    yield current


def _pdf_has_rtl(text):
    return any(unicodedata.bidirectional(char) in ("R", "AL", "AN") for char in text)


def _pdf_native_shaping():
    try:
        import uharfbuzz  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def _pdf_cue_lines(pdf, text, native_shaping):
    """(logical, drawn) pairs: the line as written, and the line as drawn."""
    from bidi.algorithm import get_base_level

    width = pdf.epw - 2 * pdf.c_margin
    for line in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        # A continuation inherits its source line's paragraph direction. An
        # explicit new line can start a new paragraph in the other direction.
        base_dir = "R" if get_base_level(line) else "L"

        # Pass logical Arabic to FPDF/HarfBuzz so that the font's mark
        # anchors can be applied, rather than drawing presentation forms.
        # Leave plain LTR lines on the previous rendering path.
        shape_natively = native_shaping and _pdf_has_rtl(line)
        if shape_natively:
            pdf.set_text_shaping(direction="rtl" if base_dir == "R" else "ltr")
        else:
            pdf.set_text_shaping(False)

        def render(logical):
            return logical if shape_natively else _shape(logical, base_dir)

        for logical in _pdf_wrap_line(line, lambda value: pdf.get_string_width(render(value)) <= width):
            yield logical, render(logical)


def _pdf_actual_text(logical):
    """The /ActualText value for one drawn line: the line as the author wrote it.

    A PDF does not record that two letters were drawn as one ligature, or that
    a run was placed right to left; a reader that only sees the glyphs returns
    the shaped presentation string, so copying or searching the file gives
    "اإلسكندرية" for "الإسكندرية". /ActualText on the marked-content span around
    the drawn line tells the reader what the line actually says, so extraction
    returns the logical text while the page is drawn exactly as before.

    The spec asks for a UTF-16BE string with a BOM when the text is not plain
    PDFDocEncoding, written here as a hex string so the bytes never pass
    through the content stream's own escaping.
    """
    return "<FEFF%s>" % str(logical).encode("utf-16-be").hex().upper()


def _pdf_marked_line(pdf, height, drawn, logical, align="R"):
    """Draw one line inside a span that carries its logical text.

    The drawn text, the font and the position are exactly what a bare cell()
    call writes; the span only adds the text layer a reader extracts.
    """
    # A page break inside the span would open it on one page and close it on
    # the next, so the break happens first, exactly where cell() would make it.
    if pdf.will_page_break(height):
        pdf._perform_page_break()
    marker = _pdf_actual_text(logical) if callable(getattr(pdf, "_out", None)) else None
    if marker is None:
        # A writer that cannot carry marked content still draws the page.
        pdf.cell(0, height, drawn, align=align, new_x="LMARGIN", new_y="NEXT")
        return
    pdf._out("/Span <</ActualText %s>> BDC" % marker)
    try:
        pdf.cell(0, height, drawn, align=align, new_x="LMARGIN", new_y="NEXT")
    finally:
        pdf._out("EMC")


def _pdf_plain(rows, title=""):
    """صفوف PDF والعنوان: الوسم بيتشال، مش بيتطبع.

    الخط اللي بيتبعت مع البرنامج وش واحد: مفيش له ميل ولا تخانة تانية، فـPDF
    ما يقدرش يشكّل الوسم. اللي يقدر يعمله إنه ما يطبعوش - المشاهد يقرا الكلمة،
    مش `<i>` حواليها.
    """
    return ([[row[0], row[1], subtitles.plain_markup(row[2])] for row in rows],
            subtitles.plain_markup(title))


def write_pdf(path, rows, title=""):
    """ملف PDF بجدول بسيط: الوقت والنص، بخط فيه عربي."""
    from fpdf import FPDF

    font_path, font_name = _find_font()
    if not font_path:
        raise RuntimeError("No font with Arabic support was found on this PC")
    rows, title = _pdf_plain(rows, title)
    _pdf_check_coverage(rows, title, font_path, font_name)

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(True, margin=15)
    try:
        pdf.add_font(font_name, "", font_path)
    except TypeError:
        pdf.add_font(font_name, "", font_path, uni=True)
    pdf.set_font(font_name, size=15)
    pdf.add_page()
    native_shaping = _pdf_native_shaping()
    if title:
        # File names are also Unicode and may have Arabic vowel marks.
        if native_shaping and _pdf_has_rtl(title):
            pdf.set_text_shaping()
            _pdf_marked_line(pdf, 10, title, title)
            pdf.set_text_shaping(False)
        else:
            _pdf_marked_line(pdf, 10, _shape(title), title)
        pdf.ln(2)
    pdf.set_font(font_name, size=10)
    for index, row in enumerate(rows, 1):
        start = vtt_time(row[0]).replace(".", ",")
        end = vtt_time(row[1]).replace(".", ",")
        # الرقم والقوس بيتقلبوا في سياق RTL، فبنحط علامة LTR حواليهم
        stamp = "\u202a%d)\u202c %s - %s" % (index, start, end)
        pdf.set_text_color(90, 90, 90)
        _pdf_marked_line(pdf, 5, _shape(stamp), stamp)
        pdf.set_text_color(20, 20, 20)
        for logical, drawn in _pdf_cue_lines(pdf, row[2], native_shaping):
            _pdf_marked_line(pdf, 6, drawn, logical)
        pdf.set_text_shaping(False)
        pdf.ln(1.5)
    # نفس السبب: fpdf بيكتب على المسار على طول، والقفل في النص بيسيب PDF ناقص
    with _atomic.atomic_path(path) as temp:
        pdf.output(temp)
