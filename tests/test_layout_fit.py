# -*- coding: utf-8 -*-
"""حارس الهندسة: الشاشة الافتراضية 1060x760 بتشيل كل عنصر من غير تراكب ومن غير قص.

اختبارات السلوك بتتحقق إن كل زرار بيعمل اللي بيقول عليه، ومش بتشوف إذا كان نصه
بيتقصّ ولا بيغطي اللي جنبه. شريط التصدير طلع للإصدار ده وفيه ١٥ عنصر: تخطيطه
كان بيطلب 1367 بكسل والديفولت 1060، فزرار «ابدأ التصدير» كان بيترسم 73 من 166،
ومسار الخرج كان بيركب على العدّاد — ومحدش لاحظ، لأن كل الفحوص كانت سلوك.

اللي هنا بيقيس الهندسة نفسها: الشاشة لازم تقدر تكون 1060x760 فعلًا، مفيش عنصرين
ظاهرين بيغطي بعض، ومفيش عنصر نصه أوسع من المساحة اللي التخطيط إدّاها له.

ونافذة «قبل البدء» ليها نفس الحارس هنا كمان: هي نافذة بلا إطار، مش بتتحرك
ومش بتتكبر، فمحتواها اللي أطول من الشاشة كان بيطلّع سطر «إلغاء / ابدأ النسخ»
منها من غير أي طريق ليه — والطابور الأطول من سبع صفوف كان بيتقصّ في جدول
بارتفاع ثابت وشريط مقفول. الاختبارات اللي تحت بتقيس الاتنين على شاشة
1366x768، بالماوس وبالكيبورد.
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
    from PySide6 import QtCore, QtTest, QtWidgets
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

    def make(self, lang="en", queued=False, resize=True):
        from subflow_qt.window import MainWindow
        self.i18n.set_language(lang)
        engine = FakeEngine()
        values = engine.load_settings()
        values["ui_language"] = lang
        self.theme.apply(self.app, True, 100)
        window = MainWindow(engine, values)
        # الحجم اللي التطبيق اختاره بنفسه، قبل ما النافذة تظهر: بعد show()
        # ممكن مدير النوافذ يغيّره، والقراءة دي هي اختيار التطبيق.
        window.chosen_size = (window.width(), window.height())
        window.show()
        self.app.processEvents()
        if queued:
            folder = tempfile.mkdtemp()
            path = os.path.join(folder, "interview_take_03.mp4")
            with open(path, "wb") as handle:
                handle.write(b"v" * 2048)
            window.add_paths([path])
            self.app.processEvents()
        if resize:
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
    def test_the_opening_size_fits_the_screen(self):
        """حجم البداية اللي التطبيق بيختاره بيسع الشاشة، والحد الأدنى اللي
        بيعلنه (الحارس) بيسعها كمان، والمحتوى بيسع عند الحارس.

        الحجم بيتقاس مرتين: قبل show() — ده اختيار التطبيق — وبعدها، عشان لو
        مدير النوافذ غيّر النافذة يبان الفرق في اللوج بدل ما يختلط بالاختيار.

        وطلب التخطيط بيتقاس من المساحة نفسها (`workspace.minimumSizeHint()`)
        مش من `window.minimumSizeHint()`: بعد ما الـQScrollArea بقى central
        widget، الـhint بتاع النافذة بقى بيوصف الشريط (38×105) مش المحتوى،
        فبيتطبع كدليل بس. ومفيش ادعاء إن الطلب ≤ مقاس التصميم 1060×760: الطلب
        بيكبر مع الأعمدة النسبية لما العرض يزيد (1216×649 عند مرجع 1440).

        على offscreen الشاشة وهمية (٨٠٠×٨٠٠) ومش شاشة منتج، فالتحقق من ملاءمة
        النافذة للشاشة بيتعمل على جوب الشاشة الحقيقية اللي بيشغّل نفس الملف.
        """
        if self.app.platformName() == "offscreen":
            raise unittest.SkipTest(
                "the offscreen screen is a virtual 800x800, not a product screen: "
                "the window-to-screen fit is checked on the real-display job, which "
                "runs this same file")
        screen = self.app.primaryScreen()
        rect = screen.availableGeometry() if screen is not None else None
        self.assertIsNotNone(rect, "no screen geometry to compare the window with")
        print("available screen: %dx%d" % (rect.width(), rect.height()))
        for lang in ("en", "ar"):
            window = self.make(lang, resize=False)
            chosen = window.chosen_size
            shown = (window.width(), window.height())
            # مقياسين مختلفين، وكل واحد بيتسمّى باللي بيقيسه:
            # - `window.minimumSizeHint()` بقى بيقيس الـQScrollArea اللي بقى
            #   central widget (38×105)، فبيتطبع كدليل بس ومفيش تأكيد عليه.
            # - طلب التخطيط الحقيقي هو `workspace.minimumSizeHint()` عند
            #   المقاس اللي النافذة فتحت بيه، وده اللي بيتقارن بالحارس.
            window_hint = window.minimumSizeHint()
            floor = window.minimumSize()
            need = window.workspace.minimumSizeHint()
            # وكل رقم في السطر جنبه المقاس اللي اتقاس عنده: الطلب بيتقاس
            # عند مقاس النافذة الحالي، والحارس بيتحسب عند العرض المرجعي
            # min(الفتح، الشاشة). ولو الشاشة أضيق من 664 بيبقى عرض الفتح 640
            # (أرضية _start_size) والسقف بيبقى الشاشة نفسها.
            opening_w, opening_h = window._start_size()
            # والطلب عند مقاس الحارس نفسه: بيتقاس بعد ما النافذة تتثبت عليه،
            # لأن الطلب بيتغيّر مع العرض.
            window.resize(floor.width(), floor.height())
            for _ in range(6):
                self.app.processEvents()
            at_guard = window.workspace.minimumSizeHint()
            where = ("%s: available %dx%d, chosen before show %dx%d, after show %dx%d, "
                     "window minimumSizeHint at the shown size (the scroll area, "
                     "evidence only) %dx%d, workspace ask at the shown size %dx%d, "
                     "workspace ask at the guard size %dx%d, minimumSize (the guard, "
                     "computed at reference %dx%d = min(opening %dx%d, screen)) %dx%d"
                     % (
                         lang, rect.width(), rect.height(),
                         chosen[0], chosen[1], shown[0], shown[1],
                         window_hint.width(), window_hint.height(),
                         need.width(), need.height(),
                         at_guard.width(), at_guard.height(),
                         min(opening_w, rect.width()), min(opening_h, rect.height()),
                         opening_w, opening_h,
                         floor.width(), floor.height()))
            print(where)

            # الحارس نفسه ما بيطلبش أكتر من الشاشة: ده اللي #209 بيضمنه.
            self.assertLessEqual(
                floor.width(), rect.width(),
                "%s: the guard demands more width than the screen" % where)
            self.assertLessEqual(
                floor.height(), rect.height(),
                "%s: the guard demands more height than the screen" % where)

            # طلب المساحة هنا بيتطبع كدليل عند مقاس النافذة اللي التطبيق خده
            # فعلًا، ومش بيتقارن بالحارس: الحارس بيتحسب عند العرض المرجعي
            # (min(الفتح، الشاشة))، والمقارنة بين رقمين متقاسين عند حالتين
            # مختلفتين بتقيس حاجة تانية. المقارنة دي معمولة في التست السلوكي
            # بعد ما النافذة تتثبت على مقاس الحارس نفسه.
            self.assertGreater(need.width(), 0,
                               "%s: the workspace ask at the opening size was never "
                               "measured" % where)
            self.assertGreater(need.height(), 0,
                               "%s: the workspace ask at the opening size was never "
                               "measured" % where)

            # الحجم اللي التطبيق اختاره بيسع الشاشة.
            self.assertLessEqual(
                chosen[0], rect.width(),
                "%s: the app chooses a width wider than the screen allows" % where)
            self.assertLessEqual(
                chosen[1], rect.height(),
                "%s: the app chooses a height taller than the screen allows" % where)

            # والحد الأدنى اللي بيعلنه بيسع الشاشة، وإلا مش هيقدر يتصغّر لها.
            self.assertLessEqual(
                floor.width(), rect.width(),
                "%s: the minimum width it declares does not fit the screen" % where)
            self.assertLessEqual(
                floor.height(), rect.height(),
                "%s: the minimum height it declares does not fit the screen" % where)

            # واللي النافذة ما بتعرضهوش لازم يتوصل له بالسكرول، مش يتقصّ.
            # الطلب بيتقاس عند مقاس النافذة اللي التطبيق خده فعلًا، لأن الطلب
            # بيتغيّر مع العرض؛ والحارس نفسه بيتحسب عند العرض المرجعي، فمقارنة
            # الحارس بالطلب عند مقاس تاني بتقيس حاجة تانية.
            need = window.workspace.minimumSizeHint()
            scroll = window.scroll
            if need.width() > window.width():
                self.assertGreater(
                    scroll.horizontalScrollBar().maximum(), 0,
                    "%s: the content needs %d px and the window has %d, and nothing "
                    "scrolls sideways" % (lang, need.width(), window.width()))
                self.assertTrue(
                    scroll.horizontalScrollBar().isVisible(),
                    "%s: the content needs %d px and the window has %d, and the "
                    "scrollbar that reaches it is not shown"
                    % (lang, need.width(), window.width()))
            if need.height() > window.height():
                self.assertGreater(
                    scroll.verticalScrollBar().maximum(), 0,
                    "%s: the content needs %d px and the window has %d, and nothing "
                    "scrolls down" % (lang, need.height(), window.height()))
                self.assertTrue(
                    scroll.verticalScrollBar().isVisible(),
                    "%s: the content needs %d px and the window has %d, and the "
                    "scrollbar that reaches it is not shown"
                    % (lang, need.height(), window.height()))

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
        """الحارس ماشي مع المحتوى في الاتجاهين، من غير ما يعيد حساب المعادلة.

        النسخة اللي كانت هنا بتعيد حساب الحارس بنفس تعبير الـchrome اللي في
        الكود، فكانت بتثبت إن المعادلة مطابقة لنفسها مش إن الحارس صح — وده
        اللي خلّى الـ١٦٠ بكسل الزيادة في `chrome_h` تعدّي. التأكيدات هنا
        سلوكية: النافذة بترفض تنزل تحت الحارس، وبيسع عند الحارس، ومش أكبر من
        طلب المحتوى عند العرض المرجعي + سمك شريطي السكرول، والتخطيط بيعيش في
        في كل مقاس وفي اللغتين: الحارس ≤ الشاشة، والوصول بالتمرير لعنصر هدف
        جوّه الـviewport. والحالة اللي مفيش فيها overflow بتتقال صريح (مفيش
        حاجة تتمرر، والعنصر جوّه الـviewport) مش بتعدّي كأنها أثبتت الوصول.
        ادعاء مقاس التصميم نفسه عند 100% بس، وله تست لوحده. وسمك الشريط
        بيتاخد من Qt (`PM_ScrollBarExtent`) مش من دالة الحارس.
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
                thickness = scroll.style().pixelMetric(
                    QtWidgets.QStyle.PM_ScrollBarExtent, None, scroll)

                # طلب المحتوى عند العرض المرجعي: النافذة على عرض الفتح (أو
                # الشاشة لو هي أضيق) والتخطيط بيسأل نفسه. مفيش دالة من الكود
                # داخلة في الرقم ده.
                opening_w, opening_h = window._start_size()
                window.resize(min(opening_w, screen.width()),
                              min(opening_h, screen.height()))
                for _ in range(6):
                    self.app.processEvents()
                need = window.workspace.minimumSizeHint()

                # (١) بيرفض تحت الحارس: الحد مفروض، مش محسوب.
                window.resize(guard.width() - 1, guard.height())
                for _ in range(6):
                    self.app.processEvents()
                self.assertGreaterEqual(
                    window.width(), guard.width(),
                    "%s %d%%: the window accepted %d px of width under a %d px guard"
                    % (lang, scale, window.width(), guard.width()))

                # (٢) بيسع عند الحارس: الطلب عند مقاس الحارس نفسه داخل فيه.
                window.resize(guard.width(), guard.height())
                for _ in range(6):
                    self.app.processEvents()
                at_guard = window.workspace.minimumSizeHint()
                self.assertLessEqual(
                    at_guard.width(), guard.width() + PIXELS,
                    "%s %d%%: at the guard the content needs %d px of width and "
                    "the guard is %d" % (lang, scale, at_guard.width(), guard.width()))
                self.assertLessEqual(
                    at_guard.height(), guard.height() + PIXELS,
                    "%s %d%%: at the guard the content needs %d px of height and "
                    "the guard is %d" % (lang, scale, at_guard.height(), guard.height()))

                # (٣) مش أوسع من اللازم: الحارس = طلب المحتوى عند العرض
                # المرجعي + سمك الشريطين، والسماحية بتغطي فرق اللفّ بين
                # العرض المرجعي والعرض اللي الحارس بيفرضه. حارس منفوخ بيرسب هنا.
                slack = thickness + 4 * PIXELS
                self.assertLessEqual(
                    guard.width(), need.width() + slack,
                    "%s %d%%: the guard is %d px of width for %d px of content "
                    "(a scrollbar is %d px)" % (lang, scale, guard.width(),
                                                need.width(), thickness))
                self.assertLessEqual(
                    guard.height(), need.height() + slack,
                    "%s %d%%: the guard is %d px of height for %d px of content "
                    "(a scrollbar is %d px)" % (lang, scale, guard.height(),
                                                need.height(), thickness))

                # (٤) السقف والوصول في كل مقاس: الحارس ما بيطلبش أكتر من
                # الشاشة، واللي ما بيسعش لازم السكرول يوصّله. والحالة اللي
                # مفيش فيها overflow بتتقال صريح: مفيش حاجة تتمرر، والعنصر
                # لازم يبقى جوّه الـviewport من غير تمرير.
                self.assertLessEqual(
                    guard.width(), screen.width(),
                    "%s %d%%: the guard asks %d px of a %d px screen"
                    % (lang, scale, guard.width(), screen.width()))
                self.assertLessEqual(
                    guard.height(), screen.height(),
                    "%s %d%%: the guard asks %d px of a %d px screen"
                    % (lang, scale, guard.height(), screen.height()))
                port = scroll.viewport()
                for target, bar, inside, where in (
                        (window.workspace.export_bar, scroll.verticalScrollBar(),
                         lambda box: box.top() >= 0 and box.bottom() < port.height(),
                         "the export bar at the bottom"),
                        (window.workspace.media, scroll.horizontalScrollBar(),
                         lambda box: box.left() >= 0 and box.right() < port.width(),
                         "the media column at the right")):
                    if bar.maximum() <= 0:
                        box = QtCore.QRect(target.mapTo(port, QtCore.QPoint(0, 0)),
                                           target.size())
                        print("\nscroll reach: %s %d%% %s: overflow=False "
                              "(nothing to scroll), before=%s after=%s "
                              "inside_viewport=%s viewport=%dx%d"
                              % (lang, scale, where, box, box, inside(box),
                                 port.width(), port.height()))
                        self.assertTrue(
                            inside(box),
                            "%s %d%%: nothing to scroll and %s sits at %s in a "
                            "%dx%d viewport" % (lang, scale, where, box,
                                                port.width(), port.height()))
                        continue
                    bar.setValue(0)
                    for _ in range(4):
                        self.app.processEvents()
                    before = QtCore.QRect(target.mapTo(port, QtCore.QPoint(0, 0)),
                                          target.size())
                    self.assertFalse(
                        inside(before),
                        "%s %d%%: %s is already inside the viewport at the start of "
                        "the content, so scrolling to it proves nothing"
                        % (lang, scale, where))
                    bar.setValue(bar.maximum())
                    for _ in range(4):
                        self.app.processEvents()
                    after = QtCore.QRect(target.mapTo(port, QtCore.QPoint(0, 0)),
                                         target.size())
                    print("\nscroll reach: %s %d%% %s: overflow=True range=%d "
                          "before=%s after=%s inside_viewport=%s viewport=%dx%d"
                          % (lang, scale, where, bar.maximum(), before, after,
                             inside(after), port.width(), port.height()))
                    self.assertTrue(
                        inside(after),
                        "%s %d%%: after scrolling to the end %s sits at %s in a "
                        "%dx%d viewport" % (lang, scale, where, after,
                                            port.width(), port.height()))

                # (٥) رقم المعادلة يتطبع كدليل، مش يتأكد عليه.
                hint = window.minimumSizeHint()
                print("\nlayout guard: %s %d%% guard=%dx%d content_need=%dx%d "
                      "scrollbar=%d qt_hint=%dx%d"
                      % (lang, scale, guard.width(), guard.height(),
                         need.width(), need.height(), thickness,
                         hint.width(), hint.height()))

    def test_the_design_size_holds_at_the_default_scale(self):
        """مقاس التصميم 1060×760 ادعاء عند الخط الافتراضي (100%) بس.

        بيتقاس على التخطيط عند مقاس مسمّى: المساحة بتتفرض على 1060×760 ناقص
        سمك الشريط، و`workspace.minimumSizeHint()` لازم يدخل فيه. عند 125%
        و140% المحتوى بيطلب أكتر (125% إنجليزي: 1137 مقابل 1046)، والحارس
        بيسقّفه على الشاشة والتمرير بيغطي الباقي — فالأرقام دي بتتطبع كدليل
        من غير تأكيد.
        """
        self.screen()
        for lang in ("en", "ar"):
            for scale in (100, 125, 140):
                window = self.make(lang)
                window.set_language(lang)
                window.set_font_scale(scale)
                for _ in range(6):
                    self.app.processEvents()
                scroll = window.scroll
                thickness = scroll.style().pixelMetric(
                    QtWidgets.QStyle.PM_ScrollBarExtent, None, scroll)
                design_w = WINDOW_W - thickness
                design_h = WINDOW_H - thickness
                workspace = window.workspace
                size_before = workspace.size()
                minimum_before = workspace.minimumSize()
                maximum_before = workspace.maximumSize()
                try:
                    workspace.setFixedSize(design_w, design_h)
                    for _ in range(6):
                        self.app.processEvents()
                    need = workspace.minimumSizeHint()
                finally:
                    workspace.setMinimumSize(minimum_before)
                    workspace.setMaximumSize(maximum_before)
                    workspace.resize(size_before)
                print("\ndesign size %dx%d: %s %d%% layout needs %dx%d"
                      % (design_w, design_h, lang, scale,
                         need.width(), need.height()))
                if scale != 100:
                    continue
                self.assertLessEqual(
                    need.width(), design_w,
                    "%s at the default scale: at the %dx%d design size the layout "
                    "needs %d px of width and gets %d"
                    % (lang, WINDOW_W, WINDOW_H, need.width(), design_w))
                self.assertLessEqual(
                    need.height(), design_h,
                    "%s at the default scale: at the %dx%d design size the layout "
                    "needs %d px of height and gets %d"
                    % (lang, WINDOW_W, WINDOW_H, need.height(), design_h))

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
                            guards[start].width() + PIXELS, need.width(),
                            "%s %s %d%% from %dx%d: the guard allows %d px of "
                            "width, the content needs %d"
                            % (family, lang, scale, start[0], start[1],
                               guards[start].width(), need.width()))
                        self.assertGreaterEqual(
                            guards[start].height() + PIXELS, need.height(),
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
        # الطلب عند مقاس النافذة اللي التطبيق خده فعلًا، كشرط مسبق للتست
        # (مش مقارنة مع الحارس).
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

        # الوصول: المدى لوحده مش دليل. بنحرّك السكرول لآخره، ونتأكد إن
        # العنصر اللي في آخر المحتوى مستطيله بقى جوّه الـviewport — وقبل
        # التمرير ما كانش. كل اتجاه بيتقاس لوحده، عشان التمرير الأفقي
        # ما يصلحش ارتفاع وعنصر طويل يفضل مقصوص من فوق.
        port = scroll.viewport()
        checks = (
            ("the export bar at the bottom of the content",
             window.workspace.export_bar, scroll.verticalScrollBar(),
             lambda box: box.top() >= 0 and box.bottom() < port.height()),
            ("the media column at the right of the content",
             window.workspace.media, scroll.horizontalScrollBar(),
             lambda box: box.left() >= 0 and box.right() < port.width()),
        )
        for where, widget, bar, inside in checks:
            scroll.horizontalScrollBar().setValue(0)
            scroll.verticalScrollBar().setValue(0)
            for _ in range(6):
                self.app.processEvents()
            before = QtCore.QRect(widget.mapTo(port, QtCore.QPoint(0, 0)),
                                  widget.size())
            self.assertFalse(
                inside(before),
                "%s is already inside the viewport at the start of the content "
                "(%s in a %dx%d viewport), so scrolling to it proves nothing"
                % (where, before, port.width(), port.height()))
            bar.setValue(bar.maximum())
            for _ in range(6):
                self.app.processEvents()
            after = QtCore.QRect(widget.mapTo(port, QtCore.QPoint(0, 0)),
                                 widget.size())
            print("\nscroll reach: en 140%% %s: overflow=True range=%d before=%s "
                  "after=%s inside_viewport=%s viewport=%dx%d"
                  % (where, bar.maximum(), before, after, inside(after),
                     port.width(), port.height()))
            self.assertTrue(
                inside(after),
                "%s: after scrolling to the end of the content it sits at %s in "
                "a %dx%d viewport" % (where, after, port.width(), port.height()))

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
        self.assertGreaterEqual(released.width() + PIXELS, need.width())
        self.assertGreaterEqual(released.height() + PIXELS, need.height())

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
        # الطلب عند مقاس النافذة الحالي (اللي التطبيق خده فعلًا)؛ الحارس
        # بيتقاس بعد resize(1,1) عند مقاسه هو.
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


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class PreflightFitTest(unittest.TestCase):
    """نافذة «قبل البدء» على شاشة 1366x768: كل زر وكل صف بيوصل.

    العيب اللي الاختبار ده بيمسكه اتقاس على الكود اللي قبله: النافذة كانت
    بتفتح ٩١٠×٨١٢ عند ١٤٠٪ على شاشة ٧٦٨ بكسل ارتفاع، وسطر «إلغاء / ابدأ
    النسخ» كان آخره عند ٧٩٨ — أي ٣٠ بكسل تحت الشاشة، والنافذة بلا إطار ومفيش
    فيها سكرول. والجدول كان ٢٣٨ بكسل ثابت وشريطه الرأسي مقفول، فعشرين ملف
    كانوا بيسيبوا تلاتاشر صف مش باينين ولا فيهم حاجة بتقول إنهم موجودين.

    المقاسات هنا متقاسين مش محسوبين: النافذة بتتفتح فعلًا، والمستطيلات
    بتتقري من الويدجت بعد التخطيط، والشاشة بتتسمّى صريح (`screen`).
    """

    # الشاشة اللي البند بيتكلم عنها: لابتوب 1366×768، وهي أصغر شاشة في
    # أدوات المشروع نفسها (tools/audit_shots.py بترسم عليها).
    SMALL = (1366, 768)
    # مقاسات الخط اللي الإعدادات بتعرضها، من أولها لآخرها
    SCALES = (90, 100, 125, 140)
    # أقصى عدد صفوف بيبان في الجدول: سبعة، وده اللي البند بيقوله
    TABLE_ROWS = 7

    @classmethod
    def setUpClass(cls):
        import i18n
        from subflow_qt import theme
        cls.i18n, cls.theme = i18n, theme
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def screen(self, width, height):
        """الشاشة اللي الاختبار بيقيس عليها، مسمّاة ومثبّتة.

        شاشة الـoffscreen وهمية ٨٠٠×٨٠٠، وأي قياس عليها بيقيس سقفها مش
        الشاشة اللي البند بيتكلم عنها. النافذة بتسأل `_available` عن الشاشة،
        فالاختبار بيحطها في مكان الشاشة الحقيقية.
        """
        from subflow_qt.preflight import PreflightDialog
        rect = QtCore.QRect(0, 0, width, height)
        original = PreflightDialog.__dict__.get("_available")
        PreflightDialog._available = staticmethod(lambda: QtCore.QRect(rect))
        if original is None:
            # النسخة اللي ما بتسألش عن الشاشة خالص: الحاجة اللي بتتضاف بتتشال
            self.addCleanup(delattr, PreflightDialog, "_available")
        else:
            self.addCleanup(setattr, PreflightDialog, "_available", original)
        return rect

    def dialog(self, lang="en", scale=100, files=3, engine=None):
        """نافذة «قبل البدء» على طابور فيه عدد ملفات، بنفس اللي المستخدم بيعمله."""
        import tempfile
        from subflow_qt.preflight import PreflightDialog
        from subflow_qt.state import Batch, BatchFile
        self.i18n.set_language(lang)
        # الاتجاه على التطبيق كله زي window.apply_direction: من غيره النافذة
        # بتتقاس بشاسيه LTR ونصها عربي، فالقياس مش هو اللي المستخدم بيشوفه —
        # نفس الغلطة اللي طلّعت صور عربي مش متعكسة.
        previous = QtWidgets.QApplication.layoutDirection()
        QtWidgets.QApplication.setLayoutDirection(
            QtCore.Qt.RightToLeft if lang == "ar" else QtCore.Qt.LeftToRight)
        self.addCleanup(QtWidgets.QApplication.setLayoutDirection, previous)
        # نفس اللي بيحصل من صفحة الإعدادات: الخط بيتغيّر على التطبيق كله
        self.theme.apply(self.app, True, scale)
        self.addCleanup(self.theme.apply, self.app, True, 100)
        engine = engine if engine is not None else FakeEngine()
        batch = Batch(engine, engine.load_settings())
        folder = tempfile.mkdtemp()
        for index in range(files):
            path = os.path.join(folder, "interview_take_%02d.mp4" % (index + 1))
            with open(path, "wb") as handle:
                handle.write(b"v" * 1024)
            entry = BatchFile(path)
            entry.duration = 760.0
            entry.expected = 950.0
            batch.files.append(entry)
        dialog = PreflightDialog(batch, None)
        dialog.move(0, 0)
        dialog.show()
        for _ in range(8):
            self.app.processEvents()
        self.addCleanup(destroy, dialog)
        return dialog

    @staticmethod
    def box(widget, parent):
        return QtCore.QRect(widget.mapTo(parent, QtCore.QPoint(0, 0)), widget.size())

    def assert_inside(self, box, holder, where):
        self.assertGreater(box.width(), 0, "%s has no width: %s" % (where, box))
        self.assertGreater(box.height(), 0, "%s has no height: %s" % (where, box))
        self.assertGreaterEqual(box.top(), 0, "%s starts above the top: %s" % (where, box))
        self.assertGreaterEqual(box.left(), 0, "%s starts left of the edge: %s" % (where, box))
        self.assertLess(box.bottom(), holder.height(),
                        "%s ends at %d in %d px: %s"
                        % (where, box.bottom(), holder.height(), box))
        self.assertLess(box.right(), holder.width(),
                        "%s ends at %d in %d px: %s"
                        % (where, box.right(), holder.width(), box))

    # ---------- النافذة بتسع الشاشة ----------
    def test_the_start_row_is_inside_the_screen_at_every_scale(self):
        """«إلغاء» و«ابدأ النسخ» جوّه الشاشة عند ٩٠ و١٠٠ و١٢٥ و١٤٠٪، بالعربي والإنجليزي.

        الرقم اللي بيتأكد عليه هو المقاس الفعلي للنافذة بعد ما تظهر، مش طلب
        المحتوى: الطلب أكبر من الشاشة عند ١٤٠٪ (٩١٠×٨١٢) والجسم هو اللي
        بيسكرول جوّه النافذة. اللي بيوصل للمستخدم هو النافذة والأزرار.
        """
        rect = self.screen(*self.SMALL)
        for lang in ("en", "ar"):
            for scale in self.SCALES:
                for files in (3, 20):
                    dialog = self.dialog(lang, scale, files)
                    where = ("%s %d%% %d files: dialog %dx%d at %d,%d, screen %dx%d"
                             % (lang, scale, files, dialog.width(), dialog.height(),
                                dialog.x(), dialog.y(), rect.width(), rect.height()))
                    print("\npreflight fit: " + where)
                    # النافذة نفسها جوّه الشاشة: بلا إطار ومش بتتحرك، فمقاسها
                    # هو اللي بيحدد إذا كان سطر الأزرار بيوصل ولا لأ
                    self.assertLessEqual(
                        dialog.width(), rect.width(),
                        "%s: the dialog is wider than the screen" % where)
                    self.assertLessEqual(
                        dialog.height(), rect.height(),
                        "%s: the dialog is taller than the screen" % where)
                    # والمستطيلات مقاسة على النافذة اللي ظهرت فعلًا، ومنها
                    # على الشاشة: نافذة بيسعها الشاشة وأزرار جوّه النافذة
                    # معناها أزرار بيسعها الشاشة
                    for name, widget in (("Cancel", dialog.cancel_btn),
                                         ("Start", dialog.start_btn)):
                        box = self.box(widget, dialog)
                        self.assert_inside(box, dialog, "%s %s" % (where, name))
                        print("    %s at %d..%d in a %d px dialog"
                              % (name, box.top(), box.bottom(), dialog.height()))

    def test_the_bottom_of_the_body_can_be_scrolled_to_while_the_footer_stays(self):
        """على 140% الشاشة أقصر من المحتوى: النص اللي تحت بيوصل، وسطر الأزرار ثابت.

        الحالة اللي البند بيوصفها: سطر «إلغاء / ابدأ النسخ» كان آخره تحت
        الشاشة. دلوقتي السطر ثابت جوّه النافذة، والجسم هو اللي بيتحرك.
        """
        self.screen(*self.SMALL)
        for lang in ("en", "ar"):
            dialog = self.dialog(lang, 140, 3)
            self.assertIsInstance(
                getattr(dialog, "scroll", None), QtWidgets.QAbstractScrollArea,
                "%s 140%%: the dialog has no scroll area at all, so there is no "
                "way to reach what does not fit" % lang)
            bar = dialog.scroll.verticalScrollBar()
            port = dialog.scroll.viewport()
            self.assertGreater(
                bar.maximum(), 0,
                "%s 140%%: the body fits the dialog, so the scroll path is not "
                "exercised here" % lang)
            card = dialog.preset_card
            bar.setValue(0)
            for _ in range(6):
                self.app.processEvents()
            before = self.box(card, port)
            footer_before = self.box(dialog.start_btn, dialog)
            self.assertGreater(
                before.bottom(), port.height() - 1,
                "%s: the last card already fits at the top of the body (%s in a "
                "%dx%d viewport), so scrolling to it proves nothing"
                % (lang, before, port.width(), port.height()))
            bar.setValue(bar.maximum())
            for _ in range(6):
                self.app.processEvents()
            after = self.box(card, port)
            print("\npreflight scroll: %s 140%% range=%d card before=%s after=%s "
                  "viewport=%dx%d footer before=%s after=%s"
                  % (lang, bar.maximum(), before, after, port.width(), port.height(),
                     footer_before, self.box(dialog.start_btn, dialog)))
            self.assertGreaterEqual(
                after.top(), 0,
                "%s: after scrolling to the end the card starts at %d in the "
                "viewport" % (lang, after.top()))
            self.assertLessEqual(
                after.bottom(), port.height(),
                "%s: after scrolling to the end the card ends at %d in a %d px "
                "viewport" % (lang, after.bottom(), port.height()))
            # وسطر الأزرار ما اتحركش: هو برّه المساحة اللي بتسكرول
            self.assertEqual(
                (footer_before.x(), footer_before.y()),
                (self.box(dialog.start_btn, dialog).x(),
                 self.box(dialog.start_btn, dialog).y()),
                "%s: the start button moved with the body" % lang)
            self.assert_inside(self.box(dialog.start_btn, dialog), dialog,
                               "%s: the start button after scrolling" % lang)

    # ---------- النص المقصوص ----------
    def test_no_text_in_the_dialog_is_cut_at_any_scale(self):
        """مفيش نص بيتقصّ في النافذة: أوضاع الدفعة، شرحها، خانات القالب، والسطر اللي تحت.

        النافذة كانت بتفتح على تلتي الشاشة (٩١٠ على ١٣٦٦) والمحتوى بيطلب
        ١١٤٩، فعناوين أوضاع الدفعة كانت بتتقصّ من نص الكلمة («e only — no
        tr») عند كل المقاسات، والشرح الملفوف جنبها كان بياخد عمود ضيق
        ويزوّد ارتفاع السطر.

        القياس: كل عنصر ظاهر بيحمل نص، وعرضه أقل من `minimumSizeHint` بتاعه.
        القوايم مستثناة: طلبها الأدنى بيتحسب من أطول عنصر جواها مش من اللي
        ظاهر، فبتتقصّ عن قصد والتلميح هو المسار للنص الكامل.
        """
        self.screen(*self.SMALL)
        for lang in ("en", "ar"):
            for scale in self.SCALES:
                for files in (3, 20):
                    dialog = self.dialog(lang, scale, files)
                    cut = []
                    for widget in dialog.findChildren(QtWidgets.QWidget):
                        if not widget.isVisible():
                            continue
                        if isinstance(widget, (QtWidgets.QComboBox, QtWidgets.QAbstractScrollArea)):
                            continue
                        if isinstance(widget, QtWidgets.QLabel) and widget.wordWrap():
                            continue
                        text = widget.text() if hasattr(widget, "text") else ""
                        if not isinstance(text, str) or not text.strip():
                            continue
                        need = widget.minimumSizeHint().width()
                        if need and widget.width() < need:
                            cut.append("%s %r is %d px wide, needs %d"
                                       % (widget.objectName() or
                                          widget.metaObject().className(),
                                          text[:28], widget.width(), need))
                    print("\npreflight text: %s %d%% %d files dialog=%d cut=%d %s"
                          % (lang, scale, files, dialog.width(), len(cut),
                             "; ".join(cut[:4])))
                    self.assertEqual(
                        cut, [],
                        "%s %d%% %d files: text is cut in a %d px dialog: %s"
                        % (lang, scale, files, dialog.width(), "; ".join(cut)))

    # ---------- الشريحتان ----------
    def test_the_two_chips_follow_the_engine_that_is_selected(self):
        """«محلي» و«أونلاين» بيقولوا فين بيتعالج النص، لكل محرك في قايمة المنتج.

        مفيش بديل في الطريق ده: النافذة بتتبني على المحرك الحقيقي، والتصنيف
        بيتسأل من `engine.online_engine` اللي الواجهة بتناديها. البديل اللي كان
        هنا هو اللي خبّى العيب: كان معرّف `translate_engine_paid`، وهي دالة
        المنتج مش عنده، فكل نداء كان بينجح في الاختبار وبيفشل في النسخة.

        الحالة بتتحدد قبل كل ضغطة، والضغطة على الزرار نفسه (click)، مش على
        المعالج: شريحة بتغلط لما تبدأ من حالة معينة بس لازم تتلقط.
        """
        import translate

        try:
            import engine as product
        except Exception as error:  # pragma: no cover - زي test_qt_real_engine
            self.skipTest("needs the real engine: %s" % error)

        self.screen(*self.SMALL)
        listed = [str(name) for _label, name in product.translate_engines({})]
        self.assertEqual(len(listed), 7,
                         "the product list should be seven names, not %s" % listed)
        # دالة المنتج والطبقة اللي تحتها لازم يتفقوا على كل اسم
        for name in listed:
            self.assertEqual(
                bool(product.online_engine(name)),
                bool(translate.is_online_engine(name)),
                "%s: engine.online_engine and translate disagree" % name)

        dialog = self.dialog("en", 100, 3, engine=product)
        card = dialog.preset_card
        self.assertEqual(
            [str(card.engine.itemData(index) or "") for index in range(card.engine.count())],
            listed, "the dialog does not offer the product's engine list")
        for name in listed:
            online = bool(product.online_engine(name))
            for side, chip in (("cloud", card.cloud_chip), ("local", card.local_chip)):
                # المحرك بيتختار من القايمة زي ما المستخدم بيعمله، والشريحتين
                # لازم يتبعوه من غير ما حد يضغط عليهما
                card.engine.setCurrentIndex(card.engine.findData(name))
                self.assertEqual(
                    card.cloud_chip.isChecked(), online,
                    "%s: the cloud chip is %s and the engine is %s"
                    % (name, card.cloud_chip.isChecked(),
                       "online" if online else "local"))
                self.assertEqual(card.local_chip.isChecked(), not online,
                                 "%s: the local chip disagrees with the cloud chip" % name)
                chip.click()
                chosen = str(card.engine.currentData() or "")
                if side == "cloud":
                    self.assertTrue(product.online_engine(chosen),
                                    "%s: Online selected %r, which is not online"
                                    % (name, chosen))
                else:
                    self.assertFalse(product.online_engine(chosen),
                                     "%s: Local selected %r, which is online"
                                     % (name, chosen))
                    self.assertNotEqual(chosen, "auto",
                                        "%s: Local selected auto, which is a chain" % name)
                # وبعد الضغط الشريحتين بيوصفوا اللي اتختار فعلًا
                self.assertEqual(card.cloud_chip.isChecked(),
                                 bool(product.online_engine(chosen)),
                                 "%s: after %s the cloud chip disagrees with %r"
                                 % (name, side, chosen))
                self.assertEqual(card.local_chip.isChecked(),
                                 not bool(product.online_engine(chosen)),
                                 "%s: after %s the local chip disagrees with %r"
                                 % (name, side, chosen))

    # ---------- اتجاه النص ----------
    def test_the_arabic_engine_note_starts_right_to_left(self):
        """أول حرف قوي في شرح المحرك العربي لازم يكون عربي.

        الشرح كان بيبدأ بـ«Argos»، وهو مقطع لاتيني، فاتجاه الفقرة كان بيتحل
        LTR والنص بيتترسم بترتيب منطقي من الشمال: القارئ العربي بيقابل آخر
        الجملة الأول. الكلمات كانت صح والاتجاه غلط، وده حاجة مش بتتشاف في
        الكود ولا في لقطة إلا لو حد قرا السطر من اليمين.

        الاختبار بيمشي على النص ويطنّش الحروف المحايدة، وأول حرف قوي لازم
        يكون عربي — فأي إعادة كتابة تبدأ باسم مزوّد لاتيني بترجّع العيب.
        """
        import unicodedata
        self.screen(*self.SMALL)
        dialog = self.dialog("ar", 100, 3)
        text = dialog.preset_card.note.text()
        self.assertTrue(text.strip(), "the engine note is empty in Arabic")
        strong = [(ch, unicodedata.bidirectional(ch)) for ch in text
                  if unicodedata.bidirectional(ch) in ("L", "R", "AL")]
        self.assertTrue(strong, "the note has no strong-directional character")
        print("\npreflight direction: ar note starts %r (%s)"
              % (strong[0][0], strong[0][1]))
        self.assertIn(
            strong[0][1], ("R", "AL"),
            "the Arabic note starts with %r (%s), a left-to-right character, so "
            "the paragraph resolves left to right and the sentence reads "
            "backwards for an Arabic reader" % (strong[0][0], strong[0][1]))

    # ---------- العرض والوصول ----------
    def test_the_body_is_never_wider_than_its_viewport_and_every_control_opens(self):
        """مفيش سكرول أفقي، وكل عنصر في بطاقة القالب بيوصل بالتمرير.

        ده سؤال تالت غير «النص مش مقصوص»: جسم أعرض من الـviewport بيفتح شريط
        أفقي، وعنصر تحت في البطاقة مش معناه إنه بيوصل. الحالتين بيتقاسوا هنا
        في نفس اللفة، وكل واحدة بتفشل لوحدها.
        """
        self.screen(*self.SMALL)
        for lang in ("en", "ar"):
            for scale in self.SCALES:
                for files in (3, 20):
                    dialog = self.dialog(lang, scale, files)
                    port = dialog.scroll.viewport()
                    body = dialog.body
                    where = "%s %d%% %d files" % (lang, scale, files)
                    self.assertLessEqual(
                        body.width(), port.width(),
                        "%s: the body is %d px in a %d px viewport, so the body "
                        "scrolls sideways" % (where, body.width(), port.width()))
                    self.assertEqual(
                        dialog.scroll.horizontalScrollBar().maximum(), 0,
                        "%s: the body has a horizontal scroll range" % where)
                    card = dialog.preset_card
                    controls = [w for w in card.findChildren(QtWidgets.QWidget)
                                if isinstance(w, (QtWidgets.QComboBox,
                                                  QtWidgets.QLineEdit,
                                                  QtWidgets.QPushButton,
                                                  QtWidgets.QCheckBox))
                                and w.isVisible()]
                    bar = dialog.scroll.verticalScrollBar()
                    reachable = 0
                    for widget in controls:
                        top = widget.mapTo(body, QtCore.QPoint(0, 0)).y()
                        bottom = top + widget.height()
                        for value in (max(0, min(bar.maximum(), top - 8)),
                                      max(0, min(bar.maximum(),
                                                 bottom + 8 - port.height()))):
                            bar.setValue(value)
                            for _ in range(2):
                                self.app.processEvents()
                            if (top - bar.value() >= 0
                                    and bottom - bar.value() < port.height()):
                                reachable += 1
                                break
                    bar.setValue(0)
                    print("\npreflight body: %s body=%d viewport=%d card controls %d/%d"
                          % (where, body.width(), port.width(), reachable,
                             len(controls)))
                    self.assertEqual(
                        reachable, len(controls),
                        "%s: %d of the preset card's %d controls cannot be brought "
                        "into view" % (where, len(controls) - reachable,
                                       len(controls)))

    # ---------- الطابور الطويل ----------
    def test_every_row_of_a_long_queue_can_be_brought_into_view(self):
        """عشرين ملف: كل صف بيوصل، والجدول ما بيكبرش عن سبع صفوف.

        قبل كده الجدول كان ٢٣٨ بكسل ثابت والشريط الرأسي مقفول، فالصفوف من
        التامن لالعشرين كانت بتترسم بره الـviewport ومفيش حاجة توصلها.
        """
        self.screen(*self.SMALL)
        for lang in ("en", "ar"):
            for scale in (100, 140):
                dialog = self.dialog(lang, scale, 20)
                table = dialog.table
                rows = table.rowCount()
                row = table.verticalHeader().defaultSectionSize()
                cap = 26 + self.TABLE_ROWS * row + 2
                where = "%s %d%% 20 files" % (lang, scale)
                print("\npreflight rows: %s table=%dx%d rows=%d row_height=%d cap=%d "
                      "scroll_range=%d" % (where, table.width(), table.height(),
                                           rows, row, cap,
                                           table.verticalScrollBar().maximum()))
                self.assertEqual(rows, 20, "%s: the table lost rows" % where)
                self.assertLessEqual(
                    table.height(), cap + PIXELS,
                    "%s: the table is %d px for a %d px seven-row maximum"
                    % (where, table.height(), cap))
                self.assertGreater(
                    table.verticalScrollBar().maximum(), 0,
                    "%s: twenty rows in a seven-row table and the bar has no range"
                    % where)
                # الشريط نفسه لازم يبان: المدى المخفي مش طريق للمستخدم،
                # والجدول اللي بيسيب ١٣ صف برّه من غير شريط بيقول إنه كله هنا
                self.assertTrue(
                    table.verticalScrollBar().isVisible(),
                    "%s: the table scrolls to row 20 but shows no scrollbar, so "
                    "nothing tells the user there are rows below" % where)
                for index in range(rows):
                    table.scrollToItem(table.item(index, 0),
                                       QtWidgets.QAbstractItemView.PositionAtCenter)
                    for _ in range(3):
                        self.app.processEvents()
                    box = table.visualRect(table.model().index(index, 0))
                    self.assertGreaterEqual(
                        box.top(), 0,
                        "%s: row %d starts at %d in the viewport"
                        % (where, index, box.top()))
                    self.assertLess(
                        box.bottom(), table.viewport().height(),
                        "%s: row %d ends at %d in a %d px viewport"
                        % (where, index, box.bottom(), table.viewport().height()))
                    self.assertGreaterEqual(
                        box.height(), row - 1,
                        "%s: row %d is %d px for a %d px row"
                        % (where, index, box.height(), row))

    # ---------- الكيبورد ----------
    def test_both_buttons_can_be_tabbed_to_and_used_from_the_keyboard(self):
        """الوصول الحقيقي: Tab بيوصل للزرارين، والمسافة بتضغطهم، من الطرفين.

        «جوّه مستطيل الشاشة» مش وصول لو مفيش طريق بالكيبورد: النافذة بلا
        إطار ومفيش فيها شريط عنوان، فالكيبورد هو المسار الوحيد للي مش بيستخدم
        الماوس. اللي بيتقاس هنا: أول عنصر في النافذة (زرار القفل فوق) وآخرها
        (سطر الأزرار تحت) الاتنين في سلسلة الـTab، وكل عنصر جوّه الجسم بيتسحب
        له السكرول لما ياخد التركيز، والمسافة بتضغط الزرار فعلًا.
        """
        self.screen(*self.SMALL)
        for lang in ("en", "ar"):
            for scale in (90, 140):
                dialog = self.dialog(lang, scale, 20)
                self.assertIsInstance(
                    getattr(dialog, "scroll", None), QtWidgets.QAbstractScrollArea,
                    "%s %d%%: the dialog has no scroll area, so a control that "
                    "does not fit cannot be brought into view"
                    % (lang, scale))
                port = dialog.scroll.viewport()
                reached = []
                body_focus = 0
                for _ in range(120):
                    QtTest.QTest.keyClick(dialog, QtCore.Qt.Key_Tab)
                    for _ in range(2):
                        self.app.processEvents()
                    widget = dialog.focusWidget()
                    if widget is None:
                        continue
                    reached.append(widget)
                    if dialog.scroll.isAncestorOf(widget) and widget is not dialog.scroll:
                        body_focus += 1
                        box = self.box(widget, port)
                        self.assert_inside(
                            box, port,
                            "%s %d%%: the focused %s is not scrolled into view"
                            % (lang, scale, widget.metaObject().className()))
                    if widget is dialog.start_btn or widget is dialog.cancel_btn:
                        self.assert_inside(
                            self.box(widget, dialog), dialog,
                            "%s %d%%: the focused button" % (lang, scale))
                self.assertIn(dialog.start_btn, reached,
                              "%s %d%%: Tab never reached Start"
                              % (lang, scale))
                self.assertIn(dialog.cancel_btn, reached,
                              "%s %d%%: Tab never reached Cancel"
                              % (lang, scale))
                # الطرف التاني: زرار القفل فوق، بالرجوع بالكيبورد
                back = 0
                for _ in range(120):
                    QtTest.QTest.keyClick(dialog, QtCore.Qt.Key_Tab,
                                          QtCore.Qt.KeyboardModifier.ShiftModifier)
                    for _ in range(2):
                        self.app.processEvents()
                    if dialog.focusWidget() is dialog.close_btn:
                        back = 1
                        break
                self.assertEqual(back, 1,
                                 "%s %d%%: Shift+Tab never reached the close button"
                                 % (lang, scale))
                print("\npreflight keys: %s %d%% reached=%d body_stops=%d"
                      % (lang, scale, len(reached), body_focus))

                # والضغط فعلًا: زرار في نافذة، وزرار في نافذة تانية، عشان
                # «ابدأ» ممكن يقفل النافذة و«إلغاء» بيقفلها أكيد.
                pressed = []
                starter = self.dialog(lang, scale, 3)
                starter.start_btn.clicked.connect(lambda: pressed.append("start"))
                starter.start_btn.setFocus()
                for _ in range(3):
                    self.app.processEvents()
                QtTest.QTest.keyClick(starter.start_btn, QtCore.Qt.Key_Space)
                for _ in range(3):
                    self.app.processEvents()
                self.assertEqual(pressed, ["start"],
                                 "%s %d%%: Space on Start did nothing"
                                 % (lang, scale))

                pressed = []
                closer = self.dialog(lang, scale, 3)
                closer.cancel_btn.clicked.connect(lambda: pressed.append("cancel"))
                closer.cancel_btn.setFocus()
                for _ in range(3):
                    self.app.processEvents()
                QtTest.QTest.keyClick(closer.cancel_btn, QtCore.Qt.Key_Space)
                for _ in range(3):
                    self.app.processEvents()
                self.assertEqual(pressed, ["cancel"],
                                 "%s %d%%: Space on Cancel did nothing"
                                 % (lang, scale))


if __name__ == "__main__":
    unittest.main()
