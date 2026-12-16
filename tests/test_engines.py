# -*- coding: utf-8 -*-
"""عقد الاستقرار لكل محرك ترجمة، وسجل المحركات نفسه.

المحركات الحقيقية بتتكلم الشبكة أو موديل محلي، فمش مناسب نختبر العقد عليها.
بنحط محركات وهمية بتغلط بشكل متعمّد (ترجّع عدد سطور أقل أو أكتر، ترمي
استثناء، ترجّع سطور فاضية، أو ترجّع رسالة رفض) ونتأكد إن السلوك واحد.
"""

import hashlib
import os
import shutil
import tempfile
import unittest
from unittest import mock

import translate


class FakeEngine:
    """محرك وهمي بيتصرف حسب mode، وبيسجل كل دفعة اتبعتت له."""

    def __init__(self, mode="good", name="fake"):
        self.mode = mode
        self.name = name
        self.calls = []

    def __call__(self, texts, ctx):
        self.calls.append(list(texts))
        count = len(texts)
        if self.mode == "raise":
            raise RuntimeError("engine is down")
        if self.mode == "none":
            return None
        if self.mode == "short":
            return ["y"] * (count - 1) if count > 1 else []
        if self.mode == "short_then_ok":
            # الدفعة الكبيرة بترجع ناقصة، والسطر الواحد بيترجم صح
            return ["y"] * (count - 1) if count > 1 else ["ok"]
        if self.mode == "long":
            return ["y"] * (count + 1)
        if self.mode == "empty":
            return ["" for _ in texts]
        if self.mode == "same":
            return list(texts)
        if self.mode == "refusal":
            return ["MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY"
                    for _ in texts]
        return ["t:" + text for text in texts]


def rows(count=5):
    return [[index * 1000, index * 1000 + 900, "line %d" % index] for index in range(count)]


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.added = []

    def tearDown(self):
        for name in self.added:
            translate.ENGINE_SPECS.pop(name, None)
            translate.ENGINE_CALLS.pop(name, None)
            translate.CAPABILITIES.pop(name, None)
            translate.ENGINE_LABEL.pop(name, None)
        for name in getattr(self, "pins", []):
            translate.MODEL_PINS.pop(name, None)
        shutil.rmtree(self.folder, ignore_errors=True)

    def register(self, fake, batch=2):
        """بيسجّل محرك وهمي في السجل الحقيقي."""
        name = fake.name
        translate.ENGINE_SPECS[name] = {"label": name, "kind": "free_online",
                                        "batch": batch, "context": False,
                                        "glossary": False, "formality": False}
        translate.CAPABILITIES[name] = {"context": False, "glossary": False,
                                        "formality": False, "batch": batch}
        translate.ENGINE_LABEL[name] = name
        translate.ENGINE_CALLS[name] = fake
        self.added.append(name)
        return name


class SameLineCount(EngineTestCase):
    """أول بند في العقد: نفس عدد السطور اللي اتبعتت."""

    def test_good_engine_keeps_count_and_order(self):
        fake = FakeEngine("good")
        name = self.register(fake, batch=2)
        result = translate.translate_rows(self.folder, "en", "ar", rows(5), engine=name)
        self.assertEqual(len(result), 5)
        self.assertEqual([row[2] for row in result], ["t:line %d" % i for i in range(5)])
        self.assertEqual([row[0] for row in result], [0, 1000, 2000, 3000, 4000])

    def test_short_batch_is_split_and_retried(self):
        fake = FakeEngine("short_then_ok")
        name = self.register(fake, batch=4)
        result = translate.translate_rows(self.folder, "en", "ar", rows(4), engine=name)
        self.assertEqual(len(result), 4)
        self.assertEqual([row[2] for row in result], ["ok"] * 4)
        # أول نداء كان بدفعة 4، وبعدها اتقسمت لـ2+2 (والسطر الواحد اشتغل)
        self.assertEqual(fake.calls[0], ["line 0", "line 1", "line 2", "line 3"])
        self.assertTrue(all(len(call) < 4 for call in fake.calls[1:]))

    def test_short_answer_on_one_line_is_an_error(self):
        fake = FakeEngine("short")
        name = self.register(fake, batch=1)
        with self.assertRaises(translate.EngineError):
            translate.translate_rows(self.folder, "en", "ar", rows(3), engine=name)

    def test_extra_lines_are_an_error_not_trimmed(self):
        fake = FakeEngine("long")
        name = self.register(fake, batch=1)
        with self.assertRaises(translate.EngineError):
            translate.translate_rows(self.folder, "en", "ar", rows(3), engine=name)

    def test_none_answer_is_an_error(self):
        fake = FakeEngine("none")
        name = self.register(fake, batch=1)
        with self.assertRaises(translate.EngineError):
            translate.translate_rows(self.folder, "en", "ar", rows(2), engine=name)

    def test_empty_lines_keep_the_original_text(self):
        fake = FakeEngine("empty")
        name = self.register(fake, batch=2)
        result = translate.translate_rows(self.folder, "en", "ar", rows(3), engine=name)
        self.assertEqual([row[2] for row in result], ["line 0", "line 1", "line 2"])

    def test_unknown_engine_is_an_error(self):
        with self.assertRaises(translate.EngineError):
            translate.translate_rows(self.folder, "en", "ar", rows(2), engine="not-an-engine")


class FallThrough(EngineTestCase):
    """تاني بند: المحرك اللي بيفشل مش بيخرّب الملف، السلسلة بتكمّل."""

    def test_failing_engine_falls_through_to_the_next(self):
        broken = FakeEngine("raise", name="fake_broken")
        good = FakeEngine("good", name="fake_good")
        self.register(broken)
        self.register(good)
        with mock.patch.object(translate, "ENGINES", ["fake_broken", "fake_good"]), \
                mock.patch.object(translate, "AUTO_ORDER", ("fake_broken", "fake_good")):
            result, used, failures = translate.translate_rows_with_fallback(
                self.folder, "en", "ar", rows(3))
        self.assertEqual(used, "fake_good")
        self.assertEqual([row[2] for row in result], ["t:line %d" % i for i in range(3)])
        self.assertEqual(failures[0][0], "fake_broken")

    def test_refusal_answer_is_treated_as_a_failure(self):
        refusal = FakeEngine("refusal", name="fake_refusal")
        good = FakeEngine("good", name="fake_good")
        self.register(refusal)
        self.register(good)
        with mock.patch.object(translate, "ENGINES", ["fake_refusal", "fake_good"]), \
                mock.patch.object(translate, "AUTO_ORDER", ("fake_refusal", "fake_good")):
            result, used, failures = translate.translate_rows_with_fallback(
                self.folder, "en", "ar", rows(3))
        self.assertEqual(used, "fake_good")
        self.assertEqual(len(result), 3)
        self.assertIn("limit or error message", failures[0][1])

    def test_unchanged_lines_are_treated_as_a_failure(self):
        same = FakeEngine("same", name="fake_same")
        good = FakeEngine("good", name="fake_good")
        self.register(same)
        self.register(good)
        with mock.patch.object(translate, "ENGINES", ["fake_same", "fake_good"]), \
                mock.patch.object(translate, "AUTO_ORDER", ("fake_same", "fake_good")):
            _result, used, failures = translate.translate_rows_with_fallback(
                self.folder, "en", "ar", rows(3))
        self.assertEqual(used, "fake_good")
        self.assertIn("unchanged", failures[0][1])

    def test_all_engines_failing_is_one_clear_error(self):
        broken = FakeEngine("raise", name="fake_broken")
        self.register(broken)
        with mock.patch.object(translate, "ENGINES", ["fake_broken"]), \
                mock.patch.object(translate, "AUTO_ORDER", ("fake_broken",)):
            with self.assertRaises(translate.EngineError):
                translate.translate_rows_with_fallback(self.folder, "en", "ar", rows(2))


class Registry(unittest.TestCase):
    """السجل: مصدر واحد، وكل محرك فيه كامل."""

    def test_every_engine_has_everything(self):
        for name, spec in translate.ENGINE_SPECS.items():
            self.assertIn(name, translate.ENGINE_LABEL, name)
            self.assertIn(name, translate.CAPABILITIES, name)
            self.assertIn(name, translate.ENGINE_CALLS, name)
            for field in ("label", "kind", "batch", "context", "glossary", "formality"):
                self.assertIn(field, spec, name)
            self.assertIn(spec["kind"], ("offline", "local_model", "free_online",
                                         "unofficial", "cloud_key"), name)
            if spec["kind"] == "cloud_key":
                self.assertTrue(spec.get("needs_key"), name)

    def test_lists_only_reference_known_engines(self):
        for name in tuple(translate.ENGINES) + tuple(translate.AUTO_ORDER) + \
                tuple(translate.LOCAL_MODEL_ENGINES) + tuple(translate.KEY_ENGINES):
            self.assertIn(name, translate.ENGINE_SPECS, name)

    def test_unofficial_google_is_off_until_chosen(self):
        original = translate.unofficial_allowed()
        try:
            translate.set_unofficial_allowed(False)
            self.assertNotIn("google", translate.ENGINES)
            self.assertFalse(translate.engine_ready("google", "/tmp/nomodels", "en", "ar"))
            translate.set_unofficial_allowed(True)
            self.assertIn("google", translate.ENGINES)
        finally:
            translate.set_unofficial_allowed(original)

    def test_auto_order_uses_measured_rank_and_keeps_default_as_fallback(self):
        # الترتيب المقيس هو الأول، والافتراضي المحفوظ (Argos) يظل آخر ضمان مجاني.
        ranks = [translate.ENGINE_SPECS[name].get("rank") or 99
                 for name in translate.AUTO_ORDER]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(translate.AUTO_ORDER[-1], translate.DEFAULT_ENGINE)
        self.assertEqual(translate.DEFAULT_ENGINE, "argos")
        self.assertTrue(all(not translate.is_paid(name)
                            for name in translate.AUTO_ORDER))
        self.assertEqual(set(translate.AUTO_ORDER), set(translate.READY_ENGINES))


class Coverage(unittest.TestCase):
    """التغطية: نقول اللي نعرفه، ونسكت عن اللي المزوّد بيقرره."""

    def test_argos_direct_and_pivot(self):
        self.assertEqual(translate.coverage("argos", "en", "ar")[0], "ok")
        status, note = translate.coverage("argos", "ar", "ko")
        self.assertEqual(status, "pivot")
        self.assertIn("English", note)

    def test_argos_pair_without_packages_is_reported(self):
        self.assertEqual(translate.coverage("argos", "tr", "en")[0], "no")

    def test_local_model_uses_its_own_language_list(self):
        self.assertEqual(translate.coverage("hymt", "ar", "ko")[0], "ok")
        self.assertEqual(translate.coverage("hymt", "xx", "ar")[0], "no")

    def test_model_without_a_language_list_does_not_claim(self):
        self.assertEqual(translate.coverage("index", "ar", "ko")[0], "provider")

    def test_cloud_engines_do_not_claim_a_pair(self):
        for name in ("deepl", "google_cloud", "libretranslate", "mymemory", "google"):
            self.assertEqual(translate.coverage(name, "ar", "ko")[0], "provider", name)

    def test_unknown_engine_is_not_covered(self):
        self.assertEqual(translate.coverage("nope", "ar", "ko")[0], "no")

    def test_choices_follow_the_settings(self):
        plain = [row["name"] for row in translate.engine_choices("ar", "ko", {})]
        self.assertEqual(plain, list(translate.ENGINES))
        with_key = [row["name"] for row in translate.engine_choices(
            "ar", "ko", {"deepl_key": "k", "libretranslate_url": "http://127.0.0.1:5000"})]
        self.assertIn("deepl", with_key)
        self.assertIn("libretranslate", with_key)


class ModelPins(EngineTestCase):
    """الموديلات المحلية: بصمة وحجم ورخصة قبل أي تنزيل."""

    def test_every_pin_is_complete(self):
        for name, pin in translate.MODEL_PINS.items():
            self.assertTrue(pin["url"].startswith("https://"), name)
            self.assertTrue(pin["source"].startswith("https://"), name)
            self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$", name)
            self.assertGreater(int(pin["bytes"]), 0, name)
            self.assertTrue(pin["licence"], name)
            self.assertIn("%s", pin["prompt"], name)
            self.assertIn("llm", translate.local_model_path(self.folder, name), name)

    def test_runtime_pin_is_complete(self):
        pin = translate.RUNTIME_PIN
        self.assertTrue(pin["url"].startswith("https://"))
        self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
        self.assertGreater(int(pin["bytes"]), 0)
        self.assertTrue(pin["licence"])

    def test_missing_model_is_not_ready(self):
        self.assertFalse(translate.local_model_ready(self.folder, "hymt"))
        self.assertGreater(translate.local_model_mb("hymt"), 1000)

    def _pin(self, name, path, sha=None):
        data = open(path, "rb").read()
        translate.MODEL_PINS[name] = {
            "file": os.path.basename(path),
            "url": "file://" + path,
            "sha256": sha or hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "licence": "Apache-2.0",
            "source": "https://example.invalid/model",
            "languages": None,
            "prompt": "%s\n\n%s",
        }
        self.pins = getattr(self, "pins", []) + [name]

    def test_download_accepts_a_matching_hash(self):
        source = os.path.join(self.folder, "tiny-model.gguf")
        with open(source, "wb") as handle:
            handle.write(b"not really a model")
        self._pin("tiny_ok", source)
        path = translate.download_model(self.folder, "tiny_ok")
        self.assertTrue(os.path.exists(path))
        self.assertTrue(translate.local_model_ready(self.folder, "tiny_ok"))

    def test_download_refuses_a_wrong_hash_and_leaves_nothing_behind(self):
        source = os.path.join(self.folder, "tiny-bad.gguf")
        with open(source, "wb") as handle:
            handle.write(b"tampered")
        self._pin("tiny_bad", source, sha="0" * 64)
        with self.assertRaises(translate.EngineError):
            translate.download_model(self.folder, "tiny_bad")
        target = translate.local_model_path(self.folder, "tiny_bad")
        self.assertFalse(os.path.exists(target))
        self.assertFalse(os.path.exists(target + ".part"))


    def test_windows_style_file_urls_resolve_to_the_same_file(self):
        """file://C:/... و file:///C:/... و file:///tmp/x كلهم بيوصلوا لمسار.

        على ويندوز الرابط بيطلع بصيغة فيها حرف القرص، و`urlopen` مش بيفهمها،
        فالتنزيل كان بيفشل على ويندوز بس.
        """
        self.assertEqual(translate._local_path("file://C:/Users/a/m.gguf"),
                         "C:/Users/a/m.gguf")
        self.assertEqual(translate._local_path("file:///C:/Users/a/m.gguf"),
                         "C:/Users/a/m.gguf")
        self.assertEqual(translate._local_path("file:///tmp/m.gguf"), "/tmp/m.gguf")
        self.assertEqual(translate._local_path("file://" + os.path.join(
            self.folder, "m.gguf")).replace("\\", "/").endswith("m.gguf"), True)
        self.assertEqual(translate._local_path("https://example.invalid/m.gguf"), "")

    def test_download_survives_a_locked_target_file(self):
        """ويندوز: os.replace بيفشل لو الملف الهدف مفتوح لحظة (فاحص فيروسات).

        الكود بيعيد المحاولة، فالملف بيوصل مكانه في الآخر بدل ما التنزيل يفشل.
        """
        source = os.path.join(self.folder, "tiny-locked.gguf")
        with open(source, "wb") as handle:
            handle.write(b"locked model bytes")
        self._pin("tiny_locked", source)
        real_replace = os.replace
        calls = {"count": 0}

        def flaky_replace(one, two):
            calls["count"] += 1
            if calls["count"] <= 2:
                raise PermissionError(13, "The process cannot access the file")
            return real_replace(one, two)

        with mock.patch.object(translate.os, "replace", flaky_replace), \
                mock.patch.object(translate.time, "sleep", lambda _s: None):
            path = translate.download_model(self.folder, "tiny_locked")
        self.assertEqual(calls["count"], 3)
        self.assertTrue(os.path.exists(path))
        self.assertTrue(translate.local_model_ready(self.folder, "tiny_locked"))


class LocalTransport(unittest.TestCase):
    """عنوان محلي بس هو اللي مسموح له بـhttp؛ الباقي https إجباري."""

    def test_loopback_and_private_addresses_are_local(self):
        for url in ("http://127.0.0.1:8000", "http://localhost:5000",
                    "http://192.168.1.9:5000", "http://10.0.0.5:8000",
                    "http://172.16.4.4:8000"):
            self.assertTrue(translate._is_local_address(url), url)

    def test_public_addresses_are_not_local(self):
        for url in ("http://example.com", "http://8.8.8.8", "http://172.32.0.1"):
            self.assertFalse(translate._is_local_address(url), url)

    def test_plain_http_is_refused_for_a_public_host(self):
        with self.assertRaises(translate.EngineError):
            translate._post_json("http://example.com/v1", {}, {}, "Test")

    def test_local_server_without_a_model_is_not_ready(self):
        original = dict(translate.API_KEYS)
        try:
            translate.API_KEYS["llama_server"] = "http://127.0.0.1:9"
            self.assertFalse(translate.local_server_ready(timeout=0.2))
        finally:
            translate.API_KEYS.clear()
            translate.API_KEYS.update(original)


if __name__ == "__main__":
    unittest.main()
