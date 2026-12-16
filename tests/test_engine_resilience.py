# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine_resilience import (  # noqa: E402
    EngineDescriptor, EngineResilience, FailFastError, Policy,
    QuotaExceeded, classify_error, estimate_chars,
)

HY = EngineDescriptor("hy-mt3")
INDEX = EngineDescriptor("index")
ARGOS = EngineDescriptor("argos")
DEEPL = EngineDescriptor("deepl", online=True, paid=True)
GOOGLE = EngineDescriptor("google", online=True)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class ResilienceTests(unittest.TestCase):
    def make(self, **kw):
        kw.setdefault("sleep", lambda s: None)
        kw.setdefault("rng", lambda: 0.0)
        return EngineResilience(**kw)

    def test_filter_before_order_no_silent_online_paid(self):
        r = self.make()
        allowed = r.allowed([ARGOS, DEEPL, GOOGLE, HY, INDEX])
        self.assertEqual([d.engine_id for d in allowed],
                         ["hy-mt3", "index", "argos"])
        allowed = r.allowed([ARGOS, DEEPL, GOOGLE],
                            Policy(allow_online=True))
        self.assertEqual([d.engine_id for d in allowed], ["argos", "google"])
        allowed = r.allowed([DEEPL], Policy(allow_online=True, allow_paid=True))
        self.assertEqual([d.engine_id for d in allowed], ["deepl"])

    def test_fallback_records_engine_and_reason(self):
        r = self.make(max_retries=0)

        def call(d):
            if d.engine_id == "hy-mt3":
                raise RuntimeError("model not installed")
            return ["ok"]

        result, engine_id, attempts = r.run([HY, INDEX, ARGOS], call,
                                            texts=["hello"])
        self.assertEqual((result, engine_id), (["ok"], "index"))
        self.assertEqual(attempts[0].engine_id, "hy-mt3")
        self.assertFalse(attempts[0].ok)
        self.assertTrue(attempts[-1].ok)
        self.assertEqual(attempts[-1].chars, 5)

    def test_transient_retry_backoff_jitter(self):
        delays = []
        r = self.make(sleep=delays.append, rng=lambda: 0.5, max_retries=2)
        calls = []

        def call(d):
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("429 rate limit")
            return ["ok"]

        result, _, _ = r.run([ARGOS], call)
        self.assertEqual(result, ["ok"])
        self.assertEqual(len(calls), 3)
        self.assertEqual(delays, [0.75, 1.25])

    def test_config_fail_fast_no_fallback(self):
        r = self.make()
        seen = []

        def call(d):
            seen.append(d.engine_id)
            raise RuntimeError("invalid api key")

        with self.assertRaises(FailFastError):
            r.run([HY, ARGOS], call)
        self.assertEqual(seen, ["hy-mt3"])
        self.assertEqual(r.breaker_state("hy-mt3"), "open")

    def test_circuit_opens_cooldown_half_open_recovers(self):
        clock = FakeClock()
        r = self.make(clock=clock, failure_threshold=2, cooldown=60,
                      max_retries=0)

        def fail(d):
            raise RuntimeError("connection timeout")

        for _ in range(2):
            with self.assertRaises(FailFastError):
                r.run([ARGOS], fail)
        self.assertEqual(r.breaker_state("argos"), "open")
        with self.assertRaises(FailFastError):
            r.run([ARGOS], lambda d: ["ok"])  # مفتوح: لا محاولة
        clock.now = 61
        self.assertEqual(r.breaker_state("argos"), "half_open")
        result, _, _ = r.run([ARGOS], lambda d: ["ok"])
        self.assertEqual(result, ["ok"])
        self.assertEqual(r.breaker_state("argos"), "closed")

    def test_quota_warn_80_stop_100_estimate(self):
        r = self.make(quotas={"deepl": 100})
        policy = Policy(allow_online=True, allow_paid=True)
        self.assertEqual(estimate_chars(["abc", "de"]), 5)
        r.run([DEEPL], lambda d: ["ok"], texts=["x" * 80], policy=policy)
        self.assertTrue(r.warnings)
        self.assertTrue(r.quota_status("deepl")["warning"])
        with self.assertRaises(QuotaExceeded):
            r.run([DEEPL], lambda d: ["ok"], texts=["x" * 21], policy=policy)

    def test_output_validation_fallback(self):
        r = self.make(max_retries=0)
        result, engine_id, attempts = r.run(
            [HY, ARGOS], lambda d: [d.engine_id],
            validate=lambda res: (res != ["hy-mt3"], "unusable output"))
        self.assertEqual(engine_id, "argos")
        self.assertEqual(attempts[0].error_kind, "output")

    def test_classify(self):
        self.assertEqual(classify_error(RuntimeError("503 unavailable")),
                         "transient")
        self.assertEqual(classify_error(RuntimeError("unauthorized")), "config")
        self.assertEqual(classify_error(RuntimeError("model not installed")),
                         "unavailable")


if __name__ == "__main__":
    unittest.main()
