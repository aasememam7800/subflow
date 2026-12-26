# -*- coding: utf-8 -*-
"""قايمة كليك يمين في المستكشف: القيم اللي بتتكتب، والمسارات اللي بتوصل.

اللي بيتجرّب هنا على أي نظام:
- شكل الريجستري: المفتاح تحت HKCU وعلى كل الملفات، والليبل، والأيقونة، وMultiSelectModel.
- سطر الأوامر: كل مسار بين علامتي تنصيص، والـplaceholder بيفضل placeholder.
- تحليل سطر الأوامر اللي التطبيق بياخده من المستكشف.
- إن كل سكربت تسطيب بيحط وبيشيل نفس المفتاح اللي الموديول بيكتبه.
- التسليم نفسه بين نسختين حقيقيتين على بورتات مؤقتة: النسخة اللي شغالة بتاخد
  المسارات كاملة، والنسخة اللي بعدها بتقفل من غير نافذة.

اللي محتاج ويندوز ونقرة حقيقية، ومش بيتجرّب هنا: إن الخيار يظهر في المستكشف
(وتحت "Show more options" في ويندوز 11)، وإن اختيار أكتر من ملف بيوصل كامل.
"""
import itertools
import json
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import explorer_menu
import video_clean
import brand


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


class FakeKey:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class FakeRegistry:
    """نفس سطح winreg اللي الموديول بيستخدمه، وبيسجّل كل نداء."""
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self, fail=None, refuse=()):
        self.values = {}
        self.created = []
        self.deleted = []
        self.fail = fail
        # المسارات اللي الصلاحية بتمنع حذفها، زي مفتاح عليه ACL.
        self.refuse = tuple(refuse)

    def CreateKey(self, parent, path):
        if self.fail:
            raise self.fail
        full = path if parent == self.HKEY_CURRENT_USER else parent.path + "\\" + path
        self.created.append(full)
        self.values.setdefault(full, {})
        return FakeKey(full)

    def SetValueEx(self, key, name, _reserved, _kind, value):
        self.values[key.path][name] = value

    def DeleteKey(self, parent, path):
        if path not in self.values:
            raise FileNotFoundError(2, "not found", path)
        # winreg بيرفض المفتاح اللي ليه مفاتيح تحته، وبيرفض اللي الصلاحية بتمنعه.
        # فاكي بيحذف أي حاجة بيعدّي الموديول على مسار ويندوز كان بيرفضه.
        if path in self.refuse or any(k.startswith(path + "\\") for k in self.values):
            raise PermissionError(5, "access denied", path)
        self.deleted.append(path)
        del self.values[path]

    def OpenKey(self, parent, path):
        if path not in self.values:
            raise FileNotFoundError(2, "not found", path)
        return FakeKey(path)

    def QueryValueEx(self, key, name):
        return self.values[key.path][name], self.REG_SZ


class RegistrationValues(unittest.TestCase):
    def test_the_verb_is_per_user_and_on_every_file(self):
        # HKCU مش HKLM: مفيش سؤال أدمن على عنصر قايمة
        self.assertTrue(explorer_menu.KEY_PATH.startswith("Software\\Classes\\"))
        self.assertNotIn("HKLM", explorer_menu.KEY_PATH)
        self.assertIn("\\*\\shell\\", explorer_menu.KEY_PATH)
        self.assertTrue(explorer_menu.KEY_PATH.endswith("\\" + explorer_menu.VERB))

    def test_the_menu_line_is_the_one_he_was_told(self):
        # الاسم في السطر بيتقرا بالخط اللي اللغة كانت بيه وقت التحميل،
        # فالاتنين صح: اللاتيني والعربي.
        self.assertIn(explorer_menu.LABEL,
                      (brand.say("Extract with {product}", "en"),
                       brand.say("Extract with {product}", "ar")))

    def test_multi_select_runs_once_for_the_whole_selection(self):
        values = dict(explorer_menu.verb_values())
        self.assertEqual(values[""], explorer_menu.LABEL)
        self.assertEqual(values["MultiSelectModel"], "Player")

    def test_the_icon_is_a_quoted_file_path(self):
        values = dict(explorer_menu.verb_values(icon=r"C:\Users\A B\SubFlow\app.ico"))
        self.assertEqual(values["Icon"], '"C:\\Users\\A B\\SubFlow\\app.ico"')

    def test_no_icon_is_written_when_there_is_none(self):
        self.assertNotIn("Icon", dict(explorer_menu.verb_values()))

    def test_the_command_quotes_every_path_it_carries(self):
        line = explorer_menu.command_line(
            r"C:\Program Files\Python311\pythonw.exe",
            r"C:\Users\A B\AppData\Local\SubFlow\video_clean.py")
        self.assertEqual(
            line,
            '"C:\\Program Files\\Python311\\pythonw.exe" '
            '"C:\\Users\\A B\\AppData\\Local\\SubFlow\\video_clean.py" '
            '--open-paths "%1" %*')

    def test_the_frozen_command_is_the_exe_alone(self):
        line = explorer_menu.command_line(r"C:\Program Files\SubFlow\SubFlow.exe")
        self.assertEqual(line, '"C:\\Program Files\\SubFlow\\SubFlow.exe" --open-paths "%1" %*')


class Argv(unittest.TestCase):
    def test_paths_after_the_flag_keep_their_order(self):
        paths = explorer_menu.paths_from_argv(
            ["--open-paths", r"C:\a b\one.mp4", r"C:\ملفات\اتنين.srt"])
        self.assertEqual(paths, [r"C:\a b\one.mp4", r"C:\ملفات\اتنين.srt"])

    def test_a_repeated_file_arrives_once(self):
        # Player model + %* ممكن يبعتوا الملف الأول مرتين
        paths = explorer_menu.paths_from_argv(
            ["--open-paths", r"C:\x\a.mp4", r"C:\x\b.mp4", r"C:\x\a.mp4"])
        self.assertEqual(paths, [r"C:\x\a.mp4", r"C:\x\b.mp4"])

    def test_a_placeholder_the_shell_did_not_expand_is_not_a_file(self):
        paths = explorer_menu.paths_from_argv(["--open-paths", "%*", "%1", r"C:\x\a.mp4"])
        self.assertEqual(paths, [r"C:\x\\a.mp4"] if False else [r"C:\x\a.mp4"])

    def test_another_flag_is_not_a_file(self):
        self.assertEqual(explorer_menu.paths_from_argv(["--open-paths", "--pip"]), [])

    def test_no_flag_means_no_files(self):
        self.assertEqual(explorer_menu.paths_from_argv([r"C:\x\a.mp4"]), [])
        self.assertEqual(explorer_menu.paths_from_argv([]), [])

    def test_a_percent_inside_a_real_name_is_kept(self):
        self.assertEqual(explorer_menu.paths_from_argv(["--open-paths", r"C:\x\a%20b.mp4"]),
                         [r"C:\x\a%20b.mp4"])

    def test_one_request_carries_a_bounded_selection(self):
        many = ["--open-paths"] + ["C:\\x\\%02d.mp4" % index
                                   for index in range(explorer_menu.MAX_PATHS + 5)]
        self.assertEqual(len(explorer_menu.paths_from_argv(many)), explorer_menu.MAX_PATHS)


class RegisterAndRemove(unittest.TestCase):
    def test_register_writes_the_verb_and_its_command(self):
        registry = FakeRegistry()
        ok, detail = explorer_menu.register(
            r"C:\Python311\pythonw.exe", r"C:\SubFlow\video_clean.py",
            icon=r"C:\SubFlow\app.ico", registry=registry)
        self.assertTrue(ok, detail)
        self.assertEqual(registry.created[0], explorer_menu.KEY_PATH)
        verb = registry.values[explorer_menu.KEY_PATH]
        self.assertEqual(verb[""], explorer_menu.LABEL)
        self.assertEqual(verb["MultiSelectModel"], "Player")
        self.assertEqual(verb["Icon"], '"C:\\SubFlow\\app.ico"')
        command = registry.values[explorer_menu.KEY_PATH + "\\command"][""]
        self.assertIn('"C:\\SubFlow\\video_clean.py"', command)
        self.assertTrue(command.endswith('--open-paths "%1" %*'))

    def test_register_says_so_when_it_cannot_write(self):
        registry = FakeRegistry(fail=PermissionError(5, "denied"))
        ok, detail = explorer_menu.register("x", None, registry=registry)
        self.assertFalse(ok)
        self.assertIn("PermissionError", detail)

    def test_unregister_removes_the_command_before_the_verb(self):
        registry = FakeRegistry()
        explorer_menu.register(r"C:\Python311\pythonw.exe", r"C:\SubFlow\video_clean.py",
                               registry=registry)
        ok, detail = explorer_menu.unregister(registry=registry)
        self.assertTrue(ok, detail)
        self.assertEqual(registry.deleted,
                         [explorer_menu.KEY_PATH + "\\command", explorer_menu.KEY_PATH])
        self.assertEqual(registry.values, {})

    def test_unregistering_twice_is_not_an_error(self):
        registry = FakeRegistry()
        self.assertTrue(explorer_menu.unregister(registry=registry)[0])
        self.assertTrue(explorer_menu.unregister(registry=registry)[0])

    @unittest.skipIf(os.name == "nt", "this checks the non-Windows answer")
    def test_off_windows_nothing_is_written_and_nothing_raises(self):
        ok, detail = explorer_menu.register("x")
        self.assertFalse(ok)
        self.assertIn("Windows", detail)
        self.assertFalse(explorer_menu.unregister()[0])
        self.assertEqual(explorer_menu.installed_command(), "")


class ProductOwnership(unittest.TestCase):
    """برنامجين، مفتاحين: شيل واحد مايشيلش قايمة التاني.

    النسخة اللي اتجرّبت على ويندوز كان فيها مفتاح واحد للاتنين، فأي uninstaller
    كان بيمسح قايمة البرنامج التاني معاه. الاختبارات دي بتفشل على الكود القديم.
    """

    TK = r"C:\Users\A B\AppData\Local\SubFlow\SubFlow.exe"
    QT = r"C:\Users\A B\AppData\Local\Programs\SubFlow4\SubFlow4.exe"

    def test_the_two_programs_do_not_share_a_key(self):
        tk = explorer_menu.key_path("subflow")
        qt = explorer_menu.key_path("subflow4")
        self.assertNotEqual(tk, qt)
        self.assertEqual(tk, explorer_menu.KEY_PATH)
        for key in (tk, qt):
            self.assertTrue(key.startswith("Software\\Classes\\*\\shell\\"), key)

    def test_the_two_menu_lines_say_which_program_they_are(self):
        # مفتاحين بنفس الليبل = عنصرين مش متفرّقين في القايمة لما الاتنين مسطّبين
        self.assertNotEqual(explorer_menu.product_label("subflow"),
                            explorer_menu.product_label("subflow4"))
        self.assertEqual(dict(explorer_menu.verb_values(product="subflow4"))[""],
                         explorer_menu.product_label("subflow4"))

    def test_the_qt_exe_is_its_own_product(self):
        self.assertEqual(explorer_menu.product_for_exe(self.QT), "subflow4")
        self.assertEqual(explorer_menu.product_for_exe(self.TK), "subflow")
        # من الكود المصدري مفيش اسم exe يقول، فالافتراضي هو برنامج Tk
        self.assertEqual(explorer_menu.product_for_exe(r"C:\Python311\pythonw.exe"),
                         explorer_menu.DEFAULT_PRODUCT)

    def test_the_product_flag_is_read_and_a_wrong_name_is_refused(self):
        self.assertEqual(explorer_menu.split_product(["--register-shell", "--product", "subflow4"]),
                         ("subflow4", ["--register-shell"]))
        self.assertEqual(explorer_menu.split_product(["--register-shell"])[1],
                         ["--register-shell"])
        with self.assertRaises(ValueError):
            explorer_menu.split_product(["--register-shell", "--product", "subflow5"])
        with self.assertRaises(ValueError):
            explorer_menu.split_product(["--register-shell", "--product"])

    def test_uninstalling_one_program_keeps_the_other_menu_entry(self):
        registry = FakeRegistry()
        self.assertTrue(explorer_menu.register(self.TK, None, registry=registry,
                                               product="subflow")[0])
        self.assertTrue(explorer_menu.register(self.QT, None, registry=registry,
                                               product="subflow4")[0])
        self.assertTrue(explorer_menu.unregister(registry=registry, product="subflow4",
                                                 launcher=self.QT)[0])
        tk_key = explorer_menu.key_path("subflow")
        self.assertIn(tk_key, registry.values)
        self.assertIn(self.TK, registry.values[tk_key + "\\command"][""])
        self.assertNotIn(explorer_menu.key_path("subflow4"), registry.values)

    def test_a_verb_left_under_the_old_shared_name_is_adopted(self):
        # النسخة اللي على الجهاز دلوقتي: SubFlow4 كتب المفتاح المشترك
        registry = FakeRegistry()
        explorer_menu.register(self.QT, None, registry=registry, product="subflow")
        self.assertIn(explorer_menu.key_path("subflow"), registry.values)
        self.assertTrue(explorer_menu.register(self.QT, None, registry=registry,
                                               product="subflow4")[0])
        # المفتاح القديم كان للبرنامج ده نفسه، فبيتشال: مفيش عنصر ميت ولا مكرر
        self.assertNotIn(explorer_menu.key_path("subflow"), registry.values)
        self.assertIn(explorer_menu.key_path("subflow4"), registry.values)

    def test_a_key_that_runs_the_other_program_is_left_alone(self):
        registry = FakeRegistry()
        explorer_menu.register(self.TK, None, registry=registry, product="subflow")
        explorer_menu.register(self.QT, None, registry=registry, product="subflow4")
        tk_key = explorer_menu.key_path("subflow")
        self.assertIn(tk_key, registry.values)
        self.assertIn(self.TK, registry.values[tk_key + "\\command"][""])

    def test_uninstalling_removes_the_stale_copy_of_this_program(self):
        # نسخة قديمة كتبت الاسم المشترك، والبرنامج بيتشال قبل ما حد يستخدمه تاني
        registry = FakeRegistry()
        explorer_menu.register(self.QT, None, registry=registry, product="subflow")
        self.assertTrue(explorer_menu.unregister(registry=registry, product="subflow4",
                                                 launcher=self.QT)[0])
        self.assertEqual(registry.values, {})


class UpgradePath(unittest.TestCase):
    """الترقية من مفتاح قديم: التسجيل هو المطلوب، والتنضيف بيجي بعده.

    المفتاح القديم ممكن يكون مبني بشكل مختلف (امتداد شيل جوّاه) أو صلاحيته
    بتمنع الحذف. في الحالتين المستخدم لازم يطلع بالعنصر الجديد، ومش لازم يطلع
    بمدخل ليه ليبل ومفيش وراه أمر.
    """

    QT = r"C:\Users\A B\AppData\Local\Programs\SubFlow4\SubFlow4.exe"

    def seed_old_key(self, registry, extra_subkey=None):
        """المفتاح اللي نسخة أقدم سابته: أمر بيشغّل نفس البرنامج ده."""
        old = explorer_menu.key_path("subflow")
        command = explorer_menu.command_line(self.QT)
        registry.values[old] = {"": explorer_menu.product_label("subflow"),
                                "MultiSelectModel": "Player"}
        registry.values[old + "\\command"] = {"": command}
        if extra_subkey:
            registry.values[old + "\\" + extra_subkey] = {"": "a shell extension"}
        return old, command

    def test_a_stale_key_with_a_shell_extension_does_not_cost_the_new_entry(self):
        registry = FakeRegistry()
        old, command = self.seed_old_key(registry, extra_subkey="ContextMenuHandlers")
        ok, detail = explorer_menu.register(self.QT, None, registry=registry,
                                           product="subflow4")
        self.assertTrue(ok, detail)
        new = explorer_menu.key_path("subflow4")
        self.assertIn(new, registry.values)
        self.assertIn(self.QT, registry.values[new + "\\command"][""])
        # المفتاح القديم مش راضي يطلع، فقعد زي ما كان: أمره معاه، مش ليبل فاضي
        self.assertIn(old, registry.values)
        self.assertEqual(registry.values[old + "\\command"][""], command)

    def test_a_stale_key_that_refuses_deletion_leaves_no_dead_entry(self):
        old = explorer_menu.key_path("subflow")
        registry = FakeRegistry(refuse=[old])
        old, command = self.seed_old_key(registry)
        ok, detail = explorer_menu.register(self.QT, None, registry=registry,
                                           product="subflow4")
        self.assertTrue(ok, detail)
        new = explorer_menu.key_path("subflow4")
        self.assertIn(self.QT, registry.values[new + "\\command"][""])
        self.assertEqual(registry.values[old + "\\command"][""], command)

    def test_unregister_does_not_escape_when_the_stale_key_has_structure(self):
        registry = FakeRegistry()
        old, command = self.seed_old_key(registry, extra_subkey="ContextMenuHandlers")
        ok, detail = explorer_menu.unregister(registry=registry, product="subflow4",
                                             launcher=self.QT)
        self.assertFalse(ok)
        self.assertIn(old, detail)
        self.assertIn("PermissionError", detail)
        self.assertEqual(registry.values[old + "\\command"][""], command)

    def test_our_own_key_with_structure_is_not_left_as_a_label_alone(self):
        registry = FakeRegistry()
        self.assertTrue(explorer_menu.register(self.QT, None, registry=registry,
                                               product="subflow4")[0])
        new = explorer_menu.key_path("subflow4")
        command = registry.values[new + "\\command"][""]
        registry.values[new + "\\SomeExtension"] = {"": "not ours"}
        ok, detail = explorer_menu.unregister(registry=registry, product="subflow4")
        self.assertFalse(ok)
        self.assertIn(new, detail)
        self.assertIn("PermissionError", detail)
        self.assertEqual(registry.values[new + "\\command"][""], command)


class InstallersAgree(unittest.TestCase):
    """اللي بيسطّب هو اللي بيشيل: نفس المفتاح، ومفيش نسخة تانية من القيم."""

    def test_the_uninstaller_removes_the_key_the_module_writes(self):
        # الاسم مش مكتوب في الباتش: الباتش بينده الموديول اللي بيعرف المفتاح.
        text = _read("uninstall.bat")
        self.assertIn("--unregister-shell", text)

    def test_setup_registers_through_the_module_and_ships_it(self):
        text = _read("setup.bat")
        self.assertIn("explorer_menu.py\" --register-shell", text)
        with open(os.path.join(ROOT, "tools", "setup_files.txt"), encoding="utf-8") as handle:
            self.assertIn("explorer_menu.py", handle.read().split())

    def test_both_windows_installers_register_and_unregister(self):
        for name in ("installer.nsi", "installer_qt.nsi"):
            text = _read(name)
            self.assertIn("--register-shell", text, name)
            self.assertIn("--unregister-shell", text, name)

    def test_the_inno_installer_registers_and_unregisters(self):
        text = _read("installer_qt.iss")
        self.assertIn('[UninstallRun]', text)
        self.assertIn('Parameters: "--register-shell --product subflow4"', text)
        self.assertIn('Parameters: "--unregister-shell --product subflow4"', text)

    def test_the_qt_installers_name_the_key_they_own(self):
        # الاسم الصريح مش بس اسم الـexe: لو الـexe اتغيّر، الملكية تفضل هي هي
        for name in ("installer_qt.nsi", "installer_qt.iss"):
            text = _read(name)
            self.assertIn("--register-shell --product subflow4", text, name)
            self.assertIn("--unregister-shell --product subflow4", text, name)

    def test_the_tk_uninstaller_deletes_only_the_tk_key(self):
        # المفتاح بيتشال بالنداء على الموديول، اللي بيعرف مفتاح منتجه بس -
        # فالباتش ما يقدرش يمسح مفتاح البرنامج التاني.
        text = _read("uninstall.bat")
        self.assertIn("--unregister-shell", text)
        self.assertNotIn("--product subflow4", text)
        self.assertNotIn("shell\\SubFlow", text)


CHILD = """
import json, os, sys, time
sys.path.insert(0, %r)
import video_clean
video_clean.LOCK_FILE = os.environ["LOCK_FILE"]
video_clean.LOCK_PORTS = tuple(int(p) for p in os.environ["LOCK_PORTS"].split(","))
video_clean.LOCK_SOCKET = None
print("CLAIM", video_clean.acquire_single_instance(), flush=True)
sock = video_clean.LOCK_SOCKET
print("PORT", sock.getsockname()[1] if sock is not None else 0, flush=True)
end = time.time() + float(os.environ.get("HOLD", "10"))
while time.time() < end:
    time.sleep(0.05)
    got = video_clean.take_open_paths()
    if got:
        print("GOT " + json.dumps(got), flush=True)
"""


_PORTS = itertools.count()


class Handover(unittest.TestCase):
    """نسختين حقيقيتين: واحدة ماسكة الجلسة، والتانية بتسلّمها الملفات."""

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.old = (video_clean.LOCK_FILE, video_clean.LOCK_PORTS, video_clean.LOCK_SOCKET)
        video_clean.LOCK_FILE = os.path.join(self.home, "session.lock")
        # البورت بيجي من النظام في `_holder` (صفر = أي بورت). المدى الثابت هنا
        # كان بيلف مع عدّاد في نفس التشغيل، وبيبدأ من نفس الرقم في كل تشغيل،
        # فصاحب جلسة سابته محاولة سابقة بيفضل ماسك بورت المحاولة الجديدة.
        video_clean.LOCK_PORTS = (0,)
        video_clean.LOCK_SOCKET = None
        video_clean.OPEN_PATHS.queue.clear()
        self.child = None
        self.addCleanup(self._restore)

    def _restore(self):
        if self.child is not None:
            self.child.kill()
            self.child.wait(timeout=10)
            self.child.stdout.close()
        sock = video_clean.LOCK_SOCKET
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        video_clean.LOCK_FILE, video_clean.LOCK_PORTS, video_clean.LOCK_SOCKET = self.old
        video_clean.OPEN_PATHS.queue.clear()

    def _holder(self, hold="10"):
        script = os.path.join(tempfile.mkdtemp(), "holder.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(CHILD % ROOT)
        env = dict(os.environ)
        # البورت صفر: صاحب الجلسة بياخد بورت من النظام ويقول اللي خده. قبل كده
        # كان المدى ثابت لكل تشغيل، فصاحب جلسة سابته محاولة سابقة بيفضل ماسك
        # نفس البورت، والاختبار اللي بعديه يفشل لسبب مش بتاعه.
        env.update({"LOCK_FILE": video_clean.LOCK_FILE,
                    "LOCK_PORTS": "0",
                    "HOLD": hold})
        self.child = subprocess.Popen([sys.executable, script], env=env,
                                      stdout=subprocess.PIPE, text=True)
        self.assertEqual(self.child.stdout.readline().strip(), "CLAIM True",
                         "the helper could not take the session")
        line = self.child.stdout.readline().strip()
        self.assertTrue(line.startswith("PORT "),
                        "the helper did not say which port it took: %r" % (line,))
        port = int(line.split()[1])
        self.assertTrue(port, "the helper took the session without a port")
        video_clean.LOCK_PORTS = (port,)
        self._start_reader()
        return self.child

    def _live_port(self, timeout=3.0):
        """البورت اللي النسخة الحية بترد عليه (مش بالضرورة الأول: ممكن يكون مشغول)."""
        end = time.monotonic() + timeout
        while True:
            for port in video_clean.LOCK_PORTS:
                if video_clean._probe_lock(port).get("alive"):
                    return port
            if time.monotonic() >= end:
                self.fail("the holder answers on none of the lock ports")
            time.sleep(0.05)

    def _start_reader(self):
        """يقرا سطور المساعد على خيط ويحطها في طابور.

        select() على pipe مش مدعوم على ويندوز (WinError 10038: مش socket)،
        فالاختبار اللي بيخصّ ويندوز كان بيفشل على ويندوز نفسه. القاعدة زي ما هي:
        سطر، أو "" لو مفيش حاجة وصلت في الوقت.
        """
        self._lines = queue.Queue()
        stream = self.child.stdout

        def pump():
            try:
                for line in stream:
                    self._lines.put(line.rstrip("\r\n"))
            except Exception:
                pass
            finally:
                self._lines.put(None)

        self._reader = threading.Thread(target=pump, daemon=True)
        self._reader.start()

    def _next_line(self, timeout=5.0):
        lines = getattr(self, "_lines", None)
        if lines is None:
            self.fail("no reader was started: call _holder() first")
        try:
            line = lines.get(timeout=timeout)
        except queue.Empty:
            return ""
        return "" if line is None else line.strip()

    def test_a_running_copy_takes_the_files_whole(self):
        self._holder()
        paths = [r"C:\Users\A B\فيديو.mp4", r"C:\Users\A B\two words.srt"]
        self.assertTrue(video_clean.open_in_running_copy(paths))
        self.assertEqual(json.loads(self._next_line()[len("GOT "):]), paths)

    def test_a_path_longer_than_the_old_windows_limit_survives(self):
        """مسارات طويلة: الطلب JSON فمفيش حد أقصى للطول غير الحد بتاعنا."""
        long_path = "C:\\" + ("a_very_long_folder_name\\" * 12) + "ملف.mp4"
        self.assertGreater(len(long_path), 260)
        self._holder()
        self.assertTrue(video_clean.open_in_running_copy([long_path]))
        self.assertEqual(json.loads(self._next_line()[len("GOT "):]), [long_path])

    def test_nothing_running_means_the_caller_starts_normally(self):
        self.assertFalse(video_clean.open_in_running_copy([r"C:\x\a.mp4"]))

    def test_an_older_copy_that_only_answers_the_lock_is_not_a_delivery(self):
        """نسخة قديمة بترد "subflow <pid>" بس: مش استلام، فاللي نادى يكمل عادي."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        video_clean.LOCK_PORTS = (port,)
        self.addCleanup(server.close)

        def answer():
            try:
                connection, _ = server.accept()
                connection.settimeout(1.0)
                connection.recv(64)
                connection.sendall(b"subflow 4242\n")
                connection.close()
            except Exception:
                pass

        threading.Thread(target=answer, daemon=True).start()
        self.assertFalse(video_clean.open_in_running_copy([r"C:\x\a.mp4"]))

    def test_the_plain_lock_question_gets_the_plain_answer(self):
        """القفل ما اتغيرش: سؤال النسخة التانية لسه بيرد بالـpid."""
        self._holder()
        port = self._live_port()
        probe = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.addCleanup(probe.close)
        probe.sendall(b"subflow?\n")
        reply = probe.recv(64).decode("ascii", "ignore").strip()
        self.assertTrue(reply.startswith("subflow "), reply)
        self.assertNotIn("took", reply)
        self.assertTrue(reply.split()[1].isdigit())

    def test_a_broken_request_is_refused_and_named(self):
        """طلب مثبت بالتوكن بس جسمه مش JSON: الرفض بيقول السبب."""
        self._holder()
        port = self._live_port()
        probe = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.addCleanup(probe.close)
        nonce, payload = "abc123", "not-json"
        mac = video_clean._mac("open %s %s" % (nonce, payload),
                               video_clean._session_file_token())
        probe.sendall(("subflow open %s %s %s\n"
                       % (nonce, mac, payload)).encode("ascii"))
        reply = probe.recv(64).decode("ascii", "ignore").strip()
        self.assertIn("ignored unreadable", reply)
        self.assertNotIn("took", reply)

    def test_a_request_without_the_session_token_is_refused(self):
        """الباب اللي العيب ده عنه: عملية محلية تعرف البورت ومعهاش التوكن.

        الطلب القديم (مسارات JSON على طول) كان بيتقبل من أي حد. دلوقتي بيتقال
        للمرسل إنه مرفوض، ومفيش «took» في الرد، يعني مفيش مسار دخل الطابور.
        """
        self._holder()
        port = self._live_port()
        probe = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.addCleanup(probe.close)
        probe.sendall(b'subflow open ["C:\\\\x\\\\evil.mp4"]\n')
        reply = probe.recv(64).decode("ascii", "ignore").strip()
        self.assertIn("ignored unauthenticated", reply)
        self.assertNotIn("took", reply)

    def test_a_forged_mac_is_refused(self):
        """توكن غلط أو MAC مش مطابق: نفس الرفض، مش تخمين شكله."""
        self._holder()
        port = self._live_port()
        probe = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.addCleanup(probe.close)
        nonce, payload = "abc123", '["C:\\\\x\\\\evil.mp4"]'
        mac = video_clean._mac("open %s %s" % (nonce, payload), "not-the-token")
        probe.sendall(("subflow open %s %s %s\n"
                       % (nonce, mac, payload)).encode("ascii"))
        reply = probe.recv(64).decode("ascii", "ignore").strip()
        self.assertIn("ignored unauthenticated", reply)
        self.assertNotIn("took", reply)

    def test_the_queue_hands_over_once(self):
        video_clean.OPEN_PATHS.put([r"C:\a.mp4"])
        video_clean.OPEN_PATHS.put([r"C:\b.srt", r"C:\c.mp3"])
        self.assertEqual(video_clean.take_open_paths(),
                         [r"C:\a.mp4", r"C:\b.srt", r"C:\c.mp3"])
        self.assertEqual(video_clean.take_open_paths(), [])


class RenameUpgrade(unittest.TestCase):
    """الترقية بعد تغيير اسم الـexe: المفتاح القديم بيشاور على ملف اتشال.

    النسخة القديمة كتبت الأمر باسم الـexe اللي كان وقتها. النسخة الجديدة
    بتنزّل اسم تاني وبتمسح القديم، فالمفتاح القديم بيفضل عنصر في القايمة بيفتح
    حاجة مش موجودة - نفس عيب الاختصار القديم، بس في الريجستري. الاختبارات دي
    بتثبت التنضيف، وبتحده: مفتاح برنامج لسه مسطّب أو في مجلد تاني ما بيتلمسش.
    """

    OLD_QT = r"C:\Users\A B\AppData\Local\Programs\SubFlow4\SubFlow4.exe"
    NEW_QT = r"C:\Users\A B\AppData\Local\Programs\SubFlow4\Mihbar4.exe"
    OLD_TK = r"C:\Users\A B\AppData\Local\SubFlow\SubFlow.exe"
    NEW_TK = r"C:\Users\A B\AppData\Local\SubFlow\Mihbar.exe"
    ELSEWHERE = r"D:\Somewhere\Else\SubFlow4.exe"

    def exists_only(self, *names):
        wanted = tuple(name.lower() for name in names)
        return lambda path: str(path).replace("\\", "/").rsplit("/", 1)[-1].lower() in wanted

    def commands(self, registry):
        return {key: value.get("") for key, value in registry.values.items()
                if key.endswith("\\command")}

    def test_an_old_install_under_the_shared_key_leaves_no_dead_entry_after_the_rename(self):
        """القاعدة: بعد الترقية مفيش مفتاح أمره بيشاور على ملف غير اللي اتسجّل.

        مش بنقول إن الملف موجود على القرص - بنقول إن الأمر بيسمّي البرنامج اللي
        اتسجّل دلوقتي، وده اللي بيتحقق منه.
        """
        registry = FakeRegistry()
        # النسخة اللي قبل #149 كتبت برنامج Qt تحت الاسم المشترك
        explorer_menu.register(self.OLD_QT, None, registry=registry, product="subflow")
        explorer_menu.register(self.NEW_QT, None, registry=registry, product="subflow4",
                               exists=self.exists_only("Mihbar4.exe"))
        commands = self.commands(registry)
        self.assertEqual(list(commands), [explorer_menu.key_path("subflow4") + "\\command"],
                         commands)
        self.assertIn("Mihbar4.exe", commands[explorer_menu.key_path("subflow4") + "\\command"])

    def test_the_adopted_key_carries_the_new_label_not_the_old_one(self):
        registry = FakeRegistry()
        explorer_menu.register(self.OLD_QT, None, registry=registry, product="subflow")
        explorer_menu.register(self.NEW_QT, None, registry=registry, product="subflow4",
                               exists=self.exists_only("Mihbar4.exe"))
        key = explorer_menu.key_path("subflow4")
        self.assertEqual(registry.values[key][""], explorer_menu.product_label("subflow4"))
        self.assertNotIn("SubFlow 4", registry.values[key][""])

    def test_uninstalling_one_product_leaves_the_other_in_the_same_folder(self):
        for first, second in (("subflow", "subflow4"), ("subflow4", "subflow")):
            registry = FakeRegistry()
            explorer_menu.register(self.NEW_TK, None, registry=registry, product="subflow",
                                   exists=lambda path: True)
            explorer_menu.register(self.NEW_QT, None, registry=registry, product="subflow4",
                                   exists=lambda path: True)
            explorer_menu.unregister(registry=registry, product=first,
                                     launcher=self.NEW_TK if first == "subflow" else self.NEW_QT)
            self.assertIn(explorer_menu.key_path(second), registry.values,
                          "uninstalling %s took %s with it" % (first, second))

    def test_a_stale_copy_of_the_same_product_is_still_removed_after_the_rename(self):
        registry = FakeRegistry()
        explorer_menu.register(self.OLD_QT, None, registry=registry, product="subflow4")
        explorer_menu.register(self.NEW_QT, None, registry=registry, product="subflow4",
                               exists=self.exists_only("Mihbar4.exe"))
        self.assertEqual(list(self.commands(registry)),
                         [explorer_menu.key_path("subflow4") + "\\command"])

    def test_a_copy_in_another_folder_is_not_adopted_or_removed(self):
        registry = FakeRegistry()
        explorer_menu.register(self.ELSEWHERE, None, registry=registry, product="subflow4")
        explorer_menu.register(self.NEW_QT, None, registry=registry, product="subflow4",
                               exists=self.exists_only("Mihbar4.exe"))
        commands = self.commands(registry)
        self.assertIn(explorer_menu.key_path("subflow4") + "\\command", commands)
        self.assertIn("Mihbar4.exe", commands[explorer_menu.key_path("subflow4") + "\\command"])

    def test_the_four_exe_names_map_to_two_products(self):
        self.assertEqual(explorer_menu.product_for_exe("Mihbar.exe"), "subflow")
        self.assertEqual(explorer_menu.product_for_exe("Mihbar4.exe"), "subflow4")
        self.assertEqual(explorer_menu.product_for_exe("SubFlow.exe"), "subflow")
        self.assertEqual(explorer_menu.product_for_exe("SubFlow4.exe"), "subflow4")
        # من غير --product، البرنامج الشغّال هو اللي بيقول
        original = sys.executable
        try:
            sys.executable = r"C:\App\Mihbar4.exe"
            self.assertEqual(explorer_menu.split_product(["--register-shell"]),
                             ("subflow4", ["--register-shell"]))
        finally:
            sys.executable = original

    def test_a_launcher_in_the_same_folder_with_a_different_product_is_never_treated_as_the_same_program(self):
        self.assertFalse(explorer_menu._same_program(
            '"%s" --open-paths "%%1"' % self.OLD_TK, self.NEW_QT))
        self.assertTrue(explorer_menu._same_program(
            '"%s" --open-paths "%%1"' % self.OLD_QT, self.NEW_QT))

    def test_the_legacy_shared_key_is_kept_when_the_old_executable_still_exists(self):
        """الضابط السالب للتنضيف: برنامج لسه مسطّب ما بيتشالش.

        النسخة القديمة من Tk لسه على الجهاز باسمها القديم، فمفتاحها وأمره
        بيفضلوا زي ما هما.
        """
        registry = FakeRegistry()
        explorer_menu.register(self.OLD_TK, None, registry=registry, product="subflow")
        explorer_menu.register(self.NEW_QT, None, registry=registry, product="subflow4",
                               exists=lambda path: True)
        tk_key = explorer_menu.key_path("subflow")
        self.assertIn(tk_key, registry.values)
        self.assertIn("SubFlow.exe", registry.values[tk_key + "\\command"][""])


if __name__ == "__main__":
    unittest.main()
