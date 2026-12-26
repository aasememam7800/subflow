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
    # A readiness verdict names the code record it rests on (#536). The default
    # here is the code record most of these tests post first, so a fixture that
    # does not care about the reference still binds.
    if base.get("layer") == "readiness" and "code_comment_id" not in base:
        base["code_comment_id"] = 1
    return base


def body_for(rec):
    return ("**حكم الكود — #173**\n\n<!-- subflow-verdict v1\n%s\n-->\n"
            % vr.json.dumps(rec, ensure_ascii=False))


def candidate(rec, comment_id=1, author="aasememam7800", when=NOW):
    return {"record": vr.validate(rec), "comment_id": comment_id,
            "author": author, "comment_at": when,
            "url": "https://github.com/aasememam7800/sardoon/pull/173#c%d" % comment_id}


def ctx(**overrides):
    base = {
        "pr": 173,
        "head_sha": HEAD,
        "base_tip": BASE,
        "merge_parents": {MERGE: [BASE, HEAD]},
        "author": "aasememam7800",
        "comment_at": NOW,
        "issuers": {"aasememam7800"},
    }
    base.update(overrides)
    # A readiness verdict names the code record it rests on (#536). The default
    # here is the code record most of these tests post first, so a fixture that
    # does not care about the reference still binds.
    if base.get("layer") == "readiness" and "code_comment_id" not in base:
        base["code_comment_id"] = 1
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

    def test_an_older_base_is_refused_when_the_merge_is_not_the_tree_read(self):
        """قاعدة قديمة: الحكم بيفضل بس لو الشجرة اللي هتنزل هي اللي اتقريت."""
        verdict = self.bind(record(base_sha=OTHER),
                            lands=lambda head, tip: (False, "the merge tree a is not the head tree b"))
        self.assertFalse(verdict["ok"])
        self.assertIn("does not land as read", verdict["reason"])
        self.assertIn("is not the head tree", verdict["reason"])

    def test_an_older_base_is_accepted_when_the_merge_lands_as_read(self):
        """قاعدة قديمة والرأس بيحتويها ونفس الشجرة: الحكم لسه بيوصف اللي هينزل.

        الـtested merge هنا على القاعدة اللي الحكم بيسّمها (OTHER)، مش على
        الـtip الجديد: الحكم بيوصف تركيبة واحدة، والتركيبة دي اتبنت على قاعدة
        الحكم. الـ`lands` هو اللي بيقول إنها لسه بتنزل زي ما اتقريت.
        """
        verdict = self.bind(record(base_sha=OTHER),
                            merge_parents={MERGE: [OTHER, HEAD]},
                            lands=lambda head, tip: (True, ""))
        self.assertTrue(verdict["ok"], verdict["reason"])

    def test_an_older_base_with_no_merge_tree_evidence_is_refused(self):
        """من غير دليل على الشجرة، القاعدة القديمة مش بتتحول لافتراض."""
        verdict = self.bind(record(base_sha=OTHER))
        self.assertFalse(verdict["ok"])
        self.assertIn("no merge tree was supplied", verdict["reason"])

    def test_a_head_that_does_not_contain_the_tip_is_refused(self):
        verdict = self.bind(record(base_sha=OTHER),
                            lands=lambda head, tip: (False, "the head does not contain the current tip"))
        self.assertFalse(verdict["ok"])
        self.assertIn("does not contain the current tip", verdict["reason"])

    def test_a_record_with_no_base_sha_is_refused(self):
        """base_sha إلزامي: حكم بلا قاعدة مش بيقول على أي تركيبة اتحكم."""
        bare = record()
        del bare["base_sha"]
        with self.assertRaises(vr.VerdictError) as caught:
            vr.validate(bare)
        self.assertIn("base_sha", str(caught.exception))

    def test_a_base_that_is_the_tip_is_accepted(self):
        self.assertTrue(self.bind(record(base_sha=BASE), base_tip=BASE)["ok"])

    def test_a_base_tip_that_cannot_be_read_refuses_instead_of_guessing(self):
        verdict = self.bind(record(), base_tip=None)
        self.assertFalse(verdict["ok"])
        self.assertIn("could not be read", verdict["reason"])

    def test_a_tested_merge_that_does_not_contain_the_head_is_refused(self):
        verdict = self.bind(record(), merge_parents={MERGE: [BASE, OTHER]})
        self.assertFalse(verdict["ok"])
        self.assertIn("does not have the head", verdict["reason"])

    def test_a_tested_merge_that_is_not_a_commit_here_is_refused(self):
        verdict = self.bind(record(), merge_parents={})
        self.assertFalse(verdict["ok"])
        self.assertIn("not a commit in this repository", verdict["reason"])

    # The four cases below are one rule from four sides: the tested merge has
    # to be the merge that lands, which is base then head, in that order. A
    # commit carrying the head as a parent is not enough - the other way round
    # is a tree nobody merges, a different first parent is a different
    # composition, and a single-parent commit is not a merge at all.
    def test_a_tested_merge_that_is_the_head_then_the_base_is_refused(self):
        verdict = self.bind(record(), merge_parents={MERGE: [HEAD, BASE]})
        self.assertFalse(verdict["ok"])
        self.assertIn("the head then the base", verdict["reason"])

    def test_a_tested_merge_on_a_different_base_is_refused(self):
        verdict = self.bind(record(), merge_parents={MERGE: [OTHER, HEAD]})
        self.assertFalse(verdict["ok"])
        self.assertIn("not the base", verdict["reason"])
        self.assertIn(OTHER[:7], verdict["reason"])

    def test_a_tested_commit_that_is_not_a_merge_of_two_is_refused(self):
        # An octopus merge carries the head as a parent and is still not the
        # merge that lands. (A single-parent commit never reaches this rule: it
        # has no head among its parents and is refused one line earlier, as
        # test_a_tested_merge_that_does_not_contain_the_head_is_refused shows.)
        verdict = self.bind(record(), merge_parents={MERGE: [BASE, HEAD, OTHER]})
        self.assertFalse(verdict["ok"])
        self.assertIn("not a merge of the base and the head", verdict["reason"])
        self.assertIn("3 parents", verdict["reason"])

    def test_the_base_then_head_merge_is_accepted(self):
        verdict = self.bind(record(), merge_parents={MERGE: [BASE, HEAD]})
        self.assertTrue(verdict["ok"], verdict["reason"])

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

    def test_a_readiness_verdict_signed_before_the_code_verdict_does_not_pass(self):
        """#223 on 2026-12-20 merged exactly this way: readiness 58s ahead of code.

        Both verdicts were valid, approved and on the same tuple, and the pair
        went green. Order is part of the record: readiness answers "is this
        ready to land", and nothing is ready before the change is approved.
        """
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(layer="readiness", code_comment_id=2,
                              issued_at="2026-12-19T21:21:36Z"), 1, when=NOW),
             candidate(record(issued_at="2026-12-19T21:31:36Z"), 2, when=later)],
            ctx())
        self.assertFalse(result["passed"])
        self.assertTrue(result["layers"]["code"]["passed"])
        self.assertFalse(result["layers"]["readiness"]["passed"])
        self.assertEqual("code_after_readiness",
                         result["layers"]["readiness"]["refused_by"])
        self.assertIn("later than the readiness verdict",
                      result["layers"]["readiness"]["reason"])

    def test_the_later_issued_record_wins_over_the_later_comment(self):
        """الترتيب: وقت الإصدار الأول، وبعده وقت التعليق، وبعده رقم التعليق.

        ريكورد اتكتب 21:31 واتنشر 21:32، وريكورد اتكتب 21:21 واتنشر 21:50.
        الأحدث هو اللي اتكتب متأخر، مش اللي تعليقه متأخر - والقاعدة مكتوبة في
        المستند بالترتيب ده. لو أول عنصرين في `_moment` اتبدلوا، الاختيار بيقلب
        والاختبار ده بيفشل.
        """
        later = NOW + datetime.timedelta(minutes=5)
        much_later = NOW + datetime.timedelta(minutes=30)
        early_issue_late_comment = candidate(
            record(issued_at="2026-12-19T21:21:36Z"), 2, when=much_later)
        late_issue_early_comment = candidate(
            record(issued_at="2026-12-19T21:26:36Z"), 1, when=later)
        result = vr.evaluate([early_issue_late_comment, late_issue_early_comment],
                             ctx(comment_at=much_later))
        self.assertTrue(result["layers"]["code"]["passed"],
                        result["layers"]["code"].get("reason"))
        chosen = result["layers"]["code"]["chosen"]
        self.assertEqual(1, chosen["comment_id"],
                         "the later comment won over the later issued_at")
        self.assertEqual("2026-12-19T21:26:36Z", chosen["issued_at"])

    def test_code_then_readiness_in_that_order_passes(self):
        """The inverse, so the rule cannot be satisfied by refusing everything."""
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(issued_at="2026-12-19T21:21:36Z"), 1, when=NOW),
             candidate(record(layer="readiness",
                              issued_at="2026-12-19T21:31:36Z"), 2, when=later)],
            ctx())
        self.assertTrue(result["passed"])
        self.assertTrue(result["layers"]["readiness"]["passed"])

    def test_a_readiness_verdict_with_no_code_verdict_does_not_pass(self):
        result = vr.evaluate([candidate(record(layer="readiness"), 1)], ctx())
        self.assertFalse(result["passed"])
        self.assertFalse(result["layers"]["readiness"]["passed"])
        self.assertEqual("no_code_verdict",
                         result["layers"]["readiness"]["refused_by"])
        self.assertIn("sign code", result["layers"]["readiness"]["reason"])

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
             candidate(record(layer="readiness", code_comment_id=2), 3,
                       when=later)], ctx())
        self.assertTrue(result["layers"]["code"]["passed"])
        self.assertEqual(2, result["layers"]["code"]["chosen"]["comment_id"])

    def test_a_later_reject_withdraws_an_earlier_approval(self):
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(verdict="approve"), 1),
             candidate(record(verdict="reject"), 2, when=later)], ctx())
        self.assertFalse(result["layers"]["code"]["passed"])

    # ---- a record the gate could not use never helps the layer it names ----
    # Decided by the reviewer on 2026-12-26, after #532 merged with a rejection
    # on its head and a green verdict/code check.

    def test_a_readiness_record_must_name_the_code_record_it_rests_on(self):
        """The missing-field rule, not any error that happens to name the field.

        Both this rule and the wrong-type rule mention `code_comment_id`, so a
        test that looks for the field name alone goes green when this rule is
        deleted and the type check catches the None instead. The assertion is
        the sentence this rule owns, and it says the other rule did not fire.
        """
        rec = record(layer="readiness")
        del rec["code_comment_id"]
        with self.assertRaises(vr.VerdictError) as caught:
            vr.validate(rec)
        message = str(caught.exception)
        self.assertIn("must name the code record it rests on", message)
        self.assertNotIn("positive integer", message)

    def test_a_code_record_may_not_name_a_code_record(self):
        with self.assertRaises(vr.VerdictError) as caught:
            vr.validate(record(code_comment_id=4))
        self.assertIn("readiness record", str(caught.exception))

    def test_a_readiness_record_resting_on_a_record_that_does_not_decide_fails(self):
        """#532's shape: readiness rests on an approve the head no longer keeps."""
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness", code_comment_id=1), 2,
                       when=NOW),
             candidate(record(), 3, when=later)], ctx())
        readiness = result["layers"]["readiness"]
        self.assertFalse(readiness["passed"])
        self.assertEqual("code_record_not_the_one_that_binds",
                         readiness["refused_by"])
        self.assertIn("code comment 1", readiness["reason"])

    def test_a_readiness_record_on_a_head_whose_code_record_is_a_reject_fails(self):
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness", code_comment_id=1), 2,
                       when=NOW),
             candidate(record(verdict="reject"), 3, when=later)], ctx())
        readiness = result["layers"]["readiness"]
        self.assertFalse(readiness["passed"])
        self.assertEqual("no_code_verdict", readiness["refused_by"])

    def test_a_readiness_record_resting_on_a_missing_record_fails(self):
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness", code_comment_id=99), 2)], ctx())
        readiness = result["layers"]["readiness"]
        self.assertFalse(readiness["passed"])
        self.assertEqual("code_record_absent", readiness["refused_by"])

    def test_an_unreadable_block_fails_the_layer_it_names(self):
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness", code_comment_id=1), 2)],
            ctx(unreadable=[{"comment_id": 9, "layer": "code",
                             "message": "a verdict block opens and never closes"}]))
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertIn("comment 9", result["layers"]["code"]["reason"])
        self.assertIn("never closes", result["layers"]["code"]["reason"])
        # Readiness cannot stand on a code layer that failed.
        self.assertFalse(result["layers"]["readiness"]["passed"])

    def test_an_unreadable_block_with_no_layer_fails_both(self):
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(layer="readiness", code_comment_id=1), 2)],
            ctx(unreadable=[{"comment_id": 9, "layer": None,
                             "message": "the verdict block is not JSON"}]))
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertFalse(result["layers"]["readiness"]["passed"])

    def test_a_refused_approve_naming_this_head_cannot_pass(self):
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(base_sha=OTHER), 2, when=later)],
            ctx(lands=lambda head, tip: (False, "the merge does not land as read")))
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertIn("cannot pass the layer",
                      result["layers"]["code"]["reason"])

    def test_a_refused_approve_older_than_the_binding_record_is_superseded(self):
        """The ordinary re-approval: approved, base moved, approved again."""
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(base_sha=OTHER), 1),
             candidate(record(), 2, when=later)],
            ctx(lands=lambda head, tip: (False, "the merge does not land as read")))
        self.assertTrue(result["layers"]["code"]["passed"],
                        result["layers"]["code"].get("reason"))
        self.assertEqual(2, result["layers"]["code"]["chosen"]["comment_id"])
        self.assertIn("supersedes it", result["layers"]["code"]["reason"])

    def test_a_refused_reject_newer_than_the_binding_record_blocks(self):
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(), 1),
             candidate(record(base_sha=OTHER, verdict="reject"), 2, when=later)],
            ctx(lands=lambda head, tip: (False, "the merge does not land as read")))
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertEqual("uncounted_reject",
                         result["layers"]["code"]["refused_by"])
        self.assertIn("comment 2", result["layers"]["code"]["reason"])

    def test_a_refused_reject_older_than_the_binding_record_is_superseded(self):
        later = NOW + datetime.timedelta(minutes=10)
        result = vr.evaluate(
            [candidate(record(base_sha=OTHER, verdict="reject"), 1),
             candidate(record(), 2, when=later)],
            ctx(lands=lambda head, tip: (False, "the merge does not land as read")))
        self.assertTrue(result["layers"]["code"]["passed"],
                        result["layers"]["code"].get("reason"))
        self.assertIn("supersedes it", result["layers"]["code"]["reason"])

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


if __name__ == "__main__":
    unittest.main()
