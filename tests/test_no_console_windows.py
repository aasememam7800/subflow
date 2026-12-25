# -*- coding: utf-8 -*-
"""مفيش نافذة كونسول من أي عملية ابن بيبدأها البرنامج.

كل عملية بتتولّد من غير CREATE_NO_WINDOW على ويندوز بتفتح كونسول أسود للحظة،
وده اللي المستخدم شافه عند الإقلاع (ffmpeg بيتشغّل لحساب موجة الصوت وقبل كده
لقياس الصمت). العيب ده مش بيبان في اختبار سلوكي على لينكس، فالاختبار بيفحص
الاستدعاءات نفسها.

الفحص بيمشي على الشجرة كلها مش على قايمة ملفات: قايمة اتكتبت مرة بتتقادم في
صمت، وأول موديول جديد بيبدأ عملية كان هيعدّي. ولو ملف ما اتحلّلش، الاختبار
بيفشل ويقول اسمه - مش بيتخطاه.

القاعدة: أي subprocess.run/Popen/check_output/check_call/call لازم يمرّر
creationflags، إلا لو الأمر نفسه مش بيشتغل على ويندوز أصلًا.
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPAWNERS = {"run", "Popen", "check_output", "check_call", "call"}
# برامج فتح الملفات على لينكس/ماك: مش موجودة على ويندوز، فمفيش كونسول يفتح هناك
NON_WINDOWS_COMMANDS = {"xdg-open", "open", "gio", "sensible-browser"}

# مستثنى بقرار مكتوب، مش لأن الفحص ما وصلهوش:
# - tests/ و tools/: أدوات مطوّر وتوابع اختبار، بتشتغل من تيرمنال أو بتلف
#   المحرك نفسه بدل ما تبدأ عملية.
# - selftest.py و e2e_smoke.py و check_release.py: نقط دخول بتشتغل من
#   كونسول أصلًا (فحص النسخة وبوابة الإصدار)، فالنافذة السوداء بيئتها الطبيعية.
SKIP_DIRS = {"tests", "tools", "bench", "build", "dist", "node_modules", ".git",
             "__pycache__", ".venv", ".venv-build", "preview-e2e", "e2e"}
SKIP_FILES = {"selftest.py", "e2e_smoke.py", "check_release.py"}


def tree_files():
    """كل ملفات .py في الشجرة، ما عدا المستثنى المكتوب فوق.

    المسارات بشرطة قدامية على كل الأنظمة: الفحص بيرجّع مسارات في رسايل
    الفشل، والمسار اللي بيتكتب `subflow_qt\\window.py` على ويندوز و
    `subflow_qt/window.py` على لينكس بيخلّي نفس الاختبار ينجح في مكان
    ويفشل في مكان.
    """
    found = []
    for folder, dirs, names in os.walk(ROOT):
        # الاستثناء بالاسم المجرّد مش بالمسار: مقارنة مسار بـ"tests" بتفشل
        # على ويندوز اللي بيرجّع "tests\\..."
        dirs[:] = sorted(name for name in dirs
                         if os.path.basename(name) not in SKIP_DIRS
                         and not name.startswith("."))
        for name in sorted(names):
            if not name.endswith(".py") or os.path.basename(name) in SKIP_FILES:
                continue
            found.append(os.path.relpath(os.path.join(folder, name), ROOT)
                         .replace(os.sep, "/").replace("\\", "/"))
    return found


def spawn_calls(path):
    """(السطر، الاسم، الأمر، الوسائط) لكل استدعاء عملية في الملف ده."""
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=path)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if not (isinstance(function, ast.Attribute) and function.attr in SPAWNERS):
            continue
        if not (isinstance(function.value, ast.Name) and "subprocess" in function.value.id):
            continue
        keywords = {keyword.arg for keyword in node.keywords}
        command = ""
        if node.args and isinstance(node.args[0], (ast.List, ast.Tuple)) and node.args[0].elts:
            first = node.args[0].elts[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                command = first.value
        yield node.lineno, function.attr, command, keywords, node


def _spawns_through_the_owner(node):
    """الـ**kwargs جاية من childproc.spawn_kwargs؟ ده المالك اللي بيحط العلامة.

    الفحص بيرفض **kwargs لأن الوسائط مش ظاهرة فيه، وده صح: ما ينفعش نشهد على
    حاجة مش شايفينها. بس لما الوسائط تيجي من المالك الوحيد اللي بيحط
    CREATE_NO_WINDOW، الشهادة بتتحوّل من الاستدعاء نفسه للسطر اللي بيعمل
    العلامة - والاختبار اللي تحت بيثبت إن المالك بيحطها فعلًا.
    """
    for keyword in node.keywords:
        if keyword.arg is not None:
            continue
        value = keyword.value
        if not isinstance(value, ast.Call):
            return False
        func = value.func
        if isinstance(func, ast.Name):
            # داخل childproc.py نفسه: النداء بالاسم المجرّد
            return func.id == "spawn_kwargs"
        return (isinstance(func, ast.Attribute) and func.attr == "spawn_kwargs"
                and isinstance(func.value, ast.Name) and func.value.id == "childproc")
    return False


class NoConsoleWindowTest(unittest.TestCase):
    def test_the_owner_puts_the_flag_in_every_spawn_it_makes(self):
        """الإعفاء اللي فوق بيتسند على الحقيقة دي، مش على الثقة."""
        import childproc
        # العلامة نفسها موجودة على ويندوز بس: على لينكس مفيش كونسول يتخبّى،
        # والقيمة صفر. السؤال اللي بيتسأل هنا هو إن المالك بيعدّي العلامة
        # للـPopen على النظام اللي العلامة ليها معنى فيه.
        if childproc.WINDOWS:
            self.assertTrue(childproc.spawn_flags() & childproc.NO_WINDOW,
                            "childproc.spawn_flags() no longer carries the no-console flag")
        else:
            self.assertEqual(0, childproc.NO_WINDOW)
        kwargs = childproc.spawn_kwargs()
        self.assertIn("creationflags", kwargs)
        self.assertEqual(childproc.spawn_flags(), kwargs["creationflags"])
    def test_the_walk_reaches_the_whole_tree(self):
        """الفحص مش قايمة: الملفات اللي في الشجرة كلها داخلة، والمستثنى مكتوب."""
        files = tree_files()
        self.assertGreater(len(files), 40, "the walk found almost nothing")
        for name in ("engine.py", "video_clean.py", "qc.py",
                     "subflow_qt/window.py", "subflow_qt/worker.py"):
            self.assertIn(name, files, "%s is not covered by the walk" % name)
        for name in sorted(SKIP_FILES):
            self.assertNotIn(name, files, "%s should be excluded by name" % name)
        # وموديول في الجذر بيتلقط لوحده من غير ما حد يضيفه لقايمة
        self.assertIn("explorer_menu.py", files)
        # والمسارات بشكل واحد على كل نظام: مفيش شرطة خلفية في أي مسار
        for name in files:
            self.assertNotIn("\\", name, "a Windows separator leaked into %r" % name)

    def test_every_child_process_is_started_without_a_console(self):
        offenders, unreadable, scanned = [], [], 0
        for path in tree_files():
            try:
                calls = list(spawn_calls(path))
            except (SyntaxError, UnicodeDecodeError) as error:
                # ما ينفعش نتخطى ملف ما اتحلّلش: ده بالظبط الفحص اللي بيوعد
                # بحاجة وما بيعملهاش
                unreadable.append("%s: %s" % (path, error))
                continue
            scanned += len(calls)
            for line, name, command, keywords, node in calls:
                if "creationflags" in keywords:
                    continue
                if os.path.basename(command) in NON_WINDOWS_COMMANDS:
                    continue
                if None in keywords:
                    # **kwargs: الوسائط مش ظاهرة هنا، فما ينفعش نشهد إنها سليمة
                    # - إلا لو جاية من المالك اللي بيحط العلامة بنفسه.
                    if _spawns_through_the_owner(node):
                        continue
                    offenders.append("%s:%d %s(**kwargs)" % (path, line, name))
                    continue
                offenders.append("%s:%d %s(%s)" % (path, line, name, command or "?"))
        self.assertEqual([], unreadable, "files the walk could not read")
        self.assertGreater(scanned, 10, "the walk found no child processes at all")
        self.assertEqual([], offenders,
                         "these child processes open a console window on Windows")


if __name__ == "__main__":
    unittest.main()
