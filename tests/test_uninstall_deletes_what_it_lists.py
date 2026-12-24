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
        """أمر مسح حقيقي على الملف اللي في فولدر التثبيت.

        الحارس بيسأل عن السلوك، مش عن شكل السطر: `del` أو `erase`، بأي أعلام،
        في أي مكان في السطر (شرط قبله مسموح). وبيرفض التلاتة اللي بيشبهوه:
        سطر تعليق فيه الأمر، سطر echo بيقوله، ومسار نسبي زي `del /q %%F` -
        وده مش نظري: الفولدر الحالي في المكان ده من uninstall.bat هو TEMP،
        فالمسح النسبي بيمسح في TEMP ويقول نجح.
        """
        body = loop_body(uninstall_text())
        found = []
        for line in body.splitlines():
            text = line.strip()
            lowered = text.lower()
            if not text:
                continue
            if lowered.startswith("rem ") or lowered.startswith("rem\t") or text.startswith("::"):
                continue
            if re.match(r'(?i)^echo\b', text):
                continue
            if not re.search(r'(?i)\b(del|erase)\b', text):
                continue
            if not re.search(r'"%DEST%\\%%F"', text):
                continue
            found.append(text)
        self.assertTrue(
            found,
            "the uninstall loop has no delete command that names the install folder "
            "outside a comment or an echo; its body is:\n" + body)

    def test_a_relative_delete_does_not_count(self):
        """`del /q %%F` بيشتغل في الفولدر الحالي، واللي هو TEMP هنا."""
        body = loop_body(uninstall_text())
        for line in body.splitlines():
            text = line.strip()
            if not re.search(r'(?i)\b(del|erase)\b', text):
                continue
            if re.match(r'(?i)^(echo|rem)\b', text) or text.startswith("::"):
                continue
            if not re.search(r'"%DEST%\\%%F"', text) and re.search(r'%%F', text):
                self.fail("a delete names %%F without the install folder, and the working "
                          "directory there is TEMP: %r" % text)

    def test_the_failure_flag_is_set_only_where_the_file_survived(self):
        """DELFAIL=1 جوه `if exist` بعد المسح، مش على طول.

        لو العلم بيتحط بره الشرط، الأونستولر بيقول «ما قدرتش» عن ملفات مش
        موجودة أصلاً، والفشل الحقيقي بيضيع وسط الضجة.
        """
        body = loop_body(uninstall_text())
        lines = body.splitlines()
        flag_lines = [index for index, line in enumerate(lines)
                      if re.search(r'set\s+"?DELFAIL=1"?', line, re.I)]
        self.assertTrue(flag_lines, "the loop never sets DELFAIL=1; its body is:\n%s" % body)
        for index in flag_lines:
            window = "\n".join(lines[max(0, index - 3):index])
            self.assertRegex(
                window, r'if\s+exist\s+"%DEST%\\%%F"',
                "DELFAIL=1 is set without an if-exist guard above it, so it reports failure "
                "for a file that may not be there:\n%s" % body)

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
