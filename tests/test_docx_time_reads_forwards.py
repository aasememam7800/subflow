# -*- coding: utf-8 -*-
"""ملف Word: المدى الزمني بيتقرا من البداية للنهاية، والجدول بيدخل في الصفحة.

العيب: خانة الوقت جوّه فقرة RTL. الأرقام في نص زي «00:00:00,000 - 00:00:01,500»
بتنقسم لمقطعين منفصلين عند الشرطة والمسافة، والمقطعين بياخدوا اتجاه الفقرة،
فالترتيب البصري بيتقلب والقارئ بيشوف «00:00:01,500 - 00:00:00,000» — مدى مقلوب
في كل صف. ولما الخانة تضيق، القطع بيقع عند الشرطة كمان، فالمدى بيتقسم على سطرين.

الإصلاح: المدى كله في مقطع LTR معزول (U+2066 … U+2069) جوّه الفقرة، وعمود الوقت
اتوسّع لللي بيشيله. الاختبار بيدخل من exports.write_docx — نفس البوابة اللي
«تصدير Word» بينادي عليها — وبيقرا الـdocument.xml اللي طلع منها.
"""
import os
import re
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import exports  # noqa: E402

ROWS = [[0.0, 1.5, "مرحبا بالعالم"],
        [1.5, 3.0, "سطر تاني"],
        [3600.0, 3601.25, "بعد ساعة"]]
STAMP = re.compile(r"\d\d:\d\d:\d\d,\d\d\d\s*-\s*\d\d:\d\d:\d\d,\d\d\d")
# أي زوج علامات بيعزل المدى كمقطع LTR: LRI/PDI أو LRE/PDF.
ISOLATORS = (("\u2066", "\u2069"), ("\u202a", "\u202c"))


class DocxTimeReadsForwards(unittest.TestCase):
    """البوابة: exports.write_docx، اللي «تصدير Word» بينادي عليها."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="docx-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.path = os.path.join(self.home, "out.docx")
        exports.write_docx(self.path, ROWS, title="ترجمة")
        with zipfile.ZipFile(self.path) as bundle:
            self.xml = bundle.read("word/document.xml").decode("utf-8")
        self.cells = [body for body in re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", self.xml, re.S)]

    def _stamps(self):
        found = [text for text in self.cells if STAMP.search(text)]
        self.assertTrue(found, "the export wrote no time range at all")
        return found

    def test_each_interval_is_isolated_so_it_reads_start_first(self):
        """من غير عزل، فقرة RTL بتعرض «نهاية - بداية» في كل صف."""
        for stamp in self._stamps():
            opens = [(open_mark, close_mark) for open_mark, close_mark in ISOLATORS
                     if stamp.startswith(open_mark) and stamp.endswith(close_mark)]
            self.assertTrue(opens, "the time range %r is not isolated from the "
                                   "right-to-left paragraph" % stamp)
            open_mark, close_mark = opens[0]
            inside = stamp[len(open_mark):-len(close_mark)]
            start, end = [part.strip() for part in re.split(r"\s*-\s*", inside)]
            self.assertLess(inside.index(start), inside.index(end),
                            "the interval is written end-first: %r" % inside)

    def test_the_table_fits_inside_the_page_margins(self):
        """عرض الجدول لازم يساوي مجموع خاناته ويدخل بين الهامشين."""
        page = int(re.search(r'<w:pgSz w:w="(\d+)"', self.xml).group(1))
        margin = int(re.search(r'<w:pgMar w:top="\d+" w:right="(\d+)"', self.xml).group(1))
        usable = page - 2 * margin
        grid = [int(width) for width in re.findall(r'<w:gridCol w:w="(\d+)"', self.xml)]
        self.assertTrue(grid, "the table has no grid")
        self.assertLessEqual(sum(grid), usable,
                             "the grid is %d twips wide on a %d twip page" % (sum(grid), usable))
        for row in re.findall(r"<w:tr>.*?</w:tr>", self.xml, re.S):
            widths = [int(width) for width in re.findall(r'<w:tcW w:w="(\d+)"', row)]
            self.assertEqual(widths, grid, "a row disagrees with the table grid: %r" % (widths,))

    def test_the_table_declares_its_widths_are_fixed(self):
        """حارس، مش إثبات عيب: الملف بيقول إن العرض ثابت، ومش بيقول إن Word
        بيحترمه — Word مش موجود على الجهاز اللي شغّل الاختبار.

        اللي بيتم إثباته: العنصر اللي بيخلّي العرض اللي مكتوب هو العرض اللي
        بيتنفّذ موجود، وtblW بوحدات مطلقة (dxa) بتساوي مجموع الأعمدة، والمجموع
        بيساوي عرض الصفحة ناقص الهامشين — يعني الملف متسق جوّاه. اللي مش بيتم
        إثباته: إن Word فعلاً بيرسمه كده. من غير العنصر ده الافتراضي في OOXML
        هو autofit، وعارض ممكن يوسّع عمود عشان كلمة طويلة ويرجّع الجدول بره
        الهامش تاني — نفس العيب اللي فوق راجع من باب تاني.
        """
        table_props = re.search(r"<w:tblPr>.*?</w:tblPr>", self.xml, re.S).group(0)
        self.assertIn('<w:tblLayout w:type="fixed"/>', table_props,
                      "the table leaves its column widths to the renderer's autofit")
        tbl_w = re.search(r'<w:tblW w:w="(\d+)" w:type="(\w+)"/>', table_props)
        self.assertIsNotNone(tbl_w, "the table declares no width at all")
        self.assertEqual(tbl_w.group(2), "dxa", "the table width is not absolute")
        grid = [int(width) for width in re.findall(r'<w:gridCol w:w="(\d+)"', self.xml)]
        page = int(re.search(r'<w:pgSz w:w="(\d+)"', self.xml).group(1))
        margins = re.search(r'<w:pgMar [^>]*w:right="(\d+)"[^>]*w:left="(\d+)"', self.xml)
        usable = page - int(margins.group(1)) - int(margins.group(2))
        self.assertEqual(int(tbl_w.group(1)), sum(grid),
                         "tblW and the grid disagree about how wide the table is")
        self.assertEqual(sum(grid), usable,
                         "the grid is %d twips and the page gives it %d" % (sum(grid), usable))


if __name__ == "__main__":
    unittest.main()
