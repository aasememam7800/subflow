# -*- coding: utf-8 -*-
"""بوّابات الجودة نفسها: كل بوّابة بتتأكد إنها بتفشل لما لازم تفشل.

القاعدة 2 و3 في الدستور: الفحص اللي مش قادر يفشل أسوأ من مفيش فحص، والاختبار
اللي مبيتوريش إنه بيفشل مبيثبتش حاجة. الاختبارات دي بتشغّل البوّابات على شجرة
مكسورة عمدًا وبتتأكد إنها بترجع غير صفر، وبعدين على الحالة السليمة وبتتأكد
إنها بترجع صفر. نفس الحالات موجودة كـ--self-test جوه كل أداة وبتشتغل في
workflow الجودة، والاختبارات دي بتشغّلها في شظايا CI العادية كمان.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ci_identity  # noqa: E402
import docs_refs  # noqa: E402
import merge_tree_gate  # noqa: E402
import recurring_errors  # noqa: E402


def write(folder, relative, text):
    path = os.path.join(folder, relative)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def quiet_report(function, *args, **kwargs):
    """نفس الفحص بلا طباعة: النتيجة هي رمز الخروج."""
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


class DocsReferenceTests(unittest.TestCase):
    """إحالة على اختبار مش موجود في الوثائق: البوّابة لازم تفشل."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        write(self.folder, "tests/test_live.py",
              "import unittest\n\n\nclass T(unittest.TestCase):\n"
              "    def test_a_method(self):\n        pass\n")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_a_dead_docs_reference_fails_the_gate(self):
        write(self.folder, "docs/guide.md", "see `tests/test_gone.py`\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 1)
        write(self.folder, "docs/guide.md", "see `tests/test_live.py`\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 0)

    def test_a_history_line_is_exempt_and_the_marker_is_checked(self):
        write(self.folder, "docs/guide.md",
              "`tests/test_gone.py` went away\n"
              "<!-- not-in-tree: tests/test_gone.py | deleted with the page "
              "suite -->\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 0)
        # نفس العلامة على حاجة موجودة: العلامة بقت قديمة والبوّابة بتفشل
        write(self.folder, "docs/guide.md",
              "`tests/test_live.py` is here\n"
              "<!-- not-in-tree: tests/test_live.py | no reason at all -->\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 1)

    def test_a_wrong_pair_fails_even_when_the_right_file_is_named(self):
        """الزوج المكتوب `path::name` بيتفحص كزوج، مش بملف تاني في نفس الفقرة."""
        write(self.folder, "tests/test_other.py", "def test_moved():\n    pass\n")
        write(self.folder, "docs/guide.md",
              "`tests/test_live.py::test_moved` used to live in "
              "`tests/test_other.py`\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 1)
        write(self.folder, "docs/guide.md",
              "`tests/test_other.py::test_moved` is the test, and "
              "`tests/test_live.py` is another file\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 0)

    def test_a_marker_with_one_name_back_is_stale(self):
        """علامة بتسمّي أكتر من إحالة وواحدة منهم رجعت: العلامة قديمة."""
        write(self.folder, "docs/guide.md",
              "`tests/test_gone.py` and `tests/test_live.py` went "
              "<!-- not-in-tree: tests/test_gone.py, tests/test_live.py | both "
              "were deleted with the page suite -->\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 1)

    def test_the_docs_in_this_tree_resolve(self):
        self.assertEqual(quiet_report(docs_refs.report, ROOT), 0)

    def test_a_tree_with_nothing_to_check_is_not_a_pass(self):
        """شجرة مفيش فيها ولا إحالة مش شجرة سليمة: البوّابة ما شافتش حاجة.

        من غير الحالة دي، `every reference resolves` بتتطبع على شجرة صفر
        إحالات، ومفيش حاجة بتفرّق بين «مفيش حاجة تتفحص» و«كل حاجة اتفحصت
        وسليمة» — وهي بالظبط الحالة اللي البوّابة تكون فيها مكسورة.
        """
        write(self.folder, "docs/guide.md", "نص مفيش فيه أي إحالة.\n")
        stream = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()):
            code = docs_refs.report(self.folder, stream=stream)
        self.assertEqual(code, 1, "a tree with no reference in it passed")
        self.assertIn("NOTHING CHECKED", stream.getvalue())
        self.assertNotIn("every reference resolves", stream.getvalue(),
                         "the gate still says every reference resolves")
        # ووجود إحالة واحدة سليمة بيرجّعها للنجاح، فالفرق هو اللي بيتقاس
        write(self.folder, "docs/guide.md", "see `tests/test_live.py`\n")
        self.assertEqual(quiet_report(docs_refs.report, self.folder), 0)


class IdentityJudgeTests(unittest.TestCase):
    """شهادة run على commit تاني مش دليل على الـcommit اللي بيتحكم عليه."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.commit = "a" * 40
        self.tree = "b" * 40
        self.other = "c" * 40

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def evidence(self, name, commit, tree):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"commit": commit, "tree": tree}, handle)
        return path

    def test_evidence_from_another_commit_is_not_ready(self):
        good = self.evidence("good.json", self.commit, self.tree)
        self.assertEqual(quiet_report(ci_identity.judge, self.commit, [good],
                                      ".", self.tree), 0)
        elsewhere = self.evidence("elsewhere.json", self.other, self.tree)
        self.assertEqual(quiet_report(ci_identity.judge, self.commit,
                                      [good, elsewhere], ".", self.tree), 1)

    def test_the_same_commit_on_another_tree_is_not_ready(self):
        wrong = self.evidence("wrong-tree.json", self.commit, self.other)
        self.assertEqual(quiet_report(ci_identity.judge, self.commit, [wrong],
                                      ".", self.tree), 1)

    def test_no_evidence_is_not_a_verdict(self):
        self.assertEqual(quiet_report(ci_identity.judge, self.commit, [],
                                      ".", self.tree), 1)

    def certificate(self, name, job):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"commit": self.commit, "tree": self.tree,
                       "github_job": job}, handle)
        return path

    def test_a_missing_job_certificate_is_not_ready(self):
        jobs = ["identity", "merge-tree", "docs-refs"]
        every = [self.certificate("job-%s.json" % job, job) for job in jobs]
        self.assertEqual(quiet_report(ci_identity.judge, self.commit, every,
                                      ".", self.tree, jobs), 0)
        self.assertEqual(quiet_report(ci_identity.judge, self.commit, every[1:],
                                      ".", self.tree, jobs), 1)

    def test_two_certificates_for_one_job_are_not_ready(self):
        jobs = ["identity", "merge-tree"]
        every = [self.certificate("job-%s.json" % job, job) for job in jobs]
        again = self.certificate("job-again.json", "identity")
        self.assertEqual(quiet_report(ci_identity.judge, self.commit,
                                      every + [again], ".", self.tree, jobs), 1)


class MergeTreeTests(unittest.TestCase):
    """الشجرة اللي اندمجت لازم تكون نفس شجرة إعادة بناء الدمج."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.repo = os.path.join(self.folder, "repo")
        os.makedirs(self.repo)

        def git(*args):
            return subprocess.run(("git",) + args, cwd=self.repo,
                                  capture_output=True, text=True)

        self.git = git
        git("init", "-q", "-b", "main")
        git("config", "user.email", "gate@example.invalid")
        git("config", "user.name", "gate test")
        git("config", "commit.gpgsign", "false")
        write(self.repo, "a.txt", "one\n")
        git("add", "-A")
        git("commit", "-m", "base")
        git("checkout", "-q", "-b", "feature")
        write(self.repo, "b.txt", "feature\n")
        git("add", "-A")
        git("commit", "-m", "feature")
        git("checkout", "-q", "main")
        write(self.repo, "c.txt", "main\n")
        git("add", "-A")
        git("commit", "-m", "main")
        git("merge", "--no-ff", "-m", "merge feature", "feature")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_a_clean_merge_matches_its_rebuild(self):
        self.assertEqual(quiet_report(merge_tree_gate.check_commit, self.repo,
                                      "HEAD", determinism_only=True), 0)
        # من غير الوضع الأضيق: دمج من غير شهادة مفحوصة بيفشل، لأن الحتمية
        # مش مقارنة للشجرة اللي الفحوص اشتغلت عليها.
        self.assertEqual(quiet_report(merge_tree_gate.check_commit, self.repo,
                                      "HEAD"), 1)

    def test_a_push_run_claims_determinism_only(self):
        """دمج من غير شهادة مفحوصة: الفشل هو الافتراضي، والوضع الأضيق بالاسم."""
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = merge_tree_gate.check_commit(self.repo, "HEAD")
        self.assertEqual(code, 1)
        self.assertIn("CLAIM  : none yet", printed.getvalue())
        self.assertNotIn("tested tree is compared against the identity",
                         printed.getvalue())
        self.assertNotIn("MATCH: the landing is the tree the PR's own run recorded",
                         printed.getvalue())
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = merge_tree_gate.check_commit(self.repo, "HEAD",
                                                determinism_only=True)
        self.assertEqual(code, 0)
        self.assertIn("CLAIM  : determinism only", printed.getvalue())
        self.assertIn("MODE   : determinism only (--determinism-only)",
                      printed.getvalue())
        self.assertNotIn("tested tree is compared against the identity",
                         printed.getvalue())

    def test_a_merge_whose_tree_was_edited_fails(self):
        clean = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("checkout", "-q", clean)
        write(self.repo, "a.txt", "one\ntwo\n")
        self.git("add", "-A")
        self.git("commit", "-m", "tamper")
        self.git("reset", "--soft", clean)
        self.git("commit", "--amend", "--no-edit", "--allow-empty")
        edited = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertNotEqual(edited, clean)
        self.assertEqual(quiet_report(merge_tree_gate.check_commit, self.repo,
                                      "HEAD"), 1)


class RecurringErrorTests(unittest.TestCase):
    """سجل الأخطاء المتكررة: بند من غير اختبار موجود مش بند."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        write(self.folder, "docs/guide.md", "# guide\n")
        write(self.folder, "tests/test_live.py",
              "import unittest\n\n\nclass T(unittest.TestCase):\n"
              "    def test_a_method(self):\n        pass\n")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def registry(self, **overrides):
        entry = {
            "id": "an-example-error",
            "summary": "it came back",
            "guard": "the test asserts the behaviour",
            "occurrences": [
                {"id": "first-telling", "date": "2026-12-18",
                 "evidence": "docs/guide.md", "note": "first"},
                {"id": "second-telling", "date": "2026-12-19",
                 "evidence": "docs/guide.md", "note": "second"},
            ],
            "test": "tests/test_live.py::test_a_method",
        }
        entry.update(overrides)
        return {"version": 1, "errors": [entry]}

    def check(self, registry):
        path = os.path.join(self.folder, "registry.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(registry, handle)
        return quiet_report(recurring_errors.report, path, self.folder)

    def test_a_healthy_entry_passes(self):
        self.assertEqual(self.check(self.registry()), 0)

    def test_an_error_that_happened_once_is_not_a_register_entry(self):
        once = [{"date": "2026-12-19", "evidence": "docs/guide.md", "note": "once"}]
        self.assertEqual(self.check(self.registry(occurrences=once)), 1)

    def test_an_entry_whose_test_is_gone_fails(self):
        self.assertEqual(self.check(self.registry(
            test="tests/test_live.py::test_never_written")), 1)
        self.assertEqual(self.check(self.registry(
            test="tests/test_gone.py::test_a_method")), 1)

    def test_two_evidence_references_to_one_occurrence_are_one_occurrence(self):
        """دليلين لنفس الحادثة مش واقعتين: المعرّف هو اللي بيفصل."""
        self.assertEqual(self.check(self.registry(occurrences=[
            {"id": "one-happening", "date": "2026-12-18",
             "evidence": "docs/guide.md", "note": "seen in the doc"},
            {"id": "one-happening", "date": "2026-12-18",
             "evidence": "https://example.invalid/pr/1", "note": "seen in the PR"},
        ])), 1)

    def test_a_test_the_runner_never_collects_fails(self):
        """اختبار في مسار بره tests/**/test_*.py موجود في الشجرة ومش بيشتغل في CI."""
        write(self.folder, "checks/test_ghost.py", "def test_ghost():\n    pass\n")
        self.assertEqual(self.check(self.registry(
            test="checks/test_ghost.py::test_ghost")), 1)

    def test_the_register_in_this_tree_is_clean(self):
        self.assertEqual(quiet_report(recurring_errors.report,
                                      recurring_errors.DEFAULT_REGISTRY, ROOT), 0)
