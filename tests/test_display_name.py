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

    def test_the_old_exe_and_shortcut_are_cleared_on_upgrade(self):
        # ترقية فوق نسخة قديمة لازم تشيل الـexe والاختصار القديمين، وإلا يبقى
        # فيه برنامجين واختصارين وواحد منهم بيفتح النسخة القديمة.
        qt = _read("installer_qt.iss")
        self.assertIn('[InstallDelete]', qt)
        self.assertIn('Name: "{app}\\SubFlow4.exe"', qt)
        tk = _read("installer.nsi")
        self.assertIn('Delete "$INSTDIR\\SubFlow.exe"', tk)
        self.assertIn('Delete "$DESKTOP\\SubFlow.lnk"', tk)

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
