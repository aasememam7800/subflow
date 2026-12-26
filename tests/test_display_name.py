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
import shutil
import subprocess
import sys
import tempfile
import unittest
import brand

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = "SubFlow"
NEW = brand.PRODUCT_NAME
# الـQt build اسمه بيحمل رقم الإصدار الكبير: Sardoon 4.
QT_NEW = NEW + " 4"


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
_PATH_MARK = re.compile(r'^(?:[A-Za-z]:|[%$~.]|\\\\|//)')
_EXTENSION = re.compile(r'\.[A-Za-z0-9]{1,5}$')
PRINTED_FILES = ("setup.bat", "uninstall.bat", "run.bat", "fix-console-shortcut.bat",
                 "check-release.bat", "check-tools.bat", "Mihbar4.bat")


def _is_path(token):
    """A token that names a file rather than saying something.

    A separator alone is not enough: `echo Mihbar/SubFlow` prints a name, and stripping
    every token with a slash in it would hide exactly what this check is looking for. A
    path also carries a drive letter, a variable, a relative marker, a leading separator
    or an extension.
    """
    if "\\" not in token and "/" not in token:
        return False
    return bool(_PATH_MARK.match(token) or _EXTENSION.search(token) or "%" in token)


def _without_paths(body):
    body = re.sub(r'"[^"]*"', "", body)
    return " ".join(token for token in body.split() if not _is_path(token))


def printed_text(text):
    """What a person reads from a batch file: its echo and title lines, minus any path.

    `@echo` is scanned too: the `@` only stops the command being echoed, and the line
    prints exactly like `echo`. `@echo off` and `echo on` are directives, not output.
    """
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("@"):
            stripped = stripped[1:].lstrip()
        lowered = stripped.lower()
        if lowered.startswith("echo"):
            body = stripped[4:].strip()
            if body.lower() in ("off", "on"):
                continue
        elif lowered.startswith("title"):
            body = stripped[5:].strip()
        else:
            continue
        out.append(_without_paths(body))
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


def _generated_version_resource(exe_name, product_name, description):
    """The resource the spec actually stamps, built by the tool the spec calls.

    The specs used to point at a hand-written mihbar*_version_info.txt. They now
    call tools/version_stamp.py, which reads APP_VERSION and writes the file, so
    the guard reads the same generator instead of a copy that could drift.
    """
    tools_dir = os.path.join(ROOT, "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import version_stamp
    folder = tempfile.mkdtemp(prefix="version-resource-")
    path = version_stamp.build(os.path.join(folder, "version_info.txt"),
                               exe_name=exe_name, product_name=product_name,
                               description=description, root=ROOT)
    return _version_resource(path)


class VersionResourceTest(unittest.TestCase):
    def test_the_qt_exe_carries_the_new_name_in_its_properties(self):
        info, table = _generated_version_resource("Mihbar4", QT_NEW, QT_NEW)
        self.assertEqual(table["ProductName"], QT_NEW)
        self.assertEqual(table["FileDescription"], QT_NEW)
        self.assertEqual(table["OriginalFilename"], "Mihbar4.exe")
        self.assertNotIn(OLD, " ".join(table.values()))

    def test_the_tk_exe_carries_the_new_name_in_its_properties(self):
        info, table = _generated_version_resource("Mihbar", NEW, NEW)
        self.assertEqual(table["ProductName"], NEW)
        self.assertEqual(table["OriginalFilename"], "Mihbar.exe")
        self.assertNotIn(OLD, " ".join(table.values()))

    def test_both_version_resources_say_the_shipped_version(self):
        # رقم في Explorer مختلف عن رقم البرنامج هو رقم بيغلط: الناس بتقول عليه
        # «الإصدار» وهو مش الإصدار اللي شغال.
        for exe, product in (("Mihbar4", "Mihbar 4"), ("Mihbar", "Mihbar")):
            info, table = _generated_version_resource(exe, product, product)
            self.assertEqual(table["FileVersion"], _app_version(), exe)
            self.assertEqual(table["ProductVersion"], _app_version(), exe)
            fixed = info["ffi"]
            self.assertEqual(tuple(fixed["filevers"][:3]),
                             tuple(int(part) for part in _app_version().split(".")),
                             exe)

    def test_every_spec_stamps_its_exe(self):
        for spec, exe, product in (("subflow_qt.spec", "brand.PRODUCT_NAME", 'brand.PRODUCT_NAME + " 4"'),
                                   ("subflow.spec", '"Mihbar"', "brand.PRODUCT_NAME")):
            body = _read(spec)
            self.assertIn("name=%s" % exe, body, spec)
            # الستامپ من المولّد، بالأسماء الجديدة، ومفيش ملف مورد مكتوب بالإيد.
            self.assertIn("version_stamp.build(", body, spec)
            self.assertIn("exe_name=%s" % exe, body, spec)
            self.assertIn("product_name=%s" % product, body, spec)
            self.assertIn("version=VERSION_FILE", body, spec)
            self.assertIn("name=%s, upx=False" % exe, body, spec)
            stamped = body.replace("version_info_qt.txt", "").replace("version_info_tk.txt", "")
            self.assertNotIn('version_info.txt"', stamped, spec)


class PrintedNameTest(unittest.TestCase):
    """الاسم اللي الشخص بيقراه في ملفات الدفعة والترجمة.

    مش grep على الكلمة في الشجرة: فيه مسارات ومفاتيح لازم تفضل باسمها القديم،
    والفحص ده بيسيبها ويقيس الجُمل اللي بتتطبع بس.
    """

    def test_no_script_prints_the_old_name(self):
        """A file the check can read nothing from fails, instead of passing quietly."""
        for name in PRINTED_FILES:
            lines = printed_text(_read(name))
            visible = [line for line in lines if line.strip()]
            self.assertTrue(visible,
                            "%s: the check read no printed line from it, so passing on it "
                            "means nothing" % name)
            for line in lines:
                self.assertNotIn(OLD, line,
                                 "%s prints the old name: %r" % (name, line))

    def test_the_helper_keeps_a_sentence_and_drops_a_path(self):
        """حارس الحارس: لو المساعد شال الجملة كمان، الاختبار اللي فوق بيبقى أعمى."""
        sample = ('echo Close SubFlow and run setup.bat again.\r\n'
                  'echo   "%DEST%\\SubFlow.vbs"\r\n'
                  'REM SubFlow is mentioned here and is not printed\r\n')
        self.assertEqual(["Close SubFlow and run setup.bat again.", ""],
                         printed_text(sample))

    def test_the_helper_scans_an_at_echo_and_keeps_a_name_with_a_slash(self):
        """`@` does not stop a line printing, and a slash alone does not make a path."""
        sample = ('@echo off\r\n'
                  '@echo Close SubFlow and try again.\r\n'
                  'echo Mihbar/SubFlow is what it is called\r\n'
                  'echo "%LOCALAPPDATA%\\SubFlow\\output"\r\n')
        self.assertEqual(["Close SubFlow and try again.",
                          "Mihbar/SubFlow is what it is called",
                          ""],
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
        self.assertIn('LEGACY_ASSET_NAMES = ("SubFlow4_Setup_v%s.exe", "Mihbar4_Setup_v%s.exe")',
                      _read("subflow_update.py"))
        self.assertIn('Delete "$DESKTOP\\SubFlow.lnk"', _read("installer.nsi"))


class TheNameIsReadNotAssumed(unittest.TestCase):
    """السكربتات بتقرا الاسم من brand، ولازم تفشل بصوت عالي لو ما جابتوش.

    الاختبار بيشغّل الأمر اللي السكربت بيشغّله، مش بيدوّر على كلمة APPNAME:
    لو الأمر بقى بيرجّع فاضي أو وقع، التست بتحمر. والبوابة اللي بتوقف السكربت
    لازم تكون قبل أول استخدام للاسم.
    """

    LOOKUP = 'python -c "import brand; print(brand.PRODUCT_NAME)"'
    SCRIPTS = {
        "setup.bat": "CreateShortcut",
        "fix-console-shortcut.bat": "CreateShortcut",
        "build_exe.bat": "makensis /D",
    }

    def _python(self):
        import sys
        return sys.executable

    def test_the_command_each_script_runs_prints_the_name(self):
        import brand
        for name in self.SCRIPTS:
            body = _read(name)
            self.assertIn(self.LOOKUP, body, name + " does not read the name from brand")
            out = subprocess.run([self._python(), "-c",
                                  "import brand; print(brand.PRODUCT_NAME)"],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(0, out.returncode,
                             name + ": the name lookup fails: " + out.stderr[-200:])
            printed = out.stdout.strip()
            self.assertTrue(printed, name + ": the name lookup prints nothing")
            self.assertEqual(brand.PRODUCT_NAME, printed, name + ": wrong name")

    def test_an_empty_name_stops_the_script_before_it_creates_anything(self):
        # الضمانة مش "بوابة واحدة" - الضمانة إن كل مكان بيبني اسم اختصار أو
        # بيسلّم الاسم لـmakensis بيجي بعد قراءة وفحص. سكربت فيه مسارين
        # (usevbs وfound) محتاج الاتنين محميين، ومفيش عدّ للبوابات.
        for name, first_use in self.SCRIPTS.items():
            lines = _read(name).splitlines()
            guard = [i for i, line in enumerate(lines)
                     if line.strip().lower().startswith("if not defined appname")]
            self.assertTrue(guard, name + " has no empty-name guard")
            window = "\n".join(lines[guard[0]:guard[0] + 6]).lower()
            self.assertIn("exit /b 1", window, name + ": the guard does not fail")
            self.assertIn("error", window, name + ": the guard says nothing")
            uses = [i for i, line in enumerate(lines) if first_use in line]
            self.assertTrue(uses, name + " never uses the name")
            for use in uses:
                self.assertTrue(any(g < use for g in guard),
                                "%s uses the name at line %d before checking it"
                                % (name, use + 1))

    def test_no_text_attribute_covers_a_file_with_nuls(self):
        # ملف UTF-16 فيه NULs لو اتعلن text، git بيحوّله في الشغل ويقارنه
        # بالـblob، فالملف بيفضل "متعدّل" للأبد. -text بيسيب البايتات.
        import fnmatch
        rules = []
        for line in _read(".gitattributes").splitlines():
            line = line.split("#")[0].strip()
            if not line:
                continue
            pattern, _, attrs = line.partition(" ")
            rules.append((pattern, attrs.split()))
        for path in sorted(os.listdir(ROOT)):
            full = os.path.join(ROOT, path)
            if not os.path.isfile(full):
                continue
            with io.open(full, "rb") as handle:
                if b"\x00" not in handle.read():
                    continue
            for pattern, attrs in rules:
                if fnmatch.fnmatch(path, pattern):
                    self.assertIn("-text", attrs,
                                  "%s carries NULs but %s declares it text" % (path, pattern))


class EveryGenerationIsCleanedUp(unittest.TestCase):
    """الاختصار اللي بيشاور على exe اتمسح بيفتح ولا حاجة.

    الاختصارات بتتشال عند التركيب مش عند إزالة التثبيت بس: الترقية فوق نسخة
    قديمة لازم تسيب اختصار واحد شغال، بالاسم الحالي. والباتشات محتاجة نهايات
    سطور ويندوز: cmd بيتكسر عند الـgoto لو الملف بقى LF.
    """

    PRIOR = ("SubFlow", "Mihbar")

    def test_every_installer_removes_the_earlier_generations_at_install(self):
        # كل مثبّت بيشيل أجياله: التك بيسمّي "SubFlow" و"Mihbar"، والـQt
        # بيسمّيهم " 4" لأن نسخته اتسمّت كده.
        for name, suffix in (("installer.nsi", ""),
                             ("installer_qt.nsi", " 4"),
                             ("installer_qt.iss", " 4")):
            body = _read(name)
            install = body.split('Section "Uninstall"')[0]
            for generation in self.PRIOR:
                folders = ("{autodesktop}", "{autoprograms}") if "{autoprograms}" in body \
                    else ("$DESKTOP", "$SMPROGRAMS")
                for where in folders:
                    wanted = where + "\\" + generation + suffix + ".lnk"
                    self.assertIn(wanted, install,
                                  "%s does not remove %s at install" % (name, wanted))

    def test_the_legacy_build_passes_the_name_the_installer_requires(self):
        body = _read("build_exe.bat")
        for line in body.splitlines():
            if line.strip().startswith("makensis"):
                self.assertIn("/DPRODUCTNAME=", line,
                              "build_exe.bat calls makensis without the name: " + line)

    def test_source_setup_creates_only_the_current_name(self):
        for name in ("setup.bat", "fix-console-shortcut.bat"):
            body = _read(name)
            self.assertNotIn("Mihbar.lnk", body,
                             "%s still creates the old shortcut" % name)
            self.assertIn("APPNAME", body,
                          "%s does not read the name it creates" % name)

    def test_the_batch_files_keep_their_windows_line_endings(self):
        import glob
        pinned = _read(".gitattributes")
        for pattern in ("*.bat", "*.nsi", "*.iss", "*.vbs"):
            self.assertIn(pattern, pinned, "the endings are not pinned for " + pattern)
        for path in sorted(glob.glob(os.path.join(ROOT, "*.bat"))):
            raw = io.open(path, "rb").read()
            bare = raw.replace(b"\r\n", b"").count(b"\n")
            self.assertEqual(0, bare,
                             "%s has %d line(s) without a carriage return"
                             % (os.path.basename(path), bare))


class InstallerNameTest(unittest.TestCase):
    def test_the_inno_installer_names_the_new_product(self):
        body = _read("installer_qt.iss")
        self.assertIn("AppName={#ProductName} 4", body)
        self.assertIn("DefaultGroupName={#ProductName} 4", body)
        self.assertIn('Name: "{autoprograms}\\{#ProductName} 4"', body)
        self.assertIn('Name: "{autodesktop}\\{#ProductName} 4"', body)
        self.assertIn("UninstallDisplayIcon={app}\\{#ProductName}.exe", body)
        # ملف التسطيب نفسه: أول حاجة الشخص بيشوفها قبل ما ينزّل
        self.assertIn("OutputBaseFilename={#ProductName}_Setup_v{#MyAppVersion}", body)
        self.assertIn('Source: "dist\\{#ProductName}\\*"', body)
        self.assertIn("{cm:LaunchProgram,{#ProductName} 4}", body)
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
        self.assertIn('!define APPNAME "${PRODUCTNAME} 4"', qt)
        self.assertIn('!define EXENAME "Mihbar4.exe"', qt)
        self.assertIn('File /r "dist\\Mihbar4\\*.*"', qt)
        tk = _read("installer.nsi")
        self.assertIn("${PRODUCTNAME}", tk)
        self.assertIn('MUI_FINISHPAGE_RUN "$INSTDIR\\Mihbar.exe"', tk)
        self.assertIn('File /r "dist\\Mihbar\\*.*"', tk)
        self.assertIn('CreateShortcut "$DESKTOP\\${APPNAME}.lnk"', tk)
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
        self.assertIn("dist/*_Setup_*.exe", body)
        self.assertIn("dist/installer_version.txt", body)
        # والنشر بيطلب الاسمين بالظبط للنسخة اللي بينشرها، مش أي ملف لقيَه
        publish = workflow_step_script(
            _read(os.path.join(".github", "workflows", "publish-installer.yml")),
            "The artifact carries both names, for this exact version")
        self.assertIn('new_name="Sardoon_Setup_v${version}.exe"', publish)
        self.assertIn('old_name="SubFlow4_Setup_v${version}.exe"', publish)
        self.assertIn('cmp -s "$new" "$old"', publish)
        self.assertNotIn("Setup_v*", publish)

    def test_the_ci_installs_and_runs_the_renamed_exe(self):
        body = _read(os.path.join(".github", "workflows", "build-windows.yml"))
        self.assertIn("dist\\Sardoon\\Sardoon.exe", body)
        self.assertIn("'Programs\\Sardoon\\Sardoon.exe'", body)
        self.assertIn("path: dist/%s/**" % brand.PRODUCT_NAME, body)


class IdentityStaysTest(unittest.TestCase):
    """اللي ما بيتغيرش: هوية التسطيب القايم، ومسارات بيانات المستخدم."""

    def test_the_installer_identity_is_unchanged(self):
        """الـAppId والـmutex هما اللي بيتعرف بيهم على النسخة الموجودة.

        فولدر التسطيب اتغيّر للاسم الجديد، فالضمانة اللي كان بيعملها انتقلت:
        النسخة الموجودة بتفضل في فولدرها (InitializeWizard) - لو السطر ده اتشال،
        الترقية بقت تسطيبة تانية جنب القديمة، والقديم بيفضل بـexe واختصارات
        بيشاوروا على بعض.
        """
        body = _read("installer_qt.iss")
        self.assertIn("AppId={{9C1B4A2E-5D7F-4E3B-8A61-2F0C7D5B1E44}", body)
        self.assertIn("AppMutex=SubFlow4_Running_9C1B4A2E", body)
        self.assertIn(r"DefaultDirName={localappdata}\Programs\{#ProductName}", body)
        self.assertIn("procedure InitializeWizard();", body)
        for legacy in ("SubFlow4", "Mihbar4"):
            self.assertIn(r"DirExists(ExpandConstant('{localappdata}\Programs\%s'))" % legacy,
                          body, "the installer does not reuse an existing copy's folder")
        self.assertIn("WizardForm.DirEdit.Text := ExpandConstant('{localappdata}\Programs\SubFlow4')",
                      body, "an existing copy would be installed beside instead of over")


    def test_the_updater_accepts_the_new_asset_name_and_the_old_one(self):
        """الاسم الجديد هو اللي بيتنزّل، والقديم لسه مقبول.

        نسخة متسطّبة من قبل التغيير بتشغّل كود قديم بيدوّر على الاسم القديم بس.
        لو الإصدار نزل بالاسم الجديد لوحده، النسخة دي مش هتلاقي حاجة تنزّلها.
        """
        body = _read("subflow_update.py")
        self.assertIn('INSTALL_MUTEX = "SubFlow4_Running_9C1B4A2E"', body)
        self.assertIn('ASSET_NAME = "Sardoon_Setup_v%s.exe"', body)
        self.assertIn('LEGACY_ASSET_NAMES = ("SubFlow4_Setup_v%s.exe", "Mihbar4_Setup_v%s.exe")', body)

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
        # القيم مش شكل السطور: main قسّم الـverbs على منتجين، فالسطر الحرفي مش موجود
        # وهو مش اللي بيحمي الحاجة - اللي بيحميها إن الـverb والـlabel نفس القيمتين.
        import explorer_menu
        self.assertEqual(explorer_menu.VERB, "SubFlow")
        self.assertEqual(explorer_menu.product_verb("subflow4"), "SubFlow4")
        self.assertEqual(explorer_menu.LABEL, brand.say("Extract with {product}"))

    def test_the_interface_strings_carry_no_old_name(self):
        import json
        data = json.loads(_read("lang.json"))
        for lang, table in data.items():
            for key, value in table.items():
                self.assertNotIn(OLD, key, "%s: %s" % (lang, key))
                self.assertNotIn(OLD, str(value), "%s: %s" % (lang, key))
                self.assertNotIn("ساب فلو", str(value), "%s: %s" % (lang, key))


STEP = "The artifact carries both names, for this exact version"
VERSION_FILE = "installer_version.txt"
BUILT_FILE = "built_exe_version.txt"
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "publish-installer.yml")


def workflow_step_script(text, step_name):
    """The shell a step actually runs: its script when it calls one, else its block.

    The publish step bodies live in tools/publish_steps/ so that a rehearsal
    executes the same code the publish runs. Reading the YAML for a body now finds
    a call, not the code, and running the call's text is not possible - so the
    tests read the script the step calls, which is the thing that runs.
    """
    tools_dir = os.path.join(ROOT, "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import version_stamp
    if not version_stamp.step_block(text, step_name):
        raise AssertionError("the step %r is gone from %s" % (step_name, WORKFLOW))
    script = version_stamp.step_call(text, step_name)
    if not script:
        raise AssertionError(
            "the step %r still carries its body in the workflow, so the only way to "
            "run it is to copy its text, and a copy is not what runs" % (step_name,))
    with io.open(os.path.join(ROOT, script), encoding="utf-8") as handle:
        return handle.read()


def publish_step_script():
    with io.open(WORKFLOW, encoding="utf-8", newline="") as handle:
        return workflow_step_script(handle.read(), STEP)


def publish_shell():
    """The bash that can run the publish step, or "" when this machine has none.

    The step these cases replay runs on ubuntu-latest. On Windows `bash` on PATH is
    the WSL launcher, and with no distribution installed it answers "Windows
    Subsystem for Linux has no installed distributions" instead of running
    anything - which is a failure about the machine, not about the script. Git Bash
    is a real bash and the Windows runner ships one, so it is tried second.
    """
    candidates = []
    found = shutil.which("bash")
    if found:
        candidates.append(found)
    if os.name == "nt":
        candidates += [r"C:\Program Files\Git\bin\bash.exe",
                       r"C:\Program Files (x86)\Git\bin\bash.exe"]
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        try:
            probe = subprocess.run([path, "-c", "echo ok"], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, timeout=60)
        except Exception:
            continue
        if probe.returncode == 0 and b"ok" in probe.stdout:
            return path
    return ""


class ThePublishStepCarriesBothNames(unittest.TestCase):
    """الاسمين بيتنشروا، مش الجديد بس.

    الخطوة اللي بعد الفحص بتقسّم الملفات وترفعها. لو نشرت الاسم الجديد بس،
    فالوعد بأن نسخة متسطّبة قبل التغيير تلاقي تحديث بيتنفّذ بخطوة يدوية - وده
    مش وعد، ده احتمال. الاختبار بيشغّل الخطوة نفسها بـgit مزيّف.
    """

    STEP_NAME = "Split into parts and push to the builds branch"

    def run_split(self, files):
        directory = tempfile.mkdtemp(prefix="publish-")
        self.addCleanup(shutil.rmtree, directory, True)
        # الـartifact بره مجلد التشغيل: الخطوة بتمسح كل حاجة في الـcwd (find
        # -exec rm -rf)، وده في الـworkflow بيبقى الـcheckout مش /tmp/artifact.
        artifact = tempfile.mkdtemp(prefix="artifact-")
        self.addCleanup(shutil.rmtree, artifact, True)
        for name, payload in files.items():
            with io.open(os.path.join(artifact, name), "wb") as handle:
                handle.write(payload)
        # مستودع حقيقي بدل git مزيّف: الخطوة بتعمل checkout وcommit وpush،
        # وgit مزيّف على PATH مش مضمون على ويندوز (bash هناك بيلاقي git بتاعه
        # الأول). فبنجهّز مستودع فاضي وremote بعيد، والخطوة بتشتغل زي ما هي.
        bare = tempfile.mkdtemp(prefix="bare-")
        self.addCleanup(shutil.rmtree, bare, True)
        subprocess.run(["git", "init", "--bare", "-q", bare], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        subprocess.run(["git", "init", "-q", directory], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        subprocess.run(["git", "-C", directory, "remote", "add", "origin", bare],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        script = os.path.join(directory, "split.sh")
        with io.open(script, "w", encoding="utf-8", newline="") as handle:
            with io.open(WORKFLOW, encoding="utf-8", newline="") as source:
                handle.write(workflow_step_script(source.read(), self.STEP_NAME))
        environ = dict(os.environ)
        environ["ARTIFACT_DIR"] = artifact
        environ["INSTALLER_NAME"] = "Sardoon_Setup_v4.0.0.exe"
        environ["INSTALLER_LEGACY_NAME"] = "SubFlow4_Setup_v4.0.0.exe"
        environ["RUN_ID"] = "158503293891"
        shell = publish_shell()
        if not shell:
            self.skipTest("no bash on this machine can run the publish step")
        result = subprocess.run([shell, script], cwd=directory, env=environ,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=120)
        produced = sorted(os.listdir(os.path.join(directory, "builds"))) \
            if os.path.isdir(os.path.join(directory, "builds")) else []
        return result.returncode, result.stdout.decode("utf-8", "replace"), produced

    def test_both_names_are_split_and_checksummed(self):
        code, out, produced = self.run_split({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v4.0.0.exe": b"installer bytes",
        })
        self.assertEqual(code, 0, out)
        self.assertTrue(any(n.startswith("part_new_") for n in produced),
                        "the new name was not split: %r" % (produced,))
        self.assertTrue(any(n.startswith("part_legacy_") for n in produced),
                        "the legacy name was not split: %r" % (produced,))
        self.assertIn("setup.sha256", produced)

    def test_publishing_one_name_alone_is_refused(self):
        code, out, produced = self.run_split({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
        })
        self.assertNotEqual(code, 0, out)
        self.assertIn("Refusing to publish", out)
        self.assertIn("SubFlow4_Setup_v4.0.0.exe", out)


class PublishSelectionTest(unittest.TestCase):
    """Runs the publish step's own shell against a fake artifact directory.

    Both names are pinned to the version being published, and the version comes from
    the commit the published run built. These cases execute the workflow's script
    itself, not a copy of its logic: the version is the only thing the test supplies,
    through PUBLISH_VERSION, exactly as the step before it does.
    """

    VERSION = "4.0.0"

    def run_step(self, files, version=VERSION, built=None):
        directory = tempfile.mkdtemp(prefix="artifact-")
        self.addCleanup(shutil.rmtree, directory, True)
        files = dict(files)
        if version is not None:
            files[VERSION_FILE] = version.encode("ascii")
        if built is not False:
            if built is None:
                built = (version or self.VERSION) + ".0"
            files[BUILT_FILE] = built.encode("ascii")
        for name, payload in files.items():
            with io.open(os.path.join(directory, name), "wb") as handle:
                handle.write(payload)
        script = os.path.join(directory, "step.sh")
        with io.open(script, "w", encoding="utf-8", newline="") as handle:
            handle.write(publish_step_script())
        environ = dict(os.environ)
        environ["ARTIFACT_DIR"] = directory
        environ["GITHUB_ENV"] = os.path.join(directory, "env")
        environ.pop("PUBLISH_VERSION", None)
        shell = publish_shell()
        if not shell:
            self.skipTest("no bash on this machine can run the publish step; "
                          "it runs on ubuntu-latest, and Windows' `bash` is the WSL "
                          "launcher unless a distribution is installed")
        result = subprocess.run(
            [shell, script], cwd=directory, env=environ,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
        )
        return result.returncode, result.stdout.decode("utf-8", "replace")

    def test_the_exe_carrying_another_version_is_refused_and_both_are_named(self):
        code, out = self.run_step({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v4.0.0.exe": b"installer bytes",
        }, built="4.0.1.0")
        self.assertNotEqual(code, 0, out)
        self.assertIn("4.0.1.0", out, "the version read from the exe is not named")
        self.assertIn("4.0.0", out, "the recorded version is not named")
        self.assertIn("Refusing to publish", out)

    def test_an_artifact_with_no_exe_version_is_refused(self):
        code, out = self.run_step({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v4.0.0.exe": b"installer bytes",
        }, built=False)
        self.assertNotEqual(code, 0, out)
        self.assertIn(BUILT_FILE, out)
        self.assertIn("Refusing to publish", out)

    def test_an_empty_exe_version_is_refused(self):
        code, out = self.run_step({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v4.0.0.exe": b"installer bytes",
        }, built="")
        self.assertNotEqual(code, 0, out)
        self.assertIn("Refusing to publish", out)

    def test_the_pair_for_this_version_passes(self):
        code, out = self.run_step({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v4.0.0.exe": b"installer bytes",
        })
        self.assertEqual(code, 0, out)
        self.assertIn("same_bytes=true", out)

    def test_another_version_beside_it_does_not_interfere(self):
        code, out = self.run_step({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v4.0.0.exe": b"installer bytes",
            "Sardoon_Setup_v3.9.0.exe": b"older bytes",
            "SubFlow4_Setup_v3.9.0.exe": b"older bytes",
        })
        self.assertEqual(code, 0, out)
        self.assertIn("same_bytes=true", out)

    def test_the_missing_legacy_name_fails_as_itself(self):
        code, out = self.run_step({"Sardoon_Setup_v4.0.0.exe": b"installer bytes"})
        self.assertEqual(code, 1, out)
        self.assertIn("no SubFlow4_Setup_v4.0.0.exe", out)

    def test_the_missing_new_name_fails_as_itself(self):
        code, out = self.run_step({"SubFlow4_Setup_v4.0.0.exe": b"installer bytes"})
        self.assertEqual(code, 1, out)
        self.assertIn("no Sardoon_Setup_v4.0.0.exe", out)

    def test_a_stale_file_from_an_earlier_build_does_not_stand_in(self):
        # The trap a first-match selection fell into: one file under the old name is
        # there, it is not this version's, and it would have been compared, matched,
        # and published as if it were the twin.
        code, out = self.run_step({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v3.9.0.exe": b"installer bytes",
        })
        self.assertEqual(code, 1, out)
        self.assertIn("no SubFlow4_Setup_v4.0.0.exe", out)

    def test_another_version_pair_that_is_internally_consistent_still_fails(self):
        # The stale-alias case: v3.9.0 is a perfect pair, equal to itself, and it is not
        # the version being published. An equality check alone would pass it.
        code, out = self.run_step({
            "Sardoon_Setup_v3.9.0.exe": b"older bytes",
            "SubFlow4_Setup_v3.9.0.exe": b"older bytes",
        })
        self.assertEqual(code, 1, out)
        self.assertIn("no Sardoon_Setup_v4.0.0.exe", out)
        self.assertIn("no SubFlow4_Setup_v4.0.0.exe", out)

    def test_different_bytes_fail(self):
        code, out = self.run_step({
            "Sardoon_Setup_v4.0.0.exe": b"installer bytes",
            "SubFlow4_Setup_v4.0.0.exe": b"other bytes",
        })
        self.assertEqual(code, 1, out)
        self.assertIn("not the same bytes", out)

    def test_a_missing_version_file_fails_rather_than_guessing(self):
        code, out = self.run_step({"Sardoon_Setup_v4.0.0.exe": b"installer bytes"}, version=None)
        self.assertEqual(code, 1, out)
        self.assertIn("no installer_version.txt", out)

    def test_a_version_file_that_is_not_x_y_z_fails(self):
        code, out = self.run_step({"Sardoon_Setup_v4.0.0.exe": b"installer bytes"}, version="4.0")
        self.assertEqual(code, 1, out)
        self.assertIn("does not hold a stable X.Y.Z version", out)

    def test_the_version_file_decides_not_the_file_names(self):
        code, out = self.run_step({
            "Sardoon_Setup_v3.9.0.exe": b"older bytes",
            "SubFlow4_Setup_v3.9.0.exe": b"older bytes",
        })
        self.assertEqual(code, 1, out)
        self.assertIn("Sardoon_Setup_v4.0.0.exe", out)

    def test_both_names_come_from_the_version_and_nothing_is_globbed(self):
        # Belt and braces on top of the cases above: no pattern anywhere in the step,
        # and the two names built from the one version rather than from the directory.
        script = publish_step_script()
        self.assertNotIn("Setup_v*", script)
        self.assertNotIn("head -1", script)
        self.assertNotIn(" ls ", script)
        self.assertIn('new_name="Sardoon_Setup_v${version}.exe"', script)
        self.assertIn('old_name="SubFlow4_Setup_v${version}.exe"', script)

    def test_the_version_comes_from_the_builds_own_file(self):
        """Deleting the version file, or its producer, fails this, not just the cases."""
        script = publish_step_script()
        self.assertIn('version_file="$artifact/installer_version.txt"', script)
        self.assertIn('[ ! -f "$version_file" ]', script)
        self.assertIn("version=$(tr -d", script)
        for forbidden in ("gh api", "head_sha", "git fetch", "git show", "ls "):
            self.assertNotIn(forbidden, script)
        build = _read(os.path.join(".github", "workflows", "build-windows.yml"))
        self.assertIn('Set-Content -LiteralPath "dist\\installer_version.txt"', build)
        self.assertIn("-Value $env:APP_VERSION", build)
        self.assertIn("dist/installer_version.txt", build)

if __name__ == "__main__":
    unittest.main(verbosity=2)
