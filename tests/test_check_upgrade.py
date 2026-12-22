# -*- coding: utf-8 -*-
"""فحص الترقية: اللقط قبل الترقية، والتأكد بعدها.

الفحص ده هو النص اللي بيتأكد إن الترقية فوق نسخة مسطّبة عملت الصح: اختصارات
النسخة القديمة راحت، اختصار النسخة الجديدة موجود، والملفات اللي كتبتها النسخة
القديمة لسه زي ما هي.

بيتشغّل هنا على مجلدات مؤقتة بدل ويندوز: الاختصار ملف، فالمجلد المؤقت يكفي
لاختبار المنطق. اللي مش بيتختبر هنا هو التسطيب الحقيقي نفسه.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "check_upgrade.py")


def run(*args):
    return subprocess.run([sys.executable, TOOL] + list(args),
                          capture_output=True, text=True)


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
        self.new_start = self.path("Programs", "Mihbar 4.lnk")
        self.before = self.path("before.json")

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def write(self, path, body):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)

    def record(self):
        return run("record", "--before", self.before,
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
        result = run("verify", "--before", self.before)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_surviving_old_shortcut_fails_and_names_it(self):
        # ده بالظبط العيب اللي النهارده: الاختصار القديم بيفضل بيشاور على exe اتشال
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        self.write(self.new_start, "shortcut")
        result = run("verify", "--before", self.before)
        self.assertEqual(1, result.returncode)
        self.assertIn(self.old_desktop, result.stderr)
        self.assertIn(self.old_start, result.stderr)

    def test_a_missing_new_shortcut_fails_and_names_it(self):
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        result = run("verify", "--before", self.before)
        self.assertEqual(1, result.returncode)
        self.assertIn(self.new_start, result.stderr)

    def test_a_deleted_data_file_fails_and_names_it(self):
        self.install_old()
        self.assertEqual(0, self.record().returncode)
        os.remove(self.old_desktop)
        os.remove(self.old_start)
        self.write(self.new_start, "shortcut")
        os.remove(self.output)
        result = run("verify", "--before", self.before)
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
        result = run("verify", "--before", self.before)
        self.assertEqual(1, result.returncode)
        self.assertIn(self.settings, result.stderr)

    def test_record_refuses_to_snapshot_a_file_that_is_not_there(self):
        self.assertEqual(1, self.record().returncode)
        self.assertFalse(os.path.exists(self.before), "a failed record must not write a snapshot")


class WorkflowWiringTest(unittest.TestCase):
    def test_the_upgrade_job_runs_the_checker_around_a_real_install(self):
        path = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        self.assertIn("tools/check_upgrade.py record", body)
        self.assertIn("tools/check_upgrade.py verify", body)
        # بينسطّب القديم، وبيغيّر حاجة، وبعدين الجديد فوقه
        self.assertIn("installer_qt.iss", body)
        self.assertIn("/VERYSILENT", body)
        self.assertEqual(2, body.count("/VERYSILENT"), "it must install twice: old, then new")


if __name__ == "__main__":
    unittest.main(verbosity=2)
