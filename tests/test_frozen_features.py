# -*- coding: utf-8 -*-
"""المزايا المقفولة: المدخل مش موجود، مش رمادي.

قاعدة الإصدار: اللي في الحالة المدموجة والمجمّدة بيتشحن مقفول - مفيش إعلان
ومفيش دعم ومفيش مدخل. الاختبارات دي بتتأكد من الغياب نفسه: البانل مش في
الشاشة، والمدخل مش في الشريط ولا القايمة، وقايمة القوالب مش بتعرض الرأسي.

اختبارات السلوك ورا القفل موجودة في مكانها (test_qt_folder_watch وغيره)،
وبتفتح القفل لنفسها في setUp، عشان الميزة تفضل متجربة وهي متقفولة للمستخدم.
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6 import QtWidgets

from subflow_qt import frozen


class FrozenByDefaultTest(unittest.TestCase):
    def test_everything_is_frozen_unless_a_written_decision_unlocks_it(self):
        self.assertFalse(frozen.enabled("folder_watch"))
        self.assertFalse(frozen.enabled("vertical_output"))
        self.assertTrue(frozen.reason("folder_watch"),
                        "a frozen feature has to say what unlocks it")
        self.assertEqual(frozen.UNLOCKED, set(),
                         "the unlocked set is empty until a decision names the golden item")

    def test_an_unknown_name_is_frozen_rather_than_open(self):
        self.assertFalse(frozen.enabled("something_nobody_declared"))


class WatchIsNotReachableTest(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from test_qt import FakeEngine
        from subflow_qt.window import MainWindow
        engine = FakeEngine({})
        self.window = MainWindow(engine, engine.load_settings())
        self.addCleanup(self.window._request_quit)

    def test_the_watch_panel_is_not_in_the_window_at_all(self):
        # مش مخفي: مش موجود في الشاشة أصلاً. اللي مش في layout مفيش كيبورد
        # ولا تخطيط محفوظ يوصله.
        self.assertFalse(self.window.workspace.isAncestorOf(self.window.watch),
                         "the watch panel must not be placed in the workspace while frozen")
        self.assertFalse(self.window.watch.isVisible())

    def test_the_tray_and_the_app_menu_have_no_watch_entry(self):
        self.assertIsNone(self.window.activity_action,
                          "the tray's watch entry must not exist while the watch is frozen")
        self.assertIsNone(self.window.app_activity_action,
                          "the app menu's watch entry must not exist while the watch is frozen")
        labels = [action.text() for action in self.window.tray_menu.actions()]
        self.assertEqual([text for text in labels if "watch" in text.lower()], [])


class VerticalOutputIsNotOfferedTest(unittest.TestCase):
    def setUp(self):
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        from test_qt import FakeEngine
        from subflow_qt.window import MainWindow
        engine = FakeEngine({})
        self.window = MainWindow(engine, engine.load_settings())
        self.addCleanup(self.window._request_quit)

    def test_the_preset_row_is_not_placed_and_no_vertical_preset_is_listed(self):
        panel = self.window.workspace.burn_panel
        self.assertFalse(panel.presets_offered,
                         "the preset row must not be placed while vertical output is frozen")
        values = [panel.preset.itemData(index) for index in range(panel.preset.count())]
        self.assertEqual([value for value in values if isinstance(value, tuple)], [],
                         "no vertical platform preset may be offered while frozen")
        self.assertFalse(panel.preset.isVisibleTo(panel))


class TheLockIsClosedAgainAfterItsNeighboursTest(unittest.TestCase):
    """القفل اللي بيتفتح لاختبار لازم يتقفل وراه.

    الملف اللي بيفتح القفل على مستوى الموديول بيسيبه مفتوح لباقي العملية،
    فأول اختبار بعده بيتأكد إن القفل مقفول بيسقط - مش عشان هو غلط، عشان
    جاره. الاختبار ده بيشغّل مجموعة الخرج الرأسي في نفس العملية وبعدها
    بيسأل القفل، عشان العيب يبان هنا بدل ما يبان في شارد بعيد.
    """

    def test_the_vertical_output_suite_hands_the_lock_back(self):
        import io

        import i18n
        import test_qt_vertical_output

        self.addCleanup(i18n.set_language, i18n.language())

        stream = io.StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_qt_vertical_output)
        result = unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
        self.assertTrue(result.wasSuccessful(),
                        "the vertical output suite itself is red:\n%s" % stream.getvalue())
        self.assertFalse(frozen.enabled("vertical_output"),
                         "the vertical output suite left the feature unlocked after it finished")
        self.assertEqual(frozen.UNLOCKED, set(),
                         "a suite may open a frozen feature for itself, but it has to close it again")


if __name__ == "__main__":
    unittest.main()
