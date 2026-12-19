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
    from PySide6 import QtCore, QtGui, QtWidgets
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


def text_box(widget):
    """حدود النص اللي اترسم جوه الليبل: (أول عمود، آخر عمود، عرض الليبل)."""
    image = widget.grab().toImage()
    left = right = None
    for x in range(image.width()):
        for y in range(image.height()):
            color = image.pixelColor(x, y)
            if color.alpha() > 0 and (color.red() + color.green() + color.blue()) > 90:
                left = x if left is None else left
                right = x
                break
    return left, right, image.width()


def chevron_ink(button):
    """بكسلات السهم المرسومة في زرار الفتح، عمود بعمود.

    الخلفية بتتاخد من أكتر لون موجود في الزرار، والحبر هو اللي مش خلفية،
    فالسهم والنص بيتقاسوا من اللي اترسم فعلًا مش من الإعدادات.
    """
    image = button.grab().toImage()
    seen = {}
    for x in range(image.width()):
        for y in range(image.height()):
            value = image.pixelColor(x, y).rgba()
            seen[value] = seen.get(value, 0) + 1
    background = QtGui.QColor.fromRgba(max(seen, key=seen.get))
    level = background.red() + background.green() + background.blue()
    rect = button.chevron_rect()

    def column(x, top, bottom):
        count = 0
        for y in range(top, bottom):
            color = image.pixelColor(x, y)
            if abs(color.red() + color.green() + color.blue() - level) > 90:
                count += 1
        return count

    inside = [column(x, rect.top(), rect.bottom() + 1)
              for x in range(rect.left(), rect.right() + 1)]
    # برّه السهم: النص بس. الإطار نفسه حبر برضه، فبنسيبه من الطرفين.
    frame = 6
    outside = [column(x, 0, image.height())
               for x in range(frame, image.width() - frame)
               if not (rect.left() <= x <= rect.right())]
    return inside, outside, rect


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
    def test_every_editor_action_is_still_reachable_from_the_toolbar(self):
        """خمسة أزرار على الشريط والباقي في «المزيد»: الاثناشر كلهم لسه شغالين.

        الشريط كان ١٢ زرار في أربع صفوف على ١٠٦٠ (وفي العربي أكتر)، وكل صف
        بياخده من قايمة السطور. الزرار اللي بيتشال من الشريط لازم يتلاقى في
        القايمة بنفس الفعل، مش يتشال من التطبيق.
        """
        from subflow_qt import lines as lines_module
        # «replace» اتدمج مع «find» في إدخال واحد بيفتح نفس السطر، فبقية
        # الاثناشر هي اللي لازم تتلاقى على الشريط أو في القايمة.
        eleven = {"add", "delete", "merge", "split", "find",
                  "protect", "unlock", "saveas", "timing", "sync", "quality"}
        for lang in ("en", "ar"):
            for window in self.states(lang):
                panel = window.workspace.lines
                on_bar = [name for name, (widget, _key) in panel.tool_buttons.items()
                          if shown(widget)]
                self.assertEqual(sorted(on_bar),
                                 sorted(name for name, _key in lines_module
                                        .LinesPanel.BAR_ACTIONS),
                                 "%s: the bar shows %s" % (lang, on_bar))
                self.assertEqual(len(on_bar), 5, "%s: %d buttons on the bar" % (lang, len(on_bar)))
                in_menu = sorted(panel.menu_actions)
                self.assertEqual(in_menu, sorted(name for name, _key in lines_module
                                                 .LinesPanel.MENU_ACTIONS),
                                 "%s: the More menu holds %s" % (lang, in_menu))
                self.assertEqual(set(on_bar) | set(in_menu), eleven,
                                 "%s: lost actions %s" % (lang, eleven - (set(on_bar) | set(in_menu))))
                # «استبدال» لسه في متناول اليد: نفس السطر اللي «دوّر» بيفتحه
                panel.run_editor_action("find")
                self.app.processEvents()
                self.assertTrue(panel.find_row.isVisible(), "%s: no find row" % lang)
                self.assertTrue(panel.replace_one_btn.isVisible(), "%s: no replace" % lang)
                self.assertTrue(panel.replace_all_btn.isVisible(), "%s: no replace all" % lang)
                from subflow_qt.strings import tr
                menu_labels = [action.text().split("\t")[0] for action in panel.build_menu().actions()]
                self.assertIn(tr("editor_replace_open"), menu_labels,
                              "%s: the context menu lost Replace: %s" % (lang, menu_labels))
                self.assertTrue(panel.more_btn.isVisible(), "%s: no More button" % lang)
                self.assertEqual(panel.more_btn.menu(), panel.more_menu)
                # «المزيد» بلون وخلفية الأزرار اللي جنبه: السهم هو اللي بيقول
                # إنه قايمة، مش شكل تاني يخلّيه يبان مقفول
                self.assertEqual(panel.more_btn.objectName(), "Mini", lang)
                self.assertTrue(isinstance(panel.more_btn, QtWidgets.QPushButton),
                                "%s: the More button does not take the Mini button style" % lang)
                for widget, _key in panel.tool_buttons.values():
                    self.assertEqual(widget.objectName(), panel.more_btn.objectName(), lang)
                # كل إدخال في القايمة بينادي نفس الفعل اللي الزرار كان بيناديه
                seen = []
                original = panel.run_editor_action
                panel.run_editor_action = lambda name: seen.append(name) or True
                try:
                    for name, (action, _key) in panel.menu_actions.items():
                        self.assertTrue(action.text(), "%s: %s has no text" % (lang, name))
                        action.trigger()
                finally:
                    panel.run_editor_action = original
                self.assertEqual(sorted(seen), in_menu,
                                 "%s: menu triggered %s" % (lang, seen))

    def test_the_toolbar_takes_two_rows_and_the_list_keeps_its_height(self):
        """الشريط مابيزحفش على قايمة السطور: صفين بالكتير، والقايمة مش أقل من ٢٨٠.

        قبل التغيير ده كانت القايمة ٢٢٤ بكسل على ١٠٦٠ (و٢٠٥ والشريط مفتوح)
        والزرار ١٢ في أربع صفوف. الأرقام هنا أرضية، مش قياس بالضبط.
        """
        for lang in ("en", "ar"):
            window = self.make(lang, queued=True)
            panel = window.workspace.lines
            rows = sorted({widget.mapTo(panel, QtCore.QPoint(0, 0)).y()
                           for widget, _key in panel.tool_buttons.values()
                           if shown(widget)} | {panel.more_btn.mapTo(panel, QtCore.QPoint(0, 0)).y()})
            self.assertLessEqual(len(rows), 2,
                                 "%s: the toolbar takes %d rows" % (lang, len(rows)))
            self.assertGreaterEqual(panel.view.height(), 280,
                                    "%s: the line list is %d px tall" % (lang, panel.view.height()))
            window.workspace._toggle_burn_panel(True)
            for _ in range(3):
                self.app.processEvents()
            self.assertGreaterEqual(panel.view.height(), 260,
                                    "%s: the line list is %d px tall with the burn bar open"
                                    % (lang, panel.view.height()))
            window.workspace._toggle_burn_panel(False)
            self.app.processEvents()

    def test_the_progress_line_sits_inside_the_file_it_belongs_to(self):
        """سطر التقدّم جوه كارت الملف الشغّال، تحت اسمه — مش فوق الكروت.

        فوق الكروت كان بيتقري على إنه بتاع ملخص الدفعة، وده بيغلط لما الطابور
        فيه أكتر من ملف: السطر بيبقى عن ملف واحد والكروت تحته كلها.
        """
        from subflow_qt import pipeline_view
        from subflow_qt.state import MODE_TRANSCRIBE
        for lang in ("en", "ar"):
            window = self.make(lang, queued=True)
            strip = window.workspace.pipeline_strip
            self.assertFalse(strip.isVisible(), "%s: shown with no snapshot" % lang)
            # تاني ملف هو الشغّال، وفيه ملف قبله وفيه ملف بعده
            folder = tempfile.mkdtemp()
            extra = []
            for name in ("second.mp4", "third.mp4"):
                path = os.path.join(folder, name)
                with open(path, "wb") as handle:
                    handle.write(b"v" * 1024)
                extra.append(path)
            window.add_paths(extra)
            self.app.processEvents()
            entry = window.batch.files[1]
            entry.plan({}, MODE_TRANSCRIBE)
            entry.stage_message(("Transcribing", ()))
            window.show_file(1)              # الملف النشط هو التاني
            window.workspace.refresh_pipeline(entry)
            for _ in range(3):
                self.app.processEvents()
            rows = window.workspace.queue.rows
            self.assertEqual(len(rows), 3)
            self.assertIs(rows[1].stage_line, strip,
                          "%s: the progress line is not in the running file's card" % lang)
            self.assertIsNone(rows[0].stage_line, "%s: the first card holds the line" % lang)
            self.assertIsNone(rows[2].stage_line, "%s: the last card holds the line" % lang)
            self.assertTrue(strip.isVisible(), "%s: hidden with a running file" % lang)
            snapshot = entry.pipeline.snapshot()
            current, index = pipeline_view.current_stage(snapshot)
            text = strip.line.text()
            self.assertIn(current["title"], text)
            present = [stage["title"] for stage in snapshot if stage["title"] in text]
            self.assertEqual(len(set(present)), 1, "%s: the line shows %s" % (lang, present))
            self.assertIn("%d" % (index + 1), text)
            self.assertIn(str(len(snapshot)), text)
            # والكارت بيطول قد السطر، مش بياكله
            self.assertGreater(rows[1].height(), rows[0].height(),
                               "%s: the running card did not grow for the line" % lang)
            self.assertGreaterEqual(window.workspace.lines.view.height(), 280,
                                    "%s: the line list is %d px while running"
                                    % (lang, window.workspace.lines.view.height()))
            # ولما السطر يسيب الكارت، الكارت بيرجع لطوله في نفس اللحظة مش مع
            # أول تحديث بعده: كان بيفضل بطول السطر (٢٢ بكسل) لحد refresh.
            grown, line_height = rows[1].height(), strip.height()
            self.assertIs(rows[1].release_stage_line(), strip)
            self.app.processEvents()
            self.assertEqual(rows[1].height(), grown - line_height - 2,
                             "%s: the card stayed %d px after the line left it"
                             % (lang, rows[1].height()))

    def test_the_queue_badge_stays_inside_the_card_at_its_narrowest(self):
        """الشارة جوه الكارت في أضيق عرض بياخده العمود، في اللغتين.

        عمود الطابور مثبّت على ٣١٢ بكسل (workspace.resizeEvent)، فالكارت ٢٩٦
        على أي نافذة من ١٠٦٠ لغاية أقل مقاس مسموح. الشارة مش بتتقصّ والاسم
        هو اللي بيتقصّ لو المساحة ضاقت.
        """
        for lang in ("en", "ar"):
            window = self.make(lang, queued=True)
            window.resize(1056, 713)          # أقل مقاس مسموح للنافذة
            for _ in range(3):
                self.app.processEvents()
            row = window.workspace.queue.rows[0]
            chip = row.chip
            self.assertTrue(chip.isVisible(), "%s: no badge" % lang)
            self.assertLessEqual(chip.geometry().right(), row.width() - 2,
                                 "%s: the badge ends at %d, the card is %d wide"
                                 % (lang, chip.geometry().right(), row.width()))
            self.assertFalse(chip.geometry().intersects(row.name.geometry()),
                             "%s: the badge sits on the name" % lang)
            self.assertGreaterEqual(chip.width(), chip.minimumSizeHint().width(),
                                    "%s: the badge is narrower than its own text" % lang)

    def test_the_queue_name_and_its_metadata_start_on_the_same_edge(self):
        """اسم الملف وسطر البيانات بيبدأوا من نفس جهة السطر، في اللغتين.

        Qt بتقلب محاذاة السطر العربي لوحدها: اسم لاتيني معزول والسطر العربي
        جنبه كانوا بيقعدوا على جنبين مختلفين على نفس المحاذاة. المقارنة هنا
        بين الليبلين نفسيهما مش مع رقم ثابت، عشان ما يقلبوش تاني في صمت.
        """
        for lang in ("en", "ar"):
            window = self.make(lang, queued=True)
            window.resize(1056, 713)
            for _ in range(3):
                self.app.processEvents()
            row = window.workspace.queue.rows[0]
            name = text_box(row.name)
            meta = text_box(row.meta)
            self.assertIsNotNone(name[0], "%s: the name drew nothing" % lang)
            self.assertIsNotNone(meta[0], "%s: the metadata drew nothing" % lang)
            same_left = abs(name[0] - meta[0]) <= 4
            same_right = abs(name[1] - meta[1]) <= 4
            self.assertTrue(
                same_left or same_right,
                "%s: the name runs %d-%d and the metadata %d-%d in a %d px label"
                % (lang, name[0], name[1], meta[0], meta[1], name[2]))

    def test_the_cue_preview_header_shows_the_next_step_without_cutting_it(self):
        """رأس معاينة الكادر: خطوة قصيرة ظاهرة، والشرح كامل في التلميح.

        الرأس بيعرض الحالة في ١١٧ بكسل في الإنجليزي (عرض أضيق نافذة مسموحة)،
        فالشرح الكامل اللي كان فيه بيتقصّ. كل حالة قصيرة لازم تدخل في العرض
        ده في اللغتين — أطولها مش أقصاها — والخطوة نفسها تبان من غير hover.
        """
        from subflow_qt.strings import tr
        keys = ("cue_preview_state_pick", "cue_preview_state_idle",
                "cue_preview_state_rendering", "cue_preview_state_cleared",
                "cue_preview_state_ok", "cue_preview_state_cancelled",
                "cue_preview_state_no_cue", "cue_preview_state_failed")
        for lang in ("en", "ar"):
            window = self.make(lang, queued=False)
            window.resize(1056, 713)                 # أضيق عرض مسموح
            for _ in range(3):
                self.app.processEvents()
            preview = window.workspace.lines.preview
            summary = preview.summary
            # من غير فيديو: الخطوة اللي بعدها زرار، والشرح في تلميحه
            self.assertTrue(preview.pick_btn.isVisible(),
                            "%s: the pick step is not a button" % lang)
            self.assertEqual(preview.pick_btn.text(), tr("cue_preview_state_pick"),
                             "%s: the picker says %r" % (lang, preview.pick_btn.text()))
            self.assertEqual(preview.pick_btn.toolTip(), tr("cue_preview_idle"),
                             "%s: the instruction is not in the tooltip" % lang)
            # وبعد اختيار فيديو: الخطوة اللي بعدها بقت «اضغط اعرض»
            preview.set_video(os.path.join(tempfile.mkdtemp(), "clip.mp4"))
            for _ in range(2):
                self.app.processEvents()
            self.assertEqual(summary.fullText(), tr("cue_preview_state_idle"),
                             "%s: with a video the header says %r" % (lang, summary.fullText()))
            metrics = summary.fontMetrics()
            for key in keys:
                needed = metrics.horizontalAdvance(tr(key))
                self.assertLessEqual(
                    needed, summary.width(),
                    "%s: %s needs %d px, the header gives %d"
                    % (lang, key, needed, summary.width()))

    def test_the_preview_header_row_follows_the_language_direction(self):
        """سطر الرأس بيتقلب مع اللغة، والسهم معاه.

        السطر كان مبني بترتيب ثابت (إنجليزي) في اللغتين: زرار الفتح على
        الشمال في العربي برضه. الفحص هنا بيقيس الترتيب النسبي في اللغتين —
        زرار الفتح في الطرف اللي بيبدأ منه السطر، الحالة جنبه، والفعل في
        الطرف التاني — والسهم على الجانب اللي بيبدأ منه نص الفتح وبيشاور
        جوّه البانل.
        """
        for lang in ("en", "ar"):
            window = self.make(lang, queued=False)
            window.resize(1056, 713)
            for _ in range(3):
                self.app.processEvents()
            preview = window.workspace.lines.preview
            header, summary, action = preview.header_btn, preview.summary, preview.pick_btn
            self.assertTrue(header.isVisible() and summary.isVisible() and action.isVisible())
            if lang == "ar":
                order = [action.x(), summary.x(), header.x()]
                self.assertEqual(order, sorted(order),
                                 "%s: the row is still laid out left to right: %s"
                                 % (lang, order))
            else:
                order = [header.x(), summary.x(), action.x()]
                self.assertEqual(order, sorted(order),
                                 "%s: the row is not laid out left to right: %s"
                                 % (lang, order))
            inside, outside, rect = chevron_ink(header)
            self.assertGreater(sum(inside), 0, "%s: no chevron was drawn" % lang)
            drawn = [x for x, count in enumerate(outside) if count]
            self.assertTrue(drawn, "%s: the expander text did not draw" % lang)
            text_center = (drawn[0] + drawn[-1]) / 2.0
            chevron_center = (rect.left() + rect.right()) / 2.0
            if lang == "ar":
                self.assertGreater(chevron_center, text_center,
                                   "%s: the chevron is not on the trailing side of the text" % lang)
            else:
                self.assertLess(chevron_center, text_center,
                                "%s: the chevron is not on the leading side of the text" % lang)
            # أوسع عمود في السهم هو قاعدته: الراس ناحية البانل
            base = inside.index(max(inside))
            middle = (len(inside) - 1) / 2.0
            if lang == "ar":
                self.assertGreater(base, middle,
                                   "%s: the chevron points away from the panel" % lang)
            else:
                self.assertLess(base, middle,
                                "%s: the chevron points away from the panel" % lang)
            # مفتوح: السهم لتحت والبانل ظاهر
            preview.set_open(True)
            for _ in range(3):
                self.app.processEvents()
            self.assertTrue(preview.body.isVisible(), "%s: the panel did not open" % lang)
            inside, outside, rect = chevron_ink(header)
            self.assertGreater(sum(inside), 0, "%s: the open chevron is missing" % lang)

    def test_the_pick_state_offers_a_button_not_a_line_of_text(self):
        """«اختار فيديو» زرار حقيقي، زي «جرّب تاني» وفي نفس المكان.

        الطرفين كانوا مختلفين: الفشل جنبه زرار، واللي مفيهوش فيديو جنبه سطر
        ثابت بيقول للمستخدم يعمل إيه. دلوقتي الاتنين فعل: نفس نوع الكنترول،
        نفس الارتفاع، ونفس السطر — والزرار بيفتح اختيار الفيديو.
        """
        from subflow_qt.strings import tr
        for lang in ("en", "ar"):
            window = self.make(lang, queued=False)
            window.resize(1056, 713)
            for _ in range(3):
                self.app.processEvents()
            preview = window.workspace.lines.preview
            pick, retry = preview.pick_btn, preview.retry_btn
            self.assertEqual(preview.video, "", "%s: a video exists without one" % lang)
            self.assertTrue(pick.isVisible(), "%s: no picker with no video" % lang)
            self.assertFalse(retry.isVisible(), "%s: Retry shows with no failure" % lang)
            self.assertTrue(isinstance(pick, QtWidgets.QPushButton),
                            "%s: the picker is not a button" % lang)
            self.assertEqual(pick.text(), tr("cue_preview_state_pick"), lang)
            # مش سطر ثابت: الرأس مبقاش يكرر اللي الزرار بيقوله
            self.assertEqual(preview.summary.fullText(), "",
                             "%s: the header still prints the pick line" % lang)
            # نفس شكل «جرّب تاني»: نفس الكلاس ونفس الارتفاع
            self.assertEqual(pick.metaObject().className(),
                             retry.metaObject().className(),
                             "%s: the picker is a different kind of control than Retry" % lang)
            self.assertEqual(pick.sizeHint().height(), retry.sizeHint().height(),
                             "%s: the picker is %d px tall, Retry is %d"
                             % (lang, pick.sizeHint().height(), retry.sizeHint().height()))
            # الزرار موصّل باختيار الفيديو بتاع البرنامج: الضغط بيفتحه.
            # (الحوار نفسه بيتقفل هنا بدل ما يفتح مودال جوه الاختبار.)
            opened = []
            original = QtWidgets.QFileDialog.getOpenFileNames
            QtWidgets.QFileDialog.getOpenFileNames = staticmethod(
                lambda *args, **kwargs: (opened.append(1), ([], ""))[1])
            try:
                pick.click()
            finally:
                QtWidgets.QFileDialog.getOpenFileNames = original
            self.assertEqual(opened, [1],
                             "%s: the picker does not open the video chooser" % lang)
            # وبعد ما يبقى فيه فيديو: الزرار يمشي والحالة تفضل سطر
            preview.set_video(os.path.join(tempfile.mkdtemp(), "clip.mp4"))
            for _ in range(3):
                self.app.processEvents()
            self.assertFalse(pick.isVisible(), "%s: the picker stayed after a video" % lang)
            self.assertEqual(preview.summary.fullText(), tr("cue_preview_state_idle"),
                             "%s: with a video the header says %r"
                             % (lang, preview.summary.fullText()))

    def test_a_failed_cue_preview_shows_a_state_and_a_retry_button(self):
        """الفشل حالة بلون، وجنبه زرار «جرّب تاني» حقيقي — مش كلام.

        نص الحالة لوحده كان بيخلّي الفشل شبه «اختار فيديو»، والاتنين نص عادي:
        واحد حالة وواحد خطوة. الزرار هنا لازم يبان زرار (QPushButton)، ويشتغل،
        ويختفي في الحالات اللي مش فشل.
        """
        from subflow_qt.strings import tr
        for lang in ("en", "ar"):
            window = self.make(lang, queued=False)
            window.resize(1056, 713)
            for _ in range(3):
                self.app.processEvents()
            preview = window.workspace.lines.preview
            self.assertFalse(preview.retry_btn.isVisible(),
                             "%s: Retry is showing before any failure" % lang)
            preview.clear("cue_preview_failed", ("ffmpeg said no",))
            for _ in range(3):
                self.app.processEvents()
            self.assertEqual(preview.summary.fullText(), tr("cue_preview_state_failed"),
                             "%s: the header says %r" % (lang, preview.summary.fullText()))
            retry = preview.retry_btn
            self.assertTrue(retry.isVisible(), "%s: no Retry beside the failure" % lang)
            self.assertTrue(isinstance(retry, QtWidgets.QPushButton),
                            "%s: Retry is not a button" % lang)
            self.assertTrue(retry.isEnabled(), "%s: Retry is disabled" % lang)
            self.assertEqual(retry.text(), tr("cue_preview_retry"), lang)
            asked = []
            original = preview.render
            preview.render = lambda: asked.append(1) or False
            try:
                retry.click()
            finally:
                preview.render = original
            self.assertEqual(asked, [1], "%s: Retry did not ask for a render" % lang)
            # الحالة والفشل ما بياخدوش نفس اللون
            from subflow_qt import theme
            colors = theme.palette(bool(theme.current_dark()))
            failed_color = preview.summary.palette().color(QtGui.QPalette.WindowText).name()
            preview.clear("")
            preview.set_video(os.path.join(tempfile.mkdtemp(), "clip.mp4"))
            for _ in range(3):
                self.app.processEvents()
            normal_color = preview.summary.palette().color(QtGui.QPalette.WindowText).name()
            self.assertNotEqual(failed_color.lower(), normal_color.lower(),
                                "%s: failure and normal states share a colour" % lang)
            self.assertEqual(failed_color.lower(), QtGui.QColor(colors["danger"]).name().lower())
            self.assertFalse(retry.isVisible(), "%s: Retry stayed after recovery" % lang)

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
