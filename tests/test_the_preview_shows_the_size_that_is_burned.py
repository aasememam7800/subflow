# -*- coding: utf-8 -*-
"""اللي البانل بيعرضه هو اللي بيتحرق.

كان في رقمين: الحرق بياخد 22 لما الإعداد مش موجود، والبانل بيعرض 28. يعني
المستخدم يشوف 28 على الشاشة ويطلع له ملف بحجم 22 - المعاينة مش بتوصف الملف.

التست مش بيسأل «الاتنين 28» - ده هيعدّي لو الرقمين اتغيّروا مع بعض بالغلط.
بيسأل إن الاتنين بيقروا نفس القيمة من نفس المكان: البانل الحقيقي على الشاشة،
والستايل اللي الحرق بيبنيه من نفس الإعدادات الفاضية.
"""
import io
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

MISSING = ""
try:
    from PySide6 import QtWidgets  # noqa: E402
    import engine  # noqa: E402
    import i18n  # noqa: E402
    import subtitles  # noqa: E402
    from subflow_qt import theme  # noqa: E402
    from subflow_qt.burnpanel import BurnSettings as BurnPanel  # noqa: E402
    from qt_teardown import destroy  # noqa: E402
    HAVE_QT = True
except Exception as error:                            # pragma: no cover
    # الحارس اللي بيقول «PySide6» وهو مش الناقص بيبعت اللي بيقرا يدوّر في
    # المكان الغلط. الرسالة بتسمّي اللي وقع فعلًا.
    HAVE_QT = False
    MISSING = "%s: %s" % (type(error).__name__, error)


@unittest.skipUnless(HAVE_QT, "cannot import what this test drives - " + MISSING)
class ThePreviewShowsTheBurnedSize(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        i18n.load()

    def burned_size(self, settings):
        """الرقم اللي الحرق بيبنيه فعلًا، مقروء من ستايل ASS نفسه."""
        style = engine.auto_style(settings)
        for part in str(style).split(","):
            if part.startswith("FontSize="):
                return int(part.split("=", 1)[1])
        self.fail("the burn style carries no FontSize: %r" % (style,))

    class Engine(object):
        """محرك بيسجّل: البانل بينده عليه وهو بيتبني، والمحرك الحقيقي مش هنا."""

        def __init__(self):
            self.exceptions = []

        def log_exception(self, *args, **kwargs):
            self.exceptions.append(args)

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    def make_panel(self, settings):
        theme.apply(self.app, True, 100)
        engine_stub = self.Engine()
        panel = BurnPanel(engine_stub, dict(settings))
        self.addCleanup(destroy, panel)
        return panel, engine_stub

    def panel_size(self, settings):
        panel, engine_stub = self.make_panel(settings)
        self.assertEqual([], engine_stub.exceptions,
                         "building the panel logged an exception: %r" % (engine_stub.exceptions,))
        return int(panel.size.currentData())

    def test_the_panel_and_the_burn_read_the_same_default(self):
        self.assertEqual(self.burned_size({}), self.panel_size({}),
                         "the panel shows a different size from the one the burn uses")

    def test_a_chosen_size_still_wins_in_both(self):
        # 32 من قايمة الأحجام في البانل: الحجم اللي مش في القايمة بيقع على أول
        # واحد فيها، وده عيب تاني (مش موضوعنا هنا) - التست ده بيقيس الحجم اللي
        # المستخدم يقدر يختاره فعلًا.
        settings = {"font_size": 32}
        self.assertEqual(32, self.burned_size(settings))
        self.assertEqual(32, self.panel_size(settings))

    def test_the_default_lives_in_one_place(self):
        self.assertIsInstance(subtitles.DEFAULT_FONT_SIZE, int)
        self.assertEqual(subtitles.DEFAULT_FONT_SIZE, self.burned_size({}))

    def test_both_follow_the_constant_wherever_it_moves(self):
        """الرقم بيتغيّر، والاتنين بيمشوا معاه.

        تست بيشوف قيمة واحدة مش بيفرّق بين مصدر واحد ورقمين متساويين. هنا
        الثابت بيتغيّر لقيمتين من قايمة البانل، والمفروض الحرق والبانل يقرأوا
        الجديدة - ولو حد كتب رقم تاني في أي مكان في مسار الحرق، واحد منهم
        هيفضل على القديم والتست بيحمر.
        """
        original = subtitles.DEFAULT_FONT_SIZE
        try:
            for value in (32, 22):
                subtitles.DEFAULT_FONT_SIZE = value
                self.assertEqual(value, self.burned_size({}),
                                 "the burn did not follow the constant at %d" % value)
                self.assertEqual(value, self.panel_size({}),
                                 "the panel did not follow the constant at %d" % value)
        finally:
            subtitles.DEFAULT_FONT_SIZE = original


class ThePreviewDrawsTheBurnedSize(unittest.TestCase):
    """المعاينة بترسم بنفس الرقم اللي بيتحرق.

    #499 خلّى البانل والحرق يقرأوا ثابت واحد. المعاينة كانت لسه بترسم بـ22،
    فالشخص بيحكم على صورة مش هي اللي في الملف. التست ده بينده الكود الحقيقي
    اللي بيبني ستايل المعاينة - مش بيدوّر على الرقم في النص.
    """

    class Engine(object):
        def __init__(self):
            self.sizes = []
            self.exceptions = []

        def burn_style(self, size, color, position, outline, family):
            self.sizes.append(size)
            return "FontName=%s,FontSize=%d" % (family or "Arial", int(size))

        def font_for_srt(self, path):
            return "Arial"

        def log_exception(self, *args, **kwargs):
            self.exceptions.append(args)

    def preview_size(self, settings):
        from subflow_qt.cuepreview_panel import CuePreviewPanel
        panel = CuePreviewPanel.__new__(CuePreviewPanel)
        panel.engine = self.Engine()
        panel.lineset = type("Lineset", (), {"path": "", "selected": None, "lines": []})()
        panel.settings = dict(settings)
        burn = panel._style()
        self.assertEqual([], panel.engine.exceptions,
                         "building the preview style logged an exception: %r" % (panel.engine.exceptions,))
        return int(str(burn["style"]).split("FontSize=")[1].split(",")[0])

    def test_the_preview_and_the_burn_draw_the_same_default(self):
        self.assertEqual(subtitles.DEFAULT_FONT_SIZE, self.preview_size({}),
                         "the preview draws a different size from the one that is burned")

    def test_a_chosen_size_reaches_the_preview(self):
        self.assertEqual(32, self.preview_size({"font_size": 32}))

    def test_the_preview_follows_the_constant_wherever_it_moves(self):
        original = subtitles.DEFAULT_FONT_SIZE
        try:
            for value in (32, 22):
                subtitles.DEFAULT_FONT_SIZE = value
                self.assertEqual(value, self.preview_size({}),
                                 "the preview did not follow the constant at %d" % value)
        finally:
            subtitles.DEFAULT_FONT_SIZE = original


class NoFontSizeLiteralInTheBurnPath(unittest.TestCase):
    """مفيش رقم حجم خط مكتوب في مسار الحرق: كلهم بيقروا الثابت.

    الاختبار اللي بيشوف قيمة واحدة مش بيفرّق بين مصدر واحد ورقمين متساويين -
    وده اللي خلّى أول نسخة من التست ده تعدّي والرقم 22 لسه مكتوب في مكان تاني.
    القاعدة هنا مش على قيمة، على الشكل: `.get("font_size", <رقم>)` في أي ملف
    من ملفات مسار الحرق بيفشل ويقول file:line.
    """

    # الجذر: الملفات اللي بتتوصل بمسار الحرق من بره الحزمة.
    ROOT_MODULES = ("engine.py", "video_clean.py", "subtitles.py", "exports.py",
                    "ass_writer.py")
    # استثناء بيتكتب مرة واحدة وسببه: ملف مش بيوصّل رقم للحجم اللي بيتحرق.
    EXCLUDED = {}

    @classmethod
    def files(cls):
        """كل ملف ممكن يكتب رقم حجم في مسار الحرق، مكتشف مش مكتوب بالإيد.

        القائمة الثابتة كانت هي العيب: #505 أضاف المعاينة ومرّت، وملف جديد
        في subflow_qt بيمرّ برضه. اللي بيتشيك عليه هنا هو كل حاجة، والاستثناء
        لازم يقول سببه - ولو ملف جديد اتضاف، بيفشل لحد ما يتشيك أو يتستثنى.
        """
        found = list(cls.ROOT_MODULES)
        folder = os.path.join(ROOT, "subflow_qt")
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py"):
                found.append("subflow_qt/" + name)
        return [name for name in found if name not in cls.EXCLUDED]

    @staticmethod
    def reads_the_font_size(node):
        """`.get("font_size", ...)` - الشكل اللي بيقرأ الإعداد."""
        import ast
        if not isinstance(node, ast.Call):
            return False
        function = node.func
        if not (isinstance(function, ast.Attribute) and function.attr == "get"):
            return False
        if not node.args:
            return False
        key = node.args[0]
        return isinstance(key, ast.Constant) and key.value == "font_size"

    def literals(self, source):
        """كل رقم حجم خط مكتوب في الملف، بأي شكل بيوصله للحرق.

        الشكلين اللي بيسيبوا رقم في الملف: `.get("font_size", 22)` و
        `.get("font_size") or 22`. التاني كان بيعدّي - الرقم مكتوب برضه،
        والقيمة الافتراضية اللي بيوعد بيها البانل مش هي اللي بتتحرق.
        """
        import ast
        found = []
        for node in ast.walk(ast.parse(source)):
            if self.reads_the_font_size(node):
                if len(node.args) >= 2:
                    default = node.args[1]
                    if isinstance(default, ast.Constant) and isinstance(default.value, int):
                        found.append((node.lineno, default.value))
                continue
            if isinstance(node, ast.BoolOp) and any(
                    isinstance(value, ast.Constant) and isinstance(value.value, int)
                    for value in node.values):
                if any(self.reads_the_font_size(value) for value in node.values):
                    number = [value.value for value in node.values
                              if isinstance(value, ast.Constant) and isinstance(value.value, int)]
                    found.append((node.lineno, number[0]))
                continue
            # ستايل مكتوب كقاموس: {"font_size": 28} - الرقم في الملف برضه.
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and key.value == "font_size" \
                            and isinstance(value, ast.Constant) and isinstance(value.value, int):
                        found.append((node.lineno, value.value))
                continue
            # كاتب ملف ترجمة بياخد الحجم كوسيط بقيمة افتراضية:
            # def write_ass(..., size=22). القاعدة على الكُتّاب مش على أي دالة
            # ليها وسيط اسمه size: حجم الأيقونة وحجم خط الواجهة أرقام تانية
            # مالهاش علاقة بالحجم اللي بيتحرق.
            if isinstance(node, ast.FunctionDef) and (
                    node.name.startswith("write_") or node.name.endswith("_style_line")):
                arguments = node.args.args + node.args.kwonlyargs
                defaults = list(node.args.defaults) + list(node.args.kw_defaults)
                named = {argument.arg: default for argument, default in
                         zip(node.args.args[len(node.args.args) - len(node.args.defaults):]
                             + node.args.kwonlyargs, defaults)}
                for name, default in named.items():
                    if name == "size" and isinstance(default, ast.Constant) \
                            and isinstance(default.value, int):
                        found.append((node.lineno, default.value))
        return found

    def test_every_exclusion_says_why(self):
        for name, reason in self.EXCLUDED.items():
            self.assertTrue(str(reason).strip(), "%s is excluded without a reason" % name)

    def test_the_discovery_is_not_empty_and_names_the_preview(self):
        files = self.files()
        self.assertIn("subflow_qt/cuepreview_panel.py", files)
        self.assertGreater(len(files), 12)

    def test_no_module_in_the_burn_path_writes_a_font_size_number(self):
        problems = []
        for name in self.files():
            path = os.path.join(ROOT, name.replace("/", os.sep))
            with io.open(path, encoding="utf-8") as handle:
                for line, value in self.literals(handle.read()):
                    problems.append("%s:%d defaults the font size to %d instead of "
                                    "subtitles.DEFAULT_FONT_SIZE" % (name, line, value))
        self.assertEqual([], problems)
