# -*- coding: utf-8 -*-
"""تصدير الترجمة لصيغ زيادة: vtt و txt و ssa و docx و pdf.

الـsrt بيتكتب في التطبيق نفسه، والـass في subtitles.write_ass. هنا الباقي.
الـPDF بيستخدم fpdf2 ومكتبات تشكيل العربي؛ HarfBuzz اختياري للضبط الأدق.
"""

import os
import re
import unicodedata
import zipfile
from functools import lru_cache
from xml.sax.saxutils import escape

import subtitles


# ---------------------------------------------------------------- vtt
def vtt_time(seconds):
    seconds = max(0.0, float(seconds))
    total = int(round(seconds * 1000))
    hours, total = divmod(total, 3600000)
    minutes, total = divmod(total, 60000)
    secs, millis = divmod(total, 1000)
    return "%02d:%02d:%02d.%03d" % (hours, minutes, secs, millis)


def write_vtt(path, rows):
    lines = ["WEBVTT", ""]
    for index, row in enumerate(rows, 1):
        body = str(row[2]).replace("\r\n", "\n").replace("\r", "\n")
        lines.append(str(index))
        lines.append("%s --> %s" % (vtt_time(row[0]), vtt_time(row[1])))
        lines.extend(body.split("\n"))
        lines.append("")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines))


# ---------------------------------------------------------------- txt
def txt_lines(rows):
    """سطور ملف TXT: سطر لكل كارت من غير توقيتات.

    العربي اللي بينتهي بحاجة محايدة (رقم أو قوس أو كلمة لاتينية) بياخد علامة
    RLM في آخره، بنفس قاعدة الحرق (subtitles.needs_rtl_mark)، عشان الترتيب
    ما يتقلبش في أي عارض نص.
    """
    lines = []
    for _start, _end, text in rows:
        value = " ".join(str(text or "").replace("\r\n", "\n").replace("\r", "\n").split())
        if not value:
            continue
        if subtitles.needs_rtl_mark(value) and not value.endswith(subtitles.RLM):
            value += subtitles.RLM
        lines.append(value)
    return lines


def write_txt(path, rows):
    """ملف نصي عادي: سطر لكل كارت، من غير أرقام ولا توقيتات."""
    lines = txt_lines(rows)
    # newline="" عشان السطر ينتهي بـCRLF مرة واحدة بالظبط، مش مرتين
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write("\r\n".join(lines) + ("\r\n" if lines else ""))


# ---------------------------------------------------------------- ssa
def write_ssa(path, rows, font="Arial", size=22, color="#FFFFFF",
              outline=2, position="Bottom"):
    """يكتب SSA (v4.00): نفس ستايل الحرق، بصيغة أقدم من ASS.

    الفرق الحقيقي عن ASS: ScriptType v4.00، وقسم [V4 Styles]، ومصفوفة الستايل
    فيها TertiaryColour وAlphaLevel، وDialogue بيبدأ بـMarked، وأرقام المحاذاة
    في v4 مختلفة (6 = فوق، مش 8).
    """
    value = str(color).lstrip("#")
    if len(value) != 6:
        value = "FFFFFF"
    primary = "&H00%s%s%s" % (value[4:6], value[2:4], value[0:2])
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
        body = str(text).replace("\r\n", "\n").replace("\n", "\\N")
        lines.append("Dialogue: Marked=0,%s,%s,Default,,0,0,0,,%s" % (
            subtitles.ass_time(start), subtitles.ass_time(end), body))
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as handle:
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


def _docx_paragraph(text, bold=False, size=None, align="right"):
    run_props = "<w:rtl/>" + ("<w:b/>" if bold else "")
    if size:
        run_props += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (size, size)
    return (
        '<w:p><w:pPr><w:bidi/><w:jc w:val="%s"/></w:pPr>'
        '<w:r><w:rPr>%s</w:rPr><w:t xml:space="preserve">%s</w:t></w:r></w:p>'
        % (align, run_props, escape(str(text)))
    )


def _docx_cell(text, width, bold=False, shade=None):
    shading = ('<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % shade) if shade else ""
    return (
        '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>'
        % (width, shading, _docx_paragraph(text, bold=bold))
    )


def write_docx(path, rows, title=""):
    """ملف Word: عنوان + جدول (# / الوقت / النص) بالعربي من اليمين للشمال."""
    body = []
    if title:
        body.append(_docx_paragraph(title, bold=True, size=32))
    header = (
        "<w:tr>"
        + _docx_cell("#", 900, bold=True, shade="EFEFEF")
        + _docx_cell("Time", 2600, bold=True, shade="EFEFEF")
        + _docx_cell("Text", 6200, bold=True, shade="EFEFEF")
        + "</w:tr>"
    )
    lines = [
        "<w:tbl><w:tblPr><w:bidiVisual/><w:tblW w:w=\"0\" w:type=\"auto\"/>"
        + _BORDERS + "</w:tblPr>"
        "<w:tblGrid><w:gridCol w:w=\"900\"/><w:gridCol w:w=\"2600\"/>"
        "<w:gridCol w:w=\"6200\"/></w:tblGrid>",
        header,
    ]
    for index, row in enumerate(rows, 1):
        start = vtt_time(row[0]).replace(".", ",")
        end = vtt_time(row[1]).replace(".", ",")
        text = str(row[2]).replace("\r\n", "\n").replace("\r", "\n")
        text_cell = (
            '<w:tc><w:tcPr><w:tcW w:w="6200" w:type="dxa"/></w:tcPr>'
            + "".join(_docx_paragraph(part) for part in (text.split("\n") or [""]))
            + "</w:tc>"
        )
        lines.append("<w:tr>"
                     + _docx_cell(str(index), 900)
                     # مسافة غير فاصلة: الوقت ما يتقسّمش على سطرين في الخانة
                     + _docx_cell("%s\u00a0-\u00a0%s" % (start, end), 3000)
                     + text_cell
                     + "</w:tr>")
    lines.append("</w:tbl>")
    body.extend(lines)
    body.append(
        '<w:p><w:pPr><w:bidi/></w:pPr></w:p>'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" '
        'w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>'
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>" + "".join(body) + "</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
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
            yield render(logical)


def write_pdf(path, rows, title=""):
    """ملف PDF بجدول بسيط: الوقت والنص، بخط فيه عربي."""
    from fpdf import FPDF

    font_path, font_name = _find_font()
    if not font_path:
        raise RuntimeError("No font with Arabic support was found on this PC")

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
            pdf.cell(0, 10, title, align="R", new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_shaping(False)
        else:
            pdf.cell(0, 10, _shape(title), align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
    pdf.set_font(font_name, size=10)
    for index, row in enumerate(rows, 1):
        start = vtt_time(row[0]).replace(".", ",")
        end = vtt_time(row[1]).replace(".", ",")
        # الرقم والقوس بيتقلبوا في سياق RTL، فبنحط علامة LTR حواليهم
        stamp = "\u202a%d)\u202c %s - %s" % (index, start, end)
        pdf.set_text_color(90, 90, 90)
        pdf.cell(0, 5, _shape(stamp), align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(20, 20, 20)
        for line in _pdf_cue_lines(pdf, row[2], native_shaping):
            pdf.cell(0, 6, line, align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_shaping(False)
        pdf.ln(1.5)
    pdf.output(path)
