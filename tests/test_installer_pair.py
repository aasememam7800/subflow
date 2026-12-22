# -*- coding: utf-8 -*-
"""حارس الاسمين: التسطيب بيتنزّل بالاسمين، والاتنين نفس الملف بالظبط.

النسخ المتسطّبة قبل تغيير الاسم بتدوّر على الاسم القديم بس. إصدار بالاسم الجديد
لوحده معناه إن كل النسخ دي ما تلاقيش حاجة تنزّلها، من غير أي رسالة تفهمها.

الاختبارات دي بتشغّل الأداة اللي الـworkflow بيشغّلها فعلاً، في عمليات منفصلة،
على مجلدات صغيرة بدل بناء ويندوز. التلات حالات اللي لازم توقف التسليم:
الاسم القديم غايب، والاسم القديم بتاع بناء قديم، والاسم القديم موجود والبايتات
مختلفة. كل واحدة لازم تخرج بكود مش صفر وتسمّي الملفين.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import installer_pair  # noqa: E402

TOOL = os.path.join(ROOT, "tools", "installer_pair.py")
NEW = "Mihbar4_Setup_v4.0.0.exe"
OLD = "SubFlow4_Setup_v4.0.0.exe"


def run(*args):
    """The tool as CI runs it: a separate process, its own exit code and output."""
    return subprocess.run([sys.executable, TOOL] + list(args),
                          capture_output=True, text=True)


class PairFixture(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.folder, ignore_errors=True))

    def write(self, name, body):
        with open(os.path.join(self.folder, name), "wb") as handle:
            handle.write(body)
        return os.path.join(self.folder, name)

    def installers(self):
        return sorted(name for name in os.listdir(self.folder) if name.endswith(".exe"))


class VerifyTest(PairFixture):
    def test_a_complete_pair_passes(self):
        self.write(NEW, b"MZ installer")
        self.write(OLD, b"MZ installer")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn(NEW, result.stdout)
        self.assertIn(OLD, result.stdout)

    def test_the_old_name_absent_fails_and_names_both(self):
        self.write(NEW, b"MZ installer")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(1, result.returncode, "a missing old name must fail the handoff")
        self.assertIn(NEW, result.stderr)
        self.assertIn(OLD, result.stderr)

    def test_the_old_name_from_an_earlier_build_fails_and_names_both(self):
        # الملف القديم موجود، بس بتاع إصدار قبله: لو الأداة خدت أي SubFlow4_Setup
        # لقيته، الإصدار يعدّي وهو شايل ملف مش بتاعه.
        self.write(NEW, b"MZ installer")
        stale = self.write("SubFlow4_Setup_v3.9.0.exe", b"MZ installer")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(1, result.returncode, "an earlier build's file must fail the handoff")
        self.assertIn(OLD, result.stderr)
        self.assertIn(stale, result.stderr)

    def test_the_old_name_with_different_bytes_fails_and_names_both(self):
        self.write(NEW, b"MZ installer")
        self.write(OLD, b"MZ a different build")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(1, result.returncode, "two different files must fail the handoff")
        self.assertIn(NEW, result.stderr)
        self.assertIn(OLD, result.stderr)

    def test_a_different_size_is_caught_even_when_the_prefix_matches(self):
        self.write(NEW, b"MZ installer")
        self.write(OLD, b"MZ installer and then some")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(1, result.returncode)

    def test_no_new_name_installer_fails(self):
        self.write(OLD, b"MZ installer")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(1, result.returncode)

    def test_another_version_beside_this_one_does_not_interfere(self):
        self.write(NEW, b"MZ installer")
        self.write(OLD, b"MZ installer")
        self.write("Mihbar4_Setup_v3.9.0.exe", b"older build")
        self.write("SubFlow4_Setup_v3.9.0.exe", b"older build")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(0, result.returncode, result.stderr)

    def test_another_versions_pair_that_is_internally_consistent_still_fails(self):
        # الحالة اللي لسه مش مغطّاة: إصدار تاني، جوز ملفات متساويين مع نفسهم، ومش
        # الإصدار اللي بينشر. مقارنة الاتنين ببعض لوحدها كانت هتعدّيه.
        self.write("Mihbar4_Setup_v3.9.0.exe", b"older build")
        self.write("SubFlow4_Setup_v3.9.0.exe", b"older build")
        result = run("--verify", self.folder, "--version", "4.0.0")
        self.assertEqual(1, result.returncode, "a consistent pair from another build must fail")
        self.assertIn(NEW, result.stderr)
        self.assertIn(OLD, result.stderr)
        self.assertNotIn("ok:", result.stdout)

    def test_the_version_is_required_and_never_read_out_of_the_folder(self):
        self.write(NEW, b"MZ installer")
        self.write(OLD, b"MZ installer")
        result = run("--verify", self.folder)
        self.assertNotEqual(0, result.returncode, "no version means no verdict")
        self.assertNotIn("ok:", result.stdout)


class ProduceTest(PairFixture):
    def test_produce_makes_the_old_name_and_passes(self):
        self.write(NEW, b"MZ installer")
        result = run("--produce", self.folder, "--version", "4.0.0")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([NEW, OLD], self.installers())
        self.assertEqual(installer_pair.problems(self.folder, "4.0.0"), [])

    def test_produce_refuses_when_the_installer_it_copies_is_missing(self):
        result = run("--produce", self.folder, "--version", "4.0.0")
        self.assertEqual(1, result.returncode)
        self.assertIn(NEW, result.stderr)

    def test_produce_refuses_a_version_that_is_not_x_y_z(self):
        self.write(NEW, b"MZ installer")
        result = run("--produce", self.folder, "--version", "4.0")
        self.assertEqual(1, result.returncode)
        self.assertEqual([NEW], self.installers(), "it must not write a half-named copy")


class WorkflowUsesTheToolTest(unittest.TestCase):
    """الـworkflow لازم يشغّل الأداة دي، مش نسخة من القاعدة مكتوبة جواه."""

    def read(self, name):
        with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as handle:
            return handle.read()

    def test_the_build_produces_the_pair_with_the_tool(self):
        body = self.read("build-windows.yml")
        self.assertIn("tools/installer_pair.py --produce dist", body)

    def test_the_publish_step_verifies_with_the_tool(self):
        body = self.read("publish-installer.yml")
        self.assertIn('tools/installer_pair.py --verify "$artifact" --version "$version"', body)
        # وتحذير ونسخة كمّل مش مقبولين
        self.assertNotIn("|| true", body.split("tools/installer_pair.py")[1][:200])


if __name__ == "__main__":
    unittest.main(verbosity=2)
