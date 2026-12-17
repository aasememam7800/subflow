# -*- coding: utf-8 -*-
"""قراءة المستندات: zip + XML من المكتبة القياسية، ورسائل رفض مختلفة لكل سبب."""
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import documents  # noqa: E402

DOCX_BODY = """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>الفقرة الأولى</w:t></w:r></w:p>
    <w:p><w:r><w:t>Second paragraph</w:t></w:r></w:p>
    <w:tbl>
      <w:tr><w:tc><w:p><w:r><w:t>خلية</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>cell</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
  </w:body>
</w:document>"""

XLSX_SHARED = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <si><t>الاسم</t></si><si><t>العمر</t></si><si><t>أحمد</t></si>
</sst>"""

XLSX_SHEET = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row>
    <row><c t="s"><v>2</v></c><c><v>30</v></c></row>
  </sheetData>
</worksheet>"""

XLSX_BOOK = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheets><sheet name="البيانات" sheetId="1"/></sheets>
</workbook>"""

ODT_CONTENT = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
  xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body><office:text>
    <text:p>سطر أول</text:p>
    <text:p>second line</text:p>
  </office:text></office:body>
</office:document-content>"""

EPUB_CONTAINER = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles>
</container>"""

EPUB_OPF = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf">
  <manifest>
    <item id="c1" href="ch1.xhtml"/>
    <item id="c2" href="ch2.xhtml"/>
  </manifest>
  <spine><itemref idref="c1"/><itemref idref="c2"/></spine>
</package>"""

EPUB_CH1 = "<html><body><p>الفصل الأول</p></body></html>"
EPUB_CH2 = "<html><body><p>Chapter two</p></body></html>"


def _zip(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name, body in entries.items():
            archive.writestr(name, body)
    return path


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def path(self, name):
        return os.path.join(self.folder, name)

    def test_docx_gives_one_line_per_paragraph_and_one_per_table_row(self):
        target = _zip(self.path("a.docx"), {"word/document.xml": DOCX_BODY})
        lines = documents.extract_text(target)
        self.assertIn("الفقرة الأولى", lines)
        self.assertIn("Second paragraph", lines)
        self.assertIn("خلية\tcell", lines)

    def test_xlsx_is_a_line_per_row_with_the_sheet_name_kept(self):
        # الخلايا مش فقرات: الصف هو الوحدة، والخلية مفصولة بـtab
        target = _zip(self.path("a.xlsx"), {
            "xl/sharedStrings.xml": XLSX_SHARED,
            "xl/workbook.xml": XLSX_BOOK,
            "xl/worksheets/sheet1.xml": XLSX_SHEET,
        })
        lines = documents.extract_text(target)
        self.assertIn("# البيانات", lines)
        self.assertIn("الاسم\tالعمر", lines)
        self.assertIn("أحمد\t30", lines)

    def test_csv_keeps_quoted_commas_together(self):
        target = self.path("a.csv")
        with open(target, "w", encoding="utf-8-sig", newline="") as handle:
            handle.write('name,note\n"Smith, John",ok\n')
        lines = documents.extract_text(target)
        self.assertEqual(lines[1], "Smith, John\tok")

    def test_odt_reads_paragraphs(self):
        target = _zip(self.path("a.odt"), {"content.xml": ODT_CONTENT})
        lines = documents.extract_text(target)
        self.assertIn("سطر أول", lines)
        self.assertIn("second line", lines)

    def test_epub_follows_the_spine_order(self):
        target = _zip(self.path("a.epub"), {
            "META-INF/container.xml": EPUB_CONTAINER,
            "OEBPS/content.opf": EPUB_OPF,
            "OEBPS/ch1.xhtml": EPUB_CH1,
            "OEBPS/ch2.xhtml": EPUB_CH2,
        })
        lines = documents.extract_text(target)
        self.assertEqual([line for line in lines if line in ("الفصل الأول", "Chapter two")],
                         ["الفصل الأول", "Chapter two"])

    def test_an_encrypted_office_file_is_not_called_broken(self):
        # ملف Office المشفّر OLE مش zip: الرسالة لازم تقول محمي بكلمة سر
        target = self.path("locked.docx")
        with open(target, "wb") as handle:
            handle.write(documents.OLE_MAGIC + b"\x00" * 64)
        with self.assertRaises(documents.DocumentError) as caught:
            documents.extract_text(target)
        self.assertEqual(caught.exception.kind, "encrypted")

    def test_a_broken_zip_is_not_called_encrypted(self):
        target = self.path("broken.docx")
        with open(target, "wb") as handle:
            handle.write(b"PK\x03\x04 not really a zip")
        with self.assertRaises(documents.DocumentError) as caught:
            documents.extract_text(target)
        self.assertEqual(caught.exception.kind, "broken")

    def test_legacy_and_undocumented_formats_are_refused_by_name(self):
        for name, kind in (("old.doc", "legacy_word"), ("old.xls", "legacy_excel"),
                           ("deck.pptx", "presentation"), ("x.pages", "apple_document")):
            self.assertEqual(documents.kind_of(self.path(name)), kind)
        with self.assertRaises(documents.DocumentError) as caught:
            documents.extract_text(self.path("old.doc"))
        self.assertEqual(caught.exception.kind, "legacy_word")

    def test_a_document_with_no_text_says_so(self):
        target = _zip(self.path("empty.docx"), {"word/document.xml":
                                                '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                                                'wordprocessingml/2006/main"><w:body/></w:document>'})
        with self.assertRaises(documents.DocumentError) as caught:
            documents.extract_text(target)
        self.assertEqual(caught.exception.kind, "no_text")
