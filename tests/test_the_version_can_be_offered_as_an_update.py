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
