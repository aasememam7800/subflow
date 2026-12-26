# -*- coding: utf-8 -*-
"""فحص الترقية: اللقط قبل الترقية، والتأكد بعدها.

الفحص ده هو النص اللي بيتأكد إن الترقية فوق نسخة مسطّبة عملت الصح: اختصارات
النسخة القديمة راحت، اختصار النسخة الجديدة موجود، والملفات اللي كتبتها النسخة
القديمة لسه زي ما هي.

بيتشغّل هنا على مجلدات مؤقتة بدل ويندوز: الاختصار ملف، فالمجلد المؤقت يكفي
لاختبار المنطق. اللي مش بيتختبر هنا هو التسطيب الحقيقي نفسه.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import brand

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "check_upgrade.py")


def run(*args):
    return subprocess.self.call([sys.executable, TOOL] + list(args),
                          capture_output=True, text=True)



def _workflow_steps(body):
    """(name, script) for every step that has both, in file order."""
    import re as _re
    steps = []
    pattern = _re.compile(r"^      - name: (?P<name>.+?)\n(?P<body>(?:        .*\n|\n)*)", _re.M)
    for match in pattern.finditer(body):
        script = "\n".join(line for line in match.group("body").splitlines()
                           if line.strip())
        steps.append((match.group("name").strip(), script))
    return steps


class UpgradeCheckTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.desktop = self.path("Desktop")
        self.programs = self.path("Programs")
        self.data = self.path("SubFlow")
        os.makedirs(self.desktop)
        os.makedirs(self.programs)
        os.makedirs(os.path.join(self.data, "output"))
        self.settings = self.path("SubFlow", "settings.json")
        self.output = self.path("SubFlow", "output", "probe.srt")
        self.old_desktop = self.path("Desktop", "SubFlow 4.lnk")
        self.old_start = self.path("Programs", "SubFlow 4.lnk")
        self.new_start = self.path("Programs", brand.PRODUCT_NAME + " 4.lnk")
        self.before = self.path("before.json")
        # الاختصار الجديد بيشاور على الـexe المثبّت: الهدف ده موجود، فالحالة
        # السليمة سليمة فعلًا والاختبارات اللي عايزة هدف ضايع بتغيّره.
        self.new_exe = self.path("installed-app", brand.PRODUCT_NAME + ".exe")
        self.write(self.new_exe, "exe")
        self.module = self.load(target=self.new_exe)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def write(self, path, body):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)

    def load(self, target=None):
        """The checker with its one platform seam replaced.

        `shortcut_target` reads a Windows shortcut through the shell object; on
        anything else it returns "" and says so. Every assertion about a shortcut
        goes through that seam, so the tests replace it here instead of pretending
        a plain file on Linux is a shortcut.
        """
        spec = importlib.util.spec_from_file_location("check_upgrade_%d" % id(self), TOOL)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if target is not None:
            module.shortcut_target = lambda path: target
        return module

    def call(self, *args):
        """Run the checker in this process, so the seam above is in force."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.module.main(list(args))
        result = type("Result", (), {})()
        result.returncode, result.stdout, result.stderr = code, out.getvalue(), err.getvalue()
        return result

    def record(self):
        return self.call("record", "--before", self.before,
                   "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                   "--new-shortcut", self.new_start,
                   "--data", self.settings, "--data", self.output)

    def install_old(self):
        self.write(self.old_desktop, "shortcut")
        self.write(self.old_start, "shortcut")
        self.write(self.settings, '{"update_check_enabled": false}')
        self.write(self.output, "1\n00:00:01,000 --> 00:00:02,000\nhello\n")

    def test_a_good_upgrade_passes(self):
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_surviving_old_shortcut_fails_and_names_it(self):
        # ده بالظبط العيب اللي النهارده: الاختصار القديم بيفضل بيشاور على exe اتشال
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before)
        self.assertEqual(1, result.returncode)
        self.assertIn(self.old_desktop, result.stderr)
        self.assertIn(self.old_start, result.stderr)

    def test_a_missing_new_shortcut_fails_and_names_it(self):
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        result = self.call("verify", "--before", self.before)
        self.assertEqual(1, result.returncode)
        self.assertIn(self.new_start, result.stderr)

    def test_a_deleted_data_file_fails_and_names_it(self):
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        os.remove(self.output)
        result = self.call("verify", "--before", self.before)
        self.assertEqual(1, result.returncode)
        self.assertIn(self.output, result.stderr)

    def test_a_rewritten_settings_file_fails_even_though_it_still_exists(self):
        """الملف اللي بيتحوّل لشكل جديد بيفضل موجود وبيضيّع الإعداد.

        الوجود لوحده مش دليل، فبنقارن المحتوى.
        """
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        self.write(self.settings, '{"update_check_enabled": true}')
        result = self.call("verify", "--before", self.before)
        self.assertEqual(1, result.returncode)
        self.assertIn(self.settings, result.stderr)

    def test_a_file_the_new_build_does_not_ship_is_a_leftover(self):
        """الملف اللي النسخة القديمة حطته والجديدة ما بتنزّلوش: Setup سابه، مش استبدلته.

        الـexe القديم هو الحالة اللي بتهم - ده اللي الاختصار القديم بيشاور عليه -
        بس أي موديول قديم بيعدّ بنفس القاعدة.
        """
        installed = self.path("Programs", "SubFlow4")
        shipped = self.path("dist", "Mihbar4")
        self.write(os.path.join(installed, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(installed, "SubFlow4.exe"), "old exe")
        self.write(os.path.join(installed, "_internal", "app.ico"), "icon")
        self.write(os.path.join(shipped, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(shipped, "_internal", "app.ico"), "icon")
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", installed,
                     "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                     "--new-shortcut", self.new_start,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(0, result.returncode, result.stderr)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before,
                     "--installed-dir", installed, "--shipped-dir", shipped)
        self.assertEqual(1, result.returncode)
        self.assertIn(os.path.join(installed, "SubFlow4.exe"), result.stderr)
        self.assertNotIn("app.ico", result.stderr)

    def test_the_same_file_shipped_by_both_builds_is_not_a_leftover(self):
        """الملف اللي النسختين بتنزّلهوش واحد: مش leftover، هو الملف نفسه اتبدّل."""
        installed = self.path("Programs", "SubFlow4")
        shipped = self.path("dist", "Mihbar4")
        self.write(os.path.join(installed, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(installed, "_internal", "app.ico"), "icon")
        self.write(os.path.join(shipped, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(shipped, "_internal", "app.ico"), "icon")
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", installed,
                     "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                     "--new-shortcut", self.new_start,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(0, result.returncode, result.stderr)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before,
                     "--installed-dir", installed, "--shipped-dir", shipped)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_shared_file_the_upgrade_did_not_replace_fails(self):
        """الملف اللي النسختين بتنزّله: الاسم موجود، فالقاعدة القديمة كانت بتعدّيه.

        الملف اللي الترقية ما استبدلتوش هو بالظبط الحالة اللي القاعدة موجودة
        عشانها، والاسم لوحده مش دليل إنه اتستبدل.
        """
        installed = self.path("Programs", "SubFlow4")
        shipped = self.path("dist", "Mihbar4")
        self.write(os.path.join(installed, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(installed, "_internal", "app.ico"), "OLD icon")
        self.write(os.path.join(shipped, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(shipped, "_internal", "app.ico"), "NEW icon")
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", installed,
                     "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                     "--new-shortcut", self.new_start,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(0, result.returncode, result.stderr)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before,
                     "--installed-dir", installed, "--shipped-dir", shipped)
        self.assertEqual(1, result.returncode)
        self.assertIn("was not replaced", result.stderr)
        self.assertIn("app.ico", result.stderr)

    def test_a_new_shortcut_whose_target_cannot_be_read_fails(self):
        """الضمانة الساكتة: اختصار جديد هدفه ما اتقراش بيعدّي في صمت.

        على لينكس shortcut_target بترجع "" دايمًا، وعلى ويندوز بترجعها لما
        الـpowershell أو كائن الشل يفشل. الاختبار اللي بيسأل "الهدف موجود؟" بس
        بيبقى معطّل بالظبط في اللحظة اللي القراية فشلت، وما بيقولش إنه ما شافش.
        """
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_upgrade_unreadable", TOOL)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        module.shortcut_target = lambda path: ""
        problems, _compared = module.verify(self.before)
        self.assertTrue(
            any("could not be read" in p and "new build's shortcut" in p for p in problems),
            "a target that could not be read passed: %r" % (problems,))

    def test_a_shipped_file_the_upgrade_did_not_install_fails(self):
        """ملف البناء ده بيشحنه والترقية ما حطّتوش: ناقص، مش سليم.

        القاعدة كانت بتقارن البايتات لما الملف المثبّت موجود بس، فالملف اللي
        الترقية فشلت تحطه كان بيعدّي - وهو نفس عيب الترقية اللي بنقيسه.
        """
        installed = self.path("Programs", "SubFlow4")
        shipped = self.path("dist", brand.PRODUCT_NAME)
        self.write(os.path.join(installed, "Sardoon.exe"), "new exe")
        self.write(os.path.join(installed, "_internal", "app.ico"), "icon")
        self.write(os.path.join(shipped, "Sardoon.exe"), "new exe")
        self.write(os.path.join(shipped, "_internal", "app.ico"), "icon")
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", installed,
                     "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                     "--new-shortcut", self.new_start,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(0, result.returncode, result.stderr)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        # الترقية حطّت الـexe وسابت app.ico بره: الملف اللي البناء ده بيشحنه ناقص.
        os.remove(os.path.join(installed, "_internal", "app.ico"))
        result = self.call("verify", "--before", self.before,
                     "--installed-dir", installed, "--shipped-dir", shipped)
        self.assertEqual(1, result.returncode)
        self.assertIn("did not install it", result.stderr)
        self.assertIn("app.ico", result.stderr)

    def test_a_shortcut_pointing_at_a_deleted_exe_fails(self):
        """الوجود مش الضمانة: الاختصار اللي بيشاور على ملف اتمسح موجود برضه."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_upgrade_under_test", TOOL)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        module.shortcut_target = lambda path: self.path("gone", "Sardoon.exe")
        problems, _compared = module.verify(self.before)
        self.assertTrue(any("points at a file that is not there" in p for p in problems), problems)

    def test_a_leftover_shortcut_says_what_it_points_at(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_upgrade_under_test2", TOOL)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        self.write(self.new_start, "shortcut")
        module.shortcut_target = lambda path: self.path("Programs", "SubFlow4", "SubFlow4.exe")
        problems, _compared = module.verify(self.before)
        self.assertTrue(any("it points at" in p for p in problems), problems)

    def test_the_uninstaller_setup_writes_itself_is_not_a_leftover(self):
        """unins000.exe و unins000.dat بيكتبهم Setup نفسه في كل تسطيب.

        القديم حطهم، فبيلاقوا في اللقطة، ومفيش بيلد بينزّلهم، والجديد بيكتبهم فوق
        القديم في نفس المكان. لو حسبناهم leftover كل ترقية هتفشل.
        """
        installed = self.path("Programs", "SubFlow4")
        shipped = self.path("dist", "Mihbar4")
        self.write(os.path.join(installed, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(installed, "unins000.exe"), "old uninstaller")
        self.write(os.path.join(installed, "unins000.dat"), "old log")
        self.write(os.path.join(shipped, "Mihbar4.exe"), "new exe")
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", installed,
                     "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                     "--new-shortcut", self.new_start,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(0, result.returncode, result.stderr)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before,
                     "--installed-dir", installed, "--shipped-dir", shipped)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_stale_module_is_still_a_leftover_beside_setup_s_own_files(self):
        """الاستثناء للـuninstaller بس: أي ملف قديم تاني لسه بيتحسب."""
        installed = self.path("Programs", "SubFlow4")
        shipped = self.path("dist", "Mihbar4")
        self.write(os.path.join(installed, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(installed, "unins000.exe"), "old uninstaller")
        self.write(os.path.join(installed, "old_helper.py"), "stale module")
        self.write(os.path.join(shipped, "Mihbar4.exe"), "new exe")
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", installed,
                     "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                     "--new-shortcut", self.new_start,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(0, result.returncode, result.stderr)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before,
                     "--installed-dir", installed, "--shipped-dir", shipped)
        self.assertEqual(1, result.returncode)
        self.assertIn("old_helper.py", result.stderr)
        self.assertNotIn("unins000", result.stderr)

    def test_record_does_not_claim_the_upgrade_behaved(self):
        """الـrecord بيسجّل اللي موجود، ومش بيقول حاجة عن ترقية لسه ما حصلتش.

        الشكل اللي اتشال: الاتنين كانوا بيطبعوا نفس سطر النجاح، فاللوج كان بيقول
        "الترقية سابت الاختصارات والبيانات زي ما هي" قبل ما أي ترقية تحصل.
        """
        self.install_old()
        result = self.record()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("recorded 2 old shortcut(s)", result.stdout)
        self.assertNotIn("the upgrade left", result.stdout)

    def test_a_pass_says_what_it_compared(self):
        """النجاح بيقول عدّد إيه: كام ملف قديم، كام منهم البيلد مش بينزّلهم، وكام لسه موجود.

        "ok" لوحده بيطلب من القارئ يثق؛ التلات أرقام دي هو اللي يقدر يتأكد منهم.
        """
        installed = self.path("Programs", "SubFlow4")
        shipped = self.path("dist", "Mihbar4")
        self.write(os.path.join(installed, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(installed, "SubFlow4.exe"), "old exe")
        self.write(os.path.join(installed, "_internal", "app.ico"), "icon")
        self.write(os.path.join(shipped, "Mihbar4.exe"), "new exe")
        self.write(os.path.join(shipped, "_internal", "app.ico"), "icon")
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", installed,
                     "--old-shortcut", self.old_desktop, "--old-shortcut", self.old_start,
                     "--new-shortcut", self.new_start,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(0, result.returncode, result.stderr)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        os.remove(os.path.join(installed, "SubFlow4.exe"))
        self.write(self.new_start, "shortcut")
        result = self.call("verify", "--before", self.before,
                     "--installed-dir", installed, "--shipped-dir", shipped)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("compared 3 installed file(s); 1 not shipped by this build; "
                      "0 of those still present", result.stdout)

    def test_record_refuses_an_install_folder_that_is_empty(self):
        """مجلد التسطيب اللي فيه صفر ملفات مش لقطة: معناها إن المسار غلط."""
        empty = self.path("Programs", "SubFlow4")
        os.makedirs(empty)
        self.install_old()
        result = self.call("record", "--before", self.before, "--installed-dir", empty,
                     "--old-shortcut", self.old_desktop,
                     "--data", self.settings, "--data", self.output)
        self.assertEqual(1, result.returncode)
        self.assertIn("put no files there", result.stderr)

    def test_the_job_asserts_the_old_exe_is_gone(self):
        path = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("SubFlow4.exe", body)
        self.assertIn("is still there after the upgrade", body)
        self.assertIn("--shipped-dir", body)

    def test_record_refuses_to_snapshot_a_file_that_is_not_there(self):
        self.assertEqual(1, self.record().returncode)
        self.assertFalse(os.path.exists(self.before), "a failed record must not write a snapshot")


class WorkflowWiringTest(unittest.TestCase):
    def test_the_before_install_is_the_shipped_release(self):
        """الـ"قبل" هو الإصدار اللي نزل فعلًا، ومش base الـpull request.

        أول تشغيل للجوب فشل لأن الـbase بقى Sardoon خلاص: البي-build اللي قبله بقى
        بيطلع Mihbar4_Setup، والجوب بيدوّر على SubFlow4_Setup. والنسخة اللي نزلت
        (v4.0.0) هي SubFlow4 فعلًا، فالتثبيت عليها هو اللي بيمنع التكرار - وأقوى
        من كده: بيتأكد بالهاش، فالبايتات هي اللي الشخص بينزّلها.
        """
        path = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("releases/download", body)
        self.assertIn("6ce619dc9acd366c6acfe6c7873b0496152b0d32767b7c2bbb03301634316218", body)
        self.assertIn("SubFlow4_Setup_v", body)
        self.assertNotIn("github.event.pull_request.base.sha", body)
        # ومفيش بناء للنسخة القديمة: اللي بيتنزّل هو اللي الشخص بياخده.
        self.assertNotIn("git worktree add --detach base", body)

    def test_the_upgrade_job_runs_the_checker_around_a_real_install(self):
        path = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("tools/check_upgrade.py record", body)
        self.assertIn("tools/check_upgrade.py verify", body)
        self.assertIn("installer_qt.iss", body)
        # العدّ على علامة مشتركة مش اختبار: خطوة إزالة التثبيت بتستخدم نفس
        # /VERYSILENT، فالعدّ بيفضل صح لو خطوة من التسطيبين اتشالت وبقت
        # الإزالة مكانها. الاختبار بيسأل عن الخطوتين نفسيهما.
        steps = _workflow_steps(body)
        by_name = {name: script for name, script in steps}
        old_step = by_name.get("Install the base build")
        new_step = by_name.get("Install this branch's build over it")
        self.assertIsNotNone(old_step, "no step installs the old build")
        self.assertIsNotNone(new_step, "no step installs this branch's build")
        self.assertIn("$env:BASE_SETUP", old_step, "the old install does not run the base installer")
        self.assertIn("$env:NEW_SETUP", new_step, "the upgrade does not run this build's installer")
        for name, script in (("old", old_step), ("new", new_step)):
            self.assertIn("/VERYSILENT", script, "the %s install is not silent" % name)
            self.assertIn("Start-Process", script, "the %s install does not wait for Setup" % name)
        uninstall = by_name.get("Start from no installed copy", "")
        self.assertNotIn("$env:NEW_SETUP", uninstall)


    def test_the_job_compares_the_hash_it_prints(self):
        """اللي بيطبع رقمين جانب بعض مش فحص: المقارنة هي الفحص."""
        path = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        by_name = dict(_workflow_steps(body))
        assert_step = by_name.get("The upgrade left the shortcuts and the data as expected", "")
        self.assertIn("$upgraded -ne $built", assert_step,
                      "the job prints both hashes without comparing them")
        self.assertIn("is not the one this build produced", assert_step)

    def test_the_installer_removes_the_old_shortcuts_and_the_job_only_asserts(self):
        """الفحص اللي بيشيل اللي بيتأكد إنه راح مش بيقدر يشوف Setup بطّل يشيله.

        النسخة السابقة كانت بتنزّل خطوة في الجوب بتمسح اختصارات النسخة القديمة
        وبعدها تأكد إنها راحت - فالـSetup اللي بطّل يمسحها كان بيعدّي، وده بالظبط
        العيب اللي الجوب موجود عشانه. المسح بقى في المثبّت، والجوب بيسأل.
        """
        path = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        by_name = dict(_workflow_steps(body))
        self.assertNotIn("Delete the previous build's shortcuts, and say if one will not go",
                         by_name, "the job still deletes the shortcuts it asserts are gone")
        self.assertNotIn("removed_or_absent", body,
                         "the job still reports a shortcut it removed itself")
        installer = os.path.join(ROOT, "installer_qt.iss")
        with open(installer, encoding="utf-8") as handle:
            iss = handle.read()
        self.assertIn("function RemoveOldShortcuts(): String;", iss,
                      "the installer has no deterministic shortcut removal")
        self.assertIn("ShortcutProblem := RemoveOldShortcuts();", iss,
                      "the installer defines the removal and never calls it")
        prepare = iss[iss.index("function PrepareToInstall"):]
        self.assertIn("RemoveOldShortcuts();", prepare,
                      "the removal does not run before the files are replaced")
        install_delete = iss[iss.index("[InstallDelete]"):iss.index("[Files]")]
        self.assertNotIn(".lnk", install_delete,
                         "the shortcuts are still left to best-effort [InstallDelete]")
        self.assertIn("could not be removed", iss,
                      "a shortcut the installer could not remove is not named")

    def test_the_installer_names_exactly_the_old_shortcuts_and_reports_deletefile(self):
        """الأسامي بالظبط، والنجاح هو ناتج DeleteFile مش ثابت.

        Inno ما بتشتغلش هنا، فالـ.iss بيتقرا نص والتشغيل الحقيقي في الجوب على
        ويندوز - وعشان كده النص لازم يكون بالظبط. اسم غلط في القايمة يعني
        اختصار قديم بيفضل على سطح المكتب، و`if True then` يعني المثبّت بيقول
        إنه مسح اختصار وهو ما مسحوش.
        """
        with open(os.path.join(ROOT, "installer_qt.iss"), encoding="utf-8") as handle:
            iss = handle.read()
        # القسم نفسه، من أول السطر: تعليق بينادي على [Code] مش هو القسم.
        header = re.search(r"^\[Code\]", iss, re.M)
        self.assertIsNotNone(header, "no [Code] section")
        code = iss[header.end():]
        names = re.findall(r"Names\[\d\] := '([^']+)';", code)
        self.assertEqual(["SubFlow 4.lnk", "SubFlow.lnk", "Mihbar 4.lnk", "Mihbar.lnk"], names,
                         "the installer does not remove exactly the previous build's shortcuts")
        self.assertIn("if DeleteFile(Shortcut) then", code,
                      "the removal is not gated by DeleteFile's own result")
        self.assertNotIn("if True then", code,
                         "a constant decides whether a shortcut was removed")

    def test_the_wait_for_the_upgraded_exe_is_bounded_and_a_missing_one_fails(self):
        """الانتظار 30 ثانية محدود، وغياب الملف بعدها فشل - والاتنين محتاجين حماية."""
        path = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        by_name = dict(_workflow_steps(body))
        assert_step = by_name.get("The upgrade left the shortcuts and the data as expected", "")
        self.assertIn("$deadline = (Get-Date).AddSeconds(30)", assert_step,
                      "the wait for the upgraded exe has no bound")
        self.assertIn("while (-not (Test-Path $exe) -and ((Get-Date) -lt $deadline))", assert_step,
                      "the wait does not poll until its own deadline")
        self.assertIn('Write-Error "the upgraded install has no $exe"', assert_step,
                      "an exe that never appears is not a failure")


if __name__ == "__main__":
    unittest.main(verbosity=2)
