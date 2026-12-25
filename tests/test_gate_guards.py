# -*- coding: utf-8 -*-
"""Tests for the two checks that keep the rest of the chain honest.

`tools/ruleset_guard.py` reads the live ruleset and the commits that actually
landed on main; `tools/main_red.py` decides whether main is *known* red. Both
are pure enough to test without a network, which is the point: a guard whose
rules cannot be exercised is a guard nobody can trust.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))

import main_red  # noqa: E402
import ruleset_guard  # noqa: E402

GITHUB = "GitHub <noreply@github.com>"


def ruleset(**overrides):
    data = {
        "id": 29845570,
        "name": "main: pull request, required checks, up to date",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"],
                                    "exclude": []}},
        "bypass_actors": [],
        # A real ruleset always carries one, and the recorded bypass read is
        # compared against it as an instant.
        "updated_at": "2026-12-20T19:38:35Z",
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": {
                "required_approving_review_count": 0}},
            {"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [
                    {"context": name}
                    for name in ruleset_guard.EXPECTED_CONTEXTS]}},
        ],
    }
    data.update(overrides)
    return data


def commit(subject="Merge pull request #173 from a/b", parents=2,
           email="noreply@github.com", sha="a" * 40):
    return {"sha": sha,
            "commit": {"message": subject + "\n\nbody",
                       "committer": {"email": email, "name": "x"}},
            "parents": [{"sha": "1" * 40} for _ in range(parents)]}


class RulesetTests(unittest.TestCase):
    def test_the_current_ruleset_passes(self):
        self.assertEqual([], ruleset_guard.evaluate_ruleset(ruleset()))

    def test_no_ruleset_at_all_is_a_failure(self):
        problems = ruleset_guard.evaluate_ruleset(None)
        self.assertEqual(1, len(problems))
        self.assertIn("no active ruleset", problems[0])

    def test_a_bypass_actor_is_a_failure(self):
        problems = ruleset_guard.evaluate_ruleset(
            ruleset(bypass_actors=[{"actor_id": 1, "actor_type": "User"}]))
        self.assertTrue(any("bypass list is not empty" in p for p in problems))

    def test_an_unreadable_bypass_list_is_a_failure_not_a_pass(self):
        broken = ruleset()
        del broken["bypass_actors"]
        problems = ruleset_guard.evaluate_ruleset(broken)
        self.assertTrue(any("could not be read" in p for p in problems))

    def test_losing_the_pull_request_rule_is_a_failure(self):
        broken = ruleset()
        broken["rules"] = [r for r in broken["rules"]
                           if r["type"] != "pull_request"]
        problems = ruleset_guard.evaluate_ruleset(broken)
        self.assertTrue(any("pull_request rule is gone" in p for p in problems))

    def test_a_dropped_required_context_is_a_failure(self):
        broken = ruleset()
        for rule in broken["rules"]:
            if rule["type"] == "required_status_checks":
                rule["parameters"]["required_status_checks"] = [
                    {"context": "static"}, {"context": "parity"}]
        problems = ruleset_guard.evaluate_ruleset(broken)
        joined = " ".join(problems)
        self.assertIn("required contexts missing", joined)
        self.assertIn("verdict/code", joined)

    def test_turning_off_up_to_date_is_a_failure(self):
        broken = ruleset()
        for rule in broken["rules"]:
            if rule["type"] == "required_status_checks":
                rule["parameters"]["strict_required_status_checks_policy"] = False
        problems = ruleset_guard.evaluate_ruleset(broken)
        self.assertTrue(any("up to date" in p for p in problems))


class HistoryTests(unittest.TestCase):
    def test_pull_request_merges_pass(self):
        self.assertEqual([], ruleset_guard.evaluate_history(
            [commit(), commit(sha="b" * 40)]))

    def test_a_locally_created_merge_is_caught_by_its_committer(self):
        problems = ruleset_guard.evaluate_history(
            [commit(email="aasememam7800@gmail.com")])
        self.assertEqual(1, len(problems))
        self.assertIn("made somewhere else and pushed", problems[0])

    def test_a_commit_that_is_not_a_pull_request_merge_is_caught(self):
        problems = ruleset_guard.evaluate_history(
            [commit(subject="fix: a thing nobody reviewed", parents=1)])
        self.assertEqual(1, len(problems))
        self.assertIn("did not arrive as a pull request merge", problems[0])

    def test_a_merge_that_does_not_name_a_pull_request_is_caught(self):
        problems = ruleset_guard.evaluate_history(
            [commit(subject="Merge branch 'main' into main")])
        self.assertEqual(1, len(problems))


class FingerprintTests(unittest.TestCase):
    def test_a_bypass_change_shows_up_even_when_the_list_is_unreadable(self):
        before = ruleset_guard.fingerprint(ruleset())
        after = ruleset_guard.fingerprint(ruleset(updated_at="2026-12-20T00:00:00Z"))
        problems = ruleset_guard.compare_to_baseline(after, before)
        self.assertTrue(any("was edited" in p for p in problems))

    def test_an_unchanged_ruleset_has_nothing_to_say(self):
        live = ruleset_guard.fingerprint(ruleset())
        self.assertEqual([], ruleset_guard.compare_to_baseline(live, live))

    def test_a_dropped_context_shows_up_in_the_diff(self):
        live = ruleset_guard.fingerprint(ruleset())
        broken = ruleset()
        for rule in broken["rules"]:
            if rule["type"] == "required_status_checks":
                rule["parameters"]["required_status_checks"] = [{"context": "static"}]
        problems = ruleset_guard.compare_to_baseline(
            ruleset_guard.fingerprint(broken), live)
        self.assertTrue(any("contexts changed" in p for p in problems))

    def test_an_unreadable_bypass_list_is_recorded_as_unreadable(self):
        data = ruleset()
        del data["bypass_actors"]
        self.assertEqual("unreadable",
                         ruleset_guard.fingerprint(data)["bypass"])


class FirstParentTests(unittest.TestCase):
    def test_the_walk_follows_the_first_parent_only(self):
        tip = {"sha": "c3", "parents": [{"sha": "c2"}, {"sha": "b9"}]}
        second = {"sha": "c2", "parents": [{"sha": "c1"}, {"sha": "b8"}]}
        first = {"sha": "c1", "parents": [{"sha": "c0"}]}
        root = {"sha": "c0", "parents": []}
        interior = {"sha": "b9", "parents": [{"sha": "b8"}]}
        line = ruleset_guard.first_parent([tip, second, first, root, interior], 10)
        self.assertEqual(["c3", "c2", "c1", "c0"], [c["sha"] for c in line])

    def test_the_walk_stops_at_the_requested_length(self):
        commits = [{"sha": "s%d" % i,
                    "parents": [{"sha": "s%d" % (i + 1)}] if i < 4 else []}
                   for i in range(5)]
        line = ruleset_guard.first_parent(commits, 2)
        self.assertEqual(["s0", "s1"], [c["sha"] for c in line])


class FakeApi(object):
    """A GitHub that answers from memory, so the walk can be exercised."""

    def __init__(self, pages, rulesets=()):
        self.pages = pages
        self._rulesets = list(rulesets)

    def commits(self, branch, count=100, page=1):
        if 1 <= page <= len(self.pages):
            return self.pages[page - 1]
        return []

    def pulls_for_commit(self, sha):
        """الحارس بقى بيسأل الـAPI إن الكوميت مربوط بـPR مدمج، فالفيك بيعرف يجاوب.

        الرقم اللي في العنوان هو اللي بيرجّعه، عشان الاختبارات دي بتقيس المشي
        على الخط، مش ربط الـPR نفسه.
        """
        for page in self.pages:
            for commit in page:
                if commit.get("sha") != sha:
                    continue
                match = re.search(r"#(\d+)", commit.get("commit", {}).get("message", ""))
                if match:
                    return [{"number": int(match.group(1)),
                             "merged_at": "2026-12-24T00:00:00Z"}]
        return []

    def rulesets(self):
        return [{"id": entry["id"], "target": "branch",
                 "enforcement": "active"} for entry in self._rulesets]

    def ruleset(self, number):
        for entry in self._rulesets:
            if entry["id"] == number:
                return entry
        return None


def merge_chain(length, start=0):
    """A first-parent chain, newest first, with an interior commit after each."""
    commits = []
    for index in range(length):
        sha = "c%d" % (start + index)
        parent = "c%d" % (start + index + 1)
        commits.append({"sha": sha,
                        "commit": {"message": "Merge pull request #%d from a/b"
                                               % (900 - index),
                                   "committer": {"email": "noreply@github.com"}},
                        "parents": [{"sha": parent}, {"sha": "b%d" % index}]})
        commits.append({"sha": "b%d" % index,
                        "commit": {"message": "interior",
                                   "committer": {"email": "a@b"}},
                        "parents": [{"sha": "c%d" % (start + index + 1)}]})
    return commits


class WalkTests(unittest.TestCase):
    def test_a_page_that_runs_out_reports_how_far_it_walked(self):
        api = FakeApi([merge_chain(5)])
        line, ran_out = ruleset_guard.walk_first_parent(api, "main", 20)
        self.assertEqual(5, len(line))
        self.assertTrue(ran_out)

    def test_a_second_page_is_fetched_rather_than_stopping_early(self):
        first = merge_chain(3, start=0)
        second = merge_chain(3, start=3)
        api = FakeApi([first, second])
        line, ran_out = ruleset_guard.walk_first_parent(api, "main", 6)
        self.assertEqual(6, len(line))
        self.assertFalse(ran_out)

    def test_the_report_says_how_many_were_walked_not_how_many_were_asked(self):
        import contextlib
        import io
        import tempfile
        import json as jsonlib
        api = FakeApi([merge_chain(5)], rulesets=[ruleset()])
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        shape = ruleset_guard.fingerprint(ruleset())
        # The baseline carries the documented bypass read as well: CI cannot
        # read that list, so the record stands in its place (see
        # tests/test_the_guard_checks_the_recorded_bypass_read.py).
        shape["bypass_read"] = {"value": "empty", "at": "2026-12-25T15:27:00Z",
                                "by": "the ruleset settings page"}
        jsonlib.dump(shape, handle)
        handle.close()
        original = ruleset_guard.Api
        ruleset_guard.Api = lambda *a, **k: api
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                ruleset_guard.main(["--repo", "x", "--baseline", handle.name,
                                    "--history", "20"])
            text = out.getvalue()
        finally:
            ruleset_guard.Api = original
            os.unlink(handle.name)
        self.assertIn("5 first-parent commit(s)", text)
        self.assertNotIn("20 first-parent commit(s)", text)
        self.assertIn("no more", text)


class ManyRulesetsTests(unittest.TestCase):
    def test_a_second_active_ruleset_is_evaluated_too(self):
        first = ruleset()
        second = ruleset(id=29845999, name="a second gate")
        for rule in second["rules"]:
            if rule["type"] == "required_status_checks":
                rule["parameters"]["required_status_checks"] = [{"context": "static"}]
        problems = ruleset_guard.evaluate_rulesets([first, second])
        self.assertTrue(any("29845999" in problem for problem in problems),
                        problems)
        self.assertTrue(any("required contexts missing" in problem
                            for problem in problems), problems)

    def test_two_rulesets_that_disagree_are_named(self):
        first = ruleset()
        second = ruleset(id=29845999, name="a second gate")
        for rule in second["rules"]:
            if rule["type"] == "required_status_checks":
                rule["parameters"]["strict_required_status_checks_policy"] = False
        problems = ruleset_guard.evaluate_rulesets([first, second])
        self.assertTrue(any("more than one active ruleset" in problem
                            for problem in problems), problems)


class BaselineTests(unittest.TestCase):
    def test_a_baseline_missing_a_known_context_is_a_problem(self):
        import contextlib
        import io
        import tempfile
        import json as jsonlib
        api = FakeApi([merge_chain(2)], rulesets=[ruleset()])
        narrow = ruleset_guard.fingerprint(ruleset())
        narrow["contexts"] = [name for name in narrow["contexts"]
                              if name != "verdict/code"]
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        jsonlib.dump(narrow, handle)
        handle.close()
        original = ruleset_guard.Api
        ruleset_guard.Api = lambda *a, **k: api
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                ruleset_guard.main(["--repo", "x", "--baseline", handle.name,
                                    "--json", "--history", "0"])
            report = jsonlib.loads(out.getvalue())
        finally:
            ruleset_guard.Api = original
            os.unlink(handle.name)
        self.assertFalse(report["ok"])
        self.assertTrue(any("does not list contexts the code requires" in problem
                            for problem in report["problems"]), report["problems"])
        self.assertEqual(list(ruleset_guard.EXPECTED_CONTEXTS), report["required"])


class MainRedTests(unittest.TestCase):
    def runs(self, *entries):
        return [{"name": name, "conclusion": conclusion,
                 "started_at": "2026-12-19T05:0%d:00Z" % index,
                 "html_url": "https://example.invalid/%s" % name}
                for index, (name, conclusion) in enumerate(entries)]

    def test_a_green_main_is_not_red(self):
        result = main_red.evaluate(
            ["static", "build"],
            self.runs(("static", "success"), ("build", "success")))
        self.assertFalse(result["red"])

    def test_a_pending_check_is_not_red(self):
        # Every merge leaves main pending for half an hour. Treating that as
        # red would block every pull request for most of the working day.
        result = main_red.evaluate(
            ["static", "build"],
            self.runs(("static", "success"), ("build", None)))
        self.assertFalse(result["red"])
        self.assertEqual(["build"], result["pending"])

    def test_a_missing_check_is_not_red_but_is_named(self):
        result = main_red.evaluate(["static", "build"],
                                   self.runs(("static", "success")))
        self.assertFalse(result["red"])
        self.assertEqual(["build"], result["missing"])

    def test_a_failed_check_makes_main_red(self):
        result = main_red.evaluate(
            ["static", "tests (shard 2 of 4)"],
            self.runs(("static", "success"),
                      ("tests (shard 2 of 4)", "failure")))
        self.assertTrue(result["red"])
        self.assertEqual("tests (shard 2 of 4)", result["failures"][0]["name"])

    def test_a_timeout_is_red_too(self):
        result = main_red.evaluate(["build"], self.runs(("build", "timed_out")))
        self.assertTrue(result["red"])

    def test_a_rerun_that_succeeds_supersedes_the_failure(self):
        runs = [{"name": "build", "conclusion": "failure",
                 "started_at": "2026-12-19T05:01:00Z"},
                {"name": "build", "conclusion": "success",
                 "started_at": "2026-12-19T05:30:00Z"}]
        self.assertFalse(main_red.evaluate(["build"], runs)["red"])

    def test_a_rerun_that_fails_after_a_success_is_red(self):
        runs = [{"name": "build", "conclusion": "success",
                 "started_at": "2026-12-19T05:01:00Z"},
                {"name": "build", "conclusion": "failure",
                 "started_at": "2026-12-19T05:30:00Z"}]
        self.assertTrue(main_red.evaluate(["build"], runs)["red"])

    def test_an_unrelated_check_on_main_changes_nothing(self):
        # The verdict gate leaves a `verdict-gate` job check on the default
        # branch every time it runs from a comment. It is not a required
        # context and must not be read as one, in either direction.
        runs = self.runs(("build", "success"), ("verdict-gate", "failure"),
                         ("verdict", "success"))
        result = main_red.evaluate(["build"], runs)
        self.assertFalse(result["red"])
        self.assertEqual([], result["failures"])

    def test_a_cancelled_shard_does_not_read_like_a_failed_one(self):
        # Both are red, because neither tested the commit, but the output has
        # to say which happened: one is the code, the other is nobody knowing.
        cancelled = main_red.summarise(
            main_red.evaluate(["build"], self.runs(("build", "cancelled"))),
            "a" * 40)
        failed = main_red.summarise(
            main_red.evaluate(["build"], self.runs(("build", "failure"))),
            "a" * 40)
        self.assertIn("cancelled", cancelled)
        self.assertNotIn("cancelled", failed)

    def test_the_summary_names_the_failure(self):
        result = main_red.evaluate(["build"], self.runs(("build", "failure")))
        text = main_red.summarise(result, "a" * 40)
        self.assertIn("is red", text)
        self.assertIn("build", text)

    def test_the_summary_says_pending_is_not_red(self):
        result = main_red.evaluate(["build"], self.runs(("build", None)))
        text = main_red.summarise(result, "a" * 40)
        self.assertIn("not known red", text)
        self.assertIn("has not", text)


if __name__ == "__main__":
    unittest.main()
