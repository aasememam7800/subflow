# -*- coding: utf-8 -*-
"""التثبيت من ملف مثبّت بالإصدار والبصمة، مش `pip install <اسم>` الحر.

الباب اللي العيب بييجي منه في كل اختبار هنا مكتوب في الـdocstring بتاعه:
نافذة أول تشغيل (firstrun._pip_install)، أو setup.bat اللي بينده
`bootstrap.py`، أو التركيب نفسه (قايمة setup.bat وuninstall.bat).

اللي كان بيحصل: firstrun.py كان بينده `pip install <اسم الحزمة>` وbootstrap.py
كان بينده `pip install --upgrade <اسم>`، فالإصدار اللي الشخص بياخده هو اللي
PyPI بيرجّعه في الدقيقة دي، ومفيش حاجة بتقارن الملفات اللي بتنزل باللي
البرنامج اتجرب عليه. الاختبارات دي بتفشل على الكود القديم وبتعدّي على الجديد.
"""
import ast
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PIN_FILE = "requirements-win-py311.txt"
HASH_LINE = re.compile(r"^--hash=sha256:([0-9a-f]{64})$")
REQUIREMENT_LINE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\]+)\s*\\?$")


def read(name):
    with io.open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as handle:
        return handle.read()


def normalise(name):
    """PEP 503: arabic_reshaper وarabic-reshaper اسم واحد."""
    return re.sub(r"[-_.]+", "-", name).lower()


def pins():
    """{name: version} من ملف التثبيت، مع بصماته: {name: [hash, ...]}."""
    versions, hashes = {}, {}
    current = None
    for raw in read(PIN_FILE).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        found = HASH_LINE.match(line)
        if found:
            hashes.setdefault(current, []).append(found.group(1))
            continue
        found = REQUIREMENT_LINE.match(line)
        if not found:
            raise AssertionError("%s has a line that is neither a pin nor a hash: %r"
                                 % (PIN_FILE, raw))
        current = normalise(found.group(1))
        versions[current] = found.group(2)
    return versions, hashes


def requirements_txt():
    """{name: version} من requirements.txt، بلا تعليقات ولا -r."""
    found = {}
    for raw in read("requirements.txt").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)$", line)
        if match:
            found[normalise(match.group(1))] = match.group(2)
    return found


def pip_commands_in(name):
    """كل قايمة نصية في ملف بتذكر pip: [(line, [elements])]."""
    tree = ast.parse(read(name), name)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.List, ast.Tuple)):
            continue
        items = []
        for element in node.elts:
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                items.append(element.value)
            else:
                items.append("")
        if "pip" in items:
            found.append((node.lineno, items))
    return found


class PinFileTest(unittest.TestCase):
    def test_every_requirement_carries_a_version_and_a_hash(self):
        """الباب: الملف اللي pip بيتشغّل عليه في أول تشغيل.

        --require-hashes بيرفض أي سطر من غير بصمة، فالسطر من غير بصمة في
        الملف معناه إما تثبيت بيفشل أو (أسوأ) بصمة بتتشال من غير ما حد ياخد
        باله. الاتنين مرفوضين هنا.
        """
        versions, hashes = pins()
        self.assertGreater(len(versions), len(read("requirements.txt").splitlines()) // 2,
                           "the pin file looks empty")
        for name in sorted(versions):
            self.assertIn(name, hashes, "%s is pinned without a hash" % name)
            for digest in hashes[name]:
                self.assertEqual(len(digest), 64)
        self.assertNotIn(None, hashes, "a hash line stands before any requirement")

    def test_the_pin_file_is_the_versions_requirements_txt_names(self):
        """الإصدارين ما يختلفوش: requirements.txt بيقول البرنامج بيعتمد على إيه،
        وملف التثبيت بيقول اللي بينزل فعلًا. لو اختلفوا، واحد منهم بيكدب."""
        pinned, _hashes = pins()
        named = requirements_txt()
        import firstrun
        top = {normalise(package) for _module, package, _needed in firstrun.REQUIRED}
        self.assertTrue(top, "firstrun.REQUIRED is empty")
        for package in sorted(top):
            self.assertIn(package, named, "requirements.txt does not name " + package)
            self.assertIn(package, pinned, PIN_FILE + " does not pin " + package)
            self.assertEqual(pinned[package], named[package],
                             "%s is %s in requirements.txt and %s in %s"
                             % (package, named[package], pinned[package], PIN_FILE))

    def test_the_build_tools_are_not_installed_on_a_persons_machine(self):
        """pyinstaller وpip بيبنوا البرنامج، مش حاجة الشخص بيثبتها.

        لو دخلوا الملف، أول تشغيل بيحطهم في بايثون الشخص.
        """
        pinned, _hashes = pins()
        for build_only in ("pyinstaller", "pip"):
            self.assertNotIn(build_only, pinned,
                             "%s is a build tool and belongs in requirements-build.txt"
                             % build_only)

    def test_every_package_the_app_installs_is_in_the_pin_file(self):
        """أي حزمة في قايمة التثبيت لازم تكون مثبّتة في الملف، وإلا
        --require-hashes بيرفضها والتركيب بيقف عندها."""
        pinned, _hashes = pins()
        import firstrun
        import bootstrap
        wanted = {normalise(package) for _module, package, _needed in firstrun.REQUIRED}
        wanted |= {normalise(package) for _module, package in bootstrap.PACKAGES}
        missing = sorted(wanted - set(pinned))
        self.assertEqual([], missing, "not pinned: " + ", ".join(missing))


class FirstRunTest(unittest.TestCase):
    def test_the_first_run_window_installs_from_the_pin_file(self):
        """الباب: نافذة أول تشغيل (firstrun._pip_install)، اللي بينده عليها
        firstrun.run لما في حزمة ناقصة.

        الأمر المسجّل هنا هو اللي بيتنفّذ على جهاز الشخص. المطلوب منه:
        --require-hashes، والملف المثبّت، ومفيش اسم حزمة حر جواه.
        """
        import firstrun

        recorded = []

        class FakeProcess(object):
            returncode = 0

            def __init__(self):
                self.stdout = iter([b"Successfully installed\n"])

            def wait(self, timeout=None):
                return 0

            def kill(self):
                pass

        real_popen = firstrun.subprocess.Popen

        def fake_popen(command, **kwargs):
            recorded.append(list(command))
            return FakeProcess()

        firstrun.subprocess.Popen = fake_popen
        self.addCleanup(setattr, firstrun.subprocess, "Popen", real_popen)
        ok, _tail = firstrun._pip_install()

        self.assertTrue(ok, "the pinned install did not report success")
        self.assertEqual(1, len(recorded), "first run ran more than one pip command")
        command = recorded[0]
        self.assertIn("--require-hashes", command,
                      "the first-run install does not check hashes: %r" % (command,))
        self.assertIn("-r", command, "the first-run install names no requirement file")
        self.assertIn(firstrun.pinned_requirements(), command,
                      "the first-run install does not use the pin file: %r" % (command,))
        self.assertTrue(command[-1].endswith(PIN_FILE))
        for element in command:
            self.assertFalse(element in ("faster-whisper", "pysubs2", "fpdf2"),
                             "a bare package name reached pip: %r" % (command,))

    def test_first_run_says_it_cannot_install_when_the_pin_file_is_missing(self):
        """الباب: نفس النافذة، لكن الملف مش جانب البرنامج.

        السكوت هنا معناه رجوع لـ pip الحر. الأصح إنه يقول مش قادر.
        """
        import firstrun
        real = firstrun.pinned_requirements
        firstrun.pinned_requirements = lambda: ""
        self.addCleanup(setattr, firstrun, "pinned_requirements", real)
        self.assertEqual([], firstrun.install_command())
        ok, tail = firstrun._pip_install()
        self.assertFalse(ok)
        self.assertIn(PIN_FILE, tail)

    def test_firstrun_has_no_unpinned_pip_command_left(self):
        """حارس ضد الرجوع: مفيش قايمة pip في firstrun.py من غير --require-hashes.

        من غير الفحص ده، الـworker ممكن يرجع لـ pip install <اسم> والاختبار
        اللي فوق يفضل أخضر لأنه بيفحص دالة تانية.
        """
        commands = pip_commands_in("firstrun.py")
        self.assertTrue(commands, "firstrun.py runs no pip command at all")
        for line, items in commands:
            self.assertIn("--require-hashes", items,
                          "firstrun.py:%d builds a pip command without --require-hashes: %r"
                          % (line, items))
            self.assertIn("-r", items, "firstrun.py:%d names no requirement file" % line)


class BootstrapTest(unittest.TestCase):
    def run_packages_only(self, have, command_result=(0, "")):
        """بيشغّل `bootstrap.py --packages-only`، اللي setup.bat بينده، ويرجّع
        (كود الخروج, الأوامر اللي اتنفذت, اللي اتطبع)."""
        import bootstrap

        recorded = []
        real_run = bootstrap.run
        real_have = bootstrap.have_module
        real_log = bootstrap.LOG_PATH
        real_argv = sys.argv
        handle, log_path = tempfile.mkstemp()
        os.close(handle)

        def fake_run(command, timeout=1800):
            recorded.append(list(command))
            return command_result

        bootstrap.run = fake_run
        bootstrap.have_module = have
        bootstrap.LOG_PATH = log_path
        sys.argv = ["bootstrap.py", "--packages-only"]
        printed = io.StringIO()
        real_stdout = sys.stdout
        sys.stdout = printed
        try:
            code = bootstrap.main()
        finally:
            sys.stdout = real_stdout
            bootstrap.run = real_run
            bootstrap.have_module = real_have
            bootstrap.LOG_PATH = real_log
            sys.argv = real_argv
            try:
                os.remove(log_path)
            except OSError:
                pass
        return code, recorded, printed.getvalue()

    def test_setup_installs_the_pinned_set_with_hashes(self):
        """الباب: setup.bat بينده `bootstrap.py` على جهاز الشخص.

        فpdf ناقص هنا، والباقي موجود: الأمر اللي بيتنفّذ لازم يكون الملف
        المثبّت بـ--require-hashes، مش `pip install --upgrade fpdf2`.
        """
        code, recorded, text = self.run_packages_only(
            lambda module: module != "fpdf")
        self.assertGreaterEqual(len(recorded), 1, "nothing was installed at all")
        installs = [c for c in recorded if "install" in c]
        self.assertEqual(1, len(installs), "setup ran %d pip commands: %r"
                         % (len(installs), recorded))
        command = installs[0]
        self.assertIn("--require-hashes", command, "no hash check: %r" % (command,))
        self.assertIn("-r", command)
        self.assertIn(os.path.join(ROOT, PIN_FILE), command,
                      "bootstrap did not install from the pin file: %r" % (command,))
        self.assertNotIn("--upgrade", command,
                         "--upgrade on a pinned set is a different version, not a repair")
        self.assertIn("fpdf2", text, "the report does not name the package it repaired")

    def test_setup_says_it_cannot_install_when_the_pin_file_is_missing(self):
        """الباب: نفس النداء، والملف مش جانب bootstrap.py.

        القايمة الناقصة لازم تتقال بالاسم، والكود يرجع فشل — مش نص عدّى.
        """
        import bootstrap
        real = bootstrap.pinned_requirements
        bootstrap.pinned_requirements = lambda: ""
        try:
            code, recorded, text = self.run_packages_only(
                lambda module: module != "fpdf")
        finally:
            bootstrap.pinned_requirements = real
        self.assertEqual([], [c for c in recorded if "install" in c],
                         "it installed something without a pin file")
        self.assertIn(PIN_FILE, text)
        self.assertNotEqual(0, code, "a missing pin file is not a clean setup")

    def test_bootstrap_has_no_unpinned_pip_command_left(self):
        """حارس ضد الرجوع: مفيش قايمة pip في bootstrap.py من غير --require-hashes."""
        commands = pip_commands_in("bootstrap.py")
        self.assertTrue(commands, "bootstrap.py runs no pip command at all")
        for line, items in commands:
            self.assertIn("--require-hashes", items,
                          "bootstrap.py:%d builds a pip command without "
                          "--require-hashes: %r" % (line, items))
            self.assertIn("-r", items, "bootstrap.py:%d names no requirement file" % line)


def function_source(name, function):
    """مصدر دالة واحدة من ملف، من غير تشغيل الملف (engine.py محتاج tkinter)."""
    text = read(name)
    for node in ast.walk(ast.parse(text, name)):
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return ast.get_source_segment(text, node) or ""
    return ""


class RepairButtonTest(unittest.TestCase):
    """صفحة الفحص في واجهة Qt عندها زر تصلّح: engine.fix_missing.

    الباب: زر التصلّح، اللي بينده engine.fix_missing، اللي بينفّذ pip على جهاز
    الشخص. الفحص هنا على المصدر مش على التنفيذ، لأن استيراد engine بيسحب
    video_clean ومعاه tkinter، والملف ده ما بيعتمدش على واجهة.
    """

    def test_the_repair_button_installs_from_the_pin_file(self):
        """المصدر: fix_missing لازم ياخد الأمر من firstrun، مش يبنيه بنفسه."""
        source = function_source("engine.py", "fix_missing")
        self.assertTrue(source, "engine.py has no fix_missing")
        self.assertIn("install_command()", source,
                      "the repair button still builds its own pip command:\n" + source)
        self.assertNotIn('"-m", "pip"', source,
                         "the repair button still builds a pip command by hand:\n" + source)

    def test_no_hand_built_pip_command_is_left_in_engine(self):
        """حارس عام: أي قايمة في engine.py بتذكر pip لازم تكون مثبّتة.

        دلوقتي مفيش ولا واحدة، وده المطلوب: الأمر كله من firstrun.
        """
        self.assertEqual([], pip_commands_in("engine.py"),
                         "engine.py builds a pip command of its own")


class ShippedWithTheInstallTest(unittest.TestCase):
    def setup_lists(self):
        text = read("setup.bat")
        # نفس الشكل اللي tests/test_install.py بيقرا بيه: قوايم النسخ والتحقق
        # بس، مش مسح الملفات الزيادة (اللي بيقرا من "%DEST%\*.py").
        return [[name.strip() for name in item.split() if name.strip()]
                for item in re.findall(r"for %%F in \(([^)]*)\) do \(", text)]

    def test_the_installer_copies_the_pin_file_and_the_uninstaller_removes_it(self):
        """الباب: التركيب نفسه. ملف مش منسوخ = أول تشغيل على جهاز الشخص
        بيلاقي نفسه من غير الأمر اللي يثبت منه، والملف المنسوخ اللي مش
        بيتشال = مجلد تركيب مش فاضي بعد الإزالة."""
        lists = self.setup_lists()
        self.assertGreaterEqual(len(lists), 2)
        for files in lists:
            self.assertIn(PIN_FILE, files, "setup.bat does not copy " + PIN_FILE)
        match = re.search(r"for %%F in \(([^)]*)\) do", read("uninstall.bat"))
        self.assertIsNotNone(match)
        deleted = {name.strip() for name in match.group(1).split() if name.strip()}
        self.assertIn(PIN_FILE, deleted, "uninstall.bat does not delete " + PIN_FILE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
