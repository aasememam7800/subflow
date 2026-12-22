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


def branch(lines, opener):
    """(أول سطر، آخر سطر) للبلوك اللي بيفتحه السطر اللي فيه opener."""
    start = None
    for index, line in enumerate(lines):
        if opener in line:
            start = index
            break
    assert start is not None, "no line in the step contains %r" % opener
    depth = lines[start].count("{")
    assert depth > 0, "%r opens no block" % opener
    for index in range(start + 1, len(lines)):
        depth += lines[index].count("{") - lines[index].count("}")
        if depth <= 0:
            return start, index
    raise AssertionError("the block opened by %r never closes" % opener)


def text(lines, span):
    return "\n".join(lines[span[0]:span[1] + 1])


class TheFFmpegSources(unittest.TestCase):
    """الفشلين بيتسجلوا في الفرعين اللي بيولّدوهم، مش في نص الرسالة."""

    def setUp(self):
        self.lines = step(read(), FFMPEG_STEP).splitlines()

    def test_a_fetch_that_never_completed_is_recorded_as_download_failed(self):
        catch = text(self.lines, branch(self.lines, "} catch {"))
        self.assertIn("$script:outcome = 'download-failed'", catch,
                      "the catch branch does not record that the fetch failed")

    def test_wrong_bytes_are_recorded_as_a_hash_mismatch(self):
        mismatch = text(self.lines, branch(self.lines, "if ($actual -ne $Sha.ToLower()) {"))
        self.assertIn("$script:outcome = 'hash-mismatch'", mismatch,
                      "the mismatch branch does not record that the bytes were wrong")

    def test_a_verified_source_is_recorded_before_it_is_returned(self):
        _start, end = branch(self.lines, "if ($actual -ne $Sha.ToLower()) {")
        tail = self.lines[end + 1:]
        self.assertTrue(tail, "nothing follows the mismatch branch")
        self.assertEqual("$script:outcome = 'verified'", tail[0].strip(),
                         "a verified download is not recorded before it is returned")
        self.assertEqual("return $true", tail[1].strip())

    def test_the_outcome_is_collected_per_source_and_printed(self):
        span = branch(self.lines, "foreach ($source in $sources) {")
        loop = text(self.lines, span)
        collected = '$outcomes += "$($source.Name)=$($script:outcome)"'
        self.assertEqual(2, loop.count(collected),
                         "the loop does not collect the outcome on both paths")
        after = "\n".join(self.lines[span[1]:])
        self.assertIn('Write-Host ("ffmpeg sources: " + ($outcomes -join \' \'))', after,
                      "the collected outcomes are never printed")

    def test_the_failure_message_names_each_source(self):
        self.assertIn('"no ffmpeg source could be downloaded and verified ("', "\n".join(self.lines),
                      "the failure message does not carry the per-source outcomes")

    def test_the_two_sources_are_named_as_different_distributions(self):
        block = step(read(), FFMPEG_STEP)
        self.assertIn("different distributions", block)
        self.assertNotIn("the same build", block)


if __name__ == "__main__":
    unittest.main()
