# -*- coding: utf-8 -*-
"""الاسم اللي الشخص بيقراه: Sardoon، مش الاسم القديم.

الاسم اتغيّر بقرار صاحبه. وهو علامة تجارية بتتكتب لاتيني في كل مكان، حتى جوه
الجملة العربي، فمفيش نسخة عربية من الاسم في نصوص الواجهة.

الاختبار ده مش بيتأكد إن الملف بيتقرا: بيتأكد إن مفيش سطر واحد في جدول النصوص
ولا في عنوان النافذة ولا في عنوان صناديق الرسايل رجع للاسم القديم. لو حد رجّع
سطر واحد، أو رجّع العنوان، بيفشل.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_qt import HAVE_QT, WorkspaceFixture  # noqa: E402

from subflow_qt import UI_NAME, UI_VERSION, frozen, strings  # noqa: E402
import brand

OLD = "SubFlow"
NEW = brand.PRODUCT_NAME


class InterfaceStringsTest(unittest.TestCase):
    def test_no_interface_string_carries_the_old_name(self):
        offenders = []
        for key, pair in strings._TABLE.items():
            for side in pair:
                if isinstance(side, str) and OLD in side:
                    offenders.append("%s: %s" % (key, side[:70]))
        self.assertEqual([], offenders,
                         "the old name is still in the interface strings")

    def test_the_strings_that_name_the_product_name_the_new_one(self):
        naming = [key for key, pair in strings._TABLE.items()
                  if strings.PRODUCT in pair[0] or strings.PRODUCT in pair[1]]
        self.assertGreaterEqual(len(naming), 10,
                                "almost nothing in the table names the product any more: %r"
                                % (naming,))

    def test_no_interface_string_hands_the_token_to_a_person(self):
        """التوكن بيتحوّل في مكان واحد، والاختبار ده هو اللي بيشوف المكان ده.

        لو `tr` بطّلت تحوّل، الجملة بتوصل للشخص فيها `{product}` - والعدّاد
        ما بيلاحظش، لأن النص في الجدول سليم. الاختبار بيسأل عن النص اللي
        بيتقرا فعلًا، في اللغتين.
        """
        import i18n
        was = i18n.language()
        self.addCleanup(i18n.set_language, was)
        for language in ("ar", "en"):
            i18n.set_language(language)
            for key, pair in strings._TABLE.items():
                side = pair[0] if language == "ar" else pair[1]
                if strings.PRODUCT not in side:
                    continue
                shown = strings.tr(key)
                self.assertNotIn(strings.PRODUCT, shown,
                                 "%s hands the token to a person in %s"
                                 % (key, language))
                # كل لغة بتقرا الاسم بخطها: العربي بالعربي واللاتيني باللاتيني.
                expected = (brand.PRODUCT_NAME_AR if language == "ar"
                            else brand.PRODUCT_NAME)
                self.assertIn(expected, shown,
                              "%s does not name the product in %s"
                              % (key, language))

    def test_the_interface_identity_is_the_new_brand(self):
        self.assertIn(NEW, UI_NAME)
        self.assertNotIn(OLD, UI_NAME)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WindowTitleTest(WorkspaceFixture, unittest.TestCase):
    def test_the_window_title_is_the_new_brand(self):
        _engine, window = self.make()
        self.assertEqual("%s %s" % (NEW, UI_VERSION), window.windowTitle())
        self.assertNotIn(OLD, window.windowTitle(),
                         "the window title still carries the old name")

    def test_the_header_and_the_tray_name_the_new_brand(self):
        # العنوان فوق، والهيدر جوه، والـtooltip على أيقونة الـtray: تلاتة بيقروا
        # الاسم في نفس اللحظة. لو واحد منهم رجع، الشاشة بتقول اسمين.
        #
        # التلميح بيسمّي المراقبة بس لما المراقبة مفتوحة، فالاختبار بيفتحها
        # الأول: الحالة اللي بيسأل عنها هي اللي فيها الاسم الكامل. مقفولة،
        # الاسم لوحده هو الصح - وده اللي test_visible_entries بيتأكد منه.
        frozen.UNLOCKED.add("folder_watch")
        self.addCleanup(frozen.UNLOCKED.discard, "folder_watch")
        _engine, window = self.make()
        self.assertEqual(NEW, window.workspace.brand.text())
        self.assertTrue(window.tray.toolTip().startswith(NEW + ": "),
                        "the tray tooltip says %r" % (window.tray.toolTip(),))

    def test_the_about_box_names_the_new_brand(self):
        # صفحة الإعدادات الحقيقية، مش نسخة بتحاكيها: النص اللي بيتقري في «حول»
        # هو اللي بيتأكد منه هنا.
        import engine
        from subflow_qt.pages import SettingsPage
        page = SettingsPage(engine, {})
        self.addCleanup(page.deleteLater)
        text = page.about_text.text()
        # السطر الأول هو الاسم والنسخة. السطر التاني مسار فولدر الشغل، وفولدر
        # الشغل اسمه من ضمن الهوية اللي بتتغيّر في خطوة تانية، مش هنا.
        first = text.splitlines()[0]
        self.assertEqual("%s v%s" % (NEW, engine.APP_VERSION), first,
                         "the About box says %r" % (text,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
