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
from qtpump import pump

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

    def test_every_declaration_has_exactly_one_property_and_a_value(self):
        css = theme.stylesheet(False, 140)
        for body in re.findall(r"\{([^}]*)\}", css):
            for declaration in [part for part in body.split(";") if part.strip()]:
                # آخر جزء قبل القوس لازم يكون مكتمل (مفيش خاصية ملزوقة في اللي قبلها)
                self.assertEqual(self._colons(declaration), 1,
                                 "declaration looks merged: " + declaration.strip()[:80])

    @staticmethod
    def _colons(declaration):
        """عدد القولونات في الإعلان بعد شيل url(...) والنصوص بين علامات تنصيص.

        على ويندوز المسار فيه حرف قرص: image: url("C:/Users/.../chevron.svg")
        فيه قولونين، والعدّ الساذج كان بيفشل على ويندوز بس.
        """
        text = re.sub(r"url\([^)]*\)", "url()", declaration)
        text = re.sub(r'"[^"]*"', '""', text)
        text = re.sub(r"'[^']*'", "''", text)
        return text.count(":")

    def test_a_windows_path_does_not_break_the_check(self):
        """نفس اللي وقع على الـCI: حرف القرص في مسار الصورة."""
        declaration = 'image: url("C:/Users/aasem/AppData/Local/Temp/subflow_qt_assets/chevron_light.svg")'
        self.assertEqual(self._colons(declaration), 1)
        merged = 'padding: 10px 14px text-align: start'
        self.assertEqual(self._colons(merged), 2)
        self.assertEqual(self._colons('font-family: Consolas, "DejaVu Sans Mono", monospace'), 1)

    def test_padding_between_px_and_the_next_property_is_not_merged(self):
        css = theme.stylesheet(True, 110)
        self.assertNotRegex(css, r"padding:\s*[\d ]+px\s+[a-z-]+\s*:")

    def test_scaling_still_works(self):
        out = theme.scale_css("QWidget { font-size: 20px; }", 200)
        self.assertIn("font-size: 40px", out)


class TestTempFolder(unittest.TestCase):
    """مجلد المؤقت مقفول أو ناقص: التطبيق لازم يفتح من غير سهم القوائم."""

    def test_the_stylesheet_still_works_without_the_arrow_file(self):
        original = theme._chevron
        theme._chevron = lambda dark: ""
        try:
            css = theme.stylesheet(False)
        finally:
            theme._chevron = original
        self.assertNotIn('url("")', css)
        self.assertNotIn("image:", css)
        self.assertIn("QComboBox", css)

    def test_a_broken_temp_folder_does_not_raise(self):
        import tempfile
        original_temp, original_chevron = tempfile.gettempdir, theme._chevron

        def boom():
            raise OSError("no temp")
        tempfile.gettempdir = boom
        theme._chevron = original_chevron     # النسخة الحقيقية
        try:
            self.assertEqual(theme._chevron(False), "")
        finally:
            tempfile.gettempdir = original_temp
            theme._chevron = original_chevron


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class TestQtParsesTheStylesheet(unittest.TestCase):
    # الخصائص اللي الستايل بيستخدمها. القايمة مقصودة: خاصية جديدة لازم تتضاف
    # هنا بوعي، واللي مش هنا بيفشل الاختبار بدل ما Qt يبلعها ويقول «Could not parse».
    KNOWN_PROPERTIES = frozenset((
        "background", "border", "border-bottom", "border-color", "border-radius",
        "color", "font-family", "font-size", "font-weight", "height", "image",
        "margin", "min-height", "padding", "selection-background-color",
        "selection-color", "spacing", "text-align", "width",
    ))

    def test_the_app_stylesheet_parses_without_warnings(self):
        """الستايل نص سليم: أقواس متوازنة، مفيش قاعدة فاضية، وخصائص معروفة.

        مقصود إن الاختبار ده ما بيلمسش QApplication ولا نافذة: تطبيق الستايل على
        ويدجت حقيقي بيدخل في إعادة رسم، وده اللي علّق الـCI على ويندوز مرتين.
        اللي بنفحصه هنا هو النص اللي Qt بيقراه، وده اللي اسم الاختبار بيقوله.
        """
        for dark in (False, True):
            for scale in (90, 100, 125, 140, 200):
                css = theme.stylesheet(dark, scale)
                where = "dark=%s scale=%s" % (dark, scale)
                self.assertEqual(css.count("{"), css.count("}"), "unbalanced braces: " + where)
                bodies = re.findall(r"\{([^}]*)\}", css)
                self.assertTrue(bodies, "no rules at all: " + where)
                for body in bodies:
                    self.assertTrue(body.strip(), "empty rule: " + where)
                    for declaration in [part for part in body.split(";") if part.strip()]:
                        self.assertEqual(TestScaleCss._colons(declaration), 1,
                                         "merged declaration in %s: %s"
                                         % (where, declaration.strip()[:60]))
                        name = declaration.split(":", 1)[0].strip().lower()
                        self.assertIn(name, self.KNOWN_PROPERTIES,
                                      "unknown property %r in %s" % (name, where))
                # مفيش @import ولا @media ولا أي at-rule: Qt بيبلعها أو بيفشل عليها
                self.assertEqual(re.findall(r"@[A-Za-z-]+", css), [],
                                 "at-rule in the stylesheet: " + where)
                # كل قاعدة: سيلكتور غير فاضي وجسم غير فاضي، ومفيش فاصلة منقوطة سايبة فيه
                rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
                self.assertEqual(len(rules), len(bodies),
                                 "rules did not pair up: " + where)
                for selector, _body in rules:
                    self.assertTrue(selector.strip(), "rule without a selector: " + where)
                    self.assertNotIn(";", selector,
                                     "stray semicolon in a selector: " + where)

    @unittest.skipUnless(os.environ.get("SUBFLOW_WINDOWED_TESTS") == "1",
                         "real-window styling: run with SUBFLOW_WINDOWED_TESTS=1 on Windows")
    def test_the_stylesheet_on_a_real_window_twice_is_under_a_second(self):
        """زوج حقيقي على نافذة حقيقية: للاستخدام اليدوي على ويندوز، مش للـCI."""
        import time
        from PySide6 import QtWidgets
        from test_qt import FakeEngine
        from subflow_qt.window import MainWindow
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        engine = FakeEngine()
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.addCleanup(window.close)
        pump(app)
        for dark in (False, True):
            for _round in range(2):
                start = time.time()
                theme.apply(app, dark, 125)
                pump(app)
                self.assertLess(time.time() - start, 1.0,
                                "applying the stylesheet took too long")

    def test_the_pump_helper_returns_on_its_own(self):
        """المساعد نفسه لازم يرجع بمهلته، مش يستنى مؤقّت ممكن ما يشتغلش."""
        import time
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        widget = QtWidgets.QWidget()
        widget.show()
        self.addCleanup(widget.close)
        start = time.time()
        for _round in range(5):
            pump(app, 10)
        self.assertLess(time.time() - start, 1.0, "pump did not return promptly")

    def test_the_more_hint_never_toggles_visibility(self):
        """التنبيه ثابت: مفيش setVisible من مغير المدى، فمفيش حلقة تخطيط.

        العيب اللي وقّع البيلد مرتين: rangeChanged -> setVisible -> تخطيط ->
        rangeChanged. الحل مش حارس، الحل إن السلوك نفسه اتشال: النص بيتحط مرة
        واحدة، والويدجت بيفضل ظاهر، فمفيش أي حاجة تقدر ترجع للمدى.
        """
        from PySide6 import QtWidgets
        from test_qt import FakeEngine
        from subflow_qt.window import MainWindow
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        engine = FakeEngine()
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.addCleanup(window.close)
        pump(app)
        page = window.transcribe
        calls = []
        original = page.more_hint.setVisible

        def spy(flag):
            calls.append(bool(flag))
            original(flag)
        page.more_hint.setVisible = spy
        try:
            bar = page.scroll.verticalScrollBar()
            for high in (100, 100, 0, 100, 0):
                bar.rangeChanged.emit(0, high)
                pump(app)
            self.assertEqual(calls, [], "the hint still reacts to the scroll range")
            self.assertFalse(page.more_hint.isHidden(), "the hint must stay visible")
        finally:
            page.more_hint.setVisible = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
