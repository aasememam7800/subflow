# -*- coding: utf-8 -*-
"""اختبارات بوّابة رموز الدمج (tools/merge_symbols.py).

كل اختبار بيبني مستودع صغير ويصنع دمج حقيقي: فرع بيضيف دالة، وفرع تاني
بيغيّر نفس الملف، والدمج بيتحل بنسخة ناقصة — زي اللي حصل مع
`set_key_state` بالظبط.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "merge_symbols.py")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import merge_symbols  # noqa: E402


def run(repo, *args):
    out = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True)
    if out.returncode != 0:
        raise AssertionError("git %s: %s" % (" ".join(args), out.stderr))
    return out.stdout


def write(repo, path, text):
    full = os.path.join(repo, path)
    os.makedirs(os.path.dirname(full) or repo, exist_ok=True)
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(text)


class MergeSymbolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="merge-symbols-")
        self.repo = self.tmp
        run(self.repo, "init", "-q", "-b", "main")
        run(self.repo, "config", "user.email", "t@example.com")
        run(self.repo, "config", "user.name", "t")
        write(self.repo, "translate.py",
              "KEY_STATE = {}\n\n\ndef reader():\n    return KEY_STATE\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "main")

    def tearDown(self):
        merge_symbols_remove(self.tmp)

    def merge_that_drops_the_writer(self):
        run(self.repo, "checkout", "-q", "-b", "side")
        write(self.repo, "translate.py",
              "KEY_STATE = {}\n\n\ndef reader():\n    return KEY_STATE\n\n\n"
              "def set_key_state(states):\n    KEY_STATE.update(states)\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "writer")
        run(self.repo, "checkout", "-q", "main")
        write(self.repo, "translate.py",
              "KEY_STATE = {}\n\n\ndef reader():\n    return dict(KEY_STATE)\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "reader moved on")
        # الدمج بيتحل بنسخة main: الكاتب بيضيع
        out = subprocess.run(["git", "-C", self.repo, "merge", "side"],
                             capture_output=True, text=True)
        self.assertNotEqual(out.returncode, 0, "the merge should conflict")
        write(self.repo, "translate.py",
              "KEY_STATE = {}\n\n\ndef reader():\n    return dict(KEY_STATE)\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "merge, writer lost")

    def gate(self, *args):
        return merge_symbols.main(["--repo", self.repo, "--base", "main~2",
                                   "--head", "HEAD"] + list(args))

    def test_a_name_a_merge_parent_defined_and_the_result_lost_fails(self):
        self.merge_that_drops_the_writer()
        self.assertEqual(self.gate(), 1, "the lost set_key_state must fail the gate")

    def test_the_same_loss_passes_once_it_is_written_down_with_a_reason(self):
        self.merge_that_drops_the_writer()
        allowlist = os.path.join(self.tmp, "allow.txt")
        with open(allowlist, "w", encoding="utf-8") as handle:
            handle.write("module: translate.py\nname: set_key_state\n"
                         "decision: dropped\nreason: the writer moved to the engine, "
                         "which sets the state before it is read\n")
        self.assertEqual(self.gate("--allowlist", allowlist), 0)

    def test_a_merge_that_keeps_both_sides_passes(self):
        run(self.repo, "checkout", "-q", "-b", "side")
        write(self.repo, "translate.py",
              "KEY_STATE = {}\n\n\ndef reader():\n    return KEY_STATE\n\n\n"
              "def set_key_state(states):\n    KEY_STATE.update(states)\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "writer")
        run(self.repo, "checkout", "-q", "main")
        write(self.repo, "other.py", "def helper():\n    return 1\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "other")
        subprocess.run(["git", "-C", self.repo, "merge", "--no-edit", "side"],
                       capture_output=True, text=True)
        self.assertEqual(self.gate(), 0, "nothing was lost, so nothing to name")

    def test_one_reason_covers_a_whole_deleted_module(self):
        self.merge_that_drops_the_writer()
        allowlist = os.path.join(self.tmp, "allow.txt")
        with open(allowlist, "w", encoding="utf-8") as handle:
            handle.write("module: translate.py\ndecision: deleted\n"
                         "reason: the module went with the page suite; the behaviour "
                         "is covered by the shell's own tests\n")
        self.assertEqual(self.gate("--allowlist", allowlist), 0,
                         "a module-level entry names every loss in that module")

    def test_private_names_are_not_the_gates_business(self):
        self.assertEqual(merge_symbols.public_names("def _hidden():\n    pass\n"), set())
        self.assertEqual(merge_symbols.public_names("def shown():\n    pass\n"), {"shown"})

    def test_a_name_that_now_comes_from_an_import_is_not_a_loss(self):
        """الاسم اللي بقى alias لاستيراد لسه متاح، مش ضايع.

        SUBTITLE_EXTS اتحوّل من tuple لـ`from subtitles import SUBTITLE_FORMATS
        as SUBTITLE_EXTS`، والبوّابة كانت بتقرا التعريفات بس فتقول إنه ضاع.
        """
        source = ("from subtitles import SUBTITLE_FORMATS as SUBTITLE_EXTS\n"
                  "import os.path\n"
                  "from json import loads\n"
                  "from star import *\n")
        self.assertEqual(merge_symbols.imported_names(source),
                         {"SUBTITLE_EXTS", "os", "loads"})
        self.assertEqual(merge_symbols.available_names(source),
                         {"SUBTITLE_EXTS", "os", "loads"})
        # الأب بيتقاس بالتعريف وحده: استيراد في ملف قديم مش اسم عام.
        self.assertEqual(merge_symbols.public_names(source), set())

    def test_a_merge_where_the_result_imports_the_name_instead_of_defining_it_passes(self):
        """الدمج اللي بيحوّل الثابت لاستيراد مش غياب، والبوّابة لازم تسيبه يعدي.

        ده شكل SUBTITLE_EXTS بالظبط: فرع لسه معرّف الثابت، وmain حوّله
        لـ`from x import y as SUBTITLE_EXTS`، والدمج خد نسخة الاستيراد.
        """
        run(self.repo, "checkout", "-q", "-b", "side")
        write(self.repo, "translate.py",
              "KEY_STATE = {}\n\n\ndef reader():\n    return KEY_STATE\n\n\n"
              "def side_helper():\n    return 2\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "side keeps the constant and adds a helper")
        run(self.repo, "checkout", "-q", "main")
        write(self.repo, "translate.py",
              "from state import KEY_STATE\n\n\ndef reader():\n    return KEY_STATE\n")
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-q", "-m", "the key state moved to state.py")
        # git بيدمج ده لوحده: التعريف اتشال في ناحية والمساعد اتضاف في الناحية
        # التانية، فالنتيجة استيراد + المساعد. ده نفس شكل الدمج الحقيقي.
        subprocess.run(["git", "-C", self.repo, "merge", "--no-edit", "side"],
                       capture_output=True, text=True)
        self.assertIn("from state import KEY_STATE",
                      open(os.path.join(self.repo, "translate.py"), encoding="utf-8").read(),
                      "the merged file should carry the import")
        self.assertEqual(self.gate(), 0,
                         "a name that is still imported has not been lost")


def merge_symbols_remove(path):
    import shutil
    for root, dirs, files in os.walk(path):
        for name in files:
            os.chmod(os.path.join(root, name), 0o700)
        for name in dirs:
            os.chmod(os.path.join(root, name), 0o700)
    shutil.rmtree(path, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
