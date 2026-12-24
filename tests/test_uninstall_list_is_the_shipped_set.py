# -*- coding: utf-8 -*-
"""uninstall.bat ما بيسمّيش ملف البرنامج ما بيشحنهوش.

القايمة بتتكتب مرتين في الشجرة، والاتنين بيتشحنوا للناس: `tools/setup_files.txt`
اللي setup.bat بيتولّد منه، وقايمة uninstall.bat اللي بتتمسح. الاتجاه اللي
بيتأكد منه الاختبار التاني هو «setup بينسخ حاجة، uninstall لازم يشيلها»؛
الاتجاه التاني - إن uninstall ما بيسمّيش حاجة البرنامج ما بيعملهاش - ما كانش
متأكد منه حد. وده الاتجاه اللي بيمسح: اسم قديم أو غلطة كتابة في uninstall.bat
بيمسح ملف من فولدر المستخدم ومفيش تست بيقع.

المقاس على 66029bf: القايمة 64 اسم، واللي في setup_files.txt 61، والفرق
بالظبط الأربعة اللي المثبّت نفسه بيكتبهم ناقص uninstall.bat (اللي ما بيمسحش
نفسه). الاختبار ده بيثبت الفرق ده بالاسم والسبب، وأي حاجة تانية بتفشل وبتسمّي
الملف.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# أسماء بيكتبها المثبّت نفسه، مش من قايمة البرنامج - وكل واحد بسببه
INSTALLER_OWNED = {
    "setup.bat": "the installer script itself, copied beside the app",
    "setup-log.txt": "the installer's own log, written while it runs",
    "startup-error.txt": "the file the launcher writes when it cannot start",
    "Uninstall.exe": "the uninstaller, which the install step builds",
}
# والاستثناء الوحيد: الملف اللي بيمسح الباقي ما بيمسحش نفسه
NEVER_DELETED = {
    "uninstall.bat": "the script doing the deleting; it cannot remove itself while it runs",
}


def shipped_names():
    path = os.path.join(ROOT, "tools", "setup_files.txt")
    with open(path, encoding="utf-8") as handle:
        return [line.strip() for line in handle
                if line.strip() and not line.strip().startswith("#")]


def uninstall_names():
    path = os.path.join(ROOT, "uninstall.bat")
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    match = re.search(r"for %%F in \(([^)]*)\)", text, re.S)
    if match is None:
        raise AssertionError("uninstall.bat has no `for %%F in (...)` list to read")
    return [name.strip().strip('"') for name in match.group(1).split() if name.strip()]


class TheUninstallListIsTheShippedSet(unittest.TestCase):
    def test_the_reader_sees_both_lists(self):
        """الجرد نفسه: لو ما قراش حاجة، ما بيثبتش حاجة."""
        self.assertGreater(len(shipped_names()), 50)
        self.assertGreater(len(uninstall_names()), 50)
        self.assertIn("engine.py", shipped_names())
        self.assertIn("engine.py", uninstall_names())

    def test_uninstall_is_the_shipped_set_plus_the_installers_own_files(self):
        expected = (set(shipped_names()) | set(INSTALLER_OWNED)) - set(NEVER_DELETED)
        actual = set(uninstall_names())
        self.assertEqual(sorted(expected - actual), [],
                         "uninstall.bat leaves these behind")
        self.assertEqual(sorted(actual - expected), [],
                         "uninstall.bat deletes these, and the app does not ship them")

    def test_every_name_is_a_file_the_tree_has(self):
        """الاسم اللي مش في الشجرة بيتحذف من فولدر المستخدم ومش بيبان هنا."""
        # الملفات اللي المثبّت بيكتبها وقت التركيب مش في الشجرة قبل التركيب
        missing = [name for name in uninstall_names()
                   if name not in INSTALLER_OWNED
                   and not os.path.exists(os.path.join(ROOT, name))]
        self.assertEqual([], missing, "uninstall.bat names files the tree does not have")

    def test_the_one_list_names_only_files_the_tree_has(self):
        """نفس القاعدة على القايمة الواحدة: اسم قديم فيها بيتنسخ ومش موجود."""
        missing = [name for name in shipped_names()
                   if not os.path.exists(os.path.join(ROOT, name))]
        self.assertEqual([], missing, "tools/setup_files.txt names files the tree does not have")

    def test_every_exemption_has_a_reason(self):
        for table in (INSTALLER_OWNED, NEVER_DELETED):
            for name, reason in table.items():
                self.assertTrue(str(reason).strip(), "%r is exempt with no reason" % name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
