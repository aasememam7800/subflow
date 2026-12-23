# -*- coding: utf-8 -*-
"""ملاحظة الإنترنت تحت اختيار المحرك تخص المحرك الأونلاين بس.

كان أي محرك مش argos بياخد «MyMemory محتاج إنترنت وله حد يومي»، فـauto
وhy-mt3 - وهما على الجهاز - كانوا بيقولوا للمستخدم إنهم محتاجين نت.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402
import video_clean  # noqa: E402


class TheEngineNoteUnderThePicker(unittest.TestCase):
    def test_a_local_engine_gets_no_internet_note(self):
        for name in ("auto", "hy-mt3", "argos"):
            self.assertEqual(video_clean.engine_note_keys(name), [],
                             "%r runs on this machine and still claims it needs the "
                             "internet" % name)

    def test_an_online_engine_gets_one(self):
        for name in translate.ONLINE_ENGINES + translate.CLOUD_ENGINES:
            self.assertTrue(video_clean.engine_note_keys(name),
                            "%r sends the text out and says nothing about the internet"
                            % name)


    def test_each_online_engine_gets_its_own_sentence(self):
        """كل محرك أونلاين بياخد جمله هو، ومفيهاش اسم محرك تاني."""
        expected = {
            "google": ("Google", "offline"),
            "mymemory": ("MyMemory", "daily limit"),
            "deepl": ("DeepL", "internet"),
            "google_cloud": ("Google Cloud", "internet"),
        }
        for name, (own, detail) in expected.items():
            notes = video_clean.engine_note_keys(name)
            self.assertEqual(len(notes), 1, "%r should carry exactly one note" % name)
            self.assertIn(own, notes[0], "%r does not name itself" % name)
            self.assertIn(detail, notes[0].lower(), "%r lost %r" % (name, detail))
            for other in expected:
                if other == name or other == "google_cloud" and name == "google":
                    continue
                other_name = expected[other][0]
                if other_name in own:
                    continue
                self.assertNotIn(other_name, notes[0],
                                 "%r is described with %r's sentence" % (name, other_name))

    def test_every_note_the_picker_shows_has_a_translation_in_both_locales(self):
        """السطر نفسه هو المفتاح: مفتاح مش موجود بيرجع إنجليزي على قارئ عربي.

        `video_clean` بيعمل `t(key)` على اللي `engine_note_keys` بترجّعه، فلو
        السطر مش في `lang.json` الواجهة العربية بتعرض جملة إنجليزية من غير أي
        خطأ - وده اللي حصل مع DeepL وGoogle Cloud. الاختبار ده بيسأل الجدول
        نفسه، مش بيدوّر على `t("...")` في المصدر.
        """
        import json
        with open(os.path.join(HERE, "lang.json"), encoding="utf-8") as handle:
            table = json.load(handle)
        engines = ("google", "mymemory", "deepl", "google_cloud",
                   "auto", "argos", "hy-mt3", "")
        seen = 0
        for engine in engines:
            for key in video_clean.engine_note_keys(engine):
                seen += 1
                for locale in ("ar", "en"):
                    self.assertIn(key, table.get(locale, {}),
                                  "%r has no %s translation, so the Tools page shows the "
                                  "English sentence to a %s reader" % (key, locale, locale))
        self.assertGreater(seen, 0, "no note was checked, so this proves nothing")

if __name__ == "__main__":
    unittest.main()
