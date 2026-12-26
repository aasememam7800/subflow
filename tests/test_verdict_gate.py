# -*- coding: utf-8 -*-
"""حراسة تسليم الحكم: الملف اللي الجوبات بتقرا منه لازم يقول الحقيقة.

الحكمين بقوا job checks، والجوب اللي بيقرر بيسلّم نتيجته في ملف JSON. الملف ده
هو الحد الوحيد بين «الحكم اتحسب» و«الفحص اللي الناس بتشوفه». لو اتصاغ غلط —
طبقة مقلوبة، أو `passed` مأخوذة من الطبقة التانية، أو مفتاح ناقص — الفحص هيبقى
أخضر على حكم فاشل، وده أسوأ من فحص فاشل.
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import verdict_gate  # noqa: E402


def result(code_passed, readiness_passed):
    return {
        "head_sha": "3630aa55f46ca2ca811d187fe0067ad7511b80ce",
        "passed": bool(code_passed and readiness_passed),
        "layers": {
            "code": {"passed": code_passed, "reason": "code reason"},
            "readiness": {"passed": readiness_passed, "reason": "readiness reason"},
        },
    }


class DecisionFile(unittest.TestCase):
    def write(self, code_passed, readiness_passed):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "verdict-decision.json")
        verdict_gate.write_decision(path, 220, "3630aa55f46c", result(code_passed, readiness_passed))
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_each_layer_keeps_its_own_result(self):
        """الطبقتين مختلفتين: الكود عدّى والجاهزية لأ — والملف لازم يقول كده."""
        decision = self.write(True, False)
        self.assertTrue(decision["layers"]["code"]["passed"])
        self.assertFalse(decision["layers"]["readiness"]["passed"])
        self.assertFalse(decision["passed"])

    def test_the_check_names_are_the_ones_the_ruleset_requires(self):
        """الاسم في الملف هو اللي بيتحط في الـruleset، فلازم يكون بالحرف."""
        decision = self.write(True, True)
        self.assertEqual(decision["layers"]["code"]["check"], "verdict/code")
        self.assertEqual(decision["layers"]["readiness"]["check"], "verdict/readiness")

    def test_the_head_is_carried_so_a_stale_decision_is_visible(self):
        decision = self.write(True, True)
        self.assertEqual(decision["head_sha"], "3630aa55f46c")
        self.assertEqual(decision["pull_request"], 220)

    def test_the_tuple_the_decision_was_reached_on_is_written(self):
        """الرأس والقاعدة اللي اتحكم عليهم لازم يبقوا في الملف، مش في اللوج بس."""
        res = result(True, True)
        res["base_sha"] = "7dd8fe87258b8b79c9e80b0875e59d739bb7fac6"
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "verdict-decision.json")
        verdict_gate.write_decision(path, 220, "3630aa55f46c", res)
        with open(path, encoding="utf-8") as handle:
            decision = json.load(handle)
        self.assertEqual("3630aa55f46c", decision["head_sha"])
        self.assertEqual("7dd8fe87258b8b79c9e80b0875e59d739bb7fac6",
                         decision["base_sha"])

    def test_the_reasons_survive_the_hand_off(self):
        decision = self.write(False, False)
        self.assertEqual(decision["layers"]["code"]["reason"], "code reason")
        self.assertEqual(decision["layers"]["readiness"]["reason"], "readiness reason")

    def test_an_unreadable_block_is_carried_even_when_both_layers_pass(self):
        """بلوك مااتقراش مش حكم، بس مش لا شيء: لازم يظهر في القرار اللي عدّى.

        الملاحظة كانت بتتحط في سبب طبقة فاشلة بس، فلو الحكم عدّى على سجلات
        تانية كان اللي كتب البلوك ومحاولته مااتقريتش ما ليهمش أثر في أي مكان
        حد بيقراه.
        """
        res = result(True, True)
        res["problems"] = [
            "comment 8083420915: a verdict block opens and never closes"]
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "verdict-decision.json")
        verdict_gate.write_decision(path, 524, "3630aa55f46c", res)
        with open(path, encoding="utf-8") as handle:
            decision = json.load(handle)
        self.assertTrue(decision["passed"],
                        "the test needs a decision that passed on other records")
        self.assertEqual(
            ["comment 8083420915: a verdict block opens and never closes"],
            decision["unreadable"])

    def test_no_unreadable_block_is_an_empty_list_not_a_missing_key(self):
        """المفتاح موجود دايمًا: القارئ ما يفرقش بين «مفيش» و«مكتوبش»."""
        decision = self.write(True, True)
        self.assertEqual([], decision["unreadable"])


class TheRunSummaryNamesWhatWasNotCounted(unittest.TestCase):
    """الملاحظة بتتكتب في ملخص الرن، مش في سبب طبقة فاشلة بس.

    الاختبار بيشغّل البرنامج اللي الخطوة بتشغّله، على قرار عدّى: ملف JSON فيه
    `unreadable` وملف ملخص فاضي. اللي بيتأكد منه هو اللي حد بيقراه فعلًا - سطر
    تحذير على الرن، وسطر في الملخص - مش وجود الكلمة في الملف.
    """

    def program(self):
        path = os.path.join(ROOT, ".github", "workflows", "verdict-gate.yml")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        chunks = [chunk for chunk in text.split("<<'PY'")
                  if 'decision.get("unreadable")' in chunk]
        self.assertEqual(1, len(chunks),
                         "no step of the gate runs a program that reads the "
                         "unreadable list")
        chunk = chunks[0].split("\n", 1)[1]
        stop = chunk.find("\n          PY")
        self.assertNotEqual(-1, stop, "the program has no terminator")
        return textwrap.dedent(chunk[:stop]) + "\n"

    def run_program(self, decision):
        program = self.program()
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "verdict-decision.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(decision, handle)
        summary = os.path.join(folder, "summary.md")
        open(summary, "w").close()
        env = dict(os.environ, GITHUB_STEP_SUMMARY=summary)
        done = subprocess.run([sys.executable, "-c", program], cwd=folder,
                              env=env, capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)
        with open(summary, encoding="utf-8") as handle:
            return done.stdout, handle.read()

    def test_a_passing_decision_still_announces_the_block(self):
        out, summary = self.run_program({
            "pull_request": 524, "head_sha": "a" * 40, "base_sha": "b" * 40,
            "passed": True,
            "unreadable": ["comment 8083420915: a verdict block opens and "
                           "never closes"],
            "layers": {}})
        self.assertIn("::warning::", out,
                      "the block is not announced on the run")
        self.assertIn("8083420915", out)
        self.assertIn("Verdict blocks that were not counted", summary,
                      "the block never reaches the run summary")
        self.assertIn("8083420915", summary)
        # العنوان لوحده بيقول "مش محسوب" من غير ما يقول إيه اللي مش محسوب،
        # والجملة اللي تحته هي اللي بتفرّق بين بلوك مكسور وبلوك مرفوض.
        self.assertIn("unreadable, or readable but refused", summary,
                      "the summary does not say which kinds land here")
        self.assertIn("prose that does not say who wrote it", summary,
                      "the summary does not name the prose refusal")

    def test_a_clean_decision_says_nothing(self):
        out, summary = self.run_program({
            "pull_request": 1, "head_sha": "a" * 40, "base_sha": "b" * 40,
            "passed": True, "unreadable": [], "layers": {}})
        self.assertEqual("", out.strip())
        self.assertEqual("", summary)


HEAD = "34c5d8807f5f05012d29bb523316c5e1b99f9f01"
BASE = "7dd8fe87258b8b79c9e80b0875e59d739bb7fac6"


class FakeApi(object):
    """The three reads collect() makes, answered without a network."""

    repo = "aasememam7800/subflow"

    def __init__(self, comments):
        self._comments = comments

    def pull(self, number):
        return {"number": number, "base": {"ref": "main", "sha": BASE},
                "created_at": "2026-12-19T21:00:00Z"}

    def get(self, path):
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": BASE}}
        raise AssertionError("unexpected read: %s" % path)

    def issue_comments(self, number):
        return self._comments


def comment(body, comment_id=7):
    return {"id": comment_id, "body": body,
            "user": {"login": "aasememam7800"},
            "created_at": "2026-12-19T21:10:00Z",
            "html_url": "https://github.com/aasememam7800/subflow/pull/173#c%d"
                        % comment_id}


class UnreadableBlocks(unittest.TestCase):
    """بلوك موجود ومش مقروء مش زي بلوك مش موجود: الفحص لازم يقول السبب."""

    def test_a_block_that_is_not_json_is_named_in_the_failure(self):
        api = FakeApi([comment("<!-- subflow-verdict v1\n{not json}\n-->")])
        result = verdict_gate.collect(api, 173, HEAD, {"aasememam7800"})
        reason = result["layers"]["code"]["reason"]
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertIn("were not counted", reason)
        self.assertIn("not JSON", reason)

    def test_a_block_that_never_closes_is_named_in_the_failure(self):
        api = FakeApi([comment("<!-- subflow-verdict v1\n{}")])
        result = verdict_gate.collect(api, 173, HEAD, {"aasememam7800"})
        reason = result["layers"]["readiness"]["reason"]
        self.assertIn("never closes", reason)

    def test_a_broken_readiness_block_fails_readiness_and_leaves_code_alone(self):
        """#536: بلوك مش مقروء بيسقّط الطبقة اللي بيسميها، مش بيتخطاها."""
        rec = {
            "schema": "subflow.verdict/v1", "pr": 173, "layer": "code",
            "verdict": "approve", "issuer": "aasememam7800",
            "issued_at": "2026-12-19T21:09:00Z", "head_sha": HEAD,
            "base_sha": BASE, "scope": "engine.py", "evidence": ["7/7 checks"],
            "not_tested": [],
        }
        code = signed("<!-- subflow-verdict v1\n%s\n-->" % json.dumps(rec))
        broken = ('<!-- subflow-verdict v1\n{"layer": "readiness", "pr": 173}'
                  '\n-->')
        api = FakeApi([comment(code, 1), comment(broken, 2)])
        result = verdict_gate.collect(api, 173, HEAD, {"aasememam7800"},
                                      lands=lambda head, tip: (True, ""))
        self.assertTrue(result["layers"]["code"]["passed"],
                        result["layers"]["code"].get("reason"))
        self.assertFalse(result["layers"]["readiness"]["passed"])
        self.assertIn("comment 2", result["layers"]["readiness"]["reason"])

    def test_a_broken_block_naming_no_layer_fails_both(self):
        rec = {
            "schema": "subflow.verdict/v1", "pr": 173, "layer": "code",
            "verdict": "approve", "issuer": "aasememam7800",
            "issued_at": "2026-12-19T21:09:00Z", "head_sha": HEAD,
            "base_sha": BASE, "scope": "engine.py", "evidence": ["7/7 checks"],
            "not_tested": [],
        }
        ready = dict(rec, layer="readiness", code_comment_id=1)
        api = FakeApi([comment(signed("<!-- subflow-verdict v1\n%s\n-->"
                                     % json.dumps(rec)), 1),
                       comment(signed("<!-- subflow-verdict v1\n%s\n-->"
                                     % json.dumps(ready)), 2),
                       comment("<!-- subflow-verdict v1\n{not json}\n-->", 3)])
        result = verdict_gate.collect(api, 173, HEAD, {"aasememam7800"},
                                      lands=lambda head, tip: (True, ""))
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertFalse(result["layers"]["readiness"]["passed"])
        self.assertIn("comment 3", result["layers"]["code"]["reason"])

    def test_a_verdict_issued_on_another_base_does_not_bind(self):
        rec = {
            "schema": "subflow.verdict/v1", "pr": 173, "layer": "code",
            "verdict": "approve", "issuer": "aasememam7800",
            "issued_at": "2026-12-19T21:09:00Z", "head_sha": HEAD,
            "base_sha": "11684516eb1e28fd5b4bd7db620d66defad88f0e",
            "scope": "engine.py", "evidence": ["7/7 checks"],
            "not_tested": [],
        }
        api = FakeApi([comment("<!-- subflow-verdict v1\n%s\n-->\n\n"
                               "A record with prose, so it is refused for its "
                               "base and not for its shape.\n\n"
                               "\u2014 Aasem Emam, written by his assistant"
                               % json.dumps(rec))])
        # The merge question is answered by a stand-in: a test must not depend
        # on which commits happen to exist in the checkout it runs in.
        result = verdict_gate.collect(
            api, 173, HEAD, {"aasememam7800"},
            lands=lambda head, tip: (False, "the head does not contain the current tip"))
        entry = result["layers"]["code"]
        self.assertFalse(entry["passed"])
        self.assertEqual(1, len(entry["refused"]))
        # An older base is only accepted when the head still lands on the tip
        # as the same tree; here nothing can be fetched, so it is refused
        # rather than assumed.
        self.assertIn("does not land as read", entry["refused"][0]["reason"])


class LandsAsReadTests(unittest.TestCase):
    """الشجرة اللي هتنزل لازم تكون الشجرة اللي اتقريت: ده شرط المراجع."""

    HEAD = "a" * 40
    TIP = "b" * 40

    def lands(self, answers):
        calls = []

        def fake_git(*args):
            calls.append(args)
            return answers[args[0]]

        return verdict_gate.LandsAsRead("/nowhere", git=fake_git), calls

    def test_an_ancestor_that_merges_into_its_own_tree_is_accepted(self):
        reader, _calls = self.lands({"fetch": (0, "", ""),
                                     "--version": (0, "git version 2.39.2\n", ""),
                                     "merge-base": (0, "", ""),
                                     "merge-tree": (0, "t" * 40 + "\n", ""),
                                     "rev-parse": (0, "t" * 40 + "\n", "")})
        self.assertEqual(reader(self.HEAD, self.TIP), (True, ""))

    def test_a_head_that_does_not_contain_the_tip_is_refused(self):
        """الشجرة اللي هتنزل مختلفة: الرأس مالوش علاقة بالقمة، والسبب بيتقال."""
        reader, _calls = self.lands({"fetch": (0, "", ""),
                                     "--version": (0, "git version 2.39.2\n", ""),
                                     "merge-tree": (0, "1" * 40 + "\n", ""),
                                     "rev-parse": (0, "2" * 40 + "\n", ""),
                                     "merge-base": (1, "", "")})
        ok, why = reader(self.HEAD, self.TIP)
        self.assertFalse(ok)
        self.assertIn("does not contain the current tip", why)

    def test_a_merge_that_conflicts_is_refused(self):
        reader, _calls = self.lands({"fetch": (0, "", ""),
                                     "--version": (0, "git version 2.39.2\n", ""),
                                     "merge-base": (0, "", ""),
                                     "merge-tree": (1, "", "CONFLICT")})
        ok, why = reader(self.HEAD, self.TIP)
        self.assertFalse(ok)
        self.assertIn("does not land cleanly", why)

    def test_a_merge_tree_that_differs_from_the_head_tree_is_refused(self):
        reader, _calls = self.lands({"fetch": (0, "", ""),
                                     "--version": (0, "git version 2.39.2\n", ""),
                                     "merge-base": (0, "", ""),
                                     "merge-tree": (0, "1" * 40 + "\n", ""),
                                     "rev-parse": (0, "2" * 40 + "\n", "")})
        ok, why = reader(self.HEAD, self.TIP)
        self.assertFalse(ok)
        self.assertIn("is not the head tree", why)

    def test_a_commit_that_cannot_be_fetched_is_refused_not_assumed(self):
        reader, _calls = self.lands({"fetch": (1, "", "fatal: could not fetch")})
        ok, why = reader(self.HEAD, self.TIP)
        self.assertFalse(ok)
        self.assertIn("could not be fetched", why)

    def test_the_answer_is_asked_once_per_pair(self):
        reader, calls = self.lands({"fetch": (0, "", ""),
                                    "--version": (0, "git version 2.39.2\n", ""),
                                    "merge-base": (0, "", ""),
                                    "merge-tree": (0, "t" * 40 + "\n", ""),
                                    "rev-parse": (0, "t" * 40 + "\n", "")})
        reader(self.HEAD, self.TIP)
        reader(self.HEAD, self.TIP)
        # fetch, the version question, merge-tree and rev-parse: one round of
        # questions per pair, and the second call is the cached answer.
        self.assertEqual(len(calls), 4, "the same pair was asked twice: %r" % (calls,))

    def test_an_old_git_is_refused_and_the_refusal_names_its_version(self):
        """مفيش بديل: القياس إما merge-tree أو رفض بيقول النسخة اللي لقاها."""
        reader, calls = self.lands({"fetch": (0, "", ""),
                                    "--version": (0, "git version 2.37.1\n", "")})
        ok, why = reader(self.HEAD, self.TIP)
        self.assertFalse(ok)
        self.assertIn("2.37.1", why)
        self.assertIn("2.38", why)
        self.assertEqual([call[0] for call in calls], ["fetch", "--version"],
                         "an old git still ran a merge instead of being refused: %r"
                         % (calls,))

    def test_a_vendor_suffixed_version_parses_and_the_merge_still_runs(self):
        """Apple git prints `git version 2.39.3 (Apple Git-148)`, and it works."""
        reader, calls = self.lands({"fetch": (0, "", ""),
                                    "--version": (0, "git version 2.39.3 (Apple Git-148)\n", ""),
                                    "merge-tree": (0, "t" * 40 + "\n", ""),
                                    "rev-parse": (0, "t" * 40 + "\n", "")})
        self.assertEqual(reader(self.HEAD, self.TIP), (True, ""))
        self.assertIn("merge-tree", [call[0] for call in calls],
                      "a supported suffixed git was refused instead of measured: %r"
                      % (calls,))

    def test_a_version_line_with_no_numbers_is_still_refused(self):
        """The negative control: the fix must not turn an unknown into a pass."""
        reader, calls = self.lands({"fetch": (0, "", ""),
                                    "--version": (0, "git version unknown\n", "")})
        ok, why = reader(self.HEAD, self.TIP)
        self.assertFalse(ok)
        self.assertIn("2.38", why)
        self.assertIn("git version unknown", why)
        self.assertEqual([call[0] for call in calls], ["fetch", "--version"],
                         "an unparseable version still ran a merge: %r" % (calls,))

    def test_an_unreadable_git_version_is_refused_and_quotes_what_it_got(self):
        reader, _calls = self.lands({"fetch": (0, "", ""),
                                     "--version": (1, "", "fatal: not a git")})
        ok, why = reader(self.HEAD, self.TIP)
        self.assertFalse(ok)
        self.assertIn("2.38", why)
        self.assertIn("unreadable git version", why)


def signed(body, name="Aasem Emam"):
    """A comment the way a real record arrives: prose, then the signature."""
    return (body + "\n\nThis is the record for this head, and this is why it "
            "says what it says.\n\n\u2014 %s, written by his assistant" % name)


class WhichLayerABrokenBlockBelongsTo(unittest.TestCase):
    """#536: طبقة البلوك المكسور بتتقرا من جوه البلوك نفسه، مش من غيره."""

    def test_an_example_after_the_block_does_not_decide_its_layer(self):
        body = ('<!-- subflow-verdict v1\n{"pr": 173, "verdict": "reject"}\n'
                '--&gt;\n```\n\nThe shape, for reference:\n\n```\n'
                '<!-- subflow-verdict v1\n{"layer": "readiness"}\n-->\n```\n')
        found = verdict_gate.blocks(body)
        self.assertEqual(2, len(found))
        self.assertEqual([], verdict_gate.layers_in_block(found[0]["text"]))
        self.assertEqual(["readiness"],
                         verdict_gate.layers_in_block(found[1]["text"]))

    def test_a_block_that_names_its_layer_keeps_it_against_later_prose(self):
        body = ('<!-- subflow-verdict v1\n{"layer": "code", "pr": 173}\n'
                '--&gt;\n```\n\nReadiness was checked separately, and the '
                'readiness record is the next comment.\n')
        found = verdict_gate.blocks(body)
        self.assertEqual(["code"],
                         verdict_gate.layers_in_block(found[0]["text"]))

    def test_a_readiness_block_is_read_as_readiness(self):
        body = ('<!-- subflow-verdict v1\n{"layer": "readiness", "pr": 173}\n'
                '--&gt;\n```\n')
        found = verdict_gate.blocks(body)
        self.assertEqual(["readiness"],
                         verdict_gate.layers_in_block(found[0]["text"]))

    def test_a_block_that_names_both_layers_is_charged_to_both(self):
        """The fail-safe: an unreadable block that names both fails both.

        A block copied from another layer and half edited is the shape: the
        field says one thing, the text inside says the other, and neither can
        be trusted because the block cannot be read.
        """
        body = ('<!-- subflow-verdict v1\n{"layer": "code", "pr": 173,\n'
                ' "layer": "readiness"\n--&gt;\n```\n')
        found = verdict_gate.blocks(body)
        self.assertEqual(["code", "readiness"],
                         verdict_gate.layers_in_block(found[0]["text"]))


def code_record(**overrides):
    rec = {
        "schema": "subflow.verdict/v1", "pr": 173, "layer": "code",
        "verdict": "approve", "issuer": "aasememam7800",
        "issued_at": "2026-12-19T21:09:00Z", "head_sha": HEAD,
        "base_sha": BASE, "scope": "engine.py", "evidence": ["7/7 checks"],
        "not_tested": [],
    }
    rec.update(overrides)
    return rec


PROSE = ("This is the record for this head, and this is why it says what it "
         "says.\n\n\u2014 Aasem Emam, written by his assistant\n\n")


class OneCommentTwoBlocks(unittest.TestCase):
    """#536: تعليق فيه بلوكين - اللي مااتقريش بيتحسب على طبقه هو بس.

    الطبقة كانت بتتاخد من أول بلوك في التعليق، فبلوك readiness مكسور بعد بلوك
    code سليم كان بيتحسب على code والـreadiness بتعدي. دي نفس الفتحة اللي
    الباتش موجود عشانها، لسه مفتوحة.
    """

    def collect(self, comments):
        api = FakeApi(comments)
        return verdict_gate.collect(api, 173, HEAD, {"aasememam7800"},
                                    lands=lambda head, tip: (True, ""))

    def test_a_readable_code_block_then_an_unreadable_readiness_block(self):
        body = (PROSE
                + "<!-- subflow-verdict v1\n%s\n-->\n\n" % json.dumps(code_record())
                + "<!-- subflow-verdict v1\n{\"layer\": \"readiness\", "
                  "\"pr\": 173")
        result = self.collect([comment(body, 1)])
        self.assertTrue(result["layers"]["code"]["passed"],
                        result["layers"]["code"].get("reason"))
        self.assertFalse(result["layers"]["readiness"]["passed"])
        self.assertIn("never closes", result["layers"]["readiness"]["reason"])

    def test_an_unreadable_block_then_an_invalid_record_does_not_crash(self):
        """v3 raised UnboundLocalError here: a parse failure fell through to
        the append with whatever the previous record left in `validated`."""
        body = (PROSE
                + "<!-- subflow-verdict v1\n{\"layer\": \"code\", "
                  "\"pr\": 173\n--&gt;\n```\n\n"
                + "<!-- subflow-verdict v1\n{\"schema\": "
                  "\"subflow.verdict/v1\", \"pr\": 173, "
                  "\"layer\": \"code\"}\n-->\n")
        result = self.collect([comment(body, 1)])
        self.assertIsNone(result["layers"]["code"]["chosen"])
        self.assertFalse(result["layers"]["code"]["passed"])

    def test_an_unsigned_block_is_not_a_candidate(self):
        """A refused record is not a choice: `chosen` stays None."""
        body = ("<!-- subflow-verdict v1\n%s\n-->" % json.dumps(code_record()))
        result = self.collect([comment(body, 1)])
        self.assertIsNone(result["layers"]["code"]["chosen"])
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertIn("only a verdict block", " ".join(result["problems"]))

    def test_an_unreadable_code_block_takes_readiness_with_it(self):
        body = (PROSE
                + "<!-- subflow-verdict v1\n{\"layer\": \"code\", "
                  "\"pr\": 173")
        result = self.collect([comment(body, 1)])
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertFalse(result["layers"]["readiness"]["passed"])
        self.assertIn("never closes", result["layers"]["code"]["reason"])


class AnUnreadableBlockCannotWaiveTheFailClosedRule(unittest.TestCase):
    """#536: مفيش نص جوه بلوك مكسور بيعدّيه.

    The gate used to read a head out of an unreadable block's own text and
    exclude the block when that head was not the one under judgement. The peer
    side proposed the exception, measured it, and withdrew it: a readable
    record naming another head is already kept out by binding, and reading a
    sha out of raw text is a guess in the one place whose job is not to guess.
    So the rule is one sentence - an unreadable block fails its layer - and
    these cases pin the text that used to buy a pass.
    """

    OTHER = "0123456789abcdef0123456789abcdef01234567"

    def collect(self, comments):
        api = FakeApi(comments)
        return verdict_gate.collect(api, 173, HEAD, {"aasememam7800"},
                                    lands=lambda head, tip: (True, ""))

    def broken(self, text=""):
        return ("<!-- subflow-verdict v1\n{\"layer\": \"code\", \"pr\": 173"
                + text + "\n--&gt;\n```\n")

    def valid_code(self):
        return signed("<!-- subflow-verdict v1\n%s\n-->" % json.dumps(code_record()))

    def assert_no_text_buys_a_pass(self, text):
        result = self.collect([comment(self.valid_code(), 1),
                               comment(self.broken(text), 2)])
        reason = result["layers"]["code"]["reason"]
        self.assertFalse(result["layers"]["code"]["passed"], text)
        self.assertIn("were not counted", reason)
        self.assertNotIn(self.OTHER, reason)
        self.assertNotIn("does not govern", " ".join(result["problems"]))

    def test_a_full_sha_in_the_text_changes_nothing(self):
        self.assert_no_text_buys_a_pass("\n# the head under review was %s" % self.OTHER)

    def test_a_sentence_naming_another_head_changes_nothing(self):
        self.assert_no_text_buys_a_pass(
            "\nthis block was written about head %s, not this one" % self.OTHER)

    def test_a_line_that_looks_like_a_head_field_changes_nothing(self):
        self.assert_no_text_buys_a_pass(', "head_sha": "%s"' % self.OTHER)

    def test_a_block_with_nothing_in_it_fails_the_same_way(self):
        self.assert_no_text_buys_a_pass("")

    def test_a_sha_outside_the_block_is_not_read_at_all(self):
        body = ("the head this was written for is %s\n" % self.OTHER) + self.broken("")
        result = self.collect([comment(self.valid_code(), 1), comment(body, 2)])
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertIn("were not counted", result["layers"]["code"]["reason"])

    def test_a_block_naming_no_layer_fails_both(self):
        body = "<!-- subflow-verdict v1\n{\"pr\": 173\n--&gt;\n```\n"
        result = self.collect([comment(body, 2)])
        for layer in ("code", "readiness"):
            self.assertFalse(result["layers"][layer]["passed"], layer)
            self.assertIn("were not counted", result["layers"][layer]["reason"])

    def test_a_readable_record_for_another_head_is_kept_out_by_binding(self):
        """The one path that still keeps an old record out, and it is enough."""
        other = signed("<!-- subflow-verdict v1\n%s\n-->"
                       % json.dumps(code_record(head_sha=self.OTHER)))
        together = self.collect([comment(other, 1), comment(self.valid_code(), 2)])
        self.assertTrue(together["layers"]["code"]["passed"],
                        together["layers"]["code"].get("reason"))
        self.assertEqual(together["layers"]["code"]["chosen"]["comment_id"], 2)
        alone = self.collect([comment(other, 1)])
        self.assertFalse(alone["layers"]["code"]["passed"])
        self.assertNotIn("were not counted", alone["layers"]["code"]["reason"])


class ARecordHasToSayWhoSaysIt(unittest.TestCase):
    """The door: a comment on the pull request, read by collect(), decided by the gate.

    The hole this closes was not in the parser. A well-formed block posted by
    anyone from the shared account was counted as a verdict, which is how five
    records signed with a name that is not the issuer's came to sit on pull
    requests as if they were the issuer's. So these cases go through collect(),
    the way the gate reads comments, and they assert on the reason the gate
    gives rather than on an exception.
    """

    def record(self, layer="code"):
        return {
            "schema": "subflow.verdict/v1", "pr": 173, "layer": layer,
            "verdict": "approve", "issuer": "aasememam7800",
            "issued_at": "2026-12-19T21:09:00Z", "head_sha": HEAD,
            "base_sha": BASE, "scope": "engine.py", "evidence": ["7/7 checks"],
            "not_tested": [],
        }

    def decide(self, body):
        api = FakeApi([comment(body)])
        return verdict_gate.collect(
            api, 173, HEAD, {"aasememam7800"},
            lands=lambda head, tip: (True, ""))

    def block(self, layer="code"):
        return "<!-- subflow-verdict v1\n%s\n-->" % json.dumps(self.record(layer))

    def test_a_signature_naming_someone_else_is_refused_with_both_names(self):
        result = self.decide(signed(self.block(), name="Mohamed"))
        entry = result["layers"]["code"]
        self.assertFalse(entry["passed"])
        reason = " ".join(result["problems"])
        self.assertIn("Mohamed", reason)
        self.assertIn("aasememam7800", reason)

    def test_a_comment_that_is_only_a_block_is_refused(self):
        result = self.decide(self.block())
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertIn("only a verdict block", " ".join(result["problems"]))

    def test_a_record_with_prose_and_the_right_signature_still_passes(self):
        result = self.decide(signed(self.block("code")))
        self.assertTrue(result["layers"]["code"]["passed"],
                        result["layers"]["code"].get("reason"))
        self.assertEqual([], result["problems"])

    def test_a_signature_without_the_phrase_is_refused(self):
        body = self.block() + "\n\n\u2014 Aasem Emam\n"
        result = self.decide(body)
        self.assertFalse(result["layers"]["code"]["passed"])
        self.assertIn("written by his assistant", " ".join(result["problems"]))


if __name__ == "__main__":
    unittest.main()


class TheExitCodeIsNotTheDecision(unittest.TestCase):
    """الحكم المحجوب بيطلع exit 0، لأن الـcheck هو اللي بيحمل الأحمر.

    العدد اللي كان بيتحسب في `main` ماكانش بيتقرا: الخروج لازم يفضل صفر في
    الحالتين، لأن جوب انهار بيسيب check مطلوب ناقص، وده فشل مختلف وأسوأ من
    check أحمر. الاختبار ده بيثبت العقد ده صريح بدل ما يسيب العدد الميت.
    """

    def test_a_blocked_pull_request_still_exits_zero(self):
        import contextlib
        import io
        from unittest import mock
        event = {"pull_request": {"number": 259, "head": {"sha": "a" * 40}}}
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        try:
            json.dump(event, handle)
            handle.close()
            blocked = result(False, False)
            blocked["independent_issuers"] = False
            with mock.patch.object(verdict_gate, "Api", lambda *a, **k: object()), \
                    mock.patch.object(verdict_gate, "collect",
                                      lambda *a, **k: blocked), \
                    mock.patch.object(verdict_gate, "read_issuers",
                                      lambda *a, **k: set()):
                with contextlib.redirect_stdout(io.StringIO()):
                    code = verdict_gate.main(["--event", handle.name,
                                              "--event-name", "pull_request_target",
                                              "--repo", "owner/repo"])
        finally:
            os.unlink(handle.name)
        self.assertEqual(code, 0,
                         "a blocked decision turned into a crashed workflow")
