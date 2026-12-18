# -*- coding: utf-8 -*-
"""قراءة النص من المستندات: مكتبة بايثون القياسية بس، صفر ميجابايت.

DOCX و XLSX و ODT و EPUB كلهم zip + XML، وCSV نص عادي. اللي مش بنقدر عليه
بنقول سببه بالظبط، وكل سبب رسالة مختلفة لأن لكل سبب حل مختلف عند المستخدم:

- ملف مشفّر: الرسالة تقول إنه محمي بكلمة سر، والحل إنه يشيل الحماية.
- PDF مسح ضوئي: مفيش طبقة نص، والحل إنه يجيب الملف الأصلي أو ينسخ النص.
- صيغة قديمة (.doc/.xls) أو غير مدعومة: الرسالة تقول الصيغة والبديل.

«غير مدعوم» لكله كانت هتبقى نفس غلطة مربع السحب: المستخدم مش عارف يعمل إيه.
"""
import csv
import io
import os
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
T = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
OFFICE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"

# توقيع ملفات OLE: ملفات Office القديمة، وكمان OOXML المشفّر
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

SUPPORTED = (".docx", ".xlsx", ".csv", ".tsv", ".odt", ".epub")
REFUSED = {
    ".doc": "legacy_word",
    ".xls": "legacy_excel",
    ".ppt": "legacy_powerpoint",
    ".pptx": "presentation",
    ".pages": "apple_document",
    ".numbers": "apple_document",
    ".key": "apple_document",
}


class DocumentError(Exception):
    """خطأ في مستند، ونوعه بيحدد الرسالة اللي المستخدم بيشوفها."""

    def __init__(self, kind, detail=""):
        super().__init__(detail or kind)
        self.kind = kind
        self.detail = detail


def kind_of(path):
    """نوع المستند من الامتداد، أو رفض بسبب محدد."""
    extension = os.path.splitext(str(path or ""))[1].lower()
    if extension in SUPPORTED:
        return "supported"
    if extension in REFUSED:
        return REFUSED[extension]
    return "unsupported"


def _open_zip(path):
    """فتح المستند، مع التمييز بين المشفّر والتالف.

    ملف Office المشفّر بيبقى OLE مش zip، فلازم يتقال «محمي بكلمة سر» مش
    «الملف تالف»: المستخدم عنده حل للأولى ومفيش حل للتانية.
    """
    try:
        with open(path, "rb") as handle:
            head = handle.read(8)
    except OSError as error:
        raise DocumentError("unreadable", str(error))
    if head.startswith(OLE_MAGIC):
        raise DocumentError("encrypted")
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise DocumentError("broken")


def _xml(archive, name):
    try:
        return ElementTree.fromstring(archive.read(name))
    except KeyError:
        raise DocumentError("broken", name)
    except ElementTree.ParseError:
        raise DocumentError("broken", name)


def _docx_lines(archive):
    root = _xml(archive, "word/document.xml")
    lines = []
    for paragraph in root.iter(W + "p"):
        text = "".join(node.text or "" for node in paragraph.iter(W + "t"))
        lines.append(text)
    # الجداول: صف لكل سطر، خلية مفصولة بـtab
    for table in root.iter(W + "tbl"):
        for row in table.iter(W + "tr"):
            cells = []
            for cell in row.iter(W + "tc"):
                cells.append("".join(node.text or "" for node in cell.iter(W + "t")).strip())
            if any(cells):
                lines.append("\t".join(cells))
    return lines


def _xlsx_lines(archive):
    shared = []
    if "xl/sharedStrings.xml" in archive.namelist():
        root = _xml(archive, "xl/sharedStrings.xml")
        for item in root.iter(S + "si"):
            shared.append("".join(node.text or "" for node in item.iter(S + "t")))
    names = {}
    if "xl/workbook.xml" in archive.namelist():
        book = _xml(archive, "xl/workbook.xml")
        for index, sheet in enumerate(book.iter(S + "sheet"), start=1):
            names[index] = sheet.get("name") or ("Sheet%d" % index)
    lines = []
    sheets = sorted(name for name in archive.namelist()
                    if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"))
    for position, name in enumerate(sheets, start=1):
        if lines:
            lines.append("")
        lines.append("# " + names.get(position, os.path.basename(name)))
        root = _xml(archive, name)
        for row in root.iter(S + "row"):
            cells = []
            for cell in row.iter(S + "c"):
                kind = cell.get("t") or ""
                value = ""
                if kind == "inlineStr":
                    value = "".join(node.text or "" for node in cell.iter(S + "t"))
                else:
                    raw = cell.find(S + "v")
                    value = (raw.text or "") if raw is not None else ""
                    if kind == "s" and value.strip().isdigit():
                        index = int(value)
                        value = shared[index] if 0 <= index < len(shared) else ""
                cells.append(value)
            while cells and not cells[-1].strip():
                cells.pop()
            if any(cell.strip() for cell in cells):
                lines.append("\t".join(cells))
    return lines


def _csv_lines(path, delimiter):
    # utf-8-sig الأول: ملفات Excel العربية بتيجي كده، والباقي زي ملفات النص
    with open(path, "rb") as handle:
        raw = handle.read()
    for encoding in ("utf-8-sig", "cp1256", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    rows = csv.reader(io.StringIO(text), delimiter=delimiter)
    return ["\t".join(cell for cell in row) for row in rows]


def _odt_lines(archive):
    root = _xml(archive, "content.xml")
    lines = []
    for paragraph in root.iter(T + "p"):
        lines.append("".join(paragraph.itertext()).strip())
    for heading in root.iter(T + "h"):
        lines.append("".join(heading.itertext()).strip())
    for table in root.iter(TABLE + "table"):
        for row in table.iter(TABLE + "table-row"):
            cells = ["".join(cell.itertext()).strip()
                     for cell in row.iter(TABLE + "table-cell")]
            if any(cells):
                lines.append("\t".join(cells))
    return lines


class _HtmlText(HTMLParser):
    """نص من XHTML: فقرة لكل بلوك، ومن غير أي وسوم."""

    BLOCKS = ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "br", "tr")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._buffer = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self._flush()

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            self._flush()

    def handle_data(self, data):
        self._buffer.append(data)

    def _flush(self):
        text = " ".join("".join(self._buffer).split())
        if text:
            self.parts.append(text)
        self._buffer = []

    def close(self):
        super().close()
        self._flush()


def _epub_lines(archive):
    names = archive.namelist()
    opf = ""
    if "META-INF/container.xml" in names:
        container = _xml(archive, "META-INF/container.xml")
        for node in container.iter():
            if str(node.tag).endswith("rootfile") and node.get("full-path"):
                opf = node.get("full-path")
                break
    if not opf or opf not in names:
        opf = next((name for name in names if name.endswith(".opf")), "")
    if not opf:
        raise DocumentError("broken", "opf")
    package = _xml(archive, opf)
    base = os.path.dirname(opf)
    items = {}
    for node in package.iter():
        if str(node.tag).endswith("item") and node.get("id") and node.get("href"):
            items[node.get("id")] = node.get("href")
    order = [node.get("idref") for node in package.iter()
             if str(node.tag).endswith("itemref") and node.get("idref")]
    lines = []
    for idref in order:
        href = items.get(idref)
        if not href:
            continue
        name = os.path.normpath(os.path.join(base, href)).replace("\\", "/")
        if name not in names:
            continue
        parser = _HtmlText()
        parser.feed(archive.read(name).decode("utf-8", "replace"))
        parser.close()
        lines.extend(parser.parts)
    return lines


def extract_text(path):
    """نص المستند كسطور. بيرمي DocumentError بنوع يحدد الرسالة."""
    kind = kind_of(path)
    if kind != "supported":
        raise DocumentError(kind)
    extension = os.path.splitext(str(path))[1].lower()
    if extension in (".csv", ".tsv"):
        lines = _csv_lines(path, "\t" if extension == ".tsv" else ",")
    else:
        with _open_zip(path) as archive:
            if extension == ".docx":
                lines = _docx_lines(archive)
            elif extension == ".xlsx":
                lines = _xlsx_lines(archive)
            elif extension == ".odt":
                lines = _odt_lines(archive)
            else:
                lines = _epub_lines(archive)
    lines = [line for line in lines]
    if not any(line.strip() for line in lines):
        raise DocumentError("no_text")
    return lines
