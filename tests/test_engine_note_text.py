# -*- coding: utf-8 -*-
"""الجملة اللي تحت الشريحة لازم تسمّي المحركات اللي بتشتغل فعلًا.

كانت بتقول «محلي = Argos... سحابي = جوجل»، والجانب المحلي هو auto (Hy-MT3
وبعده Argos)، والجانب الأونلاين فيه MyMemory وDeepL وGoogle Cloud.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402
from subflow_qt import strings  # noqa: E402


class TheChipNote(unittest.TestCase):
    def note(self, index):
        return strings._TABLE["engine_note"][index]

    def test_the_note_names_the_engines_that_actually_run(self):
        for index, language in ((0, "arabic"), (1, "english")):
            text = self.note(index)
            self.assertIn("Hy-MT3", text,
                          "the %s note does not say the local side starts with Hy-MT3"
                          % language)
            self.assertIn("Argos", text, "the %s note does not name Argos" % language)
            self.assertIn("MyMemory", text,
                          "the %s note does not name an engine that runs online" % language)
            # «Google Cloud» فيها كلمة Google، فالتأكيد على الاسم لوحده:
            # النص من غير Google Cloud لازم يفضل فيه Google.
            self.assertIn("Google", text.replace("Google Cloud", ""),
                          "the %s note does not name Google, which this build ships "
                          "and classifies online" % language)
            self.assertNotIn("سحابي = جوجل", text)
            self.assertNotIn("Online = Google,", text)
    def test_the_note_names_the_first_engine_in_the_auto_order(self):
        """الجملة تتبع AUTO_ORDER، مش تكرّرها.

        النص بيقول «Hy-MT3 الأول وبعده Argos» لأن ده اللي auto بتعمله النهارده:
        translate.AUTO_ORDER = ("hy-mt3", "index", "argos"). لو الترتيب اتغيّر،
        الاختبار ده بيفشل والجملة لازم تتغيّر معاه - وإلا الشاشة هتفضل تقول
        حاجة والبرنامج بيعمل حاجة تانية، وده أسوأ جملة تتغلط.
        """
        labels = {"hy-mt3": "Hy-MT3", "argos": "Argos", "index": "Index"}
        first = translate.AUTO_ORDER[0]
        expected = labels.get(first, first)
        # الجملة بتقول مين الأول، مش بس بتسمّي المحركين: «X الأول» / «X first».
        # من غير الجزء ده، ملاحظة بتسمّي الاتنين بتعدّي مهما كان الترتيب.
        phrase = {0: "%s الأول", 1: "%s first"}
        for index, language in ((0, "arabic"), (1, "english")):
            text = self.note(index)
            self.assertIn(phrase[index] % expected, text,
                          "auto starts with %r and the %s note does not say it comes "
                          "first" % (first, language))



if __name__ == "__main__":
    unittest.main()
