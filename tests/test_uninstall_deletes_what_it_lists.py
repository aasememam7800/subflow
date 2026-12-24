# -*- coding: utf-8 -*-
"""uninstall.bat بيمسح اللي بيسطّره، مش بيقول إنه ما قدرش.

الاختبار التاني في الشجرة (#366) بيقارن القايمة باللي البرنامج بيشحنه. ده مش
نفس السؤال: قايمة صح في لوب فاضي بتفضل قايمة صح، والمستخدم بيفضل عنده البرنامج
بعد ما قال «امسح».

ده اللي حصل: في `45fee74` (PR #310) سطرين اتحوّلوا لـ`nul`، فاللوب بقى بيلف
على ٦٤ اسم ويعمل ولا حاجة، وبعدها يقول COULD NOT DELETE لكل ملف موجود. ولو
المستخدم قال y على البيانات، البيانات تتمسح والبرنامج يفضل - أسوأ تركيبة من
الاتنين.

الاختبار ده بيقرا جسم اللوب ويسأل سؤال واحد: فيه أمر `del` بيندّي `%%F`؟
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def uninstall_text():
    with open(os.path.join(ROOT, "uninstall.bat"), encoding="utf-8", errors="replace") as handle:
        return handle.read()


def loop_body(text):
    """جسم لوب الملفات: من `do (` لحد القوس اللي بيقفله في أول سطر."""
    start = text.index("for %%F in (")
    body_start = text.index("do (", start) + len("do (")
    lines = text[body_start:].splitlines()
    body = []
    for line in lines[1:]:
        if line.strip() == ")":
            break
        body.append(line)
    return "\n".join(body)


class TheUninstallLoopDeletes(unittest.TestCase):
    def test_the_loop_body_names_the_file_in_a_delete_command(self):
        body = loop_body(uninstall_text())
        self.assertRegex(
            body, r'del\s+/q\s+"%DEST%\\%%F"',
            "the uninstall loop does not delete the file it names; its body is:\n%s" % body)

    def test_the_loop_rechecks_the_file_after_deleting_it(self):
        body = loop_body(uninstall_text())
        self.assertRegex(
            body, r'if\s+exist\s+"%DEST%\\%%F"',
            "the loop no longer rechecks the file, so COULD NOT DELETE would be unreachable or wrong")

    def test_the_loop_names_files_at_all(self):
        text = uninstall_text()
        start = text.index("for %%F in (")
        names = text[start:text.index(")", start)].split()
        self.assertGreater(len(names), 40,
                           "the loop names %d files, which is too few to be the shipped set"
                           % len(names))

    def test_no_loop_body_in_the_scripts_is_a_bare_nul(self):
        """الشكل اللي #310 سابها: `do (` وبعده سطر `nul` - أمر ماله معنى."""
        for name in ("uninstall.bat", "setup.bat"):
            path = os.path.join(ROOT, name)
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                lines = handle.read().splitlines()
            for index, line in enumerate(lines):
                if line.strip() == "nul":
                    self.fail("%s line %d is a bare 'nul': a loop body that does nothing"
                              % (name, index + 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
