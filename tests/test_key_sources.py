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


class _FailingStore(_Store):
    """قبو بيرمي عند القراءة، وبيسجّل أي كتابة تحصل بعدها."""

    def __init__(self, values=None):
        super().__init__(values)
        self.writes = []

    def get_password(self, service, field):
        raise RuntimeError("the vault is locked")

    def set_password(self, service, field, value):
        self.writes.append((field, value))
        super().set_password(service, field, value)


class KeySourceTests(unittest.TestCase):
    def use_store(self, store):
        self._real = engine._keyring
        engine._keyring = lambda: store
        engine._translate.API_KEYS.clear()
        # الحالة مش موجودة في النسخ الأقدم، والاختبار بيفشل على التأكيد مش على غيابها
        getattr(engine._translate, "KEY_STATE", {}).clear()
        if getattr(engine, "_KEYS_LOADED", None):
            engine._KEYS_LOADED[0] = False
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

    def test_a_vault_read_failure_is_not_an_absent_key(self):
        """القبو اللي بيرمي مش «مفيش مفتاح»: ما ينقلش، ما يكتبش، وما يرجعش للملف."""
        store = _FailingStore({"deepl_key": "stored-new"})
        self.use_store(store)
        settings = {"deepl_key": "stale-file"}
        state = {}
        values = engine.load_keys(settings, state)
        self.assertEqual(values["deepl_key"], "")
        self.assertEqual(state["deepl_key"], "vault_failed")
        # ما كتبش حاجة، وما مسحش قيمة الملف
        self.assertEqual(store.writes, [])
        self.assertEqual(settings["deepl_key"], "stale-file")

    def test_a_confirmed_stored_key_clears_the_stale_file_value(self):
        # لو سيبناها، أول قراءة فاشلة بعد كده هتلاقيها هي المرجع
        store = _Store({"deepl_key": "stored-new"})
        self.use_store(store)
        settings = {"deepl_key": "stale-file"}
        state = {}
        self.assertEqual(engine.load_keys(settings, state)["deepl_key"], "stored-new")
        self.assertEqual(state["deepl_key"], "stored")
        self.assertEqual(settings["deepl_key"], "")

    def test_the_vault_failure_has_its_own_reason_and_message(self):
        store = _FailingStore({"deepl_key": "stored-new"})
        self.use_store(store)
        engine.configure_keys({"online_engines": True, "deepl_key": "stale-file"})
        self.assertEqual(engine.engine_blocker("deepl", {"online_engines": True}),
                         "key_vault_failed")
        self.assertEqual(engine.engine_note("deepl", {"online_engines": True}),
                         "key_vault_failed")
        self.assertNotEqual(engine.engine_blocker("deepl", {"online_engines": True}),
                            "key_missing")

    def test_start_asks_the_vault_before_saying_the_key_is_missing(self):
        """الواجهة اللي بتسأل قبل ما المفاتيح تتقرا ما تقولش «مفيش مفتاح» كدب."""
        store = _Store({"deepl_key": "stored-new"})
        self.use_store(store)
        settings = {"online_engines": True}
        self.assertEqual(engine.engine_blocker("deepl", settings), "")
        self.assertEqual(engine.engine_note("deepl", settings), "keyed")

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
