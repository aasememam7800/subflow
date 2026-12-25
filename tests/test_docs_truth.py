# -*- coding: utf-8 -*-
"""الشجرة والدستور: كل قاعدة بتتفشل بحاجة ممنوعة، وبالملف الحقيقي بتعدّي.

Each test puts the thing its rule forbids into a file and runs the tool the way
the gate runs it - `python tools/docs_truth.py --tree|--constitution` as a
subprocess, on a real path - then reads the failure. The last two tests run it on
the repository's own docs, because a rule that only fails on a fixture says
nothing about the file people read.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "docs_truth.py")

TREE = """# The tree

Read against main at `{sha}` on 18 December 2026.

## Open work

- The drop surface.
"""

CONSTITUTION = """# Constitution

## Article 5: what is merged

| item | status | verification freshness | Implementation SHA (merge or PR head) |
|---|---|---|---|
| Vertical output | merged | Verified against main `{sha}` | `{sha}` (merge #80) |

## Article 7: how we work

1. **Nothing is dropped silently.** A merge names it.
2. **A check must be able to fail.** A gate that compares nothing.
"""


def run_tool(*args):
    return subprocess.run([sys.executable, TOOL] + list(args), cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)


class Repository(object):
    """مستودع مؤقت فيه كوميت اسمه merge #80، وكوميت تاني بعده."""

    def __init__(self):
        self.directory = tempfile.mkdtemp()
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
        self.git("init", "-q", ".")
        self.git("config", "user.email", "t@e")
        self.git("config", "user.name", "t")
        self.merge_sha = self.commit("Merge pull request #80 from x/y\n")
        self.head_sha = self.commit("a later commit\n")

    def git(self, *args):
        done = subprocess.run(["git"] + list(args), cwd=self.directory,
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=self.env)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout.strip()

    def commit(self, message):
        path = os.path.join(self.directory, "file.txt")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(message)
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def write(self, name, text):
        path = os.path.join(self.directory, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def cleanup(self):
        shutil.rmtree(self.directory, True)


class TreeTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repository()
        self.addCleanup(self.repo.cleanup)

    def check(self, text):
        path = self.repo.write("FEATURE-TREE.md", text)
        return run_tool("--tree", path, "--root", self.repo.directory)

    def test_a_clean_tree_passes_and_says_how_many_shas_it_read(self):
        result = self.check(TREE.format(sha=self.repo.head_sha[:7]))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("1 SHA(s) checked", result.stdout)

    def test_a_pull_request_number_fails(self):
        result = self.check(TREE.format(sha=self.repo.head_sha[:7])
                            + "\n- Landed in #123.\n")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("a pull request number ('#123')", result.stdout)

    def test_a_shard_state_fails(self):
        result = self.check(TREE.format(sha=self.repo.head_sha[:7])
                            + "\n- Shard 2 is green.\n")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("CI or shard state", result.stdout)

    def test_a_price_fails(self):
        result = self.check(TREE.format(sha=self.repo.head_sha[:7])
                            + "\n- Costs $40 a month.\n")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("a price", result.stdout)

    def test_a_sha_that_is_not_in_the_repository_fails(self):
        result = self.check(TREE.format(sha="0123456789abcdef0123456789abcdef01234567"))
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("is not a commit in this repository", result.stdout)


class ConstitutionTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repository()
        self.addCleanup(self.repo.cleanup)

    def check(self, text):
        """النص وحده: مفيش git، فمفيش مراجع ولا تاريخ."""
        path = self.repo.write("CONSTITUTION.md", text)
        return run_tool("--constitution", path, "--root", self.repo.directory)

    def check_history(self, text, main_ref=None):
        path = self.repo.write("CONSTITUTION.md", text)
        return run_tool("--constitution-history", path,
                        "--root", self.repo.directory,
                        "--main-ref", main_ref or self.repo.head_sha)

    def clean(self, extra=""):
        return CONSTITUTION.format(sha=self.repo.merge_sha) + extra

    def test_a_clean_constitution_passes_and_reports_what_it_read(self):
        result = self.check(self.clean())
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("2 rule(s), 1 Article 5 row(s)", result.stdout)

    def test_a_reference_to_a_rule_that_does_not_exist_fails(self):
        result = self.check(self.clean("\nRule 99 governs this.\n"))
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("Rule 99 is referenced", result.stdout)

    def test_a_duplicated_rule_number_fails(self):
        duplicated = self.clean().replace(
            "2. **A check must be able to fail.** A gate that compares nothing.",
            "1. **A second rule one.** Another sentence.")
        result = self.check(duplicated)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("rule 1 is numbered twice", result.stdout)

    def test_a_constitution_with_no_readable_article_5_row_fails(self):
        """جدول مفيش فيه صف مقروء = الفحص ماقاسش حاجة، ولازم يفشل مش يعدّي.

        الحراسة دي كانت بلا اختبار: شيلها من الأداة ومفيش تست بيحمرّ، يعني
        دستور بجدول فاضي كان هيعدّي كإنه اتفحص.
        """
        empty = CONSTITUTION.format(sha=self.repo.merge_sha).replace(
            "| Vertical output | merged | Verified against main `%s` | `%s` (merge #80) |"
            % (self.repo.merge_sha, self.repo.merge_sha),
            "| nothing here | | | |")
        result = self.check(empty)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("no Article 5 row was read", result.stdout)

    def test_a_constitution_with_no_numbered_rule_fails(self):
        """مفيش قاعدة مرقّمة = كل إشارة لـ«Rule N» هتعدّي على الفاضي."""
        bare = CONSTITUTION.format(sha=self.repo.merge_sha).replace(
            "1. **Nothing is dropped silently.** A merge names it.\n", "").replace(
            "2. **A check must be able to fail.** A gate that compares nothing.\n", "")
        result = self.check(bare)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("no numbered rule was found", result.stdout)

    def test_a_merged_row_whose_sha_is_not_merged_fails(self):
        # كوميت موجود ومش سلف للـmain المطلوب: الحالة "merged" بقت كدبة.
        text = CONSTITUTION.format(sha=self.repo.head_sha).replace(
            "merge #80", "merge #81")
        result = self.check_history(text, main_ref=self.repo.merge_sha)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("is not an ancestor of", result.stdout)

    def test_a_merge_number_no_sha_names_fails(self):
        text = CONSTITUTION.format(sha=self.repo.merge_sha).replace(
            "merge #80", "merge #81")
        result = self.check_history(text)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("does not name that pull request", result.stdout)

    def test_a_row_naming_two_commits_has_to_say_which_one_merged(self):
        # الصف بيسمّي كوميتين والرقم جنب التاني، والتاني مش هو اللي اتمرج:
        # قارئ الصف مش قادر يعرف مين اتمرج، والفحص لازم يقول كده.
        text = CONSTITUTION.format(sha=self.repo.merge_sha).replace(
            "`{0}` (merge #80)".format(self.repo.merge_sha),
            "`{0}`, carried further by `{1}` (merge #80)".format(
                self.repo.merge_sha, self.repo.head_sha))
        result = self.check_history(text)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("does not name that pull request", result.stdout)

    def test_a_row_naming_two_commits_and_the_right_one_merged_passes(self):
        # نفس الصف لكن الرقم جنب الكوميت اللي اتمرج فعلاً: ده صح ومينفعش يفشل.
        text = CONSTITUTION.format(sha=self.repo.merge_sha).replace(
            "`{0}` (merge #80)".format(self.repo.merge_sha),
            "`{0}` (merge #80), carried further by `{1}`".format(
                self.repo.merge_sha, self.repo.head_sha))
        result = self.check_history(text)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("1 Article 5 row(s)", result.stdout)

    def test_a_merge_number_with_no_sha_before_it_fails(self):
        # الصف بيقول اتمرج في #80 ومش بيسمّي كوميت قبله في الصف: مفيش حاجة
        # تتحقق منها، والقارئ مش عارف إيه اللي اتمرج.
        text = self.clean().replace(
            "Verified against main `{0}`".format(self.repo.merge_sha), "Verified")
        text = text.replace("`{0}` (merge #80)".format(self.repo.merge_sha),
                            "merge #80")
        result = self.check(text)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("names no SHA before it", result.stdout)

    def test_the_merge_of_form_is_checked_too(self):
        # "merge of #61" كانت صيغة بتعدي من غير فحص لأن الفحص كان بيدور على
        # "(merge #N)" بالظبط. دلوقتي الرقم الغلط في الصيغة دي بيفشل.
        text = self.clean().replace("(merge #80)", "merge of #81")
        result = self.check_history(text)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("does not name that pull request", result.stdout)


class TheRepositorysOwnDocs(unittest.TestCase):
    """الملفات اللي الناس بتقرا: لو دول اتحمّروا، الفحص مش بيوصف حالنا."""

    def test_a_clone_without_the_history_says_so_instead_of_blaming_the_rows(self):
        """نسخة ماعندهاش تاريخ: الرسالة تتهم النسخة، مش 25 صف.

        `merge-base --is-ancestor` بيرجع 1 للحالتين، والخلط بينهم في تشغيل
        الـPR قال إن كل صف في الدستور غلط.
        """
        result = run_tool("--constitution-history",
                          os.path.join(ROOT, "docs", "CONSTITUTION.md"),
                          "--root", ROOT, "--main-ref", "no-such-ref-here")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("cannot tell whether", result.stdout)
        self.assertNotIn("is not an ancestor of no-such-ref-here", result.stdout)

    def test_the_gate_runs_the_history_half_too(self):
        """الـjob لازم يشغّل الفحصين: النص والتاريخ.

        لو الخطوة التانية اتشالت، الفحص التاريخي بيبقى موجود في الأداة ومش
        بيتشغّل - وده بالظبط «فحص بيسيب نفسه».
        """
        workflow = os.path.join(ROOT, ".github", "workflows", "quality-gates.yml")
        with open(workflow, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("tools/docs_truth.py --constitution docs/CONSTITUTION.md",
                      text)
        self.assertIn("tools/docs_truth.py --constitution-history "
                      "docs/CONSTITUTION.md --main-ref origin/main", text)

    def test_the_feature_tree_passes(self):
        result = run_tool("--tree", os.path.join(ROOT, "docs", "FEATURE-TREE.md"),
                          "--root", ROOT)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_the_constitution_passes(self):
        """النص وحده - ده اللي أي checkout يقدر يجيبه.

        التاريخ بيتسأل في الـjob اللي main هو الـcheckout بتاعه، لأن الفرع
        بيبقى أقدم من merges في main فسؤال «سلف main؟» مش سؤال الفرع.
        """
        result = run_tool("--constitution",
                          os.path.join(ROOT, "docs", "CONSTITUTION.md"),
                          "--root", ROOT)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
