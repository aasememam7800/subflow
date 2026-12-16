# -*- coding: utf-8 -*-
"""قاعدة المنتج: المجاني هو الافتراضي، والمدفوع اختياري بمفتاح المستخدم.

البرنامج لازم يشتغل من غير مفتاح ومن غير دفع. الاختبارات دي بتقفل القاعدة عشان
ما تتكسرش بعدين بإضافة محرك مدفوع للمسار الافتراضي أو للمسار التلقائي.
"""

import json
import os
import unittest
from unittest import mock

import translate


class FreeIsTheDefault(unittest.TestCase):
    def test_the_rule_holds_today(self):
        self.assertEqual(translate.free_by_default_problems(), [])

    def test_the_default_engine_is_free(self):
        self.assertIn(translate.DEFAULT_ENGINE, translate.FREE_ENGINES)
        self.assertFalse(translate.is_paid(translate.DEFAULT_ENGINE))

    def test_the_translation_entry_point_tries_the_best_free_engine_first(self):
        """A missing engine runs the real chain: the best free local one that is there."""
        import inspect
        default = inspect.signature(translate.translate_rows).parameters["engine"].default
        self.assertIsNone(default)
        ready_attempts, calls = [], []
        original = dict(translate.ENGINE_CALLS)
        original_ready = translate.engine_ready
        try:
            translate.engine_ready = lambda name, *_args: (ready_attempts.append(name) or True)
            for name in list(translate.ENGINE_CALLS):
                def fake(chunk, context, _name=name):
                    calls.append(_name)
                    return ["مرحبا" for _row in chunk]
                translate.ENGINE_CALLS[name] = fake
            translate.translate_rows("", "en", "ar", [[0, 1000, "hello"]])
        finally:
            translate.ENGINE_CALLS.clear()
            translate.ENGINE_CALLS.update(original)
            translate.engine_ready = original_ready
        self.assertEqual(ready_attempts, ["hymt"])
        self.assertEqual(calls, ["hymt"])
        self.assertTrue(set(calls).isdisjoint(translate.PAID_ENGINES))

    def test_without_the_local_model_the_chain_falls_to_the_offline_default(self):
        """No model on the machine: the chain skips it and uses Argos, never a paid engine."""
        ready_attempts, calls = [], []
        original = dict(translate.ENGINE_CALLS)
        original_ready = translate.engine_ready
        try:
            translate.engine_ready = lambda name, *_args: (
                ready_attempts.append(name) or name not in translate.LOCAL_MODEL_ENGINES)
            for name in list(translate.ENGINE_CALLS):
                def fake(chunk, context, _name=name):
                    calls.append(_name)
                    return ["مرحبا" for _row in chunk]
                translate.ENGINE_CALLS[name] = fake
            translate.translate_rows("", "en", "ar", [[0, 1000, "hello"]])
        finally:
            translate.ENGINE_CALLS.clear()
            translate.ENGINE_CALLS.update(original)
            translate.engine_ready = original_ready
        self.assertEqual(ready_attempts, ["hymt", "index", "argos"])
        self.assertEqual(calls, ["argos"])
        self.assertTrue(set(calls).isdisjoint(translate.PAID_ENGINES))

    def test_the_automatic_chain_has_no_paid_engine(self):
        for name in translate.AUTO_ORDER:
            self.assertFalse(translate.is_paid(name), name)

    def test_the_ready_engine_list_has_no_paid_engine(self):
        for name in translate.ENGINES:
            self.assertFalse(translate.is_paid(name), name)

    def test_paid_engines_are_keyed_and_optional(self):
        self.assertTrue(translate.PAID_ENGINES)
        for name in translate.PAID_ENGINES:
            spec = translate.ENGINE_SPECS[name]
            self.assertEqual(spec["kind"], "cloud_key", name)
            self.assertTrue(spec.get("needs_key"), name)
            self.assertNotIn(name, translate.NO_CONFIG_ENGINES, name)
            self.assertNotIn(name, translate.LOCAL_MODEL_ENGINES, name)

    def test_paid_engines_do_not_work_without_a_key(self):
        original = dict(translate.API_KEYS)
        try:
            translate.API_KEYS.clear()
            for name in translate.PAID_ENGINES:
                self.assertFalse(translate.engine_ready(name, "/tmp/nomodels", "en", "ar"), name)
            translate.configure({"deepl": "a-key"})
            self.assertTrue(translate.engine_ready("deepl", "/tmp/nomodels", "en", "ar"))
        finally:
            translate.API_KEYS.clear()
            translate.API_KEYS.update(original)

    def test_choices_without_keys_are_all_free(self):
        rows = translate.engine_choices("en", "ar", {})
        self.assertTrue(rows)
        for row in rows:
            self.assertFalse(row["paid"], row["name"])

    def test_paid_engines_only_appear_when_configured(self):
        rows = translate.engine_choices("en", "ar", {"deepl_key": "k"})
        names = [row["name"] for row in rows]
        self.assertIn("deepl", names)
        paid = [row for row in rows if row["paid"]]
        self.assertEqual([row["name"] for row in paid], ["deepl"])

    def test_label_marks_only_paid_engines(self):
        self.assertEqual(translate.engine_label("argos", "optional, paid"),
                         translate.ENGINE_LABEL["argos"])
        self.assertIn("optional, paid", translate.engine_label("deepl", "optional, paid"))
        self.assertEqual(translate.engine_label("deepl"), translate.ENGINE_LABEL["deepl"])


class QualityBar(unittest.TestCase):
    """المجاني مش معناه ضعيف: القايمة الجاهزة فيها اللي عدّى العتبة بس."""

    def test_every_ready_engine_passed_the_bar(self):
        self.assertTrue(translate.READY_ENGINES)
        for name in translate.READY_ENGINES:
            self.assertTrue(translate.ENGINE_SPECS[name].get("bar_passed"), name)

    def test_engines_that_failed_the_bar_are_not_offered(self):
        failed = [name for name, spec in translate.ENGINE_SPECS.items()
                  if not spec.get("bar_passed")]
        self.assertTrue(failed)
        for name in failed:
            self.assertNotIn(name, translate.ENGINES, name)
            self.assertNotIn(name, translate.AUTO_ORDER, name)
            self.assertNotIn(name, translate.READY_ENGINES, name)
            self.assertTrue(translate.ENGINE_SPECS[name].get("bar_reason"), name)

    def test_my_memory_is_out_for_quota(self):
        self.assertNotIn("mymemory", translate.READY_ENGINES)
        self.assertIn("429", translate.ENGINE_SPECS["mymemory"]["bar_reason"])

    def test_the_default_is_offline_and_keyless(self):
        spec = translate.ENGINE_SPECS[translate.DEFAULT_ENGINE]
        self.assertIn(spec["kind"], ("offline", "local_model"))
        self.assertFalse(spec.get("needs_key"))
        self.assertTrue(spec.get("bar_passed"))

    def test_the_automatic_chain_runs_in_measured_quality_order(self):
        """السلسلة بترتيب rank المقيس، والافتراضي المحفوظ جزء منها كضمان أخير."""
        ranks = [translate.ENGINE_SPECS[name].get("rank") or 99
                 for name in translate.AUTO_ORDER]
        self.assertEqual(ranks, sorted(ranks))
        self.assertIn(translate.DEFAULT_ENGINE, translate.AUTO_ORDER)
        self.assertNotIn(translate.AUTO_ORDER[0], translate.PAID_ENGINES)


class TheReleaseRuleFollowsTheChain(unittest.TestCase):
    """قاعدة 16 نفسها محمية: العقد اللي بتحرسه هو اللي في translate."""

    def test_the_rule_accepts_the_real_chain(self):
        import check_release
        self.assertEqual(check_release.chain_problems(translate), [])

    def test_the_rule_fails_when_the_chain_starts_with_another_engine(self):
        import check_release
        with mock.patch.object(translate, "AUTO_ORDER", ("index", "argos")):
            problems = check_release.chain_problems(translate)
        self.assertTrue(any("measured best" in item for item in problems), problems)

    def test_the_rule_fails_when_the_default_needs_a_download(self):
        import check_release
        with mock.patch.object(translate, "DEFAULT_ENGINE", "hymt"):
            problems = check_release.chain_problems(translate)
        self.assertTrue(any("needs a download" in item for item in problems), problems)

    def test_the_rule_fails_when_the_default_leaves_the_chain(self):
        import check_release
        with mock.patch.object(translate, "AUTO_ORDER", ("hymt", "index")):
            problems = check_release.chain_problems(translate)
        self.assertTrue(any("not in the automatic chain" in item for item in problems),
                        problems)

    def test_the_rule_fails_when_a_paid_engine_is_in_the_chain(self):
        import check_release
        with mock.patch.object(translate, "AUTO_ORDER", ("hymt", "argos", "deepl")):
            problems = check_release.chain_problems(translate)
        self.assertTrue(any("paid engine" in item for item in problems), problems)


class RuleCatchesRegressions(unittest.TestCase):
    """لو حد ضاف محرك مدفوع للمسار الافتراضي، القاعدة لازم تقول."""

    def test_a_paid_engine_in_the_automatic_chain_is_reported(self):
        with mock.patch.object(translate, "AUTO_ORDER", ("argos", "deepl")):
            problems = translate.free_by_default_problems()
        self.assertTrue(any("automatic chain" in item for item in problems), problems)

    def test_a_paid_default_is_reported(self):
        with mock.patch.object(translate, "DEFAULT_ENGINE", "deepl"):
            problems = translate.free_by_default_problems()
        self.assertTrue(any("default engine" in item for item in problems), problems)

    def test_a_paid_engine_in_the_ready_list_is_reported(self):
        with mock.patch.object(translate, "ENGINES", ["argos", "google_cloud"]):
            problems = translate.free_by_default_problems()
        self.assertTrue(any("ready engine list" in item for item in problems), problems)


class Wording(unittest.TestCase):
    """الكلام اللي المستخدم بيشوفه لازم يقول إن المدفوع اختياري."""

    def setUp(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "subflow_qt", "strings.py"), encoding="utf-8") as handle:
            self.strings = handle.read()
        with open(os.path.join(here, "lang.json"), encoding="utf-8") as handle:
            self.data = json.load(handle)

    def test_the_settings_note_says_no_key_and_no_payment(self):
        self.assertIn("works with no key and no payment", self.strings)

    def test_the_optional_marker_exists_in_every_language(self):
        source = "optional, paid"
        for language, table in self.data.items():
            self.assertIn(source, table, language)
            self.assertTrue(str(table[source]).strip(), language)


if __name__ == "__main__":
    unittest.main()
