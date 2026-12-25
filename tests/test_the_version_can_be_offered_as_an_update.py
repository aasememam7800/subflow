# -*- coding: utf-8 -*-
"""رقم واحد، وقّدام المنشور.

المحدِّث بيرفض الترقية لما رقم البناء مساوي أو أقدم من المثبّت
(`subflow_update.py:117-118`)، فالبناء اللي رقمه 4.0.0 مش بيوصل لحد - وده اللي
حصل: النسخة فضلت 4.0.0 والبناء الجديد مش باين لأي مستخدم. الاختبار بيسأل عن
الحاجتين اللي بيقوم عليهما ده: الأرقام في الشجرة متساوية (تلاتة: البرنامج،
الـbootstrap، الواجهة)، والبوّابة بترفض المساواة والأقدم.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import bootstrap  # noqa: E402
import subflow_qt  # noqa: E402
import version_ahead  # noqa: E402
import video_clean  # noqa: E402


class OneNumberTest(unittest.TestCase):
    def test_the_three_constants_agree(self):
        self.assertEqual(video_clean.APP_VERSION, bootstrap.APP_VERSION,
                         "the bootstrap and the program disagree on the version")
        self.assertEqual(video_clean.APP_VERSION, subflow_qt.UI_VERSION,
                         "the window and the program disagree on the version")

    def test_the_version_is_a_plain_x_y_z(self):
        self.assertRegex(video_clean.APP_VERSION, r"^\d+\.\d+\.\d+$")


class TheGateRefusesAnInvisibleBuildTest(unittest.TestCase):
    def test_equality_is_refused(self):
        with self.assertRaises(version_ahead.VersionNotAhead):
            version_ahead.check("4.0.0", "4.0.0")

    def test_older_is_refused(self):
        with self.assertRaises(version_ahead.VersionNotAhead):
            version_ahead.check("4.0.0", "4.1.0")

    def test_newer_passes(self):
        self.assertEqual("4.1.0", version_ahead.check("4.1.0", "4.0.0"))

    def test_nothing_published_passes(self):
        self.assertEqual("4.1.0", version_ahead.check("4.1.0", ""))

    def test_the_newest_stable_release_is_the_one_compared(self):
        releases = [{"tag_name": "v4.2.0", "draft": True, "prerelease": False},
                    {"tag_name": "v4.1.5", "draft": False, "prerelease": False},
                    {"tag_name": "v4.3.0", "draft": False, "prerelease": True},
                    {"tag_name": "nightly", "draft": False, "prerelease": False}]
        self.assertEqual("4.1.5", version_ahead.published_version(releases))

    def test_a_version_that_did_not_move_passes_on_any_event(self):
        """main بيحمل رقم الإصدار نفسه بين الإصدار والتغيير اللي بعده - مش عطل."""
        self.assertEqual("4.0.0", version_ahead.check("4.0.0", "4.0.0", base="4.0.0"))

    def test_a_version_set_back_to_a_published_number_is_refused(self):
        """الحالة اللي كانت بتعدّي لما المساواة كانت مسموحة بالحدث."""
        with self.assertRaises(version_ahead.VersionNotAhead):
            version_ahead.check("4.0.0", "4.0.0", base="4.1.0")

    def test_a_version_that_moved_backwards_is_refused(self):
        with self.assertRaises(version_ahead.VersionNotAhead):
            version_ahead.check("4.0.0", "4.1.0", base="4.2.0")

    def test_a_version_that_moved_ahead_passes(self):
        self.assertEqual("4.1.0", version_ahead.check("4.1.0", "4.0.0", base="4.0.0"))


class EveryPlaceTheNumberIsWrittenTest(unittest.TestCase):
    """الرقم بيتكتب في خمس أماكن، ومفيش واحدة منهم بتتقري لوحدها.

    `check_release.py:138-139` بيفشل لو عنوان README.txt مش بيسمّي النسخة -
    وده اللي وقع على أول رأس في #497. تعليق installer_qt.iss محدش بيقراه أصلاً،
    فبيمشي مع الرفع بالعادة. الاتنين هنا بيتأكدوا من نفس الرقم.
    """

    def test_the_readme_header_names_the_version(self):
        with open(os.path.join(ROOT, "README.txt"), encoding="utf-8-sig") as handle:
            header = " ".join(handle.read().splitlines()[:2])
        self.assertIn(video_clean.APP_VERSION, header,
                      "README.txt's header does not name the version the build claims")

    def test_the_installer_build_comment_names_the_version(self):
        with open(os.path.join(ROOT, "installer_qt.iss"), encoding="utf-8") as handle:
            head = "\n".join(handle.read().splitlines()[:4])
        self.assertIn("MyAppVersion=" + video_clean.APP_VERSION, head,
                      "the installer's build comment names a different version")
