# -*- coding: utf-8 -*-
"""اللغة اللي الواجهة بتفتح بيها: إنجليزي لما المفتاح مش موجود، في الواجهتين.

القرار في DECISIONS: النسخة الجديدة بتفتح إنجليزي. القرار ده كان مطبّق على Qt
لوحده - `subflow_qt_main.py` بيرجع لـ`en`، و`video_clean.py` كان بيرجع لـ`ar` -
فنفس ملف الإعدادات من غير المفتاح كان بيفتح عربي في Tk وإنجليزي في Qt. الافتراضي
بقى في مكان واحد في `i18n`، والاتنين بيسألوا نفس المكان.
"""
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import i18n


def _read(name):
    with io.open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as handle:
        return handle.read()


class TheDefaultLanguageTest(unittest.TestCase):

    def test_a_settings_file_without_the_key_opens_english(self):
        """الملف من غير المفتاح = إنجليزي. الحالة اللي القرار بيتكلم عنها."""
        self.assertEqual("en", i18n.settings_language({}))
        self.assertEqual("en", i18n.settings_language({"dark": True}))
        self.assertEqual("en", i18n.settings_language({"ui_language": ""}))
        self.assertEqual("en", i18n.settings_language(None))
        self.assertEqual("en", i18n.set_language(i18n.settings_language({})))
        self.assertEqual("en", i18n.language())

    def test_a_saved_choice_is_kept(self):
        """اختيار الشخص ما بيتلغيش: عربي بيفضل عربي."""
        self.assertEqual("ar", i18n.settings_language({"ui_language": "ar"}))
        self.assertEqual("ar", i18n.set_language(i18n.settings_language({"ui_language": "ar"})))

    def test_both_interfaces_take_the_default_from_one_place(self):
        """مافيش افتراضي تاني مكتوب في أي من الواجهتين."""
        self.assertIn("i18n.settings_language(self.settings)", _read("video_clean.py"))
        self.assertIn("i18n.settings_language(settings)", _read("subflow_qt_main.py"))
        for name in ("video_clean.py", "subflow_qt_main.py", "subflow_qt/pages.py"):
            for line in _read(name).splitlines():
                for literal in ('get("ui_language", "ar")', 'get("ui_language", "en")'):
                    self.assertNotIn(literal, line,
                                     "%s writes its own default: %s" % (name, line.strip()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
