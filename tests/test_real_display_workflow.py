# -*- coding: utf-8 -*-
"""حارس جوب العرض الحقيقي: المنصة ومعاها شاشة، والتحميل اللي فشل مش ملف غلط.

الجوب ده مش من الـcontexts المطلوبة، فأي حاجة فيه بتتكسر بترجع بصمت. الملف
ده بيقرا الـworkflow كنص زي `test_verdict_gate_workflow.py`، وبيشغّل سطر
المنصة نفسه على PySide6 مزيّف عشان يثبت إنه بيفشل فعلًا في الحالتين.
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(HERE, ".github", "workflows", "windows-qt-tests.yml")

PLATFORM_STEP = "Record the head, the Qt version and the platform the tests get"
FFMPEG_STEP = "Put a pinned ffmpeg on PATH"

STUB_INIT = '__version__ = "stub"\n'

STUB_QT = '''
import os


class _App:
    def platformName(self):
        return os.environ.get("STUB_PLATFORM", "windows")

    def screens(self):
        return [object()] * int(os.environ.get("STUB_SCREENS", "1"))


def QApplication(argv=None):
    return _App()
'''


def read():
    with open(WORKFLOW, "r", encoding="utf-8") as handle:
        return handle.read()


def step(text, name):
    """خطوة واحدة، من `      - name: <name>` لحد الخطوة اللي بعدها."""
    match = re.search(r"^      - name: %s\n(.*?)(?=^      - name: |\Z)"
                      % re.escape(name), text, re.MULTILINE | re.DOTALL)
    assert match, "no step %r" % name
    return match.group(1)


def platform_command(text):
    match = re.search(r'python -c "([^"]*QApplication[^"]*)"',
                      step(text, PLATFORM_STEP))
    assert match, "the platform step has no python command"
    return match.group(1)


class ThePlatformStep(unittest.TestCase):
    """اسم الجوب بيدّعي شاشة، فالخطوة تتحقق من الاتنين: المنصة والشاشة."""

    def run_command(self, platform, screens):
        folder = tempfile.mkdtemp()
        package = os.path.join(folder, "PySide6")
        os.makedirs(package)
        with open(os.path.join(package, "__init__.py"), "w", encoding="utf-8") as handle:
            handle.write(STUB_INIT)
        with open(os.path.join(package, "QtWidgets.py"), "w", encoding="utf-8") as handle:
            handle.write(STUB_QT)
        env = dict(os.environ, PYTHONPATH=folder, STUB_PLATFORM=platform,
                   STUB_SCREENS=str(screens))
        return subprocess.run([sys.executable, "-c", platform_command(read())],
                              capture_output=True, text=True, env=env)

    def test_windows_with_a_screen_passes(self):
        result = self.run_command("windows", 1)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("screens: 1", result.stdout)

    def test_a_platform_that_is_not_windows_fails(self):
        result = self.run_command("offscreen", 1)
        self.assertNotEqual(0, result.returncode,
                            "an offscreen platform passed the real-display step")

    def test_windows_with_no_screen_fails(self):
        """المنصة لوحدها مش دليل: بلاجن ويندوز على رانر من غير شاشة بيدي windows و0 screens."""
        result = self.run_command("windows", 0)
        self.assertNotEqual(0, result.returncode,
                            "Qt saw no screen and the step still passed: the job's "
                            "name is a claim nothing checks")


class TheFFmpegSources(unittest.TestCase):
    def test_a_download_failure_is_not_a_hash_mismatch(self):
        """الاتنين فشل، بس واحد منهم بيقول حاجة تانية عن الرانر."""
        block = step(read(), FFMPEG_STEP)
        self.assertIn("download-failed", block)
        self.assertIn("hash-mismatch", block)
        self.assertIn("ffmpeg sources:", block)
        self.assertIn("$outcomes", block)

    def test_the_two_sources_are_named_as_different_distributions(self):
        block = step(read(), FFMPEG_STEP)
        self.assertIn("different distributions", block)
        self.assertNotIn("the same build", block)


if __name__ == "__main__":
    unittest.main()
