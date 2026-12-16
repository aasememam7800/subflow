# -*- coding: utf-8 -*-
"""تصدير الترجمة لصيغ زيادة: vtt و docx و pdf.

الـsrt والـtxt بيتكتبوا في التطبيق نفسه، والـass في subtitles.write_ass.
هنا الباقي. مفيش مكتبات مطلوبة غير fpdf2 للـpdf (لو مش موجودة بنقول للمستخدم).
"""

import os
import zipfile
from xml.sax.saxutils import escape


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


def write_txt(path, rows):
    """الترجمة كنص عادي: سطر لكل كارت، من غير تايم كود. نفس ترتيب الملف."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            text = str(row[2] if len(row) > 2 else "").replace("\r", "").strip()
            if text:
                handle.write(text + "\n")
    return path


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


def _shape(text):
    """يظبط شكل الحروف العربية (وصل الحروف) واتجاه السطر."""
    text = str(text)
    if not text:
        return ""
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
    except Exception:
        return text
    try:
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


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
    if title:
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
        text = " ".join(str(row[2]).replace("\r\n", "\n").replace("\r", "\n").split("\n"))
        pdf.multi_cell(0, 6, _shape(text), align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)
    pdf.output(path)
