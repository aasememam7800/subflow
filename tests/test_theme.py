# -*- coding: utf-8 -*-
"""اختبار الستايل: scale_css ما يخرّبش الـQSS، والستايل بيتقرأ فعلاً من Qt.

العيب اللي وقع: `scale_css` كان بيشيل الفاصلة المنقوطة بعد `padding`/`margin`،
فالخاصية اللي بعدها بتتلزق فيها (`padding: 10px 14px text-align: start;`)،
وQt كان بيرمي «Could not parse application stylesheet» والتطبيق كله بيبقى
من غير ستايل. الاختبارات دي بتقفل الباب ده.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))

from subflow_qt import theme  # noqa: E402

try:
    from test_qt import HAVE_QT
except Exception:
    HAVE_QT = False


class TestScaleCss(unittest.TestCase):
    def test_padding_keeps_its_semicolon(self):
        out = theme.scale_css("QPushButton { padding: 10px 14px; text-align: start; }", 125)
        self.assertIn("padding: 13px 18px;", out)
        self.assertIn("text-align: start;", out)

    def test_margin_keeps_its_semicolon(self):
        out = theme.scale_css("QWidget { margin: 4px 8px; color: #fff; }", 150)
        self.assertIn("margin: 6px 12px;", out)
        self.assertIn("color: #fff;", out)

    def test_every_declaration_ends_with_a_semicolon(self):
        css = theme.stylesheet(False, 140)
        for body in re.findall(r"\{([^}]*)\}", css):
            for declaration in [part for part in body.split(";") if part.strip()]:
                # آخر جزء قبل القوس لازم يكون مكتمل (مفيش خاصية ملزوقة في اللي قبلها)
                # القولونات اللي جوه url("C:/...") أو جوه علامات تنصيص مش فاصلة بين
                # خاصيتين، فبنشيلها قبل العدّ. غير كده الاختبار بيفشل على ويندوز بس
                # لأن مسار أيقونة السهم فيه حرف قرص (C:).
                probe = re.sub(r'url\([^)]*\)', 'url()', declaration)
                probe = re.sub(r'"[^"]*"', '""', probe)
                self.assertEqual(probe.count(":"), 1,
                                 "declaration looks merged: " + declaration.strip()[:80])

    def test_padding_between_px_and_the_next_property_is_not_merged(self):
        css = theme.stylesheet(True, 110)
        self.assertNotRegex(css, r"padding:\s*[\d ]+px\s+[a-z-]+\s*:")

    def test_scaling_still_works(self):
        out = theme.scale_css("QWidget { font-size: 20px; }", 200)
        self.assertIn("font-size: 40px", out)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TestQtParsesTheStylesheet(unittest.TestCase):
    def test_the_app_stylesheet_parses_without_warnings(self):
        from PySide6 import QtCore, QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        messages = []
        QtCore.qInstallMessageHandler(lambda mode, ctx, text: messages.append(text))
        self.addCleanup(QtCore.qInstallMessageHandler, None)
        for scale in (90, 100, 125, 140, 200):
            for dark in (False, True):
                theme.apply(app, dark, scale)
                widget = QtWidgets.QWidget()
                widget.show()          # Qt بيقرا الستايل عند أول رسم
                app.processEvents()
                widget.hide()
        bad = [text for text in messages if "parse" in text.lower()]
        self.assertEqual(bad, [], "Qt could not parse the stylesheet: %s" % bad[:2])


if __name__ == "__main__":
    unittest.main(verbosity=2)
