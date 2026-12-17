# -*- coding: utf-8 -*-
"""مصدر المفتاح، ورسالة المفتاح الناقص.

المرجع: مفتاح مخزّن أحدث ومفتاح قديم في ملف الإعدادات. الترتيب كان بيخلّي
قيمة الملف تكتب فوق المخزّن، ومفتاح ناقص كان بيتقال عليه «الخدمة رفضته».
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402


class _Store:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get_password(self, service, field):
        return self.values.get(field, "")

    def set_password(self, service, field, value):
        self.values[field] = value

    def delete_password(self, service, field):
        self.values.pop(field, None)


class KeySourceTests(unittest.TestCase):
    def use_store(self, store):
        self._real = engine._keyring
        engine._keyring = lambda: store
        self.addCleanup(lambda: setattr(engine, "_keyring", self._real))

    def test_a_stored_key_wins_over_a_stale_settings_value(self):
        store = _Store({"deepl_key": "stored-new"})
        self.use_store(store)
        values = engine.load_keys({"deepl_key": "stale-file"})
        self.assertEqual(values["deepl_key"], "stored-new")
        # والمخزّن ما اتكتبش فوقه
        self.assertEqual(store.values["deepl_key"], "stored-new")

    def test_a_file_value_is_used_and_migrated_when_nothing_is_stored(self):
        store = _Store({})
        self.use_store(store)
        values = engine.load_keys({"google_cloud_key": "only-in-file"})
        self.assertEqual(values["google_cloud_key"], "only-in-file")
        self.assertEqual(store.values["google_cloud_key"], "only-in-file")

    def test_no_key_anywhere_is_empty_not_an_error(self):
        self.use_store(_Store({}))
        self.assertEqual(engine.load_keys({}), {"deepl_key": "", "google_cloud_key": ""})

    def test_without_a_keyring_the_file_value_is_still_used(self):
        self.use_store(None)
        values = engine.load_keys({"deepl_key": "file-only"})
        self.assertEqual(values["deepl_key"], "file-only")


class FriendlyErrorTests(unittest.TestCase):
    """رسالة المفتاح الناقص ما تقولش إن الخدمة رفضته."""

    def setUp(self):
        import i18n
        i18n.load()
        import video_clean
        self.vc = video_clean
        self.t = video_clean.t

    def test_a_missing_key_is_not_reported_as_rejected(self):
        message = self.vc.friendly_engine_error("deepl", "DeepL: the API key is missing")
        self.assertEqual(message, self.t(
            "That engine needs an API key and none is saved. Add it in Settings; "
            "nothing was sent anywhere."))

    def test_a_rejected_key_still_says_rejected(self):
        message = self.vc.friendly_engine_error("deepl", "DeepL: the API key was rejected")
        self.assertEqual(message, self.t("The translation service rejected the API key"))


if __name__ == "__main__":
    unittest.main()
