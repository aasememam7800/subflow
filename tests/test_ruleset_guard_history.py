# -*- coding: utf-8 -*-
"""الحارس على تاريخ main بيفهم الشكلين، وبيفضل حارس.

الشكلين اللي على الفرع: merge commit عنوانه «Merge pull request #N from ...»،
وكوميت عنوانه عنوان الـPR نفسه مع رقمه في الآخر - squash بوالد واحد، أو merge
بعنوان مكتوب بإيد بوالدين. الحارس القديم كان عارف الأول بس، فاتنين من كل أربع
ميرجات النهاردة طلعوا «ما دخلوش من PR» وهما دخلوا.

الاختبارات دي بتسأل الحارس على كوميتات مصنوعة، وبتغطي الاتجاهين: الشكلين
بيعدّوا، والحاجات اللي بتخلي الكوميت مش من PR بتفشل زي ما كانت.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ruleset_guard  # noqa: E402


class FakeApi(object):
    def __init__(self, pulls):
        self.pulls = pulls

    def pulls_for_commit(self, sha):
        return self.pulls.get(sha, [])


def commit(sha, subject, parents, email="noreply@github.com"):
    return {
        "sha": sha,
        "commit": {"message": subject, "committer": {"email": email}},
        "parents": [{"sha": "p%d" % index} for index in range(parents)],
    }


MERGED = lambda number: [{"number": number, "merged_at": "2026-12-24T17:00:00Z"}]


class TheGuardUnderstandsBothShapes(unittest.TestCase):
    def check(self, commits, pulls):
        return ruleset_guard.evaluate_history(commits, FakeApi(pulls))

    def test_a_default_merge_commit_passes(self):
        self.assertEqual([], self.check(
            [commit("a" * 40, "Merge pull request #5 from someone/branch", 2)],
            {"a" * 40: MERGED(5)}))

    def test_a_squash_carrying_the_pull_request_title_passes(self):
        """الشكل اللي اتغيّر النهاردة: عنوان الـPR، والد واحد، ومن GitHub."""
        self.assertEqual([], self.check(
            [commit("b" * 40, "A consumer that decides about a blank row asks the rule (#363)", 1)],
            {"b" * 40: MERGED(363)}))

    def test_a_merge_commit_titled_with_the_pull_request_title_passes(self):
        self.assertEqual([], self.check(
            [commit("c" * 40, "The Windows lock is installed on Windows (#364)", 2)],
            {"c" * 40: MERGED(364)}))

    def test_a_title_that_belongs_to_no_merged_pull_request_fails(self):
        problems = self.check(
            [commit("d" * 40, "Something that looks like a pull request (#9)", 1)], {})
        self.assertEqual(1, len(problems))
        self.assertIn("not attached to a merged pull request", problems[0])

    def test_a_subject_without_a_pull_request_number_fails(self):
        problems = self.check(
            [commit("e" * 40, "fix: a commit made on main and pushed", 1)],
            {"e" * 40: MERGED(7)})
        self.assertEqual(1, len(problems))
        self.assertIn("did not arrive as a pull request merge", problems[0])

    def test_a_merge_shaped_subject_with_one_parent_fails(self):
        problems = self.check(
            [commit("f" * 40, "Merge pull request #8 from someone/branch", 1)],
            {"f" * 40: MERGED(8)})
        self.assertEqual(1, len(problems))
        self.assertIn("has 1 parent(s)", problems[0])

    def test_a_commit_from_a_person_instead_of_github_fails(self):
        problems = self.check(
            [commit("1" * 40, "A title (#12)", 1, email="aasememam7800@gmail.com")],
            {"1" * 40: MERGED(12)})
        self.assertEqual(1, len(problems))
        self.assertIn("not by GitHub", problems[0])

    def test_a_number_that_disagrees_with_the_pull_request_fails(self):
        problems = self.check(
            [commit("2" * 40, "A title (#99)", 1)],
            {"2" * 40: MERGED(12)})
        self.assertEqual(1, len(problems))
        self.assertIn("#99 but belongs to #12", problems[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
