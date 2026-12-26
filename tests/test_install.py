# -*- coding: utf-8 -*-
"""التركيب: setup.bat بينسخ اللي SubFlow4.bat بيشغّله، والمجلد المركّب بيفتح فعلاً.

الحاجة اللي وقعت قبل كده: setup.bat كان بينسخ SubFlow4.bat وبينسى subflow_qt_main.py،
فالنسخة المركّبة كانت بتفتح ولا حاجة، وتحت pythonw من غير أي رسالة.
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import check_release


def _read(name):
    with io.open(os.path.join(ROOT, name), encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _setup_bat_lists_from(text):
    """قوايم setup.bat من نص معيّن: (النسخ، التحقق)."""
    found = re.findall(r"for %%F in \(([^)]*)\) do \(", text)
    lists = []
    for item in found:
        lists.append([name.strip() for name in item.split() if name.strip()])
    return lists


def _setup_bat_lists():
    """قوايم setup.bat: (النسخ، التحقق)."""
    return _setup_bat_lists_from(_read("setup.bat"))


def _list_parity_problems(copied, verified):
    """اختلاف قايمة النسخ وقايمة التحقق، في الاتجاهين."""
    problems = []
    only_copied = sorted(set(copied) - set(verified))
    only_verified = sorted(set(verified) - set(copied))
    if only_copied:
        problems.append("copied but not verified: " + ", ".join(only_copied))
    if only_verified:
        problems.append("verified but not copied: " + ", ".join(only_verified))
    return problems


def _launcher_files():
    """كل ملف بيشغّله SubFlow4.bat."""
    text = _read("Sardoon.bat")
    return sorted(set(re.findall(r"([A-Za-z0-9_.]+\.py)", text)))


class InstallTest(unittest.TestCase):
    def test_setup_copies_every_file_the_launcher_runs(self):
        lists = _setup_bat_lists()
        self.assertGreaterEqual(len(lists), 2, "setup.bat should copy and then verify")
        for files in lists:
            for name in _launcher_files():
                self.assertIn(name, files, "setup.bat does not carry " + name)

    def test_the_copy_list_and_the_verification_list_are_the_same(self):
        """الملف اللي بيتنسخ لازم يكون في التحقق كمان، وإلا التركيب بيكدب.

        الحالة اللي وقعت: documents.py وtext_translate.py اتضافوا لقايمة النسخ
        وسابوا قايمة التحقق، فنسخة ناقصة بتقول «تم» وتقف على أول استيراد من غير
        أي رسالة. الاختبار القديم كان بيقارن النسخ بأونinstall بس.
        """
        lists = _setup_bat_lists()
        self.assertGreaterEqual(len(lists), 2)
        copied, verified = sorted(lists[0]), sorted(lists[1])
        self.assertEqual(copied, verified,
                         "copied but not verified: %s; verified but not copied: %s"
                         % (sorted(set(copied) - set(verified)),
                            sorted(set(verified) - set(copied))))

    def test_uninstall_deletes_what_setup_installs(self):
        """setup بينسخ ملف، uninstall لازم يشيله — وإلا التركيب القديم يفضل نصّه."""
        text = _read("uninstall.bat")
        match = re.search(r"for %%F in \(([^)]*)\) do \(", text)
        self.assertIsNotNone(match, "uninstall.bat has no delete list")
        deleted = {name.strip() for name in match.group(1).split() if name.strip()}
        # uninstall.bat بيشيل نفسه في آخر سطر، فمش لازم يكون في القايمة
        self_delete = {"uninstall.bat"}
        for files in _setup_bat_lists():
            for name in files:
                if name in self_delete:
                    continue
                self.assertIn(name, deleted, "uninstall.bat does not delete " + name)

    def test_uninstall_deletes_the_folder_the_event_log_key_lives_in(self):
        """المفتاح في %DEST%\\logs، مش في %DEST%، فحذف logs هو اللي بيشيله.

        الحقيقة دي هي اللي بتخلي الإزالة تغطيه. لو المفتاح اتنقل بره المجلد
        ده يوم، الاختبار ده بيفشل وبيقول ليه.
        """
        text = _read("uninstall.bat")
        delete = text[text.index(":delete_data"):text.index(":keep_data")]
        self.assertIn('rmdir /s /q "%DEST%\\logs"', delete)
        self.assertNotIn("events.key", text)

    def test_an_uninstall_that_deleted_the_data_names_what_is_left(self):
        """rmdir الفاضي بيفشل من غير ما يقول؛ الحالة دي لازم تتقال مش تختفي."""
        text = _read("uninstall.bat")
        after = text[text.index(":after_data"):]
        self.assertIn('if "%DELETED_DATA%"=="1" if exist "%DEST%"', after)
        self.assertIn("WARNING: these files are still in", after)
        # والاختيار بيتسجّل في الفرعين، وإلا الشرط فوق بيبقى مش متحدد
        delete = text[text.index(":delete_data"):text.index(":keep_data")]
        keep = text[text.index(":keep_data"):text.index(":after_data")]
        self.assertIn('set "DELETED_DATA=1"', delete)
        self.assertIn('set "DELETED_DATA=0"', keep)

    def test_setup_copies_every_python_module_in_the_tree(self):
        """أي موديول جديد في الجذر لازم يتنسخ ويتشال.

        الحاجة اللي وقعت قبل كده: report.py وtm.py وqc.py اتضافوا والمحرك
        بيستوردهم، وsetup.bat ما كانش بينسخهم — فالنسخة المركّبة كانت بتقف في
        أول استيراد من غير أي رسالة، وده اللي وقّع test_install على الـCI.
        """
        modules = sorted(name for name in os.listdir(ROOT)
                         if name.endswith(".py") and os.path.isfile(os.path.join(ROOT, name)))
        self.assertIn("qc.py", modules)
        # القايمتين: اللي بيتنسخ واللي بيتحقق منه. الملف اللي بيتنسخ وما بيتحققش
        # منه ممكن يغيب في نسخة ناقصة والتطبيق يقول «تم» وبعدها يقف على استيراد.
        for position, files in enumerate(_setup_bat_lists()):
            missing = [name for name in modules if name not in set(files)]
            self.assertEqual(missing, [],
                             "setup.bat list %d does not carry: %s"
                             % (position, ", ".join(missing)))

        text = _read("uninstall.bat")
        match = re.search(r"for %%F in \(([^)]*)\) do \(", text)
        self.assertIsNotNone(match, "uninstall.bat has no delete list")
        deleted = {name.strip() for name in match.group(1).split() if name.strip()}
        not_deleted = [name for name in modules if name not in deleted]
        self.assertEqual(not_deleted, [], "uninstall.bat does not delete: " + ", ".join(not_deleted))

    def test_the_copy_list_and_the_verify_list_carry_the_same_files(self):
        """قايمة النسخ وقايمة التحقق لازم يكونوا نفس الملفات بالظبط.

        الثغرة اللي كانت مفتوحة: الاختبارات بتقارن قايمة النسخ بالشجرة، وبتقارن
        ملفات المشغّل في القايمتين - لكن موديول جذري كان ممكن يتشال من قايمة
        التحقق لوحده ويفضل في النسخ، فالتركيب الناقص يعدّي التحقق بدل ما يقول
        MISSING، والـCI يفضل أخضر.
        """
        lists = _setup_bat_lists()
        self.assertGreaterEqual(len(lists), 2, "setup.bat should copy and then verify")
        first = lists[0]
        self.assertGreaterEqual(len(first), 40, "the copy list looks truncated")
        for index, block in enumerate(lists):
            self.assertGreaterEqual(len(block), 40, "list %d looks truncated" % index)
            self.assertEqual(_list_parity_problems(first, block), [],
                             "setup.bat block %d carries a different set of files" % index)

    def test_the_parity_check_catches_a_module_dropped_from_one_list_only(self):
        """التحقق من التحقق: لو موديول اتشال من قايمة واحدة بس، الفحص يمسكه.

        من غير ده، الاختبار اللي فوق ممكن يبقى أخضر على أي حال لأنه بيقارن
        القايمتين بنفس الكود اللي بيفشل.
        """
        lists = _setup_bat_lists()
        module = "project_translation_memory.py"
        self.assertIn(module, lists[0])
        self.assertIn(module, lists[1])
        copied = lists[0]
        verified = [name for name in lists[1] if name != module]
        self.assertEqual(_list_parity_problems(copied, verified),
                         ["copied but not verified: " + module])
        copied = [name for name in lists[0] if name != module]
        verified = lists[1]
        self.assertEqual(_list_parity_problems(copied, verified),
                         ["verified but not copied: " + module])
        self.assertEqual(_list_parity_problems(lists[0], lists[1]), [])

    def test_the_verify_step_compares_the_bytes_not_only_the_names(self):
        """الوجود مش كفاية: ملف صفر بايت أو نسخة قديمة بنفس الاسم بتعدّي الفحص.

        الفحص القديم كان `if exist` بس، فالملف اللي اتحطّ ناقص أو نسخة قديمة
        بنفس الاسم بيعدّي، والتطبيق بيفضل عطل من غير ما حد يقول حاجة.
        """
        text = _read("setup.bat")
        self.assertIn("EMPTY", text)
        self.assertIn("DIFFERENT", text)
        self.assertIn('"%%~zD"=="0"', text, "no zero-byte check on the installed file")
        self.assertIn('if not "%%~zS"=="%%~zD"', text,
                      "no size comparison against the package")
        # والمقارنة لازم توقف التركيب، مش تسجّل وتكمّل
        self.assertRegex(text, r"if defined BADCOPY[\s\S]{0,400}exit /b 1")

    def test_a_leftover_module_is_reported_and_never_deleted(self):
        """موديول زيادة بيتقال عليه بالاسم، ومش بيتشال من مجلد التركيب.

        المجلد ده هو نفسه مجلد بيانات التطبيق، فأي ملف جواه ممكن يكون بتاع
        المستخدم. التركيب مالوش حق يقرر إن ملف مش بتاعه ويحذفه.
        """
        text = _read("setup.bat")
        self.assertIn("LEFTOVER", text)
        start = text.index('for %%F in ("%DEST%\\*.py")')
        end = text.index("if defined LEFTOVER", start)
        block = text[start:end]
        self.assertIn('>> "%INSTLOG%"', block,
                      "a leftover is not written to the install log")
        for danger in ("del ", "erase ", "rmdir", " rd /", "move "):
            self.assertNotIn(danger, block.lower(),
                             "the leftover pass must not touch the file: " + danger)

    def test_check_release_requires_what_the_launcher_runs(self):
        for name in _launcher_files():
            self.assertIn(name, check_release.REQUIRED, "check_release does not require " + name)
        for name in ("engine.py", "diag.py"):
            self.assertIn(name, check_release.REQUIRED)

    def test_the_installed_folder_can_start_the_qt_app(self):
        """بنعمل التركيب بنفس قايمة setup.bat في مجلد مؤقت، وبنشغّل النسخة المركّبة."""
        dest = tempfile.mkdtemp()
        for files in _setup_bat_lists()[:1]:
            for name in files:
                source = os.path.join(ROOT, name)
                self.assertTrue(os.path.exists(source), "missing in the tree: " + name)
                shutil.copy2(source, os.path.join(dest, name))
        shutil.copytree(os.path.join(ROOT, "subflow_qt"), os.path.join(dest, "subflow_qt"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        home = tempfile.mkdtemp()
        env = dict(os.environ)
        env.update({"QT_QPA_PLATFORM": "offscreen", "LOCALAPPDATA": home,
                    "PYTHONPATH": os.path.join(ROOT, "stubs")})
        child = subprocess.Popen([sys.executable, "subflow_qt_main.py"], cwd=dest, env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            child.kill()                      # واجهة شغالة: ده هو المطلوب
            child.wait(timeout=10)
        import brand
        logs = os.path.join(home, brand.PRODUCT_NAME, "logs")
        text = ""
        if os.path.isdir(logs):
            for name in sorted(os.listdir(logs)):
                # مجلد logs بقى فيه مجلد جلسة لكل تشغيل (سجل الأحداث)، فبنقرا
                # الملفات بس: اللي بيثبت إن النسخة اشتغلت هو اللوج نفسه.
                if not os.path.isfile(os.path.join(logs, name)):
                    continue
                with io.open(os.path.join(logs, name), encoding="utf-8", errors="replace") as handle:
                    text += handle.read()
        # الفشل لازم يقول السبب: مخرجات العملية نفسها، ومكان اللوج اللي اتقرا،
        # مش "مفيش لوج" - الرسالة دي سابت سبب مجهول مرة قبل كده.
        output = ""
        try:
            output = (child.stdout.read() or "")[-600:] if child.stdout else ""
        except Exception:
            output = ""
        self.assertIn("starting on engine", text,
                      "the installed copy did not start. log dir %r, log text %r, output %r"
                      % (logs, text[-300:], output))


if __name__ == "__main__":
    unittest.main()
