# -*- coding: utf-8 -*-
"""Tests for the verdict record and the binding rules around it.

Every case here is one of the ways a verdict can look right and be wrong: the
record that names another pull request, the record whose head has moved, the
record that claims an issuer who did not post it, the record whose tested merge
does not contain its own head, and the pull request with no record at all.

The point of the module under test is that a missing verdict must fail and a
misdirected verdict must fail, so the tests that matter most are the failures.
"""
import datetime
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))

import verdict_record as vr  # noqa: E402
import verdict_gate as vg  # noqa: E402

HEAD = "34c5d8807f5f05012d29bb523316c5e1b99f9f01"
BASE = "7dd8fe87258b8b79c9e80b0875e59d739bb7fac6"
MERGE = "4f8f87a91b60e1d5394dcc12990f9789f89b9a33"
OTHER = "11684516eb1e28fd5b4bd7db620d66defad88f0e"
NOW = datetime.datetime(2026, 12, 19, 21, 21, 36, tzinfo=datetime.timezone.utc)


def record(**overrides):
    base = {
        "schema": vr.SCHEMA,
        "pr": 173,
        "layer": "code",
        "verdict": "approve",
        "issuer": "aasememam7800",
        "issued_at": "2026-12-19T21:21:36Z",
        "head_sha": HEAD,
        "base_sha": BASE,
        "tested_merge_sha": MERGE,
        "scope": "engine.py, filestate.py",
        "evidence": ["7/7 checks on the head"],
        "not_tested": ["windowed Windows layer"],
    }
    base.update(overrides)
    return base


def body_for(rec):
    return ("**حكم الكود — #173**\n\n<!-- subflow-verdict v1\n%s\n-->\n"
            % vr.json.dumps(rec, ensure_ascii=False))


def candidate(rec, comment_id=1, author="aasememam7800", when=NOW):
    return {"record": vr.validate(rec), "comment_id": comment_id,
            "author": author, "comment_at": when,
            "url": "https://github.com/aasememam7800/subflow/pull/173#c%d" % comment_id}


def ctx(**overrides):
    base = {
        "pr": 173,
        "head_sha": HEAD,
        "base_tip": BASE,
        "is_ancestor": lambda a, b: a == b or a == BASE,
        "merge_parents": {MERGE: [BASE, HEAD]},
        "author": "aasememam7800",
        "comment_at": NOW,
        "issuers": {"aasememam7800"},
    }
    base.update(overrides)
    return base


class ParsingTests(unittest.TestCase):
    def test_one_block_is_found(self):
        found = vr.parse_body(body_for(record()))
        self.assertEqual(1, len(found))
        self.assertEqual(173, found[0]["pr"])

    def test_prose_around_the_block_is_ignored(self):
        body = "before\n" + body_for(record()) + "\nafter\n"
        self.assertEqual(1, len(vr.parse_body(body)))

    def test_two_blocks_in_one_comment_are_both_found(self):
        body = body_for(record()) + "\n" + body_for(record(layer="readiness"))
        found = vr.parse_body(body)
        self.assertEqual(2, len(found))
        self.assertEqual(["code", "readiness"], [r["layer"] for r in found])

    def test_a_comment_with_no_block_yields_nothing(self):
        self.assertEqual([], vr.parse_body("**حكم الكود** Approved: " + HEAD))

    def test_an_unclosed_block_is_an_error_not_a_skip(self):
        with self.assertRaises(vr.VerdictError):
            vr.parse_body("<!-- subflow-verdict v1\n{\"pr\": 173}\n")

    def test_a_block_that_is_not_json_is_an_error(self):
        with self.assertRaises(vr.VerdictError):
            vr.parse_body("<!-- subflow-verdict v1\nnot json\n-->")


class ShapeTests(unittest.TestCase):
    def test_a_complete_record_validates(self):
        rec = vr.validate(record())
        self.assertEqual("code", rec["layer"])

    def test_a_missing_required_field_is_refused(self):
        bad = record()
        del bad["head_sha"]
        with self.assertRaises(vr.VerdictError):
            vr.validate(bad)

    def test_an_unknown_field_is_refused(self):
        # `head` is what a typo looks like; ignoring it would drop the one
        # binding that keeps a verdict on the commit it was issued for.
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(head=HEAD))

    def test_a_wrong_schema_is_refused(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(schema="subflow.verdict/v2"))

    def test_pr_must_be_a_positive_integer(self):
        for value in (0, -1, "173", True):
            with self.assertRaises(vr.VerdictError):
                vr.validate(record(pr=value))

    def test_layer_must_be_known(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(layer="design"))

    def test_verdict_must_be_known(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(verdict="approved"))

    def test_issuer_must_be_a_login(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(issuer="Mohamed (assistant)"))

    def test_a_time_without_an_offset_is_refused(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(issued_at="2026-12-19T21:21:36"))

    def test_a_short_sha_is_refused(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(head_sha=HEAD[:7]))

    def test_scope_evidence_and_not_tested_are_required(self):
        for field in ("scope", "evidence"):
            bad = record()
            del bad[field]
            with self.assertRaises(vr.VerdictError):
                vr.validate(bad)
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(evidence=[]))
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(not_tested="none"))

    def test_not_tested_may_be_empty_but_must_be_a_list(self):
        self.assertEqual([], vr.validate(record(not_tested=[]))["not_tested"])

    def test_same_person_dual_coverage_must_cite_what_it_rests_on(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(dual_coverage={"same_person": True}))
        ok = vr.validate(record(dual_coverage={
            "same_person": True, "rests_on": "independent review 7874499946"}))
        self.assertTrue(ok["dual_coverage"]["same_person"])

    def test_attestation_must_name_a_message_and_a_time(self):
        with self.assertRaises(vr.VerdictError):
            vr.validate(record(attestation={"channel": "whatsapp"}))
        ok = vr.validate(record(attestation={
            "channel": "whatsapp", "ref": "wamid.XYZ",
            "at": "2026-12-19T21:20:00Z"}))
        self.assertEqual("wamid.XYZ", ok["attestation"]["ref"])


class BindingTests(unittest.TestCase):
    def bind(self, rec, **overrides):
        return vr.bind(vr.validate(rec), ctx(**overrides))

    def test_a_record_that_governs_this_pr_passes(self):
        self.assertTrue(self.bind(record())["ok"])

    def test_a_verdict_cited_on_the_wrong_pr_is_refused(self):
        # The exact failure from the coordination record: a verdict written for
        # one pull request and cited on another.
        verdict = self.bind(record(pr=191))
        self.assertFalse(verdict["ok"])
        self.assertIn("names PR #191", verdict["reason"])

    def test_a_verdict_naming_a_moved_head_is_refused(self):
        verdict = self.bind(record(head_sha=OTHER))
        self.assertFalse(verdict["ok"])
        self.assertIn("pull request head is", verdict["reason"])

    def test_a_record_cannot_claim_an_issuer_who_did_not_post_it(self):
        verdict = self.bind(record(), author="someone-else")
        self.assertFalse(verdict["ok"])
        self.assertIn("claims issuer", verdict["reason"])

    def test_an_issuer_off_the_list_is_refused(self):
        verdict = self.bind(record(issuer="random-user"),
                            author="random-user")
        self.assertFalse(verdict["ok"])
        self.assertIn("not on the verdict issuer list", verdict["reason"])

    def test_a_time_ahead_of_the_comment_is_refused(self):
        verdict = self.bind(record(issued_at="2026-12-19T23:00:00Z"))
        self.assertFalse(verdict["ok"])
        self.assertIn("later than the comment", verdict["reason"])

    def test_a_base_that_is_not_an_ancestor_of_the_tip_is_refused(self):
        verdict = self.bind(record(base_sha=OTHER),
                            is_ancestor=lambda a, b: False)
        self.assertFalse(verdict["ok"])
        self.assertIn("not an ancestor", verdict["reason"])

    def test_a_tested_merge_that_does_not_contain_the_head_is_refused(self):
        verdict = self.bind(record(), merge_parents={MERGE: [BASE, OTHER]})
        self.assertFalse(verdict["ok"])
        self.assertIn("does not have the head", verdict["reason"])

    def test_a_tested_merge_that_is_not_a_commit_here_is_refused(self):
        verdict = self.bind(record(), merge_parents={})
        self.assertFalse(verdict["ok"])
        self.assertIn("not a commit in this repository", verdict["reason"])

    def test_a_lazy_mapping_that_is_empty_until_asked_still_answers(self):
        # The gate fills its parent lookup on demand, so at the moment bind
        # reads it the mapping is still empty. An `or {}` on a falsy empty
        # mapping would throw that lookup away and refuse every record that
        # names a tested merge.
        class Lazy(dict):
            def __init__(self):
                dict.__init__(self)
                self.asked = 0

            def get(self, key, default=None):
                self.asked += 1
                return [BASE, HEAD]

        lazy = Lazy()
        self.assertFalse(bool(lazy))
        self.assertTrue(self.bind(record(), merge_parents=lazy)["ok"])
        self.assertEqual(1, lazy.asked)

    def test_omitting_the_tested_merge_leaves_only_head_and_base_binding(self):
        rec = record()
        del rec["tested_merge_sha"]
        self.assertTrue(self.bind(rec)["ok"])


class EvaluateTests(unittest.TestCase):
    def test_no_verdict_at_all_fails_both_layers(self):
        result = vr.evaluate([], ctx())
        self.assertFalse(result["passed"])
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertFalse(result["layers"]["readiness"]["passed"])
        self.assertIn("no valid code verdict", result["layers"]["code"]["reason"])

    def test_a_code_verdict_without_readiness_fails(self):
        # Ten of the sixteen merges audited on 2026-12-19 landed exactly here.
        result = vr.evaluate([candidate(record())], ctx())
        self.assertFalse(result["passed"])
        self.assertTrue(result["layers"]["code"]["passed"])
        self.assertFalse(result["layers"]["readiness"]["passed"])

    def test_both_layers_approving_passes(self):
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness"), 2)], ctx())
        self.assertTrue(result["passed"])

    def test_a_readiness_reject_fails_even_with_a_code_approval(self):
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness", verdict="reject"), 2)], ctx())
        self.assertFalse(result["passed"])
        self.assertIn("reject from", result["layers"]["readiness"]["reason"])

    def test_a_later_approval_supersedes_an_earlier_reject(self):
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(verdict="reject"), 1),
             candidate(record(verdict="approve"), 2, when=later),
             candidate(record(layer="readiness"), 3, when=later)], ctx())
        self.assertTrue(result["layers"]["code"]["passed"])
        self.assertEqual(2, result["layers"]["code"]["chosen"]["comment_id"])

    def test_a_later_reject_withdraws_an_earlier_approval(self):
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(verdict="approve"), 1),
             candidate(record(verdict="reject"), 2, when=later)], ctx())
        self.assertFalse(result["layers"]["code"]["passed"])

    def test_a_misdirected_verdict_is_reported_as_refused(self):
        result = vr.evaluate([candidate(record(pr=191))], ctx())
        self.assertFalse(result["passed"])
        refused = result["layers"]["code"]["refused"]
        self.assertEqual(1, len(refused))
        self.assertIn("names PR #191", refused[0]["reason"])

    def test_two_layers_from_one_login_are_one_reviewer(self):
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness"), 2)], ctx())
        self.assertTrue(result["passed"])
        self.assertTrue(result["same_person_dual"])
        self.assertEqual(1, result["independent_reviewers"])

    def test_two_layers_from_two_logins_are_two_reviewers(self):
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness", issuer="second-reviewer"), 2,
                       author="second-reviewer")],
            ctx(issuers={"aasememam7800", "second-reviewer"}))
        self.assertFalse(result["same_person_dual"])
        self.assertEqual(2, result["independent_reviewers"])

    def test_declared_same_person_dual_coverage_is_never_two(self):
        result = vr.evaluate(
            [candidate(record(dual_coverage={
                "same_person": True,
                "rests_on": "independent review 7874499946"}), 1),
             candidate(record(layer="readiness", issuer="second-reviewer"), 2,
                       author="second-reviewer")],
            ctx(issuers={"aasememam7800", "second-reviewer"}))
        self.assertTrue(result["same_person_dual"])
        self.assertEqual(1, result["independent_reviewers"])


class WorkflowRunTests(unittest.TestCase):
    """Which pull request a finished workflow run belongs to.

    The gate runs from main when another workflow completes, so this is the
    only place a pull request is identified. Getting it wrong means gating the
    wrong pull request or, worse, gating none and saying nothing.
    """

    class Api(object):
        def __init__(self, pulls):
            self.pulls = pulls

        def pulls_for_commit(self, sha):
            return self.pulls

    def test_the_payload_entry_is_used_when_present(self):
        run = {"head_sha": HEAD, "pull_requests": [{"number": 200,
                                                    "head": {"sha": HEAD}}]}
        self.assertEqual([(200, HEAD)], vg.workflow_run_targets(self.Api([]), run))

    def test_a_fork_run_with_no_pr_list_is_resolved_by_head(self):
        # workflow_run.pull_requests is empty for fork runs. Empty is not "not
        # a pull request", and treating it that way is silence where it counts.
        run = {"head_sha": HEAD, "pull_requests": []}
        api = self.Api([{"number": 201, "head": {"sha": HEAD}}])
        self.assertEqual([(201, HEAD)], vg.workflow_run_targets(api, run))

    def test_a_run_that_belongs_to_no_pull_request_gates_nothing(self):
        run = {"head_sha": HEAD, "pull_requests": []}
        self.assertEqual([], vg.workflow_run_targets(self.Api([]), run))

    def test_a_cancelled_run_is_skipped_because_the_new_head_posts_its_own(self):
        # 212 cancels a superseded pull_request run. Gating the cancelled one
        # as well would double the gate runs on every push and post a decision
        # on a head nobody is looking at any more.
        run = {"head_sha": HEAD, "conclusion": "cancelled",
               "pull_requests": [{"number": 200, "head": {"sha": HEAD}}]}
        self.assertIn("cancelled", vg.workflow_run_skip_reason(run))

    def test_main_skips_a_cancelled_run_without_touching_the_api(self):
        # الحارس لازم يبقى في المسار نفسه، مش في الدالة لوحدها: اختبار الدالة
        # بيفضل أخضر لو النداء اتشال من main.
        import json as _json
        import os as _os
        import tempfile as _tempfile
        payload = {"workflow_run": {"head_sha": HEAD, "conclusion": "cancelled",
                                    "pull_requests": [{"number": 200,
                                                       "head": {"sha": HEAD}}]}}
        handle = _tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        _json.dump(payload, handle)
        handle.close()
        self.addCleanup(_os.unlink, handle.name)

        class Boom(object):
            def __init__(self, *a, **k):
                pass

            def __getattr__(self, name):
                raise AssertionError("the api was used: %s" % name)

        saved = vg.Api
        vg.Api = Boom
        self.addCleanup(setattr, vg, "Api", saved)
        _os.environ.setdefault("GITHUB_TOKEN", "test-token")
        self.assertEqual(0, vg.main(["--event", handle.name,
                                     "--event-name", "workflow_run",
                                     "--repo", "owner/name"]))

    def test_a_failed_or_successful_run_is_still_gated(self):
        # الفشل هو وقت الحكم، مش سبب لتخطيه
        for conclusion in ("failure", "success", "timed_out", ""):
            self.assertIsNone(
                vg.workflow_run_skip_reason({"conclusion": conclusion}))

    def test_a_pull_request_for_another_head_is_not_used(self):
        run = {"head_sha": HEAD, "pull_requests": []}
        api = self.Api([{"number": 202, "head": {"sha": OTHER}}])
        self.assertEqual([], vg.workflow_run_targets(api, run))


if __name__ == "__main__":
    unittest.main()
