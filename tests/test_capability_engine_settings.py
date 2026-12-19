# -*- coding: utf-8 -*-
"""عائلة settings: الإعدادات والمفاتيح وآخر تشغيل بيفضلوا بعد إعادة الفتح.

الفحص بيمشي على كل عضو (10 أعضاء). الحفظ بيتقاس على ملف على القرص بيتقرا
تاني، والمفتاح بيتقاس على قبو مزيّف (مفيش Credential Manager على runner)،
والمساحة قبل التشغيل بتتقاس بمساحة مضبوطة من بره - فالرقم اللي الشاشة بتقرره
هو اللي بيتقاس، مش وجود الدالة.
"""
import json
import os
import shutil
import socket
import tempfile
import unittest
import urllib.error
from unittest import mock

import capability_sweep
from capability_sweep import add_root, check_member, members

add_root()
import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import translate as translate_layer  # noqa: E402
import video_clean  # noqa: E402

SWEEPS = ["family.settings"]


class FakeKeyring(object):
    def __init__(self):
        self.saved = {}

    def get_password(self, service, field):
        return self.saved.get(field, "")

    def set_password(self, service, field, value):
        self.saved[field] = value

    def delete_password(self, service, field):
        self.saved.pop(field, None)


class SettingsFamilySweep(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self._real = (video_clean.APP_DATA, video_clean.SETTINGS_PATH,
                      list(video_clean._LAST_LOAD), list(video_clean._OWNS_SETTINGS))
        video_clean.APP_DATA = self.home
        video_clean.SETTINGS_PATH = os.path.join(self.home, "settings.json")
        video_clean._LAST_LOAD[0] = ""
        video_clean._OWNS_SETTINGS[0] = True
        self.addCleanup(self._restore)

    def _restore(self):
        (video_clean.APP_DATA, video_clean.SETTINGS_PATH, last_load, owns) = self._real
        video_clean._LAST_LOAD[:] = last_load
        video_clean._OWNS_SETTINGS[:] = owns
        # حالة الترجمة عالمية في الموديول: الاختبار بيسيبها زي ما لقاها
        translate_layer.configure(None, key_state={})
        translate_layer.set_online_allowed(False)

    # ---- الأعضاء ----

    def configure_keys(self):
        # حالة معروفة من بره: مفيش مفتاح متسجل، والأونلاين مقفول
        translate_layer.configure({"deepl": None, "google_cloud": None}, key_state={})
        translate_layer.set_online_allowed(False)
        keys = FakeKeyring()
        with mock.patch.object(engine, "_keyring", lambda: keys):
            engine.configure_keys({"deepl_key": "secret-value", "online_engines": False})
        self.assertEqual(translate_layer.online_allowed(), False)
        self.assertEqual(
            translate_layer.engine_blocker("deepl", {"deepl_key": "secret-value"}),
            "online_off", "an online engine was usable with the switch off")
        with mock.patch.object(engine, "_keyring", lambda: keys):
            engine.configure_keys({"deepl_key": "secret-value", "online_engines": True})
        self.assertTrue(translate_layer.online_allowed(),
                        "the online switch did not reach the engine")
        self.assertEqual(
            translate_layer.engine_blocker("deepl", {"deepl_key": "secret-value"}), "",
            "the key in the vault was not the key the engine was given")

    def save_key(self):
        with mock.patch.object(engine, "_keyring", lambda: None):
            self.assertFalse(engine.save_key("deepl_key", "x"),
                             "a key was reported saved with no keyring")
        keys = FakeKeyring()
        with mock.patch.object(engine, "_keyring", lambda: keys):
            self.assertTrue(engine.save_key("deepl_key", "value"))
            self.assertEqual(keys.saved.get("deepl_key"), "value")
            self.assertTrue(engine.save_key("deepl_key", ""))
            self.assertNotIn("deepl_key", keys.saved)

    def save_settings(self):
        self.assertTrue(engine.save_settings({"dark": True, "quality": "small"}))
        with open(video_clean.SETTINGS_PATH, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["dark"], True)
        # ملف موجود وما اتقراش: الحفظ بيترفض، والملف ما بيتغيّرش
        video_clean._LAST_LOAD[0] = ""
        with open(video_clean.SETTINGS_PATH, encoding="utf-8") as handle:
            before = handle.read()
        self.assertFalse(engine.save_settings({"dark": False}))
        with open(video_clean.SETTINGS_PATH, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), before)

    def save_last_run(self):
        first = os.path.join(self.home, "a.mp4")
        second = os.path.join(self.home, "b.mp4")
        for path in (first, second):
            with open(path, "wb") as handle:
                handle.write(b"v")
        self.assertTrue(engine.save_last_run([first, second]))
        self.assertEqual(engine.last_run(), [first, second])
        self.assertTrue(engine.save_last_run([]))
        self.assertEqual(engine.last_run(), [])
        # ملف اتمسح بعد الحفظ ما بيظهرش في القايمة
        self.assertTrue(engine.save_last_run([first, second]))
        os.unlink(second)
        self.assertEqual(engine.last_run(), [first])

    def session_lost(self):
        with mock.patch.object(video_clean, "session_lost", lambda: True):
            self.assertTrue(engine.session_lost())
        with mock.patch.object(video_clean, "session_lost", lambda: False):
            self.assertFalse(engine.session_lost())
        with mock.patch.object(video_clean, "session_lost",
                               side_effect=RuntimeError("no session file")):
            self.assertFalse(engine.session_lost())

    def preflight(self):
        video = os.path.join(self.home, "clip.mp4")
        with open(video, "wb") as handle:
            handle.write(b"v")
        with mock.patch.object(engine, "model_cached", lambda quality: False), \
                mock.patch.object(engine, "free_space_gb", lambda: 100.0), \
                mock.patch.object(engine, "video_hours", lambda path: 0.5):
            plan = engine.preflight([video], {"quality": "small"})
        self.assertTrue(plan["enough"])
        self.assertEqual(plan["model_mb"], engine.model_sizes()["small"])
        self.assertFalse(plan["model_cached"])
        self.assertEqual(plan["hours"], 0.5)
        with mock.patch.object(engine, "model_cached", lambda quality: True), \
                mock.patch.object(engine, "free_space_gb", lambda: 1.1), \
                mock.patch.object(engine, "video_hours", lambda path: 0.5):
            tight = engine.preflight([video], {"quality": "small"})
        self.assertFalse(tight["enough"], "1.1 GB free was called enough for the run")
        self.assertEqual(tight["model_mb"], 0)

    def download_reason(self):
        self.assertTrue(engine.download_reason(urllib.error.URLError("offline")).strip())
        self.assertTrue(engine.download_reason(socket.timeout()).strip())
        self.assertTrue(engine.download_reason(RuntimeError("connection timed out")).strip())
        self.assertTrue(engine.download_reason(RuntimeError("something odd")).strip())

    def engine_note(self):
        translate_layer.configure({"deepl": None, "google_cloud": None}, key_state={})
        translate_layer.set_online_allowed(False)
        with mock.patch.object(engine, "_ensure_keys", lambda settings: None):
            off = engine.engine_note("google", {"online_engines": False})
            unkeyed = engine.engine_note("deepl", {"online_engines": True})
            local = engine.engine_note("argos", {})
        self.assertTrue(off.strip(), "an online engine with the switch off said nothing")
        self.assertTrue(unkeyed.strip(), "an engine with no key said nothing")
        self.assertNotEqual(off, unkeyed)
        self.assertEqual(local, "", "a ready local engine carried a warning")

    def friendly_error(self):
        said = engine.friendly_error(RuntimeError("does not contain any stream"))
        self.assertTrue(said.strip())
        self.assertNotEqual(said, "does not contain any stream")
        missing = engine.friendly_error(ImportError("No module named 'faster_whisper'"))
        self.assertIn("faster_whisper", missing)

    def video_hours(self):
        path = os.path.join(self.home, "clip.mp4")
        with open(path, "wb") as handle:
            handle.write(b"not a real video")
        self.assertEqual(engine.video_hours(path), 0.0)
        with mock.patch.object(video_clean, "probe_video",
                               lambda target: (1.0, "00:30:00")):
            self.assertAlmostEqual(engine.video_hours(path), 0.5, places=3)

    # ---- الفحص ----

    def test_engine_configure_keys(self):
        check_member('family.settings', 'engine:configure_keys', self.configure_keys)

    def test_engine_save_key(self):
        check_member('family.settings', 'engine:save_key', self.save_key)

    def test_engine_save_settings(self):
        check_member('family.settings', 'engine:save_settings', self.save_settings)

    def test_engine_save_last_run(self):
        check_member('family.settings', 'engine:save_last_run', self.save_last_run)

    def test_engine_session_lost(self):
        check_member('family.settings', 'engine:session_lost', self.session_lost)

    def test_engine_preflight(self):
        check_member('family.settings', 'engine:preflight', self.preflight)

    def test_engine_download_reason(self):
        check_member('family.settings', 'engine:download_reason', self.download_reason)

    def test_engine_engine_note(self):
        check_member('family.settings', 'engine:engine_note', self.engine_note)

    def test_engine_friendly_error(self):
        check_member('family.settings', 'engine:friendly_error', self.friendly_error)

    def test_engine_video_hours(self):
        check_member('family.settings', 'engine:video_hours', self.video_hours)

    def test_the_cases_cover_the_whole_family(self):
        # الحارس ده مش فحص قدرة: بيقول إن الجدول فوق لسه بيغطي كل عضو
        # في الصف، فأي عضو جديد في العائلة بيفشل هنا لحد ما ياخد فحصه.
        self.assertEqual(sorted(['engine:configure_keys', 'engine:download_reason', 'engine:engine_note', 'engine:friendly_error', 'engine:preflight', 'engine:save_key', 'engine:save_last_run', 'engine:save_settings', 'engine:session_lost', 'engine:video_hours']), sorted(members('family.settings')))

if __name__ == "__main__":
    unittest.main()
