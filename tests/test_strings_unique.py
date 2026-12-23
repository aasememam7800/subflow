# -*- coding: utf-8 -*-
"""قايمة النصوص: مفتاح متكرر في dict معناه نص ميّت.

`download_done` اتكتب مرتين في نفس الـliteral، والقيمة اللي بعدها هي اللي
بتفوز، فالنص الجديد ما كانش هيظهر أصلاً. Python ما بتقولش حاجة عن ده.
"""
import ast
import os
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRINGS = os.path.join(HERE, "subflow_qt", "strings.py")


def duplicate_keys(path=STRINGS):
    with open(path, "r", encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=path)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        seen = {}
        for key in node.keys:
            if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
                continue
            if key.value in seen:
                found.append((key.value, seen[key.value], key.lineno))
            seen[key.value] = key.lineno
    return found


class StringsTest(unittest.TestCase):
    """المفاتيح اللي الفرع ده بيستعملها. الملف فيه تكرار قديم بره الفرع:

    font_size (320/517)، engine_key_missing (482/669)،
    engine_key_vault_failed (484/671)، last_run_open (700/922)،
    last_run_folder (701/923).

    دول مش بيتصلحوا هنا: اختيار النص اللي يفوز قرار صاحبه مش قرار الفرع ده،
    وتسجيلهم هنا أحسن من اختبار بيعدّي عليهم بصمت.
    """

    def test_the_download_keys_are_declared_once(self):
        duplicates = [row for row in duplicate_keys() if row[0].startswith("download_")]
        self.assertEqual([], duplicates,
                         "a download string key is declared more than once, so the first "
                         "text is dead: %r" % (duplicates,))

    def test_the_window_done_text_is_not_the_model_ready_text(self):
        import sys
        sys.path.insert(0, HERE)
        import i18n
        i18n.load()
        i18n.set_language("en")
        from subflow_qt.strings import tr
        self.assertEqual("Done", tr("download_window_done"))
        self.assertEqual("The model is ready.", tr("download_done"))

    def test_the_duplicate_detector_finds_a_duplicate(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False,
                                         encoding="utf-8") as handle:
            handle.write('X = {"a": ("1", "one"), "a": ("2", "two")}\n')
            path = handle.name
        try:
            self.assertEqual(1, len(duplicate_keys(path)),
                             "the detector does not see a duplicate it should see")
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
