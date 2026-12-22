# -*- coding: utf-8 -*-
"""الاسم اللي بره الواجهة: التسطيب، والـexe، والاختصارات، وخصايص الملف في Explorer.

test_mihbar_name.py بيحرس النصوص اللي جوه البرنامج. الملف ده بيحرس الحاجة التانية:
الاسم على الملفات اللي الشخص بيشوفها في ويندوز، والمسارات اللي بتفضل باسمها القديم
عن قصد عشان اللي مسطّب النسخة القديمة يلاقي شغله وإعداداته زي ما هي.

الاختبارين اللي بيمسكوا الغلط الحقيقي:
  - الأربعة اللي هوية التسطيب بتتعرف بيهم (AppId، AppMutex، فولدر التسطيب، واسم
    ملف التسطيب) ما بيتغيروش. أي واحد فيهم بيتغيّر = تسطيب تاني جنب القديم، أو
    تحديث ذاتي مبيلاقيش الملف بتاعه.
  - %LOCALAPPDATA%\\SubFlow لسه هو فولدر بيانات البرنامج. تغييره = المستخدم بيفتح
    النسخة الجديدة وما بيلاقيش لا إعداداته ولا نواتجه.
"""
import io
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = "SubFlow"
NEW = "Mihbar"


def _read(name):
    with io.open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _app_version():
    match = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', _read("video_clean.py"))
    assert match, "APP_VERSION not found"
    return match.group(1)


def _version_resource(name):
    """Read a PyInstaller version resource without PyInstaller or Windows.

    The file is a Python expression made of VSVersionInfo(...) calls. Executing it
    against recording stubs returns the same structure PyInstaller would parse,
    so a syntax error or a wrong field fails here rather than in the Windows build.
    """
    text = _read(name)
    body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))

    def record(**kwargs):
        return kwargs

    def positional(*args):
        return args

    namespace = {
        "VSVersionInfo": record,
        "FixedFileInfo": record,
        "StringFileInfo": lambda tables: {"tables": tables},
        "StringTable": lambda code, rows: (code, dict(rows)),
        "StringStruct": lambda key, value: (key, value),
        "VarFileInfo": lambda entries: {"entries": entries},
        "VarStruct": lambda key, value: (key, value),
        "record": record,
        "positional": positional,
    }
    exec(compile("result = " + body, name, "exec"), namespace)
    info = namespace["result"]
    table = info["kids"][0]["tables"][0][1]
    return info, table


# What an in-place upgrade must delete, per installer, and where it has to say it:
# the install part, never only the uninstall part. An upgrade installs over the old copy,
# so anything the old build left that is only removed on uninstall outlives the exe it
# points at: the shortcut stays and opens nothing.
# The batch files print sentences and paths from the same line, and only the sentence is
# the product's name. `echo "%DEST%\\SubFlow.vbs"` names a file that must keep its name, so a
# check that greps for the word would either fail on it or have to allow it everywhere.
_PATH_TOKEN = re.compile(r'"[^"]*"|\S*[\\/]\S*')
PRINTED_FILES = ("setup.bat", "uninstall.bat", "run.bat", "fix-console-shortcut.bat",
                 "check-release.bat", "check-tools.bat", "Mihbar4.bat")


def printed_text(text):
    """What a person reads from a batch file: its echo and title lines, minus any path."""
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        lowered = stripped.lower()
        if lowered.startswith("echo"):
            body = stripped[4:].strip()
        elif lowered.startswith("title"):
            body = stripped[5:].strip()
        else:
            continue
        out.append(_PATH_TOKEN.sub("", body))
    return out


UPGRADE_CLEANUP = {
    "installer_qt.iss": (True, [
        'Type: files; Name: "{app}\\SubFlow4.exe"',
        'Type: files; Name: "{autoprograms}\\SubFlow 4.lnk"',
        'Type: files; Name: "{autodesktop}\\SubFlow 4.lnk"',
    ]),
    "installer_qt.nsi": (False, [
        'Delete "$INSTDIR\\SubFlow4.exe"',
        'Delete "$DESKTOP\\SubFlow 4.lnk"',
        'Delete "$SMPROGRAMS\\SubFlow 4.lnk"',
    ]),
    "installer.nsi": (False, [
        'Delete "$INSTDIR\\SubFlow.exe"',
        'Delete "$DESKTOP\\SubFlow.lnk"',
        'Delete "$SMPROGRAMS\\SubFlow.lnk"',
    ]),
}


def _nsi_section(text, name):
    """The body of one NSIS Section, up to its SectionEnd."""
    start = text.index('Section "%s"' % name)
    return text[start:text.index("SectionEnd", start)]


def _inno_block(text, name):
    """The lines of one Inno [Section], up to the next section header."""
    start = text.index("[%s]" % name)
    rest = text[start + len(name) + 2:]
    match = re.search(r"^\[", rest, re.M)
    return rest[:match.start()] if match else rest


def upgrade_cleanup_problems(text, inno, needles):
    """The leftovers an upgrade must remove that this script does not remove at install.

    Reads the install part only, so a deletion that lives in the uninstall part is
    reported as missing rather than counted as present.
    """
    block = _inno_block(text, "InstallDelete") if inno else _nsi_section(text, "Install")
    return [needle for needle in needles if needle not in block]


class VersionResourceTest(unittest.TestCase):
    def test_the_qt_exe_carries_the_new_name_in_its_properties(self):
        info, table = _version_resource("mihbar4_version_info.txt")
        self.assertEqual(table["ProductName"], "Mihbar 4")
        self.assertEqual(table["FileDescription"], "Mihbar 4")
        self.assertEqual(table["OriginalFilename"], "Mihbar4.exe")
        self.assertNotIn(OLD, " ".join(table.values()))

    def test_the_tk_exe_carries_the_new_name_in_its_properties(self):
        info, table = _version_resource("mihbar_version_info.txt")
        self.assertEqual(table["ProductName"], "Mihbar")
        self.assertEqual(table["OriginalFilename"], "Mihbar.exe")
        self.assertNotIn(OLD, " ".join(table.values()))

    def test_both_version_resources_say_the_shipped_version(self):
        # رقم في Explorer مختلف عن رقم البرنامج هو رقم بيغلط: الناس بتقول عليه
        # «الإصدار» وهو مش الإصدار اللي شغال.
        for name in ("mihbar_version_info.txt", "mihbar4_version_info.txt"):
            info, table = _version_resource(name)
            self.assertEqual(table["FileVersion"], _app_version(), name)
            self.assertEqual(table["ProductVersion"], _app_version(), name)
            fixed = info["ffi"]
            self.assertEqual(tuple(fixed["filevers"][:3]),
                             tuple(int(part) for part in _app_version().split(".")),
                             name)

    def test_every_spec_stamps_its_exe(self):
        for spec, resource, exe in (("subflow_qt.spec", "mihbar4_version_info.txt", "Mihbar4"),
                                    ("subflow.spec", "mihbar_version_info.txt", "Mihbar")):
            body = _read(spec)
            self.assertIn('name="%s"' % exe, body, spec)
            self.assertIn('version=os.path.join(HERE, "%s")' % resource, body, spec)
            self.assertIn('name="%s", upx=False' % exe, body, spec)


class PrintedNameTest(unittest.TestCase):
    """الاسم اللي الشخص بيقراه في ملفات الدفعة والترجمة.

    مش grep على الكلمة في الشجرة: فيه مسارات ومفاتيح لازم تفضل باسمها القديم،
    والفحص ده بيسيبها ويقيس الجُمل اللي بتتطبع بس.
    """

    def test_no_script_prints_the_old_name(self):
        for name in PRINTED_FILES:
            for line in printed_text(_read(name)):
                self.assertNotIn(OLD, line,
                                 "%s prints the old name: %r" % (name, line))

    def test_the_helper_keeps_a_sentence_and_drops_a_path(self):
        """حارس الحارس: لو المساعد شال الجملة كمان، الاختبار اللي فوق بيبقى أعمى."""
        sample = ('echo Close SubFlow and run setup.bat again.\r\n'
                  'echo   "%DEST%\\SubFlow.vbs"\r\n'
                  'REM SubFlow is mentioned here and is not printed\r\n')
        self.assertEqual(["Close SubFlow and run setup.bat again.", ""],
                         printed_text(sample))

    def test_the_english_and_the_arabic_name_the_product_together(self):
        """اللي الإنجليزي بيسمّي فيه البرنامج، العربي لازم يسمّيه كمان.

        ساب فلو كانت بتتحوّل لـ«البرنامج» في العربي، فاللغتين بيقولوا حاجتين
        مختلفين عن اللي عمل الحاجة.
        """
        import json
        data = json.loads(_read("lang.json"))
        missing = [key for key, value in data["en"].items()
                   if NEW in str(value) and NEW not in str(data["ar"].get(key, ""))]
        self.assertEqual([], missing, "the Arabic does not name the product where the English does")

    def test_the_compatibility_names_are_still_the_old_ones(self):
        """الحاجات اللي لازم تفضل قديمة، وهي سبب إن الفحص مش grep على الكلمة."""
        self.assertIn(r"%LOCALAPPDATA%\SubFlow", _read("setup.bat"))
        self.assertIn('"*.subflow *.db *.sqlite"', _read("video_clean.py"))
        self.assertIn('LEGACY_ASSET_NAMES = ("SubFlow4_Setup_v%s.exe",)', _read("subflow_update.py"))
        self.assertIn('Delete "$DESKTOP\\SubFlow.lnk"', _read("installer.nsi"))


class InstallerNameTest(unittest.TestCase):
    def test_the_inno_installer_names_the_new_product(self):
        body = _read("installer_qt.iss")
        self.assertIn("AppName=Mihbar 4", body)
        self.assertIn("DefaultGroupName=Mihbar 4", body)
        self.assertIn('Name: "{autoprograms}\\Mihbar 4"', body)
        self.assertIn('Name: "{autodesktop}\\Mihbar 4"', body)
        self.assertIn("UninstallDisplayIcon={app}\\Mihbar4.exe", body)
        # ملف التسطيب نفسه: أول حاجة الشخص بيشوفها قبل ما ينزّل
        self.assertIn("OutputBaseFilename=Mihbar4_Setup_v{#MyAppVersion}", body)
        self.assertIn('Source: "dist\\Mihbar4\\*"', body)
        self.assertIn("{cm:LaunchProgram,Mihbar 4}", body)
        # ما فيش سطر عرض لسه بيقول الاسم القديم. الأسطر اللي هوية التسطيب بتتعرف
        # بيها، وسطر مسح الـexe القديم، مستثناة: دول مش اسم بيتقري، و
        # IdentityStaysTest بيتأكد من الأول، واللي بعده بيتأكد من التاني.
        shown = re.compile(r'^(AppName=|DefaultGroupName=|UninstallDisplayIcon=|Source:|'
                           r'Name: "\{(auto(programs|desktop))\}|Description:|Filename:)')
        for line in body.splitlines():
            stripped = line.strip()
            if not shown.match(stripped):
                continue
            self.assertNotIn(OLD, stripped,
                             "the installer still shows the old name: " + stripped)

    def test_the_nsis_installers_name_the_new_product(self):
        qt = _read("installer_qt.nsi")
        self.assertIn('!define APPNAME "Mihbar 4"', qt)
        self.assertIn('!define EXENAME "Mihbar4.exe"', qt)
        self.assertIn('File /r "dist\\Mihbar4\\*.*"', qt)
        tk = _read("installer.nsi")
        self.assertIn('!define APPNAME "Mihbar"', tk)
        self.assertIn('MUI_FINISHPAGE_RUN "$INSTDIR\\Mihbar.exe"', tk)
        self.assertIn('File /r "dist\\Mihbar\\*.*"', tk)
        self.assertIn('CreateShortcut "$DESKTOP\\Mihbar.lnk"', tk)
        self.assertIn('OutFile "dist\\Mihbar_Setup_v${VERSION}.exe"', tk)

    def test_every_installer_clears_the_old_exe_and_shortcuts_at_install(self):
        # ترقية فوق نسخة قديمة لازم تشيل الـexe والاختصارات القديمة في نفس التسطيب،
        # مش عند الإزالة. الاختصار اللي بيفضل بيشاور على exe اتشال، فبيفتح ولا حاجة.
        for name, (inno, needles) in sorted(UPGRADE_CLEANUP.items()):
            with self.subTest(installer=name):
                self.assertEqual([], upgrade_cleanup_problems(_read(name), inno, needles),
                                 "%s does not clear the old leftovers at install" % name)

    def test_that_check_fails_when_the_deletion_moves_back_to_uninstall(self):
        """حارس الحارس: لو الحذف اتنقل لقسم الإزالة، الاختبار اللي فوق لازم يفشل.

        من غير ده، الاختبار ممكن يبقى أخضر وهو بيقرا الملف كله بدل قسم التسطيب،
        وده بالظبط اللي كان بيحصل قبل كده.
        """
        text = _read("installer_qt.nsi")
        needles = UPGRADE_CLEANUP["installer_qt.nsi"][1]
        install = _nsi_section(text, "Install")
        uninstall = _nsi_section(text, "Uninstall")
        moved = text.replace(install, install.replace(needles[1] + "\n", "")
                             .replace(needles[2] + "\n", ""))
        self.assertIn(needles[1], uninstall, "the fixture assumes Uninstall still has it")
        self.assertEqual(sorted(needles[1:]),
                         sorted(upgrade_cleanup_problems(moved, False, needles)),
                         "moving the deletion to Uninstall was not reported")

        inno = _read("installer_qt.iss")
        needles = UPGRADE_CLEANUP["installer_qt.iss"][1]
        block = _inno_block(inno, "InstallDelete")
        emptied = inno.replace(block, block.replace(needles[1] + "\n", "")
                               .replace(needles[2] + "\n", ""))
        self.assertEqual(sorted(needles[1:]),
                         sorted(upgrade_cleanup_problems(emptied, True, needles)),
                         "dropping the shortcut entries from InstallDelete was not reported")

    def test_the_build_produces_both_installer_names_and_compares_them(self):
        """الإصدار الانتقالي لازم يتعمل، مش يتفتكر.

        نسخة متسطّبة قبل التغيير بتدوّر على الاسم القديم بس. لو البناء ما طلّعش
        الاسمين من نفس ملف التسطيب، ولا قارنهم، فالنسخة دي مش هتلاقي حاجة تنزّلها.
        """
        body = _read(os.path.join(".github", "workflows", "build-windows.yml"))
        self.assertIn("Produce the pre-rename installer name as well", body)
        self.assertIn('$old = "dist\\SubFlow4_Setup_v$env:APP_VERSION.exe"', body)
        self.assertIn("$newHash = (Get-FileHash $new -Algorithm SHA256).Hash.ToLower()", body)
        self.assertIn("$oldHash = (Get-FileHash $old -Algorithm SHA256).Hash.ToLower()", body)
        self.assertIn("the two installer names are not the same bytes", body)
        self.assertIn("the two installer names differ in size", body)
        # الـartifact لازم يشيل الاتنين، مش الاسم الجديد بس
        self.assertIn("path: dist/*_Setup_*.exe", body)
        publish = _read(os.path.join(".github", "workflows", "publish-installer.yml"))
        self.assertIn('legacy=$(ls /tmp/artifact/SubFlow4_Setup_*.exe | head -1)', publish)
        self.assertIn('cmp -s "$exe" "$legacy"', publish)

    def test_the_ci_installs_and_runs_the_renamed_exe(self):
        body = _read(os.path.join(".github", "workflows", "build-windows.yml"))
        self.assertIn("dist\\Mihbar4\\Mihbar4.exe", body)
        self.assertIn("'Programs\\SubFlow4\\Mihbar4.exe'", body)
        self.assertIn("path: dist/Mihbar4/**", body)


class IdentityStaysTest(unittest.TestCase):
    """اللي ما بيتغيرش: هوية التسطيب القايم، ومسارات بيانات المستخدم."""

    def test_the_installer_identity_is_unchanged(self):
        body = _read("installer_qt.iss")
        self.assertIn("AppId={{9C1B4A2E-5D7F-4E3B-8A61-2F0C7D5B1E44}", body)
        self.assertIn("AppMutex=SubFlow4_Running_9C1B4A2E", body)
        self.assertIn(r"DefaultDirName={localappdata}\Programs\SubFlow4", body)


    def test_the_updater_accepts_the_new_asset_name_and_the_old_one(self):
        """الاسم الجديد هو اللي بيتنزّل، والقديم لسه مقبول.

        نسخة متسطّبة من قبل التغيير بتشغّل كود قديم بيدوّر على الاسم القديم بس.
        لو الإصدار نزل بالاسم الجديد لوحده، النسخة دي مش هتلاقي حاجة تنزّلها.
        """
        body = _read("subflow_update.py")
        self.assertIn('INSTALL_MUTEX = "SubFlow4_Running_9C1B4A2E"', body)
        self.assertIn('ASSET_NAME = "Mihbar4_Setup_v%s.exe"', body)
        self.assertIn('LEGACY_ASSET_NAMES = ("SubFlow4_Setup_v%s.exe",)', body)

    def test_the_user_data_folder_is_still_where_it_was(self):
        body = _read("video_clean.py")
        self.assertIn('APP_DATA = os.path.join(os.environ.get("LOCALAPPDATA") or '
                      'os.path.expanduser("~"), "SubFlow")', body)
        for name in ("setup.bat", "uninstall.bat"):
            self.assertIn(r"%LOCALAPPDATA%\SubFlow", _read(name), name)

    def test_the_credentials_and_the_right_click_key_are_unchanged(self):
        # مفتاح الـkeyring: تغييره = مفاتيح المستخدم المحفوظة تبقى مش موجودة.
        # ومفتاح كليك يمين: تغييره = خيارين في القايمة، واحد منهم ميت.
        self.assertIn('KEYRING_SERVICE = "SubFlow"', _read("engine.py"))
        self.assertIn('VERB = "SubFlow"', _read("explorer_menu.py"))
        self.assertIn('LABEL = "Extract with Mihbar"', _read("explorer_menu.py"))

    def test_the_interface_strings_carry_no_old_name(self):
        import json
        data = json.loads(_read("lang.json"))
        for lang, table in data.items():
            for key, value in table.items():
                self.assertNotIn(OLD, key, "%s: %s" % (lang, key))
                self.assertNotIn(OLD, str(value), "%s: %s" % (lang, key))
                self.assertNotIn("ساب فلو", str(value), "%s: %s" % (lang, key))


if __name__ == "__main__":
    unittest.main(verbosity=2)
