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
from qt_teardown import destroy  # noqa: E402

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
# فرق بكسلات في قياس العرض: القياس بيتاخد والارتفاع مختلف شوية، والنص الملفوف
# بيرجّع عرض مختلف ببكسلات مع الارتفاع. العيب اللي الاختبار ده بيمسكه ٣٠-١٣٠.
PIXELS = 4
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
        self.addCleanup(destroy, window)
        return window

    def screen(self, width=1920, height=1080):
        """الشاشة اللي الاختبار بيجري عليها، مسمّاة ومثبّتة.

        الحارس بيتحدد بالشاشة المتاحة، وشاشة الـoffscreen هنا ٨٠٠×٨٠٠: أي
        اختبار بيسأل عن المحتوى من غير ما يسمّي شاشة بيقيس سقف ٨٠٠ بكسل مش
        المحتوى. الاختبارات اللي بتسأل عن المحتوى بتقول شاشتها.
        """
        from subflow_qt.window import MainWindow
        rect = QtCore.QRect(0, 0, width, height)
        # الـstaticmethod نفسه، مش الدالة: إرجاع الدالة العادية بيخليها method
        # فتاخد self كأول وسيط وتفشل كل الاختبارات اللي بعدها.
        original = MainWindow.__dict__["_available"]
        MainWindow._available = staticmethod(lambda: QtCore.QRect(rect))
        self.addCleanup(setattr, MainWindow, "_available", original)
        return rect

    def states(self, lang="en"):
        return (self.make(lang, queued=False), self.make(lang, queued=True))

    # ---------- الشاشة نفسها ----------
    def test_the_default_window_size_is_reachable_in_both_languages(self):
        """1060x760 هو حجم الديفولت: التخطيط لازم يسمح بيه، مش يفرض أكبر منه.

        على شاشة بتشيل المقاس ده، النافذة بتاخده بالظبط. على شاشة أصغر منه،
        ويندوز ما بيعملش نافذة أكبر من الشاشة، والمقاس اللي بيطلع بيتحرّك مع
        حواف الإطار مش مع مقاس الشاشة: على مشغّل ١٠٢٤×٧٦٨ طلعت ١٠٢٨×٧٤٩،
        أعرض من الشاشة بـ٤ وأقصر منها بـ١٩. فالسقف هنا مش «مقاس الشاشة»،
        واللي بيتأكد تلات حاجات، كلها بتفشل لو السلوك غلط: النافذة ما بتعديش
        مقاس التصميم، والحارس ما بينزلش تحت اللي المحتوى محتاجه أو الشاشة
        بتديه، والمحتوى بيوصل بالسكرول لما النافذة تبقى أضيق منه.
        """
        from subflow_qt.window import MainWindow
        available = MainWindow._available()
        room = (available is not None
                and available.width() >= WINDOW_W
                and available.height() >= WINDOW_H)
        for lang in ("en", "ar"):
            window = self.make(lang)
            need = window.workspace.minimumSizeHint()
            if room:
                # الشاشة بتشيل التصميم: ده اللي بيتأكد، المقاس بالظبط والطلب جواه.
                self.assertLessEqual(
                    need.width(), WINDOW_W,
                    "%s: the layout demands %d px of width, the window is %d" % (
                        lang, need.width(), WINDOW_W))
                self.assertLessEqual(
                    need.height(), WINDOW_H,
                    "%s: the layout demands %d px of height, the window is %d" % (
                        lang, need.height(), WINDOW_H))
                self.assertEqual((window.width(), window.height()), (WINDOW_W, WINDOW_H))
                continue
            # شاشة أصغر من التصميم: مفيش مقاس واحد متوقع. اللي بيتأكد تلات
            # حاجات، وكلها بتفشل لو السلوك غلط: النافذة ما بتعديش مقاس
            # التصميم، والحارس ما بيطلبش أكتر من الشاشة، والمحتوى بيوصل عند
            # مقاس الحارس بالسكرول.
            self.assertLessEqual(
                window.width(), WINDOW_W,
                "%s: the window grew to %d px, past the %d px design size" % (
                    lang, window.width(), WINDOW_W))
            self.assertLessEqual(
                window.height(), WINDOW_H,
                "%s: the window grew to %d px, past the %d px design size" % (
                    lang, window.height(), WINDOW_H))
            guard = window.minimumSize()
            self.assertLessEqual(
                guard.width(), available.width(),
                "%s: the guard demands %d px of a %d px screen" % (
                    lang, guard.width(), available.width()))
            self.assertLessEqual(
                guard.height(), available.height(),
                "%s: the guard demands %d px of a %d px screen" % (
                    lang, guard.height(), available.height()))
            # الحارس بيتقاس عند العرض المرجعي والطلب بيتقاس عند مقاس النافذة،
            # فالفرق بينهم قياس مش سلوك. عشان كده الطلب بيتقاس هنا عند مقاس
            # الحارس نفسه، والسماحية PIXELS زي باقي الملف.
            window.resize(guard.width(), guard.height())
            for _ in range(6):
                self.app.processEvents()
            need_at_guard = window.workspace.minimumSizeHint()
            self.assertGreaterEqual(
                guard.width() + PIXELS, min(need_at_guard.width(), available.width()),
                "%s: at the guard size the content needs %d px and the guard "
                "allows %d, and the screen gives %d" % (
                    lang, need_at_guard.width(), guard.width(), available.width()))
            self.assertGreaterEqual(
                guard.height() + PIXELS, min(need_at_guard.height(), available.height()),
                "%s: at the guard size the content needs %d px and the guard "
                "allows %d, and the screen gives %d" % (
                    lang, need_at_guard.height(), guard.height(), available.height()))
            scroll = window.scroll
            if need_at_guard.width() > window.width():
                self.assertGreater(
                    scroll.horizontalScrollBar().maximum(), 0,
                    "%s: the content needs %d px and the window has %d, and "
                    "nothing scrolls sideways" % (
                        lang, need_at_guard.width(), window.width()))
                self.assertTrue(
                    scroll.horizontalScrollBar().isVisible(),
                    "%s: the content needs %d px and the window has %d, and the "
                    "scrollbar that reaches it is not shown" % (
                        lang, need_at_guard.width(), window.width()))
            if need_at_guard.height() > window.height():
                self.assertGreater(
                    scroll.verticalScrollBar().maximum(), 0,
                    "%s: the content needs %d px and the window has %d, and "
                    "nothing scrolls down" % (
                        lang, need_at_guard.height(), window.height()))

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
            self.assertIs(bar.checks[kind].parentWidget(), bar.options)
        self.assertEqual(bar.chosen(), ["mp4", "srt"])
        bar.checks["pdf"].setChecked(True)
        self.app.processEvents()
        self.assertIn("pdf", bar.chosen())
        self.assertIn("MP4", bar.export_btn.text())

    # ---------- الأماكن التانية اللي كانت بتتقصّ ----------
    def test_the_queue_header_and_the_cue_preview_fit_too(self):
        """التنين دول كانوا بيتقصّوا على 1060 قبل الشريط: «مسح القايمة» و«معاينة الكادر»."""
        for window in self.states():
            for holder in (window.workspace.queue, window.workspace.lines.preview):
                self.assertEqual(overlaps(holder), [], overlaps(holder))
                for widget in direct_children(holder):
                    self.assertEqual(squeezed(widget), "", squeezed(widget))

    def test_the_burn_bar_open_state_fits_at_the_opening_size(self):
        """شريط الحرق مفتوح على مقاس الفتح 1342x708: مفيش نص أوسع من مساحته.

        الحالة دي ما كانتش متغطية، وعشان كده صناديق «من/إلى» كانت بتتقصّ تحت
        شريط الحرق وما حدش لاحظ.
        """
        for lang in ("en", "ar"):
            window = self.make(lang, queued=True)
            window.resize(1342, 708)
            self.app.processEvents()
            window.workspace._toggle_burn_panel(True)
            for _ in range(3):
                self.app.processEvents()
            self.assertTrue(window.workspace.burn_panel.isVisible())
            found = [complaint for complaint in
                     (squeezed(widget) for widget in walk(window.workspace))
                     if complaint]
            self.assertEqual(found, [], "%s burn open: %s" % (lang, "; ".join(found)))
            for holder in [window.workspace] + list(walk(window.workspace)):
                self.assertEqual(overlaps(holder), [],
                                 "%s burn open: %s" % (lang, "; ".join(overlaps(holder))))

    def test_every_filter_chip_draws_inside_its_row(self):
        """الشيبس التلاتة لازم يكونوا جوه حدود صفهم، في اللغتين.

        FlowLayout كان بيرجّع أوسع عنصر كـsizeHint، فالودجت بياخد عرض شيب
        واحد والباقي بيتحط بره حدوده — الشيبس اختفت مرة.
        """
        for lang in ("en", "ar"):
            for window in self.states(lang):
                chips = window.workspace.lines.filters
                self.assertGreater(chips.width(), 0)
                for key, chip in chips.buttons.items():
                    self.assertTrue(chip.isVisible(), "%s: chip %s hidden" % (lang, key))
                    rect = chip.geometry()
                    self.assertLessEqual(
                        rect.right(), chips.width(),
                        "%s: chip %s ends at %d, the row is %d wide"
                        % (lang, key, rect.right(), chips.width()))
                    self.assertLessEqual(
                        rect.bottom(), chips.height(),
                        "%s: chip %s ends at %d, the row is %d tall"
                        % (lang, key, rect.bottom(), chips.height()))

    def _loaded_lines(self, lang, count=12, text="سطر طويل للاختبار رقم %d"):
        window = self.make(lang, queued=True)
        folder = tempfile.mkdtemp()
        srt = os.path.join(folder, "lines.srt")
        with open(srt, "w", encoding="utf-8") as handle:
            for number in range(1, count + 1):
                handle.write("%d\n00:00:%02d,000 --> 00:00:%02d,500\n%s\n\n"
                             % (number, number, number, text % number))
        window.workspace.lineset.load(srt)
        return window

    def _burn_open(self, window):
        window.workspace.lines.select_source(0)
        for _ in range(3):
            self.app.processEvents()
        window.workspace._toggle_burn_panel(True)
        for _ in range(6):
            self.app.processEvents()
        return window.workspace.lines

    def test_the_burn_open_state_keeps_the_line_list_usable(self):
        """والشريط مفتوح على ١٠٦٠: الصف المختار كامل، ومفيش صف مقطوع.

        الارتفاع لوحده مش مقياس: الصفوف مش بارتفاع واحد (المختار بيكبر لما
        السطر يلفّ)، والقايمة نفسها لازم تكون جوه البانل — كانت بتطلع منه
        ٢٣ بكسل والبانل بيقصّها، والصف اللي الحارس القديم كان بيقول عليه
        «كامل» كان بيتقطع في الرسم.
        """
        from subflow_qt.lines import ROW_GAP
        for lang in ("en", "ar"):
            window = self._loaded_lines(lang)
            panel = self._burn_open(window)
            view = panel.view
            port = view.viewport().rect()
            # ١) القايمة جوه البانل: ده اللي كان بيوقع
            top = view.mapTo(panel, QtCore.QPoint(0, 0)).y()
            bottom = top + view.height()
            margin = panel.layout().contentsMargins().bottom()
            self.assertLessEqual(
                bottom, panel.height() - margin + 1,
                "%s: the list ends at %d inside a %d panel and gets clipped"
                % (lang, bottom, panel.height()))
            # ٢) الصف المختار كامل من فوق
            current = view.currentIndex()
            self.assertTrue(current.isValid(), "%s: nothing selected" % lang)
            rect = view.visualRect(current)
            self.assertGreaterEqual(rect.top(), 0,
                                    "%s: the selected row starts above the list" % lang)
            self.assertLessEqual(rect.bottom(), port.height(),
                                 "%s: the selected row is cut (%d > %d)"
                                 % (lang, rect.bottom(), port.height()))
            first = view.indexAt(QtCore.QPoint(2, 2))
            self.assertTrue(first.isValid(), "%s: no row at the top of the list" % lang)
            self.assertLessEqual(view.visualRect(first).top(), 1,
                                 "%s: a fragment of a row sits above the first row" % lang)
            # ٣) آخر صف كامل، وبعده مساحة باينة جوه إطار القايمة (مش ملزوق في الحد)
            last = view.indexAt(QtCore.QPoint(2, port.height() - 1))
            self.assertTrue(last.isValid(), "%s: the list is empty" % lang)
            self.assertLessEqual(
                view.visualRect(last).bottom(), port.height() - 1,
                "%s: the last row is cut at %d of %d"
                % (lang, view.visualRect(last).bottom(), port.height()))
            vp_top = view.viewport().mapTo(view, QtCore.QPoint(0, 0)).y()
            blank = view.height() - (vp_top + view.visualRect(last).bottom() + 1)
            self.assertGreaterEqual(
                blank, ROW_GAP - 1,
                "%s: only %d px of empty space under the last row" % (lang, blank))

    def test_the_selected_cue_is_readable_in_full(self):
        """السطر المختار بيتقري كامل: بيلفّ ويكبر، مش بيتقصّ بـ(…).

        القصّ كان بيسيب التلميح هو المسار الوحيد للنص الكامل، والتلميح مش
        مسار مرئي. اللي بيتقاس هنا: ارتفاع الصف المختار كافي للنص كله،
        وشريط التلميح مش واخد تلت الصف.
        """
        long_text = "السطر ده طويل قوي عشان نتأكد إنه بيلفّ كذا سطر من غير قص %d"
        for lang in ("en", "ar"):
            window = self._loaded_lines(lang, count=8, text=long_text)
            panel = self._burn_open(window)
            view = panel.view
            delegate = view.itemDelegate()
            index = view.currentIndex()
            line = panel.model.line(index.row())
            option = QtWidgets.QStyleOptionViewItem()
            view.initViewItemOption(option)
            option.direction = view.layoutDirection()
            option.rect = QtCore.QRect(0, 0, view.viewport().width(), 46)
            wrapped = delegate.wrapped_height(line.text, delegate._text_width(option),
                                              option.direction == QtCore.Qt.RightToLeft)
            rect = view.visualRect(index)
            self.assertGreaterEqual(
                rect.height(), wrapped,
                "%s: the selected row is %d px for a %d px cue, so it gets clipped"
                % (lang, rect.height(), wrapped))
            # مفيش شريط تلميح جوه الصف: الارتفاع الزيادة على النص صغير
            self.assertLessEqual(
                rect.height(), wrapped + 24,
                "%s: the selected row is %d px for a %d px cue — something else is in it"
                % (lang, rect.height(), wrapped))
            # والنص كله داخل المساحة اللي بتترسم فعلًا جوه الصف
            self.assertLessEqual(
                wrapped, rect.height() - 18,
                "%s: %d px of cue in a %d px row leaves no room to paint it"
                % (lang, wrapped, rect.height()))

    def test_a_cue_is_drawn_in_its_own_direction_inside_the_other_interface(self):
        """سطر عربي جوه واجهة إنجليزي بيتعزل، وسطر إنجليزي جوه واجهة عربي كمان.

        العزل هو اللي بيخلي السطر التاني من النص الملفوف على نفس جهة لغته،
        وعلامة القصّ (…) على آخر النص المنطقي مش على أوله.
        """
        from subflow_qt.lines import LineDelegate
        from subflow_qt import bidi
        arabic = "الملف اللي إحنا بنتكلم عنه"
        latin = "the file we are talking about"
        self.assertTrue(LineDelegate._drawn(arabic, False).startswith(bidi.LRI))
        self.assertTrue(LineDelegate._drawn(latin, True).startswith(bidi.LRI))
        self.assertEqual(LineDelegate._drawn(arabic, True), arabic)
        self.assertEqual(LineDelegate._drawn(latin, False), latin)

    # ---------- الحارس اللي بيقيس المحتوى ----------
    def test_the_guard_is_the_layout_need_at_the_reference_width(self):
        """الحارس = طلب التخطيط عند عرض الفتح (أو الشاشة)، ومش أكبر من الشاشة.

        مفيش «مقاس أدنى للمحتوى» مستقل عن المقاس اللي بيتسأل عنده — التخطيط
        بيرجّع رقم أكبر لما العرض يقل. التعريف اللي الحارس بيقيسه: الطلب عند
        عرض الفتح (أو عرض الشاشة لو هي أضيق)، والارتفاع عنده. الاختبار بيسأل
        السؤال ده مباشرة، وفي الاتجاهين: حارس أكبر من الطلب بيفرض نافذة أكبر
        من اللي المحتوى محتاجه، وحارس أصغر بيقصّ المحتوى.

        عربي ١٠٠٪ هو الحالة اللي الاعتماد على العرض بيبان فيها (١١٤٧ عند عرض
        ١ بكسل مقابل ٩٨٨ عند عرض النافذة)، فهي متغطية هنا صراحةً.
        """
        screen = self.screen()
        for lang in ("en", "ar"):
            for scale in (100, 125, 140):
                window = self.make(lang)
                # تبديل حقيقي وقت التشغيل: نفس اللي بيحصل من صفحة الإعدادات
                window.set_language(lang)
                window.set_font_scale(scale)
                for _ in range(6):
                    self.app.processEvents()
                guard = window.minimumSize()
                scroll = window.scroll
                chrome_w = scroll.verticalScrollBar().sizeHint().width()
                chrome_h = scroll.verticalScrollBar().sizeHint().height()
                opening_w, opening_h = window._start_size()
                need = window._workspace_need(min(opening_w, screen.width()) - chrome_w,
                                              min(opening_h, screen.height()) - chrome_h)
                want_w = need.width() + chrome_w
                want_h = need.height() + chrome_h
                self.assertEqual(
                    (guard.width(), guard.height()), (want_w, want_h),
                    "%s %d%%: the guard is %dx%d, the layout needs %dx%d at the "
                    "reference width" % (lang, scale, guard.width(), guard.height(),
                                         want_w, want_h))
                # ومش أكبر من الشاشة: ده العيب الأصلي
                self.assertLessEqual(guard.width(), screen.width())
                self.assertLessEqual(guard.height(), screen.height())
                # والاتجاه التاني: الحارس مش أصغر من اللي المساحة بتطلبه عند
                # المقاس اللي هو بيفرضه، وإلا المحتوى بيتقصّ أفقيًا
                at_guard = window._workspace_need(guard.width() - chrome_w,
                                                  guard.height() - chrome_h)
                self.assertLessEqual(
                    at_guard.width(), guard.width() - chrome_w,
                    "%s %d%%: at the guard the workspace needs %d px of width and "
                    "gets %d" % (lang, scale, at_guard.width(),
                                 guard.width() - chrome_w))

    def test_the_guard_is_the_same_size_wherever_the_window_starts(self):
        """الحارس رقم واحد لنفس المحتوى، مهما كان مقاس النافذة وقت التغيير.

        القياس جوه اللفة كان بيتعمل على المساحة، و`workspace.resize()` مش
        بتأخذ مفعول (التخطيط الأب بيرجّعها)، فالطلب كان بيبقى طلب مقاس النافذة
        الحالي: Carlito عند ١٤٠٪ إنجليزي طلّع ١٢٠١×٥٤٨ من ١٤٠٠×٩٤٠ و١١٣٨×٥٣٦
        من ١٠٠٠×٦٠٠، وواحد منهم ناقص بكسل. الاختبار بيسأل السؤال اللي بيمسك ده:
        نفس المحتوى، نفس الحارس، من مكانين مختلفين — ومن غير أي سماحية.
        """
        original = list(self.theme.FONT_FAMILIES)
        self.addCleanup(lambda: setattr(self.theme, "FONT_FAMILIES", original))
        self.screen()
        families = ("__default__", "DejaVu Sans", "Liberation Sans", "Carlito")
        for family in families:
            self.theme.FONT_FAMILIES = list(original) if family == "__default__" else [family]
            for lang in ("en", "ar"):
                for scale in (125, 140):
                    guards = {}
                    for start in ((1400, 940), (1000, 600)):
                        window = self.make(lang)
                        window.resize(*start)
                        for _ in range(4):
                            self.app.processEvents()
                        window.set_language(lang)
                        window.set_font_scale(scale)
                        for _ in range(6):
                            self.app.processEvents()
                        window.resize(1, 1)
                        for _ in range(6):
                            self.app.processEvents()
                        guards[start] = window.minimumSize()
                        need = window.workspace.minimumSizeHint()
                        self.assertGreaterEqual(
                            guards[start].width(), need.width(),
                            "%s %s %d%% from %dx%d: the guard allows %d px of "
                            "width, the content needs %d"
                            % (family, lang, scale, start[0], start[1],
                               guards[start].width(), need.width()))
                        self.assertGreaterEqual(
                            guards[start].height(), need.height(),
                            "%s %s %d%% from %dx%d: the guard allows %d px of "
                            "height, the content needs %d"
                            % (family, lang, scale, start[0], start[1],
                               guards[start].height(), need.height()))
                        # النافذة بتتقفل بعد كل مكان بداية: ٣٢ نافذة حيّة
                        # بتخلّي كل تفعيل تخطيط يشيل شجرة تخطيطات كاملة.
                        destroy(window)
                    first, second = guards[(1400, 940)], guards[(1000, 600)]
                    self.assertEqual(
                        (first.width(), first.height()),
                        (second.width(), second.height()),
                        "%s %s %d%%: the guard is %dx%d from a 1400x940 start and "
                        "%dx%d from a 1000x600 start, for the same content"
                        % (family, lang, scale, first.width(), first.height(),
                           second.width(), second.height()))

    def test_the_guard_is_already_right_when_the_window_opens(self):
        """أول ما النافذة تفتح: الحارس كافي من غير أي تبديل لغة أو خط.

        القياس في __init__ بيتم قبل ما التخطيط يبقى صالح، فبيرجّع الأرضية
        (١٠٠٠×٦٣٧). القياس اللي بيفرق بيتم بعد أول show، والاختبار ده بيمسكه:
        من غيره المستخدم يقدر يصغّر النافذة تحت المحتوى قبل ما يلمس أي إعداد.
        """
        for lang in ("en", "ar"):
            self.screen()
            window = self.make(lang)          # من غير أي تبديل بعد الفتح
            window.resize(1, 1)
            for _ in range(6):
                self.app.processEvents()
            guard = window.minimumSize()
            need = window.workspace.minimumSizeHint()
            self.assertGreaterEqual(
                guard.width(), need.width() - PIXELS,
                "%s at open: the guard allows %d px of width, the content needs %d"
                % (lang, guard.width(), need.width()))
            self.assertGreaterEqual(
                guard.height(), need.height() - PIXELS,
                "%s at open: the guard allows %d px of height, the content needs %d"
                % (lang, guard.height(), need.height()))

    def test_the_guard_grows_with_the_font_instead_of_staying_put(self):
        """الحارس بيتغيّر مع الخط: ١٤٠٪ مش نفس ١٠٠٪، واللغة بتفرق كمان.

        من غير كده، أي إصلاح بيرفع الأرضية لرقم كبير بيفضل ثابت مع كل الحالات،
        والاختبار اللي فوق يبقى بيمر من غير ما الحارس يكون ليه علاقة بالمحتوى.
        """
        guards = {}
        self.screen()
        for lang in ("en", "ar"):
            window = self.make(lang)
            window.set_language(lang)
            for scale in (100, 140):
                window.set_font_scale(scale)
                for _ in range(6):
                    self.app.processEvents()
                guards[(lang, scale)] = (window.minimumWidth(), window.minimumHeight())
        for lang in ("en", "ar"):
            small = guards[(lang, 100)]
            large = guards[(lang, 140)]
            self.assertGreater(
                large[0], small[0] + 40,
                "%s: the guard is %d wide at 140%% and %d at 100%% — it did not follow the font"
                % (lang, large[0], small[0]))
            self.assertGreater(
                large[1], small[1] + 30,
                "%s: the guard is %d tall at 140%% and %d at 100%% — it did not follow the font"
                % (lang, large[1], small[1]))

    def test_a_small_screen_clamps_the_guard_and_the_content_scrolls(self):
        """شاشة أصغر من المحتوى: النافذة بتقف عند الشاشة، والمحتوى بيسكرول.

        قبل كده مفيش حاجة في مسار المقاس الأدنى كانت بتبص للشاشة: على شاشة
        ١٠٢٤×٧٦٨ النافذة بتفتح ١٠٠٠×٧٠٨، والحارس بيطلب ١٣٢١×٧٧٩ عند ١٤٠٪،
        يعني البرنامج بيطلب نافذة أكبر من الشاشة اللي شغال عليها ومفيش حاجة
        بتلاحظ. دلوقتي الحارس بيتحدد بالشاشة، والمحتوى بيتسكرول جواها.
        """
        self.screen(1024, 600)
        window = self.make("en")
        window.set_language("en")
        window.set_font_scale(140)
        for _ in range(6):
            self.app.processEvents()
        need = window.workspace.minimumSizeHint()
        window.resize(1, 1)
        for _ in range(6):
            self.app.processEvents()
        guard = window.minimumSize()
        self.assertGreater(need.height(), 600,
                           "the content fits the screen, so this proves nothing")
        self.assertLessEqual(guard.width(), 1024,
                             "the guard demands %d px of a 1024 px screen" % guard.width())
        self.assertLessEqual(guard.height(), 600,
                             "the guard demands %d px of a 600 px screen" % guard.height())
        self.assertLessEqual(window.width(), 1024)
        self.assertLessEqual(window.height(), 600)
        scroll = window.scroll
        # الشريط الأفقي مسموح لما الشاشة نفسها أضيق من المحتوى: من غير كده
        # المحتوى بيتقصّ أفقيًا ومفيش طريق توصله. وبيبقى مقفول على أي شاشة
        # بتشيل عرض المحتوى، فالنافذة اللي اتضيّقت عن قصد مش بتاخده.
        self.assertEqual(scroll.horizontalScrollBarPolicy(), QtCore.Qt.ScrollBarAsNeeded)
        self.assertGreater(scroll.horizontalScrollBar().maximum(), 0,
                           "the screen is narrower than the content and nothing scrolls sideways")
        self.assertGreater(scroll.verticalScrollBar().maximum(), 0,
                           "the content is taller than the window and nothing scrolls")
        self.assertTrue(scroll.verticalScrollBar().isVisible(),
                        "there is something to scroll and the scrollbar is not shown")

    def test_moving_to_a_bigger_screen_releases_the_clamp(self):
        """الحارس بيتقاس تاني لما الشاشة تتغير، في الاتجاهين.

        سقف الشاشة الصغيرة ما ينفعش يفضل ثابت على شاشة كبيرة: لابتوب على
        شاشة خارجية لازم يرجع للمحتوى، والعكس لازم ينزل للشاشة.
        """
        from subflow_qt.window import MainWindow
        self.screen(1024, 600)
        window = self.make("en")
        window.set_language("en")
        window.set_font_scale(140)
        for _ in range(6):
            self.app.processEvents()
        window.resize(1, 1)
        for _ in range(6):
            self.app.processEvents()
        clamped = window.minimumSize()
        self.assertLessEqual(clamped.width(), 1024)

        MainWindow._available = staticmethod(lambda: QtCore.QRect(0, 0, 1920, 1080))
        window._on_screen_changed()
        for _ in range(6):
            self.app.processEvents()
        window.resize(1, 1)
        for _ in range(6):
            self.app.processEvents()
        released = window.minimumSize()
        need = window.workspace.minimumSizeHint()
        self.assertGreater(released.width(), clamped.width(),
                           "the clamp stayed at %d px on a 1920 px screen" % released.width())
        self.assertGreaterEqual(released.width(), need.width())
        self.assertGreaterEqual(released.height(), need.height())

        MainWindow._available = staticmethod(lambda: QtCore.QRect(0, 0, 1024, 768))
        window._on_screen_changed()
        for _ in range(6):
            self.app.processEvents()
        tightened = window.minimumSize()
        self.assertLessEqual(tightened.width(), 1024,
                             "the clamp did not follow the window back to the small screen")
        self.assertLessEqual(tightened.height(), 768)

    def test_the_real_display_run_reports_the_numbers_it_measured(self):
        """التشغيل على شاشة حقيقية لازم يطبع الأرقام، مش علامة نجاح بس.

        الحارس اللي بيقف عند الشاشة ما ينفعش يتثبت بعلامة صح: العلامة بتقول
        إن الاختبار عدّى، مش إن فرع الشاشة الصغيرة اشتغل أصلًا. الاختبار ده
        بيطبع الحارس اللي اتقاس، والشاشة اللي اتقاس عليها، ومدى شريط السكرول
        الأفقي — والتشغيل بيقرا السطر ده في اللوج.

        والافتراضات بتفشل لما السلوك يتشال: لو الحارس رجع يطلب أكتر من
        الشاشة، أو لو السكرول الأفقي اتقفل والمحتوى أوسع من الحارس.
        """
        window = self.make("en")
        window.set_language("en")
        window.set_font_scale(140)
        for _ in range(6):
            self.app.processEvents()
        need = window.workspace.minimumSizeHint()
        window.resize(1, 1)
        for _ in range(6):
            self.app.processEvents()
        guard = window.minimumSize()
        screen = QtWidgets.QApplication.primaryScreen()
        rect = screen.availableGeometry() if screen is not None else None
        scroll = window.scroll
        hmax = scroll.horizontalScrollBar().maximum()
        vmax = scroll.verticalScrollBar().maximum()
        print("\nlayout guard evidence: platform=%s screen=%sx%s at %s,%s "
              "guard=%sx%s workspace_need=%sx%s horizontal_range=%d vertical_range=%d "
              "window=%sx%s"
              % (self.app.platformName(),
                 rect.width() if rect is not None else -1,
                 rect.height() if rect is not None else -1,
                 rect.x() if rect is not None else -1,
                 rect.y() if rect is not None else -1,
                 guard.width(), guard.height(),
                 need.width(), need.height(),
                 hmax, vmax,
                 window.width(), window.height()))
        self.assertGreater(guard.width(), 0, "the guard was never measured")
        self.assertGreater(guard.height(), 0, "the guard was never measured")
        if rect is not None and rect.width() >= 300 and rect.height() >= 300:
            self.assertLessEqual(guard.width(), rect.width(),
                                 "the guard asks %d px of a %d px screen"
                                 % (guard.width(), rect.width()))
            self.assertLessEqual(guard.height(), rect.height(),
                                 "the guard asks %d px of a %d px screen"
                                 % (guard.height(), rect.height()))
        if need.width() > guard.width():
            self.assertEqual(scroll.horizontalScrollBarPolicy(), QtCore.Qt.ScrollBarAsNeeded)
            self.assertGreater(hmax, 0,
                               "the content needs %d px and the guard allows %d, "
                               "and nothing scrolls sideways"
                               % (need.width(), guard.width()))

    def test_the_export_button_opens_the_dialog_instead_of_waiting_on_it(self):
        """زرار التصدير بيفتح النافذة ويرجع فوراً، والاختيار بيطلع بالإشارة.

        exec() مش بترجع من غير حد أو event loop بيحرّك النافذة، فأي حاجة
        بتوصل الزرار ده على runner من غير شاشة بتستنى للأبد: ده اللي وقّف
        shard 1. الاختبار ده بيفشل بالتعليق على الكود القديم (بيتقطع بـ
        timeout) وبينجح على open().
        """
        window = self.make("en")
        bar = window.workspace.export_bar
        asked = []
        bar.exportRequested.connect(asked.append)
        bar.export_btn.click()          # must return
        self.assertTrue(bar.options.isVisible(), "the dialog did not open")
        self.assertEqual(asked, [], "the export was emitted before the user chose")
        bar.options.accept()
        self.assertEqual(len(asked), 1, "accepting the dialog emitted nothing")
        self.assertEqual(asked[0], bar.chosen())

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
