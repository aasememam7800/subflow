# -*- coding: utf-8 -*-
"""حارس كتابة الإعدادات: الكتابة المسموحة، والرفض اللي بيتقال.

المرجع: ملف إعدادات موجود وما اتقراش في التشغيل ده. كتابته فوقه بتمسح إعدادات
المستخدم، فالرفض مقصود - بس الرفض الصامت معناه إن المستخدم فاكر إن اختياره
اتحفظ.

وعيب تاني كان مخفي ورا الحارس: أول ملف بيتعمل (بروفايل جديد) ما كانش بيسجّل
علامة القراءة، فالتغيير اللي بعده بيترفض ويعيش في الذاكرة بس - وده تسلسل أول
مستخدم جديد: أول تغيير بيتحفظ، والتاني لأ.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402
import video_clean  # noqa: E402


class SettingsGuardTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self._real = (video_clean.APP_DATA, video_clean.SETTINGS_PATH,
                      list(video_clean._LAST_LOAD), list(video_clean._LAST_LOAD_ERROR),
                      list(video_clean._OWNS_SETTINGS), list(video_clean.SAVE_REFUSED_HOOK))
        video_clean.APP_DATA = self.folder
        video_clean.SETTINGS_PATH = os.path.join(self.folder, "settings.json")
        video_clean._LAST_LOAD[0] = ""
        video_clean._LAST_LOAD_ERROR[0] = ""
        video_clean._OWNS_SETTINGS[0] = True
        video_clean.SAVE_REFUSED_HOOK[0] = None

    def tearDown(self):
        (video_clean.APP_DATA, video_clean.SETTINGS_PATH, last_load,
         last_error, owns, hook) = self._real
        video_clean._LAST_LOAD[:] = last_load
        video_clean._LAST_LOAD_ERROR[:] = last_error
        video_clean._OWNS_SETTINGS[:] = owns
        video_clean.SAVE_REFUSED_HOOK[:] = hook
        shutil.rmtree(self.folder, ignore_errors=True)

    def read_file(self):
        with open(video_clean.SETTINGS_PATH, encoding="utf-8") as handle:
            return json.load(handle)

    def test_a_fresh_profile_saves_the_first_and_the_second_change(self):
        """أول بروفايل: إنشاء الملف، وبعده تغييرين - الاتنين على القرص.

        ده التسلسل اللي كان بيفشل: الإنشاء ما كانش بيسجّل علامة القراءة، فالتغيير
        التاني كان بيترفض ويعيش في الذاكرة بس.
        """
        self.assertFalse(os.path.exists(video_clean.SETTINGS_PATH))
        self.assertTrue(video_clean.save_settings({"dark": False, "quality": "small"}))
        self.assertTrue(os.path.exists(video_clean.SETTINGS_PATH))
        self.assertEqual(self.read_file()["dark"], False)

        self.assertTrue(video_clean.save_settings({"dark": True, "quality": "small"}))
        self.assertEqual(self.read_file()["dark"], True)

        self.assertTrue(video_clean.save_settings({"dark": True, "quality": "medium"}))
        self.assertEqual(self.read_file()["quality"], "medium")

    def test_a_file_that_was_not_read_is_never_written_over(self):
        with open(video_clean.SETTINGS_PATH, "w", encoding="utf-8") as handle:
            json.dump({"dark": True, "quality": "large"}, handle)
        with open(video_clean.SETTINGS_PATH, "rb") as handle:
            before = handle.read()
        video_clean._LAST_LOAD[0] = ""
        video_clean._LAST_LOAD_ERROR[0] = "access denied"
        self.assertFalse(video_clean.save_settings({"dark": False, "quality": "small"}))
        with open(video_clean.SETTINGS_PATH, "rb") as handle:
            self.assertEqual(handle.read(), before)

    def test_the_engine_guard_agrees_with_the_file(self):
        # المحرك ما بيكتبش لو الملف موجود وما اتقراش، حتى لو الصفحة بعتت قاموس جاهز
        with open(video_clean.SETTINGS_PATH, "w", encoding="utf-8") as handle:
            json.dump({"dark": True}, handle)
        video_clean._LAST_LOAD[0] = ""
        self.assertFalse(engine.settings_read_ok())
        self.assertFalse(engine.save_settings({"dark": False}))
        self.assertEqual(self.read_file()["dark"], True)

    def test_the_refusal_is_told_to_the_user_not_only_logged(self):
        shown = []
        video_clean.SAVE_REFUSED_HOOK[0] = lambda reason: shown.append(reason)
        with open(video_clean.SETTINGS_PATH, "w", encoding="utf-8") as handle:
            json.dump({"dark": True}, handle)
        video_clean._LAST_LOAD[0] = ""
        video_clean._LAST_LOAD_ERROR[0] = "access denied"
        self.assertFalse(video_clean.save_settings({"dark": False}))
        self.assertEqual(len(shown), 1)
        self.assertIn("access denied", shown[0])

    def test_a_failed_replace_reports_failure_and_preserves_the_previous_file(self):
        self.assertTrue(video_clean.save_settings({"dark": True}))
        shown = []
        video_clean.SAVE_REFUSED_HOOK[0] = shown.append
        with patch.object(video_clean.os, "replace", side_effect=PermissionError("test refusal")):
            self.assertIs(engine.save_settings({"dark": False}), False)
        self.assertTrue(self.read_file()["dark"])
        self.assertEqual(shown, ["the file could not be written"])

    def test_a_successful_save_marks_the_file_as_read(self):
        self.assertTrue(video_clean.save_settings({"dark": True}))
        self.assertEqual(video_clean._LAST_LOAD[0], video_clean.SETTINGS_PATH)
        # وبعد كده الكتابة مسموحة والملف موجود
        self.assertTrue(video_clean.save_settings({"dark": False}))
        self.assertEqual(self.read_file()["dark"], False)


if __name__ == "__main__":
    unittest.main()
