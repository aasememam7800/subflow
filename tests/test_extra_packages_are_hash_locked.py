# -*- coding: utf-8 -*-
"""صفحة الحزم بتركّب من بصمة، مش من اسم.

العيب اللي الملف ده اتكتب عشانه (P1-20): `install` و`update_packages` في
صفحة الحزم كانوا بينادوا `pip install <name>` و`pip install --upgrade <name>`
على طول. الاسم من غير نسخة معناه إن اللي بيتركّب النهاردة مش اللي هيتركّب
بكرة، ومن غير بصمة معناه إن مفيش حاجة بتقارن الملفات باللي البرنامج اتجرّب
عليه - وده بالظبط اللي `requirements-win-py311.txt` موجود عشانه في مسار
التثبيت الأول، والاستثناء الوحيد كان الإضافات.

الشكل الجديد تلات خطوات: تنزيل الـwheels (هي واعتمادياتها)، بصمة كل واحد،
وبعدين تركيب من الفولدر ده بـ`--no-index --require-hashes`. البصمات بتتكتب
في ملف قفل جنب البرنامج، فتركيب أو تحديث تاني لنفس الحزمة على الجهاز ده
بيتقارن بالمسجّل.

الاختبارات هنا بتشتغل على `run_cmd` مزيّف: التنزيل بيكتب wheels وهمية في
الفولدر اللي الأمر طلبه، والتركيب بيقرا ملف المتطلبات اللي اتولّد قبل ما
الفولدر يتمسح. مفيش شبكة ومفيش pip حقيقي.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import video_clean as vc  # noqa: E402


class FakePip(object):
    """pip مزيّف: بينزّل wheels وهمية، وبيقرا ملف المتطلبات وقت التركيب."""

    def __init__(self, wheels=("demo-1.0-py3-none-any.whl",), contents=None):
        self.wheels = list(wheels)
        self.contents = contents or {}
        self.commands = []
        self.requirements = None

    def __call__(self, command, **kwargs):
        command = list(command)
        self.commands.append(command)
        if "download" in command:
            folder = command[command.index("-d") + 1]
            for name in self.wheels:
                with open(os.path.join(folder, name), "wb") as handle:
                    handle.write(self.contents.get(name, name.encode("utf-8")))
            return ""
        if "-r" in command:
            self.requirements = open(command[command.index("-r") + 1],
                                     encoding="utf-8").read()
        return ""

    def installs(self):
        return [command for command in self.commands if "install" in command]


class TheExtrasPathIsLocked(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lock = os.path.join(folder.name, "packages.lock.json")

    def install(self, pip, names=("demo",)):
        return vc.install_locked(list(names), run=pip, lock_path=self.lock)

    def test_it_downloads_then_installs_from_the_hashes_it_computed(self):
        pip = FakePip()
        self.install(pip)
        kinds = ["download" if "download" in command else "install"
                 for command in pip.commands]
        self.assertEqual(kinds, ["download", "install"],
                         "the extras path did not download first and install after")
        install = pip.installs()[0]
        self.assertIn("--require-hashes", install,
                      "the extras install runs pip without --require-hashes")
        self.assertIn("--no-index", install,
                      "the extras install is allowed to reach the index after the "
                      "download step")
        self.assertIn("--find-links", install)
        self.assertIn("--only-binary=:all:", pip.commands[0],
                      "the download step may build from an sdist on the user's machine")

    def test_the_requirement_set_covers_every_wheel_not_just_the_typed_name(self):
        pip = FakePip(wheels=("demo-1.0-py3-none-any.whl",
                              "demo_helper-2.1-py3-none-any.whl"))
        self.install(pip)
        self.assertIsNotNone(pip.requirements, "no requirement set was generated")
        lines = [line for line in pip.requirements.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2,
                         "the requirement set does not cover every downloaded wheel: %r"
                         % pip.requirements)
        self.assertTrue(any(line.startswith("demo==1.0 ") for line in lines),
                        "the typed package is not pinned by version: %r" % pip.requirements)
        self.assertTrue(any(line.startswith("demo-helper==2.1 ") for line in lines),
                        "the dependency is missing from the set: %r" % pip.requirements)
        self.assertTrue(all("--hash=sha256:" in line for line in lines),
                        "a line in the requirement set carries no hash: %r" % pip.requirements)

    def test_the_hashes_stay_after_the_install(self):
        pip = FakePip(wheels=("demo-1.0-py3-none-any.whl",
                              "demo_helper-2.1-py3-none-any.whl"))
        self.install(pip)
        lock = json.load(open(self.lock, encoding="utf-8"))
        self.assertEqual(sorted(lock), ["demo", "demo-helper"],
                         "the lock does not keep the whole set: %r" % lock)
        for name, entry in lock.items():
            self.assertTrue(entry.get("version"), "%s has no version in the lock" % name)
            self.assertEqual(len(entry.get("sha256", "")), 64,
                             "%s has no sha256 in the lock" % name)

    def test_a_package_with_no_wheel_installs_nothing_and_says_so(self):
        pip = FakePip(wheels=())
        with self.assertRaises(vc.PackageLockError) as caught:
            self.install(pip, names=("sdistonly",))
        self.assertIn("sdistonly", str(caught.exception),
                      "the refusal does not name the package")
        self.assertEqual(pip.installs(), [],
                         "a package with no wheel still ran an install")

    def test_a_wheel_that_changed_since_the_lock_refuses_with_both_hashes(self):
        pip = FakePip(contents={"demo-1.0-py3-none-any.whl": b"first bytes"})
        self.install(pip)
        first = json.load(open(self.lock, encoding="utf-8"))["demo"]["sha256"]

        again = FakePip(contents={"demo-1.0-py3-none-any.whl": b"other bytes"})
        with self.assertRaises(vc.PackageLockError) as caught:
            self.install(again)
        message = str(caught.exception)
        self.assertIn("demo", message, "the refusal does not name the package")
        self.assertIn(first[:12], message,
                      "the refusal does not show the recorded hash")
        self.assertEqual(again.installs(), [],
                         "a changed wheel was installed anyway")

    def test_a_newer_version_is_an_update_and_installs(self):
        """التحديث لازم يعدي: النسخة الجديدة ملف تاني، وده مش تبديل ولا هجوم.

        العيب اللي الاختبار ده اتكتب عشانه: القفل كان بيقارن البصمة بس، فأي
        نسخة جديدة كانت بتترفض كأن حد بدّل الملف، وصفحة الحزم كانت بتقول
        «فيه ملف تاني» على تحديث عادي. النسخة الأولى في القفل هي اللي بتفرّق
        بين تحديث وتبديل.
        """
        pip = FakePip(contents={"demo-1.0-py3-none-any.whl": b"one"})
        self.install(pip)
        upgrade = FakePip(wheels=("demo-2.0-py3-none-any.whl",),
                          contents={"demo-2.0-py3-none-any.whl": b"two"})
        self.install(upgrade)
        self.assertEqual(len(upgrade.installs()), 1,
                         "a normal upgrade was refused as if the wheel had been swapped")
        lock = json.load(open(self.lock, encoding="utf-8"))["demo"]
        self.assertEqual(lock["version"], "2.0", "the lock did not move to the new version")
        self.assertEqual(len(lock["sha256"]), 64)

    def test_an_update_that_brings_a_new_dependency_installs(self):
        pip = FakePip(wheels=("demo-1.0-py3-none-any.whl",
                              "demo_helper-2.1-py3-none-any.whl"),
                      contents={"demo-1.0-py3-none-any.whl": b"one",
                                "demo_helper-2.1-py3-none-any.whl": b"helper-1"})
        self.install(pip)
        upgrade = FakePip(wheels=("demo-2.0-py3-none-any.whl",
                                  "demo_helper-3.0-py3-none-any.whl"),
                          contents={"demo-2.0-py3-none-any.whl": b"two",
                                    "demo_helper-3.0-py3-none-any.whl": b"helper-2"})
        self.install(upgrade)
        self.assertEqual(len(upgrade.installs()), 1,
                         "an upgrade that moves a dependency was refused")
        lock = json.load(open(self.lock, encoding="utf-8"))
        self.assertEqual(lock["demo"]["version"], "2.0")
        self.assertEqual(lock["demo-helper"]["version"], "3.0")

    def _write_lock(self, entry):
        with open(self.lock, "w", encoding="utf-8") as handle:
            json.dump({"demo": entry}, handle)

    def test_an_entry_with_no_version_refuses_instead_of_skipping_the_check(self):
        """قفل قديم من غير نسخة: التحقق مستحيل، فبينقف - مش بيعدّي في صمت."""
        self._write_lock({"sha256": "0" * 64})
        pip = FakePip()
        with self.assertRaises(vc.PackageLockError) as caught:
            self.install(pip)
        message = str(caught.exception)
        self.assertIn("version", message, "the refusal does not name the missing field")
        self.assertIn("demo", message, "the refusal does not name the package")
        self.assertEqual(pip.installs(), [],
                         "an entry that cannot be verified still installed")

    def test_an_entry_with_no_hash_refuses_instead_of_skipping_the_check(self):
        self._write_lock({"version": "1.0"})
        pip = FakePip()
        with self.assertRaises(vc.PackageLockError) as caught:
            self.install(pip)
        self.assertIn("sha256", str(caught.exception),
                      "the refusal does not name the missing field")
        self.assertEqual(pip.installs(), [],
                         "an entry that cannot be verified still installed")

    def test_a_lock_in_the_older_shape_refuses(self):
        """الشكل القديم (بصمة لوحدها، مش قاموس) ما يعدّيش كأنه قفل سليم."""
        with open(self.lock, "w", encoding="utf-8") as handle:
            json.dump({"demo": "0" * 64}, handle)
        pip = FakePip()
        with self.assertRaises(vc.PackageLockError) as caught:
            self.install(pip)
        self.assertIn("demo", str(caught.exception))
        self.assertEqual(pip.installs(), [],
                         "a lock in the older shape still installed")

    def test_the_lock_is_written_through_the_atomic_path(self):
        """القفل بيتكتب ذريًا: لولا ده، انقطاع كهربا بيسيب بصمات نصها ضايع."""
        real = vc.atomic_write
        seen = []

        def watched(path, *args, **kwargs):
            seen.append(str(path))
            return real(path, *args, **kwargs)

        with mock.patch.object(vc, "atomic_write", watched):
            self.install(FakePip())
        self.assertIn(os.path.abspath(self.lock), [os.path.abspath(path) for path in seen],
                      "packages.lock.json was not written through atomic_write")

    def test_a_reinstall_of_the_same_bytes_is_allowed(self):
        pip = FakePip(contents={"demo-1.0-py3-none-any.whl": b"same bytes"})
        self.install(pip)
        again = FakePip(contents={"demo-1.0-py3-none-any.whl": b"same bytes"})
        self.install(again)
        self.assertEqual(len(again.installs()), 1,
                         "the same bytes were refused on a second install")


if __name__ == "__main__":
    unittest.main()
