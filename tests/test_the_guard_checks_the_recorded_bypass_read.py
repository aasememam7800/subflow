# -*- coding: utf-8 -*-
"""The bypass list is a documented read, and the guard checks the record is fresh.

The API does not return `bypass_actors` without Administration, and a workflow
token cannot hold that scope, so CI cannot read the list itself. What it can do
is refuse to believe an old read: a person reads the ruleset settings page,
records what they saw and when in the baseline, and the guard fails as soon as
the ruleset is edited after that read. A re-baseline without a fresh read is
therefore refused, which is the point - the two acts are one act.

These tests hold both halves: the record is checked for staleness, and a bypass
list that IS readable and non-empty still fails rather than being skipped.
"""
import io
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ruleset_guard  # noqa: E402


def _live(updated_at="2026-12-25T12:23:39Z", bypass=None):
    ruleset = {"id": 29845570, "name": "main", "enforcement": "active",
               "updated_at": updated_at,
               "rules": [{"type": "pull_request"}]}
    if bypass is not None:
        ruleset["bypass_actors"] = bypass
    return ruleset


def _baseline(at="2026-12-25T15:27:00Z", value="empty"):
    return {"updated_at": "2026-12-25T12:23:39Z", "bypass": 0,
            "bypass_read": {"value": value, "at": at,
                            "by": "the ruleset settings page"}}


class TheRecordedReadIsChecked(unittest.TestCase):
    def test_a_read_newer_than_the_last_edit_passes(self):
        stream = io.StringIO()
        problems = ruleset_guard.evaluate_bypass_read(
            ruleset_guard.fingerprint(_live()), _baseline(), stream)
        self.assertEqual([], problems)

    def test_a_read_older_than_the_last_edit_fails_and_names_both_times(self):
        stream = io.StringIO()
        problems = ruleset_guard.evaluate_bypass_read(
            ruleset_guard.fingerprint(_live(updated_at="2026-12-26T09:00:00Z")),
            _baseline(), stream)
        self.assertEqual(1, len(problems), problems)
        self.assertIn("2026-12-26T09:00:00Z", problems[0])
        self.assertIn("2026-12-25T15:27:00Z", problems[0])
        # الرسالة لازم تقول الطريقين: قراءة جديدة، أو تسجيل "مش متحقق" بسببها
        self.assertIn("unverified", problems[0])

    def test_a_record_with_an_offset_is_compared_as_an_instant_not_as_digits(self):
        """The record is written by hand in the reader's own timezone.

        `2026-12-25T13:00:00+02:00` is 11:00Z - before the 12:23:39Z edit - so it
        is a stale read and must be refused. Compared as text it reads "13" >
        "12" and passes, which is the wrong answer in the silent direction.
        """
        stream = io.StringIO()
        problems = ruleset_guard.evaluate_bypass_read(
            ruleset_guard.fingerprint(_live()), _baseline(at="2026-12-25T13:00:00+02:00"), stream)
        self.assertEqual(1, len(problems), problems)
        self.assertIn("2026-12-25T11:00:00Z", problems[0])

    def test_an_offset_record_after_the_edit_passes(self):
        """The mirror case: `2026-12-25T10:00:00-05:00` is 15:00Z, after the edit."""
        stream = io.StringIO()
        problems = ruleset_guard.evaluate_bypass_read(
            ruleset_guard.fingerprint(_live()), _baseline(at="2026-12-25T10:00:00-05:00"), stream)
        self.assertEqual([], problems)

    def test_a_read_time_that_is_not_a_timestamp_is_refused(self):
        stream = io.StringIO()
        problems = ruleset_guard.evaluate_bypass_read(
            ruleset_guard.fingerprint(_live()), _baseline(at="yesterday afternoon"), stream)
        self.assertEqual(1, len(problems), problems)
        self.assertIn("not both timestamps", problems[0])

    def test_a_baseline_with_no_read_is_refused(self):
        stream = io.StringIO()
        problems = ruleset_guard.evaluate_bypass_read(
            ruleset_guard.fingerprint(_live()), {"updated_at": "2026-12-25T12:23:39Z"}, stream)
        self.assertEqual(1, len(problems), problems)
        self.assertIn("no bypass read", problems[0])

    def test_the_read_is_printed_every_run(self):
        stream = io.StringIO()
        ruleset_guard.evaluate_bypass_read(ruleset_guard.fingerprint(_live()),
                                           _baseline(), stream)
        said = stream.getvalue()
        self.assertIn("bypass: empty", said)
        self.assertIn("2026-12-25T15:27:00Z", said)
        self.assertIn("the ruleset settings page", said)


class TheGateStillFailsOnWhatItCanSee(unittest.TestCase):
    def test_a_readable_non_empty_bypass_list_still_fails(self):
        ruleset = _live(bypass=[{"actor_type": "Team", "actor_id": 5}])
        problems = ruleset_guard.evaluate_ruleset(ruleset, require_bypass=False)
        self.assertTrue(any("bypass list is not empty" in item for item in problems),
                        problems)

    def test_an_unreadable_list_is_no_longer_a_failure_of_its_own(self):
        # CI cannot read it; the record above stands in its place. If this ever
        # fails, someone has put the API read back in front of the record.
        problems = ruleset_guard.evaluate_ruleset(_live(), require_bypass=False)
        self.assertFalse(any("could not be read" in item for item in problems), problems)


class TheBaselineAndTheCodeAgree(unittest.TestCase):
    def test_the_expected_contexts_are_the_twenty_the_gate_requires(self):
        self.assertEqual(20, len(ruleset_guard.EXPECTED_CONTEXTS))
        self.assertEqual(sorted(ruleset_guard.EXPECTED_CONTEXTS, key=str.lower),
                         list(ruleset_guard.EXPECTED_CONTEXTS))

    def test_the_baseline_lists_exactly_the_contexts_the_code_requires(self):
        path = os.path.join(ROOT, ".github", "ruleset-baseline.json")
        with open(path, encoding="utf-8") as handle:
            baseline = json.load(handle)
        self.assertEqual(sorted(ruleset_guard.EXPECTED_CONTEXTS),
                         sorted(baseline.get("contexts") or []))
        self.assertTrue((baseline.get("bypass_read") or {}).get("at"),
                        "the baseline carries no recorded bypass read")


if __name__ == "__main__":
    unittest.main()
