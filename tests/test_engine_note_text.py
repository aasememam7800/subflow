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
            self.assertNotIn("سحابي = جوجل", text)
            self.assertNotIn("Online = Google,", text)


if __name__ == "__main__":
    unittest.main()
