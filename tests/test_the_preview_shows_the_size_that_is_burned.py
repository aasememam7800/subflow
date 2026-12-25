# -*- coding: utf-8 -*-
"""اللي البانل بيعرضه هو اللي بيتحرق.

كان في رقمين: الحرق بياخد 22 لما الإعداد مش موجود، والبانل بيعرض 28. يعني
المستخدم يشوف 28 على الشاشة ويطلع له ملف بحجم 22 - المعاينة مش بتوصف الملف.

التست مش بيسأل «الاتنين 28» - ده هيعدّي لو الرقمين اتغيّروا مع بعض بالغلط.
بيسأل إن الاتنين بيقروا نفس القيمة من نفس المكان: البانل الحقيقي على الشاشة،
والستايل اللي الحرق بيبنيه من نفس الإعدادات الفاضية.
"""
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

try:
    from PySide6 import QtWidgets  # noqa: E402
    import engine  # noqa: E402
    import i18n  # noqa: E402
    import subtitles  # noqa: E402
    from subflow_qt import theme  # noqa: E402
    from subflow_qt.burnpanel import BurnSettings as BurnPanel  # noqa: E402
    from qt_teardown import destroy  # noqa: E402
    HAVE_QT = True
except Exception:                                     # pragma: no cover
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 is the panel this test is about")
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

    def panel_size(self, settings):
        theme.apply(self.app, True, 100)
        panel = BurnPanel(None, dict(settings))
        self.addCleanup(destroy, panel)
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
