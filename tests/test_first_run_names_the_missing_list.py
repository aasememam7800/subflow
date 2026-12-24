# -*- coding: utf-8 -*-
"""أول تشغيل بيقول السبب الحقيقي، وبيقولوا بلغة المستخدم.

لما ملف الحزم المثبّتة نفسه ما يبقاش في فولدر البرنامج، مفيش حاجة تتسطّب -
والسبب هو الملف، مش كل حزمة لوحدها. الشاشة كانت بتعدّد الحزم واحدة واحدة
(«numpy مش قادر يتسطّب»)، والمستخدم محتاج يعرف إن القايمة نفسها مش موجودة وإن
الحل setup.bat تاني. والجملة الصح كانت موجودة في المحرك بالإنجليزي بس: مفتاح
مش في lang.json، فالترجمة بترجع النص الإنجليزي زي ما هو.

الاختبار بيمسك الاتنين: الرسالة بتسمّي القايمة، والجملة ليها ترجمة عربية
مختلفة. وشيل الإصلاح - إرجاع الرسايل لكل حزمة، أو شيل المفتاح من lang.json -
والاختبار بيسقط.
"""
import ast
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tkstub  # noqa: E402

tkstub.install()

import i18n  # noqa: E402
import firstrun  # noqa: E402

MISSING = [("numpy", "numpy", True), ("fpdf", "fpdf2", False)]


class TheMissingListIsTheReason(unittest.TestCase):
    def setUp(self):
        i18n.load()
        self.addCleanup(i18n.set_language, "en")

    def test_without_the_list_the_reason_is_the_list(self):
        messages = firstrun.install_messages(MISSING, has_list=False)
        self.assertEqual(1, len(messages), "the window still blames each package: %r" % (messages,))
        kind, text = messages[0]
        self.assertEqual("error", kind)
        self.assertIn("setup.bat", text)

    def test_with_the_list_each_missing_package_is_named(self):
        messages = firstrun.install_messages(MISSING, has_list=True)
        self.assertEqual(["numpy", "fpdf2"], [text for _kind, text in messages])

    def test_the_reason_is_in_the_catalogue_in_both_languages(self):
        with open(os.path.join(ROOT, "lang.json"), encoding="utf-8") as handle:
            catalogue = json.load(handle)
        self.assertIn(firstrun.PINNED_MISSING, catalogue["en"])
        self.assertIn(firstrun.PINNED_MISSING, catalogue["ar"])
        self.assertNotEqual(catalogue["ar"][firstrun.PINNED_MISSING],
                            catalogue["en"][firstrun.PINNED_MISSING],
                            "the Arabic entry is the English sentence")

    def test_the_person_reads_it_in_their_own_language(self):
        i18n.set_language("ar")
        arabic = firstrun.install_messages(MISSING, has_list=False)[0][1]
        i18n.set_language("en")
        english = firstrun.install_messages(MISSING, has_list=False)[0][1]
        self.assertNotEqual(english, arabic, "the message did not change language")
        self.assertIn("setup.bat", arabic)

    def test_every_message_first_run_shows_is_translated(self):
        """جرد: كل نص ثابت بيدخل t() في firstrun لازم يكون في الكتالوج بالاتنين."""
        with open(os.path.join(ROOT, "lang.json"), encoding="utf-8") as handle:
            catalogue = json.load(handle)
        with open(os.path.join(ROOT, "firstrun.py"), encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), "firstrun.py")
        seen = 0
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or getattr(node.func, "id", "") != "t":
                continue
            for argument in node.args:
                if not isinstance(argument, ast.Constant) or not isinstance(argument.value, str):
                    continue
                seen += 1
                self.assertIn(argument.value, catalogue["ar"],
                              "first run shows %r and it has no Arabic" % (argument.value,))
                self.assertIn(argument.value, catalogue["en"],
                              "first run shows %r and it has no English entry" % (argument.value,))
        self.assertGreater(seen, 4, "the census found almost no t() strings to check")


if __name__ == "__main__":
    unittest.main(verbosity=2)
