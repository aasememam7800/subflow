# -*- coding: utf-8 -*-
"""الاسم اللي الشخص بيقراه: Sardoon، مش الاسم القديم.

الاسم اتغيّر بقرار صاحبه. وهو علامة تجارية بتتكتب لاتيني في كل مكان، حتى جوه
الجملة العربي، فمفيش نسخة عربية من الاسم في نصوص الواجهة.

الاختبار ده مش بيتأكد إن الملف بيتقرا: بيتأكد إن مفيش سطر واحد في جدول النصوص
ولا في عنوان النافذة ولا في عنوان صناديق الرسايل رجع للاسم القديم. لو حد رجّع
سطر واحد، أو رجّع العنوان، بيفشل.
"""
import io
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

    def is_arabic(self, shown):
        """فيه حرف عربي واحد على الأقل: النص ده عربي فعلًا مش مفتاح إنجليزي."""
        import re as _re
        return bool(_re.search("[\u0600-\u06FF]", shown))

    def wreckage(self, shown):
        """علامات إن التوكن عدّى للشخص بدل ما يتحوّل."""
        return [mark for mark in ("{", "}", "product") if mark in shown]

    def test_the_arabic_interface_never_shows_the_token_or_the_latin_name(self):
        """الشخص اللي بيقرا العربي ما يشوفش قوس ولا كلمة product ولا الاسم اللاتيني.

        الاختبار بيقرا النص اللي بيطلع فعلًا من `i18n.t` على قيم lang.json -
        الملف اللي فيه تسع قيم كانت بتطلع بأقواس - ومش على الجدول بتاع Qt لوحده.
        وbidi بيلفّ التشغيل اللاتيني بعلامات اتجاه، فلو الاسم اتحوّل بعد
        تثبيت الاتجاه كان التوكن اتكسر وما اتلاقاش: التست بيدوّر على الحطام
        (قوس، أو كلمة product) مش على التوكن بالحرف.
        """
        import i18n
        was = i18n.language()
        self.addCleanup(i18n.set_language, was)
        i18n.load()
        i18n.set_language("ar")
        seen = 0
        for key in list(i18n._strings.get("ar", {})):
            if strings.PRODUCT not in key:
                continue
            shown = i18n.t(key)
            seen += 1
            self.assertEqual([], self.wreckage(shown),
                             "the Arabic reader sees the token: %r" % (shown,))
            self.assertNotIn(brand.PRODUCT_NAME, shown,
                             "the Arabic sentence carries the Latin name: %r" % (shown,))
            self.assertIn(brand.PRODUCT_NAME_AR, shown,
                          "the Arabic sentence does not name the product: %r" % (shown,))
            self.assertTrue(self.is_arabic(shown),
                            "the Arabic reader got an English key back: %r" % (shown,))
        self.assertGreaterEqual(seen, 9,
                                "the sweep found %d Arabic values with the name" % seen)

    def test_the_first_run_splash_and_done_line_read_right_in_arabic(self):
        """الاتنين دول كانوا بيدخلوا `t(brand.say(...))`: التحويل قبل الترجمة،
        فالمفتاح ما يتلاقاش والنص العربي بيرجع إنجليزي بالاسم جواه.

        الاختبار بيقارن اللي `firstrun` بيرجّعه بالقيمة العربية اللي في
        lang.json - مش بشكل النص. لو النداء رجع للترتيب الغلط، اللي بيطلع
        مفتاح إنجليزي متحوّل، وما بيساويش القيمة العربية.
        """
        import json
        import i18n
        was = i18n.language()
        self.addCleanup(i18n.set_language, was)
        i18n.load()
        i18n.set_language("ar")
        import firstrun
        with io.open(os.path.join(os.path.dirname(HERE), "lang.json"),
                     encoding="utf-8-sig") as handle:
            stored = json.load(handle)["ar"]
        for key, shown in (("Getting {product} ready", firstrun.splash_text()),
                           ("Done. Starting {product}.", firstrun.done_text())):
            expected = i18n.bidi(brand.say(stored[key], "ar"))
            self.assertEqual(expected, shown,
                             "the first run line is not the Arabic sentence stored "
                             "for %r" % (key,))
            self.assertEqual([], self.wreckage(shown), shown)

    def test_the_qt_table_never_hands_the_token_to_a_person(self):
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
                self.assertEqual([], self.wreckage(shown),
                                 "%s hands the token to a person in %s"
                                 % (key, language))
                expected = (brand.PRODUCT_NAME_AR if language == "ar"
                            else brand.PRODUCT_NAME)
                self.assertIn(expected, shown,
                              "%s does not name the product in %s" % (key, language))

    def test_the_interface_identity_is_the_new_brand(self):
        # الاسم في UI_NAME بيتقرا بالخط اللي اللغة الحالية بتقراه، فالاتنين صح.
        self.assertTrue(NEW in UI_NAME or brand.PRODUCT_NAME_AR in UI_NAME,
                        "UI_NAME says %r" % (UI_NAME,))
        self.assertNotIn(OLD, UI_NAME)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class WindowTitleTest(WorkspaceFixture, unittest.TestCase):
    def named(self):
        """الاسم بالخط اللي الواجهة الحالية بتقرا بيه."""
        import i18n
        return brand.PRODUCT_NAME_AR if i18n.language() == "ar" else brand.PRODUCT_NAME

    def test_the_window_title_is_the_new_brand(self):
        _engine, window = self.make()
        self.assertEqual("%s %s" % (self.named(), UI_VERSION), window.windowTitle())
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
        self.assertEqual(self.named(), window.workspace.brand.text())
        self.assertTrue(window.tray.toolTip().startswith(self.named() + ": "),
                        "the tray tooltip says %r" % (window.tray.toolTip(),))

    def test_every_widget_that_names_the_product_switches_with_the_language(self):
        """مش لابل واحد: كل ويدجت بيسمّي المنتج لازم يتكتب تاني مع تبديل اللغة.

        الاختبار بيدوّر على كل ويدجت في النافذة بيحمل الاسم بأي خط، وبيسأل
        بعد التبديل إنه ما بقاش بيحمل خط التاني. لابل واحد في تست معناه
        لابل واحد في الضمانة.
        """
        import i18n
        was = i18n.language()
        self.addCleanup(i18n.set_language, was)
        _engine, window = self.make()
        for language in ("ar", "en"):
            i18n.set_language(language)
            window.retranslate()
            expected = (brand.PRODUCT_NAME_AR if language == "ar"
                        else brand.PRODUCT_NAME)
            other = (brand.PRODUCT_NAME if language == "ar"
                     else brand.PRODUCT_NAME_AR)
            seen = 0
            for widget in window.findChildren(object):
                text = ""
                for getter in ("text", "toolTip", "windowTitle"):
                    value = getattr(widget, getter, None)
                    if callable(value):
                        try:
                            text += " " + (value() or "")
                        except Exception:
                            continue
                if expected in text or other in text:
                    seen += 1
                    self.assertNotIn(other, text,
                                     "%s still says the other script after switching "
                                     "to %s: %r" % (type(widget).__name__, language, text))
            self.assertGreaterEqual(seen, 3,
                                    "the walk found %d widgets naming the product in %s"
                                    % (seen, language))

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
        self.assertEqual("%s v%s" % (self.named(), engine.APP_VERSION), first,
                         "the About box says %r" % (text,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
