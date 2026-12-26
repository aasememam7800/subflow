# -*- coding: utf-8 -*-
"""الترقية بتتجرّب من الإصدار اللي نزل فعلًا، وبتشتغل على كل تغيير.

عيبين في ملف واحد:
1. `paths:` كانت بتخلي الوظيفة تغيب بالظبط عن التغييرات اللي بتكسر الترقية -
   نهج، مفتاح ريجستري، خطوة تلمس مجلد البيانات. وفحص بيغيب ما ينفعش يبقى
   مطلوب: مطلوب + غايب = كل دمج ما بيلمسش المسارات دي بيتقفل.
2. الـ"قبل" كان بيتبني من كوميت مثبت، واللي بيحدد الشكل هو **الإصدار المنشور**:
   البايتات اللي الشخص بينزّلها، متأكدين منها بالهاش اللي جيت هَب بيسجّله.
"""
import os
import re
import unittest
import brand

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "upgrade-over-old-install.yml")


def text():
    with open(WORKFLOW, encoding="utf-8") as handle:
        return handle.read()


class UpgradeUsesTheShippedRelease(unittest.TestCase):
    def test_the_job_runs_on_every_pull_request(self):
        body = text()
        on_block = body.split("on:", 1)[1].split("permissions:", 1)[0]
        self.assertIn("pull_request:", on_block)
        self.assertNotIn("paths:", on_block,
                         "the upgrade job is path-filtered again: it will be absent from "
                         "the changes that break an upgrade, and a check that can be absent "
                         "cannot be required")

    def test_the_before_install_is_the_published_release(self):
        body = text()
        self.assertIn("releases/download", body,
                      "the before-install is built from a commit again instead of being "
                      "the release a person downloads")
        self.assertNotIn("git worktree add --detach base", body,
                         "the old version is built here again; the question is what happens "
                         "to an install that exists in the world")

    def test_the_release_asset_is_checked_by_its_hash(self):
        body = text()
        self.assertRegex(body, r"\$sha = '[0-9a-f]{64}'",
                         "the pinned release asset has no sha256 to check it against")
        self.assertIn("Get-FileHash", body)
        self.assertIn("$actual -ne $sha", body,
                      "the hash is recorded but nothing compares it")

    def test_the_before_asset_is_still_the_old_product(self):
        body = text()
        self.assertIn("SubFlow4_Setup_v", body,
                      "the pinned asset is no longer the pre-rename product, so the job "
                      "would upgrade the product with itself and pass while testing nothing")

    def test_the_installer_removes_the_previous_internals(self):
        """الترقية بتمسح مجلد البناء الداخلي القديم قبل ما تنسخ الجديد.

        اتشاف على ترقية حقيقية من v4.0.0: httpcore2 وhttpx2 فضلوا في _internal
        بعد الترقية بـdist-info بتاعتهم، والتطبيق بيستورد من مجلد نصه من نسختين.
        """
        iss = os.path.join(ROOT, "installer_qt.iss")
        with open(iss, encoding="utf-8") as handle:
            body = handle.read()
        # من أول السطر: تعليق بينادي على القسم مش هو القسم.
        header = re.search(r"^\[InstallDelete\]", body, re.M)
        self.assertIsNotNone(header, "no [InstallDelete] section")
        rest = body[header.end():]
        end = re.search(r"^\[", rest, re.M)
        section = rest[:end.start()] if end else rest
        self.assertIn('Type: filesandordirs; Name: "{app}\\_internal"', section,
                      "the installer no longer clears _internal before copying, so a "
                      "package the previous build shipped outlives the upgrade")

    def test_the_header_says_which_release_it_upgrades_from(self):
        body = text()
        self.assertIn("only published release", body,
                      "the file no longer says that v4.0.0 is the only shipped release, so "
                      "a reader would take the pin for a chosen history")


if __name__ == "__main__":
    unittest.main()
