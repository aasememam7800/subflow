# -*- coding: utf-8 -*-
"""تقرير الإعداد بيسأل نفس البحث اللي الميزة بتستخدمه، مش قايمة تانية."""
import os
import tempfile
import unittest
from unittest import mock

import bootstrap
import video_clean


class SetupReportUsesTheFeatureSearch(unittest.TestCase):
    def _machine(self):
        """جهاز فيه Subtitle Edit في المكان اللي البحث بيلاقيه فيه بس."""
        root = tempfile.mkdtemp(prefix="machine-")
        local = os.path.join(root, "Local")
        os.makedirs(local)
        folder = os.path.join(local, "Subtitle Edit")
        os.makedirs(folder)
        exe = os.path.join(folder, "SubtitleEdit.exe")
        with open(exe, "wb") as handle:
            handle.write(b"v")
        return root, local, exe

    def test_the_report_says_installed_where_the_feature_finds_it(self):
        # المكان اللي البحث بيلاقيه فيه ومش في القايمة القديمة:
        # %LOCALAPPDATA%\Subtitle Edit\SubtitleEdit.exe
        root, local, exe = self._machine()
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": local,
                                          "ProgramFiles": os.path.join(root, "PF"),
                                          "ProgramFiles(x86)": os.path.join(root, "PF86")}):
            self.assertEqual(video_clean.find_subtitle_edit(), exe,
                             "the feature's own search did not find it, so this proves nothing")
            self.assertEqual(bootstrap.subtitle_edit(), exe,
                             "the setup report does not know the place the app runs from")

    def test_bootstrap_keeps_no_list_of_its_own(self):
        # المشكلة كانت قايمتين؛ وجود قايمة تانية في الملف ده بيرجّعها.
        self.assertFalse(hasattr(bootstrap, "SUBTITLE_PATHS"),
                         "bootstrap keeps a second list of Subtitle Edit paths")
