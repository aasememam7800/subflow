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

    def test_applying_the_stylesheet_to_a_real_window_returns_quickly(self):
        """ستايل على نافذة حقيقية مرتين: بيرجع بسرعة ومش بيلف في حلقة.

        العيب اللي وقع: setStyleSheet بيعيد الرسم، وده بيغيّر مدى السكرول، والـ
        lambda بتاعت «فيه حاجة تحت» كانت بتغيّر setVisible، وده بيغيّر المدى تاني،
        فالنداء ما كانش بيرجع (مهلة 180 ثانية على الـCI).
        """
        import time
        from PySide6 import QtWidgets
        from test_qt import FakeEngine
        from subflow_qt.window import MainWindow
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        engine = FakeEngine()
        window = MainWindow(engine, engine.load_settings())
        window.show()
        self.addCleanup(window.close)
        app.processEvents()
        for dark in (False, True):
            start = time.time()
            theme.apply(app, dark, 125)
            app.processEvents()
            window.show()
            app.processEvents()
            self.assertLess(time.time() - start, 5.0,
                            "applying the stylesheet to a real window took too long")
        # والمرة التانية على نفس الحالة ما بتغيّرش حاجة ولا بتعلّق
        start = time.time()
        theme.apply(app, True, 125)
        app.processEvents()
        self.assertLess(time.time() - start, 5.0)

    def test_the_more_hint_does_not_reenter_itself(self):
        """الحلقة اللي علّقت الـCI: setVisible -> تخطيط -> rangeChanged -> setVisible.

        القديم كان lambda بتغيّر setVisible كل مرة من غير ما تسأل إذا كانت الحالة
        اتغيّرت، فأي إعادة رسم بتعمل دورة جديدة. الجديد بيتغيّر لما يبقى مختلف بس
        وعنده حارس إعادة دخول، فنداءين ورا بعض بيعملوا تغيير واحد.
        """
        from PySide6 import QtWidgets
        from test_qt import FakeEngine
        from subflow_qt.window import MainWindow
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        engine = FakeEngine()
        window = MainWindow(engine, engine.load_settings())
        self.addCleanup(window.close)
        page = window.transcribe
        calls = []
        original = page.more_hint.setVisible

        def spy(flag):
            calls.append(bool(flag))
            original(flag)
        page.more_hint.setVisible = spy
        try:
            page.scroll.verticalScrollBar().rangeChanged.emit(0, 100)
            settled = len(calls)
            # نفس المدى تاني: مفيش تغيير، فمفيش نداء جديد - ده اللي كان بيلف
            page.scroll.verticalScrollBar().rangeChanged.emit(0, 100)
            page.scroll.verticalScrollBar().rangeChanged.emit(0, 100)
            self.assertEqual(len(calls), settled,
                             "the hint flipped again on an unchanged range")
            page.scroll.verticalScrollBar().rangeChanged.emit(0, 0)
            self.assertEqual(calls[-1], False)
        finally:
            page.more_hint.setVisible = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
