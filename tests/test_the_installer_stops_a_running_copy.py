# -*- coding: utf-8 -*-
"""الترقية بتحصل والنسخة القديمة شغالة، وده اللي كسر ترقية حقيقية.

اللي اتشاف في الشغل: مثبّت النسخة القديمة بيفتح البرنامج كآخر خطوة ليه، فالنسخة
القديمة كانت شغالة لما الإعداد الجديد بدأ يكتب فوق ملفاتها. ويندوز ما بيمسحش
exe شغال، وSetup الجديد بيفتح نسخة تانية قدام الشخص وهو لسه بيستبدل ملفاته.

الحاجتين اللي بيمنعوهم الاتنين، واللي الاختبار ده بيحرسه:
  - `PrepareToInstall` بيقفل أي نسخة شغالة قبل أول ملف بيتكتب.
  - سطر التشغيل بعد التسطيب ما بيشتغلش في الترقية (`Check: not IsUpgrade`).

الاختبار بيقرا الـPascal اللي بيتنفّذ فعلًا، وكل تأكيد بيربط السلوك بنداء:
لو `PrepareToInstall` اتشال، أو `taskkill` ما بقاش بينده على اسم من الأسماء
التلاتة، أو شرط التشغيل اتشال - الاختبار بيحمر.
"""
import io
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLER = "installer_qt.iss"

# الأسماء اللي النسخة اشتغلت بيها: الحالي، والاتنين اللي قبله.
RUNNING_NAMES = ("Sardoon.exe", "Mihbar4.exe", "SubFlow4.exe")


def _read(name):
    with io.open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _section(text, name):
    """The body of one Inno section, up to the next section header.

    The header is matched at the start of a line: a comment that names a section
    is not that section, and reading from the first mention found one.
    """
    header = re.search(r"^\[%s\]" % re.escape(name), text, re.M)
    if header is None:
        raise AssertionError("no [%s] section in the installer" % name)
    rest = text[header.end():]
    match = re.search(r"^\[", rest, re.M)
    return rest[:match.start()] if match else rest


def _function(text, name):
    """The body of one Pascal function, from its header to its `end;`.

    Anchored at a line start, so a sentence that mentions the function is not
    read as its header.
    """
    header = re.search(r"^function %s\(" % re.escape(name), text, re.M)
    if header is None:
        raise AssertionError("no function %s in the installer's code" % name)
    return text[header.start():text.index("\nend;", header.start())]


class TheUpgradeDoesNotFightItself(unittest.TestCase):

    def setUp(self):
        self.body = _read(INSTALLER)
        self.code = _section(self.body, "Code")

    def test_a_running_copy_is_closed_before_the_files_are_written(self):
        # Inno بينده PrepareToInstall قبل ما يبدأ يكتب الملفات. من غير الربط ده
        # الدالة موجودة وبتتنفّذ في وقت تاني - يعني ما بتمنعش حاجة.
        prepare = _function(self.code, "PrepareToInstall")
        self.assertIn("StopRunningCopies()", prepare,
                      "PrepareToInstall does not close a running copy")
        stop = _function(self.code, "StopRunningCopies")
        self.assertIn("taskkill.exe", stop)
        self.assertIn("/F", stop, "the upgrade waits for a window to close instead of closing it")
        for name in RUNNING_NAMES:
            self.assertIn(name, stop,
                          "a running %s survives the upgrade" % name)
        # مفيش عملية = 128، ودي الحالة العادية مش فشل.
        self.assertIn("128", stop, "a machine with no running copy is reported as a failure")

    def test_the_upgrade_does_not_launch_the_app_at_the_person(self):
        run = _section(self.body, "Run")
        launching = [line for line in run.splitlines()
                     if line.strip().startswith("Filename:") and "LaunchProgram" in line]
        self.assertTrue(launching, "the installer no longer offers to start the app")
        for line in launching:
            self.assertIn("Check: not IsUpgrade", line,
                          "an upgrade starts the app while it replaces its files: " + line.strip())
        # الشرط لازم يقول الحقيقة: الترقية هي وجود نسخة متسطّبة، مش حاجة تانية.
        upgrade = _function(self.code, "IsUpgrade")
        self.assertIn("RegQueryStringValue", upgrade,
                      "IsUpgrade does not look for an installed copy")

    def test_the_shell_entry_is_registered_but_not_offered_to_the_person(self):
        # --register-shell بيكتب مفتاح كليك يمين؛ لازم يتنفّذ في كل تسطيب،
        # وما ينفعش يتعامل كسطر بيقفل الواجهة على الشخص.
        run = _section(self.body, "Run")
        lines = [line for line in run.splitlines() if "--register-shell" in line]
        self.assertEqual(1, len(lines), "the shell entry is missing or duplicated")
        self.assertIn("runhidden", lines[0])
        self.assertNotIn("postinstall", lines[0])

    def test_the_check_reads_a_real_installer(self):
        """حارس الحارس: لو الملف ما بقاش فيه [Code]، الاختبارات فوق بتبقى عميا."""
        self.assertTrue(self.code.strip(), "the installer has no [Code] section")
        self.assertIn("function PrepareToInstall(", self.code)


if __name__ == "__main__":
    unittest.main()
