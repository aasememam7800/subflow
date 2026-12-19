# -*- coding: utf-8 -*-
"""نافذة «قبل البدء» على عرض النافذة الافتراضي: مفيش زرار بيتقصّ.

النافذة دي كانت بتفتح على ٧٦٠ بكسل (setMinimumWidth في الباني)، وتخطيطها
محتاج ١١٣٦ بالإنجليزي. الحد الثابت بيغلب حد التخطيط، فكل فتحة كانت بتقصّ
أزرار الوضع في نص كلمتها («ibe only — no tra»)، وتقصّ «Automatic» في خانة
اللغة، وتكبس شرح النسخ في عمود ضيق. الاختبارات دي بتقيس نفس اللي
test_layout_fit بيقيسه على النافذة الكبيرة: مفيش عنصر نصه أوسع من المساحة
اللي التخطيط إدّاها له، على ١٠٦٠ اللي هي عرض النافذة الافتراضي، في اللغتين.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

try:
    from PySide6 import QtCore, QtWidgets
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False

# عرض النافذة الافتراضي: النافذة اللي النافذة دي بتفتح فوقها
WINDOW_W = 1060


def text_of(widget):
    for name in ("text", "currentText"):
        value = getattr(widget, name, None)
        if callable(value):
            try:
                value = value()
            except Exception:
                continue
        if isinstance(value, str) and value.strip():
            return value
    return ""


def squeezed(dialog):
    """عناصر ظاهرة بنص، والتخطيط إدّاها أقل من اللي نصها محتاجه."""
    found = []
    for child in dialog.findChildren(QtWidgets.QWidget):
        if not (child.isVisibleTo(dialog) and not child.isHidden()):
            continue
        if child.width() <= 0 or child.height() <= 0:
            continue
        if child.sizePolicy().horizontalPolicy() == QtWidgets.QSizePolicy.Ignored:
            continue
        if isinstance(child, QtWidgets.QLabel) and child.wordWrap():
            continue
        text = text_of(child)
        if not text:
            continue
        needed = child.minimumSizeHint().width()
        if needed and child.width() < needed:
            found.append("%s %r is %d px, needs %d"
                         % (child.metaObject().className(), text[:28],
                            child.width(), needed))
    return found


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PreflightFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()
        cls.theme.load_fonts()

    def dialog(self, lang="en"):
        from test_qt import FakeEngine
        from subflow_qt.preflight import PreflightDialog
        from subflow_qt.state import Batch
        self.i18n.set_language(lang)
        self.theme.apply(self.app, True, 100)
        engine = FakeEngine()
        settings = engine.load_settings()
        settings["ui_language"] = lang
        batch = Batch(engine, settings)
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "interview_take_03.mp4")
        with open(path, "wb") as handle:
            handle.write(b"v" * 2048)
        batch.add([path])
        dialog = PreflightDialog(batch)
        dialog.show()
        self.app.processEvents()
        self.addCleanup(dialog.close)
        self.addCleanup(dialog.deleteLater)
        return dialog

    # ---------- النافذة نفسها ----------
    def test_the_dialog_fits_the_default_window_width_in_both_languages(self):
        """النافذة بتفتح على ١٠٦٠ أو أقل: عرضها الحقيقي وعرض تخطيطها الاتنين."""
        for lang in ("en", "ar"):
            dialog = self.dialog(lang)
            needed = dialog.minimumSizeHint().width()
            self.assertLessEqual(
                needed, WINDOW_W,
                "%s: the dialog's own layout demands %d px, the window is %d"
                % (lang, needed, WINDOW_W))
            self.assertLessEqual(
                dialog.width(), WINDOW_W,
                "%s: the dialog opens at %d px on a %d px window"
                % (lang, dialog.width(), WINDOW_W))

    def test_no_visible_text_is_squeezed_at_the_default_width(self):
        """على ١٠٦٠: مفيش زرار أو ليبل نصه أوسع من المساحة اللي إدّاها له التخطيط."""
        for lang in ("en", "ar"):
            dialog = self.dialog(lang)
            dialog.resize(WINDOW_W, 700)
            for _ in range(4):
                self.app.processEvents()
            found = squeezed(dialog)
            self.assertEqual(found, [], "%s at %d px: %s"
                             % (lang, WINDOW_W, "; ".join(found)))

    def test_the_mode_buttons_keep_their_text_when_the_row_is_narrow(self):
        """الصف لوحده على ٦٤٠: الزرار ما بيتقصّش، الصف بيلف على سطر تاني."""
        from subflow_qt.preflight import MODES, ModeRow
        for lang in ("en", "ar"):
            self.i18n.set_language(lang)
            row = ModeRow()
            row.resize(640, 40)
            row.show()
            self.addCleanup(row.deleteLater)
            for _ in range(4):
                self.app.processEvents()
            chips = [row.buttons[key] for key in MODES]
            one_row = max(chip.height() for chip in chips)
            for chip in chips:
                self.assertGreaterEqual(
                    chip.width(), chip.minimumSizeHint().width(),
                    "%s: the button %r is cut at %d px for %d px of text"
                    % (lang, chip.text(), chip.width(), chip.minimumSizeHint().width()))
            self.assertGreater(
                row.height(), one_row,
                "%s: the chips did not wrap onto a second row at 640 px" % lang)

    def test_the_run_on_box_says_automatic_and_keeps_the_rest_in_its_tooltip(self):
        """«Automatic» بس في الخانة، والشرح كامل في التلميح: مفيش نص مقطوع."""
        from subflow_qt.preflight import PresetCard
        for lang in ("en", "ar"):
            dialog = self.dialog(lang)
            dialog.resize(WINDOW_W, 700)
            for _ in range(4):
                self.app.processEvents()
            card = dialog.findChild(PresetCard)
            self.assertIsNotNone(card, "%s: the preset card is missing" % lang)
            index = card.device.findData("auto")
            self.assertGreaterEqual(index, 0, "%s: no Automatic entry" % lang)
            shown = card.device.itemText(index)
            self.assertLessEqual(
                len(shown), 12,
                "%s: the entry is %r - a long entry is what truncates the box" % (lang, shown))
            hint = card.device.toolTip()
            self.assertTrue(hint.strip(), "%s: the tooltip is empty" % lang)
            word = "CPU" if lang == "en" else "المعالج"
            self.assertIn(word, hint,
                          "%s: the tooltip does not carry the full explanation: %r"
                          % (lang, hint))

    def test_the_long_device_notice_wraps_instead_of_being_cut(self):
        """نصيحة كارت الشاشة جملة طويلة: بتلفّ، ما بتتقصّش."""
        dialog = self.dialog("en")
        dialog.resize(WINDOW_W, 700)
        for _ in range(4):
            self.app.processEvents()
        from subflow_qt.preflight import PresetCard
        card = dialog.findChild(PresetCard)
        self.assertIsNotNone(card, "the preset card is missing")
        self.assertTrue(card.device_hint.wordWrap(),
                        "the CUDA notice is a long sentence and cannot wrap")


if __name__ == "__main__":
    unittest.main()
