# -*- coding: utf-8 -*-
"""حارس الهندسة: الشاشة الافتراضية 1060x760 بتشيل كل عنصر من غير تراكب ومن غير قص.

اختبارات السلوك بتتحقق إن كل زرار بيعمل اللي بيقول عليه، ومش بتشوف إذا كان نصه
بيتقصّ ولا بيغطي اللي جنبه. شريط التصدير طلع للإصدار ده وفيه ١٥ عنصر: تخطيطه
كان بيطلب 1367 بكسل والديفولت 1060، فزرار «ابدأ التصدير» كان بيترسم 73 من 166،
ومسار الخرج كان بيركب على العدّاد — ومحدش لاحظ، لأن كل الفحوص كانت سلوك.

اللي هنا بيقيس الهندسة نفسها: الشاشة لازم تقدر تكون 1060x760 فعلًا، مفيش عنصرين
ظاهرين بيغطي بعض، ومفيش عنصر نصه أوسع من المساحة اللي التخطيط إدّاها له.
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

from test_qt import FakeEngine  # noqa: E402

WINDOW_W = 1060
WINDOW_H = 760
# أصغر من كده تراكب مش تراكب: الحدود والظلال بتلمس بعضها
TOUCH = 2
# تراكب مقصود: الشارة بتترسم فوق سطح الفيديو عن قصد، وده تصميم مش عيب
OVERLAYS = {"PlayerBadge"}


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


def shown(widget):
    return (widget.isVisible() and not widget.isHidden()
            and widget.width() > 0 and widget.height() > 0)


def direct_children(parent):
    return [child for child in parent.findChildren(
        QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly) if shown(child)]


def rect_in(widget, parent):
    return QtCore.QRect(widget.mapTo(parent, QtCore.QPoint(0, 0)), widget.size())


def overlaps(parent):
    """كل زوج من الإخوة الظاهرين بيتغطى أكتر من لمسة حدود."""
    found = []
    kids = direct_children(parent)
    for i in range(len(kids)):
        for j in range(i + 1, len(kids)):
            first, second = kids[i], kids[j]
            if first.objectName() in OVERLAYS or second.objectName() in OVERLAYS:
                continue
            shared = rect_in(first, parent).intersected(rect_in(second, parent))
            if shared.width() > TOUCH and shared.height() > TOUCH:
                found.append("%s %r over %s %r by %dx%d" % (
                    first.metaObject().className(), text_of(first)[:24],
                    second.metaObject().className(), text_of(second)[:24],
                    shared.width(), shared.height()))
    return found


def squeezed(widget):
    """عنصر ظاهر بيحمل نص، والتخطيط إدّاه أقل من اللي نصه محتاجه."""
    if not shown(widget):
        return ""
    policy = widget.sizePolicy().horizontalPolicy()
    if policy == QtWidgets.QSizePolicy.Ignored:
        return ""                       # بيتقصّ عن قصد، والنص الكامل في التلميح
    if isinstance(widget, QtWidgets.QLabel) and widget.wordWrap():
        return ""                       # بيلفّ سطور، فالعرض مش مقياس
    if not text_of(widget):
        return ""
    needed = widget.minimumSizeHint().width()
    if needed and widget.width() < needed:
        return "%s %r is %d px wide, needs %d" % (
            widget.metaObject().className(), text_of(widget)[:32], widget.width(), needed)
    return ""


def walk(widget):
    for child in direct_children(widget):
        yield child
        for deeper in walk(child):
            yield deeper


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LayoutFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def make(self, lang="en", queued=False):
        from subflow_qt.window import MainWindow
        self.i18n.set_language(lang)
        engine = FakeEngine()
        values = engine.load_settings()
        values["ui_language"] = lang
        self.theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        window.show()
        self.app.processEvents()
        if queued:
            folder = tempfile.mkdtemp()
            path = os.path.join(folder, "interview_take_03.mp4")
            with open(path, "wb") as handle:
                handle.write(b"v" * 2048)
            window.add_paths([path])
            self.app.processEvents()
        window.resize(WINDOW_W, WINDOW_H)
        self.app.processEvents()
        self.addCleanup(window.close)
        return window

    def states(self, lang="en"):
        return (self.make(lang, queued=False), self.make(lang, queued=True))

    # ---------- الشاشة نفسها ----------
    def test_the_default_window_size_is_reachable_in_both_languages(self):
        """1060x760 هو حجم الديفولت: التخطيط لازم يسمح بيه، مش يفرض أكبر منه."""
        for lang in ("en", "ar"):
            window = self.make(lang)
            wanted = window.minimumSizeHint()
            self.assertLessEqual(
                wanted.width(), WINDOW_W,
                "%s: the layout demands %d px of width, the window is %d" % (
                    lang, wanted.width(), WINDOW_W))
            self.assertLessEqual(
                wanted.height(), WINDOW_H,
                "%s: the layout demands %d px of height, the window is %d" % (
                    lang, wanted.height(), WINDOW_H))
            self.assertEqual((window.width(), window.height()), (WINDOW_W, WINDOW_H))

    # ---------- الشريط اللي وقع ----------
    def test_no_two_controls_in_the_export_bar_overlap(self):
        for lang in ("en", "ar"):
            for window in self.states(lang):
                found = overlaps(window.workspace.export_bar)
                self.assertEqual(found, [], "%s export bar: %s" % (lang, "; ".join(found)))

    def test_every_export_bar_control_is_wide_enough_for_its_text(self):
        for lang in ("en", "ar"):
            for window in self.states(lang):
                for widget in direct_children(window.workspace.export_bar):
                    complaint = squeezed(widget)
                    self.assertEqual(complaint, "", "%s export bar: %s" % (lang, complaint))

    def test_every_format_is_still_reachable_from_the_bar(self):
        """الصيغ في قايمة: لازم تكون كلها موجودة ومربوطة بنفس الـcheckbox."""
        window = self.make("en")
        bar = window.workspace.export_bar
        for kind in ("mp4", "srt", "vtt", "txt", "docx", "ass", "ssa", "pdf"):
            self.assertIn(kind, bar.checks)
            self.assertIs(bar.checks[kind].parentWidget(), bar.formats_menu)
        self.assertEqual(bar.chosen(), ["mp4", "srt"])
        bar.checks["pdf"].setChecked(True)
        self.app.processEvents()
        self.assertIn("pdf", bar.chosen())
        self.assertIn("3", bar.formats_btn.text())

    # ---------- الأماكن التانية اللي كانت بتتقصّ ----------
    def test_the_queue_header_and_the_cue_preview_fit_too(self):
        """التنين دول كانوا بيتقصّوا على 1060 قبل الشريط: «مسح القايمة» و«معاينة الكادر»."""
        for window in self.states():
            for holder in (window.workspace.queue, window.workspace.lines.preview):
                self.assertEqual(overlaps(holder), [], overlaps(holder))
                for widget in direct_children(holder):
                    self.assertEqual(squeezed(widget), "", squeezed(widget))

    # ---------- الشاشة كلها ----------
    def test_no_two_visible_widgets_overlap_anywhere(self):
        for lang in ("en", "ar"):
            for window in self.states(lang):
                found = []
                for holder in [window.workspace] + list(walk(window.workspace)):
                    found.extend(overlaps(holder))
                self.assertEqual(found, [], "%s: %s" % (lang, "; ".join(found)))

    def test_no_visible_text_is_narrower_than_the_space_it_got(self):
        for lang in ("en", "ar"):
            for window in self.states(lang):
                found = [complaint for complaint in
                         (squeezed(widget) for widget in walk(window.workspace))
                         if complaint]
                self.assertEqual(found, [], "%s: %s" % (lang, "; ".join(found)))


if __name__ == "__main__":
    unittest.main()
