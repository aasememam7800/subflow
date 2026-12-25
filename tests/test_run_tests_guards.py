# -*- coding: utf-8 -*-
"""حراس مشغّل الاختبارات نفسه، خصوصًا في وضع الشظايا.

الحراس دي بتشغّل المشغّل كعملية على شجرة مؤقتة فيها git، لأن مرجع الجرد هو
الـbase commit نفسه (مش ملف متعهّد به). اللي بتتأكد منه:

1. تشغيل مختار (زي الشظية) بعدد اختبارات أقل من الـbase = فشل.
2. ملف كامل كان في الـbase واتشال = --check-baseline بيفشل.
3. شجرة مطابقة = --check-baseline بينجح.
4. اختبار جديد = بينجح من غير ما حد يلمس أي ملف (ده اللي بيشيل تكلفة
   إعادة المزامنة: الـPR ما بيحملش جرد يخصه).
5. اختبار اتشال بقصد ومسجّل بسببه في tools/test_removals.json = بينجح،
   والمدخل اللي مابقاش بيوصف شيل حقيقي = فشل.
6. شجرة من غير base (ولا commit) = فشل صريح، مش نجاح.
7. ملف باسم *_test.py (مش بيتجمع) = فشل، حتى في تشغيل مختار.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from childtext import run_captured  # noqa: E402

RUNNER = Path(__file__).resolve().parent.parent / "tools" / "run_tests.py"

ALPHA = """import unittest


def test_one():
    assert True


def test_two():
    assert True


class AlphaCase(unittest.TestCase):
    def test_three(self):
        assert True
"""

# A name defined twice: the second definition shadows the first, so the first can
# never run, and the plain-function loop runs the surviving name once per
# definition. Both facts have to be reported.
SHADOWED = """def test_same():
    assert True


def test_same():
    assert True
"""

# A skip nobody declared. The runner's contract is that every skip is named in
# EXPLICIT_SKIPS with a reason, so this one has to fail the run.
UNDECLARED_SKIP = """import unittest


class Skips(unittest.TestCase):
    def test_skipped(self):
        self.skipTest("not declared anywhere")
"""

# A plain test asking for a fixture the runner has no shim for. The test cannot
# run, so it must not count as a pass.
UNKNOWN_FIXTURE = """def test_needs_something(some_fixture):
    assert True
"""

# A class that looks like a test case and is not one. Its method is in the AST
# and cannot run as a TestCase test, so the file must say so instead of quietly
# counting one test fewer.
NOT_A_TEST_CASE = """class NotACase:
    def test_looks_like_one(self):
        assert True
"""

BETA = """def test_beta_only():
    assert True
"""


def git(root, *args):
    return run_captured(["git"] + list(args), cwd=str(root), timeout=120)


class RunnerGuards(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "tools").mkdir()
        (self.root / "tests").mkdir()
        shutil.copyfile(RUNNER, self.root / "tools" / "run_tests.py")
        (self.root / "tests" / "test_alpha.py").write_text(ALPHA, encoding="utf-8")
        (self.root / "tests" / "test_beta.py").write_text(BETA, encoding="utf-8")
        git(self.root, "init")
        git(self.root, "config", "user.email", "runner-guards@example.invalid")
        git(self.root, "config", "user.name", "runner guards")
        git(self.root, "config", "commit.gpgsign", "false")
        git(self.root, "add", "-A")
        committed = git(self.root, "commit", "-m", "the tree the run starts from")
        self.assertEqual(committed.returncode, 0, committed.stdout + committed.stderr)
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()

    def tearDown(self):
        self._tmp.cleanup()

    def commit(self, message):
        """A change on top of the base, the way a pull request is one commit."""
        added = git(self.root, "add", "-A")
        self.assertEqual(added.returncode, 0, added.stdout + added.stderr)
        made = git(self.root, "commit", "-m", message)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)

    def write_removals(self, data):
        (self.root / "tools" / "test_removals.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8")

    def run_runner(self, *args):
        return run_captured([sys.executable,
                             str(self.root / "tools" / "run_tests.py")]
                            + list(args), cwd=str(self.root))

    def test_a_selected_run_still_catches_a_test_that_went_missing(self):
        """الشظية بتشغّل ملفات مختارة: الاختبار اللي وقع لازم يوقفها."""
        alpha = (self.root / "tests" / "test_alpha.py").read_text(encoding="utf-8")
        (self.root / "tests" / "test_alpha.py").write_text(
            alpha.split("class AlphaCase")[0], encoding="utf-8")
        self.commit("drop one test")
        result = self.run_runner("tests/test_alpha.py", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("LOST AlphaCase.test_three", result.stdout)

    def test_deleting_a_baselined_file_fails_the_full_check(self):
        """ملف كان في الـbase واتشال: --check-baseline يفشل."""
        (self.root / "tests" / "test_beta.py").unlink()
        self.commit("delete a test file")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("LOST test_beta_only", result.stdout)

    def test_the_full_check_passes_when_the_tree_matches(self):
        # A commit that touches no test: the inventory is the base's, exactly.
        (self.root / "README.txt").write_text("a change outside tests\n",
                                              encoding="utf-8")
        self.commit("change something that is not a test")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("every test in the base commit is still in the tree",
                      result.stdout)

    def test_a_test_moved_to_another_file_is_not_a_removal(self):
        """الجرد للشجرة كلها: نقل اختبار من ملف لملف مش شيل."""
        beta = (self.root / "tests" / "test_beta.py").read_text(encoding="utf-8")
        (self.root / "tests" / "test_beta.py").unlink()
        with (self.root / "tests" / "test_alpha.py").open("a", encoding="utf-8") as handle:
            handle.write("\n\n" + beta)
        self.commit("move a test into another file")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("LOST", result.stdout)

    def test_one_of_two_same_named_tests_going_missing_is_caught(self):
        """اسم واحد في ملفين: شيل واحد بيتشاف، وشيل الاتنين بيتحسب مرتين."""
        (self.root / "tests" / "test_gamma.py").write_text(BETA, encoding="utf-8")
        self.commit("a second file with the same test name")
        pair_base = git(self.root, "rev-parse", "HEAD").stdout.strip()

        (self.root / "tests" / "test_beta.py").unlink()
        self.commit("drop one of the pair")
        result = self.run_runner("--check-baseline", "--base", pair_base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("LOST test_beta_only: 1 of them", result.stdout)

        (self.root / "tests" / "test_gamma.py").unlink()
        self.commit("drop the other one too")
        result = self.run_runner("--check-baseline", "--base", pair_base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("LOST test_beta_only: 2 of them", result.stdout)

    def test_a_new_test_passes_without_editing_any_file(self):
        """الإضافة ما بتطلبش أي ملف: ده اللي بيشيل تعارض الجرد بين الـPRs."""
        with (self.root / "tests" / "test_alpha.py").open("a", encoding="utf-8") as handle:
            handle.write("\n\nclass AddedCase(unittest.TestCase):\n"
                         "    def test_four(self):\n        assert True\n")
        self.commit("add a test")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.root / "tools" / "test_removals.json").exists(),
                         "an addition must not need a record")

    def test_a_recorded_removal_passes_and_a_stale_record_fails(self):
        """الشيل بقصد بيتسجل بسببه؛ والمدخل اللي مابقاش شيل حقيقي بيفشل."""
        (self.root / "tests" / "test_beta.py").unlink()
        self.write_removals({"tests/test_beta.py": "moved into test_alpha.py"})
        self.commit("remove a test file and record why")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # الملف رجع والشجرة بقت مطابقة: المدخل بقى كدبة، لازم يفشل.
        (self.root / "tests" / "test_beta.py").write_text(BETA, encoding="utf-8")
        self.commit("put the file back without touching the record")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("STALE REMOVAL tests/test_beta.py", result.stdout)

    def test_an_unmatched_removal_entry_cannot_cover_a_loss(self):
        """مدخل شيل مش مطابق ما بيعفيش فقد: الرصيد من مطابقة، مش من سطر."""
        alpha = (self.root / "tests" / "test_alpha.py").read_text(encoding="utf-8")
        (self.root / "tests" / "test_alpha.py").write_text(
            alpha.split("class AlphaCase")[0], encoding="utf-8")
        # مدخل بالاسم الصح والمسار الغلط: الاسم لوحده ما بيعفيش، المطابقة
        # (ملف + اسم) في جرد الـbase هي اللي بتعفي
        self.write_removals({"tests/test_beta.py::AlphaCase.test_three":
                             "names the right test in the wrong file"})
        self.commit("drop a test and record the wrong name")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("LOST AlphaCase.test_three", result.stdout)

        # ونفس الشيل بمدخل مطابق: بيعدّي
        self.write_removals({"tests/test_alpha.py::AlphaCase.test_three":
                             "removed on purpose in this change"})
        self.commit("record the removal that really happened")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("LOST", result.stdout)

    def test_a_new_removal_entry_that_names_nothing_fails(self):
        """مدخل جديد مش مطابق لأي حاجة: سجل مابيقدرش يفشل، فبيفشل هنا."""
        self.write_removals({"tests/test_alpha.py::test_never_existed":
                             "a typo, and nothing else"})
        self.commit("record a removal that never happened")
        result = self.run_runner("--check-baseline", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("REMOVAL NAMES NOTHING", result.stdout)
        self.assertIn("test_never_existed", result.stdout)

    def test_a_removal_entry_the_base_already_carries_only_warns(self):
        """مدخل قديم في الـbase: تاريخ، ما بيفشلش - وإلا كل PR بعد كده يفشل."""
        self.write_removals({"tests/test_alpha.py::test_never_existed":
                             "history: a removal recorded long ago"})
        self.commit("the base carries the entry")
        history_base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        (self.root / "README.txt").write_text("a change outside tests\n",
                                              encoding="utf-8")
        self.commit("a later change that touches no test")
        result = self.run_runner("--check-baseline", "--base", history_base)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("WARNING removal entry", result.stdout)
        self.assertNotIn("REMOVAL NAMES NOTHING", result.stdout)

    def test_a_base_with_no_tests_directory_is_an_error_not_an_empty_inventory(self):
        """جرد صفر اختبار بيخلّي كل شيل مبرَّر: لازم يفشل بصراحة."""
        bare = self.root / "notests"
        shutil.copytree(str(self.root / "tools"), str(bare / "tools"))
        (bare / "engine.py").write_text("x = 1\n", encoding="utf-8")
        git(bare, "init")
        git(bare, "config", "user.email", "runner-guards@example.invalid")
        git(bare, "config", "user.name", "runner guards")
        git(bare, "config", "commit.gpgsign", "false")
        git(bare, "add", "-A")
        git(bare, "commit", "-m", "a base with no tests")
        base = git(bare, "rev-parse", "HEAD").stdout.strip()
        (bare / "tests").mkdir()
        (bare / "tests" / "test_one.py").write_text(
            "def test_one():\n    assert True\n", encoding="utf-8")
        git(bare, "add", "-A")
        git(bare, "commit", "-m", "a commit that adds a test on top of it")
        result = run_captured(
            [sys.executable, str(bare / "tools" / "run_tests.py"),
             "--check-baseline", "--base", base], cwd=str(bare))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("has no tests/ directory", result.stdout)
        self.assertIn("empty inventory", result.stdout)

    def test_a_checkout_with_no_base_fails_rather_than_passing(self):
        """مفيش commit نقارن بيه: فشل صريح، لأن الشجرة ضد نفسها بتنجح دايمًا."""
        bare = self.root / "bare"
        shutil.copytree(str(self.root / "tests"), str(bare / "tests"))
        (bare / "tools").mkdir()
        shutil.copyfile(RUNNER, bare / "tools" / "run_tests.py")
        result = run_captured(
            [sys.executable, str(bare / "tools" / "run_tests.py"),
             "--check-baseline"], cwd=str(bare))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("inventory check could not run", result.stdout)

    def test_a_plain_run_with_no_base_does_not_claim_the_inventory(self):
        """تشغيل عادي من غير base: بيقول إن الجرد ما اتقارنش، مش إنه تمام.

        الشظية بتشتغل من غير base لما الـcheckout مالوش تاريخ، وساعتها السطر
        الأخير كان بيقول «كل تست في الـbase لسه موجود» وهو ما قارن حاجة.
        """
        bare = self.root / "bare"
        shutil.copytree(str(self.root / "tests"), str(bare / "tests"))
        (bare / "tools").mkdir()
        shutil.copyfile(RUNNER, bare / "tools" / "run_tests.py")
        result = run_captured(
            [sys.executable, str(bare / "tools" / "run_tests.py")], cwd=str(bare))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("NO BASE", result.stdout)
        self.assertNotIn("every test in the base commit is still in the tree",
                         result.stdout,
                         "the run claims an inventory it never compared")
        self.assertIn("inventory was NOT compared", result.stdout)

    def test_a_stray_test_suffix_file_is_reported_even_for_a_selected_run(self):
        """*_test.py مش بيتجمع؛ التشغيل المختار كان بيتخطى الحارس ده."""
        (self.root / "tests" / "extra_test.py").write_text(BETA, encoding="utf-8")
        self.commit("add a file the runner does not collect")
        result = self.run_runner("tests/test_alpha.py", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/extra_test.py", result.stdout)
        self.assertIn("never collected", result.stdout)

    # The four below enter through the runner's own door: a test file on disk and
    # `python tools/run_tests.py <file>`, the way CI runs a shard. Each one names
    # the sentence the runner has to print, so deleting the guard that prints it
    # turns the run green and the test red. They are here because those guards had
    # no test of their own: a guard nothing catches the removal of is a comment.

    def test_a_test_defined_twice_is_reported_as_shadowed_and_as_run_twice(self):
        """اختبار معرّف مرتين: التعريف الأول مابيشتغلش، والاسم بيتنفذ مرتين.

        Door: a file with two `def test_same()`, run by the runner as a shard
        runs it. The AST sees the name twice and the plain-function loop runs it
        once per definition, so the run has to say both: the earlier definition
        is shadowed, and the name executed more than once. A run that said
        neither would report one test where the file wrote two, and the count in
        the log would be the only thing that moved.
        """
        (self.root / "tests" / "test_shadowed.py").write_text(SHADOWED,
                                                             encoding="utf-8")
        self.commit("a test defined twice")
        result = self.run_runner("tests/test_shadowed.py", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("test_same defined 2 times", result.stdout,
                      "the shadowed definition is not named: "
                      + result.stdout + result.stderr)
        self.assertIn("executed more than once: ['test_same']", result.stdout,
                      "a test that ran twice is reported as a clean run: "
                      + result.stdout + result.stderr)

    def test_a_skip_that_is_not_declared_fails_the_run(self):
        """تخطّي مش معلن: الحارس اللي بيمنع الشارد الأخضر وهو مش شغال حاجة.

        Door: a test that calls `self.skipTest` without an EXPLICIT_SKIPS entry,
        run by the runner as a shard runs it. Every skip has to be declared with
        its reason; a skip that is not is an explicit failure, not a quiet pass.
        """
        (self.root / "tests" / "test_skips.py").write_text(UNDECLARED_SKIP,
                                                           encoding="utf-8")
        self.commit("a test that skips itself without a declaration")
        result = self.run_runner("tests/test_skips.py", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("UNEXPLAINED SKIP tests/test_skips.py::Skips.test_skipped",
                      result.stdout,
                      "an undeclared skip passed the run: "
                      + result.stdout + result.stderr)

    def test_a_plain_test_asking_for_an_unknown_fixture_is_an_error(self):
        """اختبار بيطلب fixture مالهاش shim: ما ينفعش يعدّي كأنه اشتغل.

        Door: a plain `def test_x(some_fixture)` run by the runner. The runner has
        shims for `monkeypatch` and `tmp_path` only; anything else is an explicit
        error, because a test that could not be given its argument did not run and
        must not be counted as one that passed.
        """
        (self.root / "tests" / "test_fixture.py").write_text(UNKNOWN_FIXTURE,
                                                            encoding="utf-8")
        self.commit("a plain test asking for a fixture with no shim")
        result = self.run_runner("tests/test_fixture.py", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        # الحارس بعينه: الاختبار ده بالاسم اتسجل ERROR، والـskip صفر. السؤال
        # «الرن فشل؟» ما بيميّزش - الـskip غير المعلن بيفشّل الرن كمان، فالاختبار
        # كان بيعدّي لسبب تاني غير اللي اسمه بيقوله.
        self.assertIn("ERROR tests/test_fixture.py::test_needs_something", result.stdout,
                      "the test that could not run was not recorded as an error: "
                      + result.stdout + result.stderr)
        self.assertIn("error=1", result.stdout,
                      "the run did not count this as an error: " + result.stdout + result.stderr)
        self.assertIn("skip=0", result.stdout,
                      "the runner turned a fixture it cannot provide into a skip: "
                      + result.stdout + result.stderr)

    def test_a_class_that_is_not_a_test_case_cannot_be_silent(self):
        """كلاس شكله TestCase ومش واحد: طريقته لازم تتقال، ما تختفيش.

        Door: a class with a `test_` method that does not inherit TestCase, run by
        the runner. The AST counts the method, unittest cannot run it, and the two
        guards that have to speak are the class check ("is not a TestCase class")
        and the accounting ("discovered but NOT executed"). Silence here is a file
        that reports one test discovered and one fewer executed, and a run that
        stays green while a test never ran.
        """
        (self.root / "tests" / "test_notacase.py").write_text(NOT_A_TEST_CASE,
                                                             encoding="utf-8")
        self.commit("a class that looks like a test case and is not one")
        result = self.run_runner("tests/test_notacase.py", "--base", self.base)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("NotACase is not a TestCase class defined in this module",
                      result.stdout,
                      "a class that cannot run as a TestCase was not named: "
                      + result.stdout + result.stderr)
        self.assertIn("1 discovered but NOT executed: ['NotACase.test_looks_like_one']",
                      result.stdout,
                      "a discovered test that never ran was not counted as lost: "
                      + result.stdout + result.stderr)


class CompletionMarker(unittest.TestCase):
    """علامة الإتمام: جولة بتعدّي بلا علامة ما ينفعش تعدّي كخضراء.

    الثلاثة دول بيقيسوا اللي الحراس التانية ما بتقيسهوش: العلامة بتتكتب في آخر
    الجولة بس، وبالعدد الصح، وما بتتكتبش لا في جولة فشلت ولا في خروج مبكر بـ0.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "tools").mkdir()
        (self.root / "tests").mkdir()
        shutil.copyfile(RUNNER, self.root / "tools" / "run_tests.py")
        (self.root / "tests" / "test_alpha.py").write_text(ALPHA, encoding="utf-8")
        (self.root / "tests" / "test_beta.py").write_text(BETA, encoding="utf-8")
        # الجرد بقى من الـbase commit، فالـfixture لازم يبقى مستودع git له
        # commit - وملف baseline متعهّد به مابقاش موجود أصلًا.
        git(self.root, "init")
        git(self.root, "config", "user.email", "runner-guards@example.invalid")
        git(self.root, "config", "user.name", "runner guards")
        git(self.root, "config", "commit.gpgsign", "false")
        git(self.root, "add", "-A")
        committed = git(self.root, "commit", "-m", "the tree the run starts from")
        self.assertEqual(committed.returncode, 0, committed.stdout + committed.stderr)
        # كوميت تاني: الجرد بيتقارن بالـbase، والـbase مش هو الـHEAD إلا على
        # push على main. الـfixture هنا بيمثّل شغل عادي فوق الـbase.
        with open(self.root / "tests" / "test_beta.py", "a", encoding="utf-8") as handle:
            handle.write("\n\n# a change on top of the base\n")
        git(self.root, "add", "-A")
        ahead = git(self.root, "commit", "-m", "a change on top of the base")
        self.assertEqual(ahead.returncode, 0, ahead.stdout + ahead.stderr)
        self.marker = self.root / "done.json"

    def tearDown(self):
        self._tmp.cleanup()

    def run_runner(self, *args):
        return run_captured(
            [sys.executable, str(self.root / "tools" / "run_tests.py")]
            + list(args), cwd=str(self.root))

    def test_a_full_run_writes_the_marker_with_the_counts(self):
        result = self.run_runner("--marker", str(self.marker))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        data = json.loads(self.marker.read_text(encoding="utf-8"))
        self.assertEqual(data["scheduled"], 2)
        self.assertEqual(data["finished"], 2)
        self.assertEqual(sorted(data["files"]),
                         ["tests/test_alpha.py", "tests/test_beta.py"])

    def test_a_failed_run_writes_no_marker(self):
        (self.root / "tests" / "test_alpha.py").write_text(
            "import unittest\n\n\nclass A(unittest.TestCase):\n"
            "    def test_boom(self):\n        self.assertTrue(False)\n",
            encoding="utf-8")
        result = self.run_runner("--marker", str(self.marker))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse(self.marker.exists(),
                         "a failed run wrote a completion marker")

    def test_a_run_that_exits_zero_from_inside_the_loop_writes_no_marker(self):
        """خروج بـ0 من جوّه اللفة: العملية مشيت والشغل ما خلصش.

        ده الشكل اللي حصل فعلًا: مش خروج قبل ما الاختبارات تبدأ، ولا فشل،
        لكن عملية اختفت في النص بكود 0. لو العلامة اتكتبت هنا، الـworkflow
        كان هيقبل شظية ما خلصتش.
        """
        (self.root / "tests" / "test_alpha.py").write_text(
            "import os\n\n\ndef test_goes_away():\n    os._exit(0)\n",
            encoding="utf-8")
        result = self.run_runner("--marker", str(self.marker))
        # العملية اللي جوه اللفة مشيت بـ0، لكن الجولة نفسها ما خلصتش: الكود
        # بيرجع غير صفر والعلامة ما بتتكتبش، فمافيش قارئ للكود ولا للعلامة
        # بيشوف نجاح.
        self.assertNotEqual(
            result.returncode, 0,
            "a run that lost a file to a clean-looking exit reported success: "
            + result.stdout + result.stderr)
        self.assertFalse(
            self.marker.exists(),
            "a run that lost a file to a clean-looking exit wrote a marker, "
            "so the workflow would have accepted a shard that never finished")

    def test_a_result_file_does_not_excuse_a_non_zero_exit(self):
        """الملف كتب نتيجته وبعدين العملية مشيت بكود غير صفر: ده مش نجاح.

        الشكل اللي حصل فعلًا: الاختبار عدّى، وatexit نادى os._exit(9) أثناء
        إنهاء المفسّر. ملف النتيجة فضل يقول pass: 1، والمشغّل كان بيطبع TOTAL
        أخضر ويكتب العلامة، فالشظية كانت بتقبل تشغيل فيه عملية ماتت. الملف
        الجديد ما بيلمسش ملفات الـbase، فالاختبار ده بيفشل بسبب المقارنة
        الجديدة بس، مش بسبب جرد ناقص.
        """
        (self.root / "tests" / "test_shutdown.py").write_text(
            "import atexit\n"
            "import os\n\n\n"
            "def _die_in_teardown():\n"
            "    os._exit(9)\n\n\n"
            "atexit.register(_die_in_teardown)\n\n\n"
            "def test_passes_then_the_process_dies():\n"
            "    assert True\n",
            encoding="utf-8")
        result = self.run_runner("--marker", str(self.marker))
        self.assertIn(
            "PASS tests/test_shutdown.py::test_passes_then_the_process_dies",
            result.stdout,
            "the result file is not the one this case is about: "
            + result.stdout + result.stderr)
        self.assertNotEqual(
            result.returncode, 0,
            "a file that passed and then died in shutdown was reported green: "
            + result.stdout + result.stderr)
        self.assertFalse(
            self.marker.exists(),
            "a run whose child exited non-zero wrote a completion marker, so "
            "the workflow would have accepted the shard")
        self.assertIn("exited 9", result.stdout + result.stderr,
                      "the failure does not say how the child ended: "
                      + result.stdout + result.stderr)

    @unittest.skipIf(os.name == "nt",
                     "Windows has no signal exit to observe: os.kill ends the "
                     "process with the number as an exit code")
    def test_a_signal_before_a_result_is_named(self):
        """الملف مات بإشارة قبل ما يكتب نتيجة: الرسالة بتسمي الإشارة كمان.

        الفرع ده (مفيش ملف نتيجة) كان بيطبع الرقم الخام زي كود خروج عادي،
        فنفس الغلطة اللي اتصلحت في فرع «نتيجة موجودة» كانت عايشة هنا.
        """
        (self.root / "tests" / "test_killed.py").write_text(
            "import os\n"
            "import signal\n\n"
            "os.kill(os.getpid(), signal.SIGSEGV)\n",
            encoding="utf-8")
        result = self.run_runner("--marker", str(self.marker))
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.marker.exists(),
                         "a run that lost a file to a signal wrote a marker")
        self.assertIn("killed by signal", result.stdout + result.stderr,
                      "the failure does not say the child was killed: "
                      + result.stdout + result.stderr)
        self.assertIn("tests/test_killed.py", result.stdout + result.stderr)

    def test_an_early_exit_with_code_zero_writes_no_marker(self):
        result = self.run_runner("--check-baseline", "--marker", str(self.marker))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.marker.exists(),
                         "an early exit with code 0 wrote a completion marker")


class ChildExitReading(unittest.TestCase):
    """كود الخروج لوحده مش بيقول إذا كانت العملية خرجت ولا اتقتلت.

    اللي بيقرا فشل الشظية بيحاول يفرّق «اختبار خرج بكود» من «العملية ماتت».
    الاتنين بيوصلوا كرقم، وده اللي كان بيخلّي الانهيار يتقري كأنه فشل عادي.
    """

    def runner(self):
        sys.path.insert(0, str(RUNNER.parent))
        import run_tests
        return run_tests

    def test_a_plain_exit_code_is_not_dressed_up(self):
        module = self.runner()
        self.assertEqual(module.exit_explanation(0), "")
        self.assertEqual(module.exit_explanation(9), "")
        self.assertEqual(module.exit_explanation(3, windows=False), "")
        self.assertEqual(module.exit_explanation(1, windows=True), "")

    def test_a_signal_death_names_the_signal(self):
        module = self.runner()
        number = int(signal.SIGSEGV)
        text = module.exit_explanation(-number, windows=False)
        self.assertIn("signal %d" % number, text,
                      "a signal death reads as a plain exit code: %r" % text)
        self.assertNotEqual(text, "")

    def test_a_windows_exception_code_is_named(self):
        module = self.runner()
        text = module.exit_explanation(0xC0000005, windows=True)
        self.assertIn("0xC0000005", text, text)
        self.assertIn("access violation", text, text)
        # نفس الرقم على POSIX مش كود استثناء، فما يتسماش انهيار
        self.assertEqual(module.exit_explanation(0xC0000005, windows=False), "")

    def test_an_unknown_large_code_is_not_called_a_crash(self):
        """رقم كبير على ويندوز مش دليل على انهيار: ممكن يكون كود خروج عادي كبير."""
        module = self.runner()
        text = module.exit_explanation(0xDEAD0001, windows=True)
        self.assertIn("not a known exception code", text, text)
        self.assertIn("does not say whether the process crashed", text, text)
        self.assertNotIn("exception code:", text, text)

    def test_an_unreadable_code_is_not_guessed(self):
        module = self.runner()
        self.assertEqual(module.exit_explanation(None), "")
        self.assertEqual(module.exit_explanation("not a number"), "")


class PythonVersionGuard(unittest.TestCase):
    """حارس نسخة بايثون: 3.11 زي Windows CI، وبيرفض لما الفحص نفسه يفشل.

    الفحص اتحط عشان تشغيل محلي على 3.10 كان بيفشل في `TestCase.enterContext`
    قبل ما أي اختبار يشتغل، فالنتيجة كانت «ملف مش بيتحمّل» مش «نسخة غلط».
    """

    def runner(self):
        sys.path.insert(0, str(RUNNER.parent))
        import run_tests
        return run_tests

    def test_the_windows_version_passes(self):
        module = self.runner()
        self.assertIsNone(module.python_version_problem((3, 11, 8)))
        self.assertIsNone(module.python_version_problem((3, 11, 0, "final", 0)))

    def test_another_minor_version_is_refused_and_named(self):
        module = self.runner()
        older = module.python_version_problem((3, 10, 12))
        newer = module.python_version_problem((3, 12, 1))
        self.assertIn("3.10.12", older)
        self.assertIn("3.12.1", newer)
        self.assertIn("3.11", older)

    def test_an_unreadable_version_is_refused(self):
        """الفحص نفسه لو وقع، ما نسمحش بتشغيل اختبارات على نسخة مش معروفة."""
        module = self.runner()

        class Broken(object):
            def __getitem__(self, item):
                raise RuntimeError("no version here")

        self.assertEqual(module.python_version_problem(Broken()),
                         "the Python version could not be read")
        self.assertEqual(module.python_version_text(Broken()), "an unreadable version")

    def test_the_runner_exits_two_and_runs_nothing_off_version(self):
        """من غير ما نعتمد على نسخة المفسّر اللي بنشغّل بيها الاختبار نفسه."""
        script = ("import runpy, sys\n"
                  "sys.version_info = (3, 10, 12, 'final', 0)\n"
                  "runpy.run_path(%r, run_name='__main__')\n" % str(RUNNER))
        done = run_captured([sys.executable, "-c", script])
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("No tests were run", done.stderr)
        self.assertIn("3.10.12", done.stderr)
        self.assertEqual(done.stdout.strip(), "", "a refused run must not report tests")

    def test_the_same_script_does_not_refuse_the_windows_version(self):
        """الضابط السالب: نفس الطريقة بترجع غير 2 لما النسخة تكون 3.11."""
        script = ("import runpy, sys\n"
                  "sys.version_info = (3, 11, 0, 'final', 0)\n"
                  "runpy.run_path(%r, run_name='__main__')\n" % str(RUNNER))
        done = run_captured([sys.executable, "-c", script, "--check-baseline"])
        self.assertNotEqual(done.returncode, 2, done.stdout + done.stderr)


class ChildOutputIsReadAsUtf8(unittest.TestCase):
    """مخرجات الطفل بتتقرا UTF-8، مش بترميز اللغة المحلية.

    Door: `run_captured`, which every child read in this file goes through.

    The mechanism, named: `text=True` alone decodes with the interpreter's locale
    encoding, and a byte that encoding cannot decode kills the reader thread,
    leaves `stdout` as None, and turns the assertion that follows into a
    `TypeError` on None - the guard then hides the result it exists to report.
    This sandbox runs Python in UTF-8 mode, so the locale cannot be forced onto an
    ASCII code page here; the child below writes bytes that are neither valid
    UTF-8 nor valid in a single-byte code page, which is the same reader death a
    code page causes, and the helper has to come back with text.
    """

    def test_bytes_the_reader_cannot_decode_do_not_kill_the_read(self):
        code = "import sys; sys.stdout.buffer.write(b'\\xff\\xfe ok\\n')"
        # القراءة اللي بتموت بترمي من جوّه subprocess، فبنسمّيها فشل بدل ما
        # تسيب الاختبار يطلع exception: الفشل بيقول اللي حصل، والـerror مش حجة.
        try:
            result = run_captured([sys.executable, "-c", code])
        except UnicodeDecodeError as error:
            self.fail("the reader decoded with the locale and died on a byte the "
                      "code page cannot map: %s" % error)
        self.assertIsNotNone(result.stdout,
                             "the reader thread died and stdout came back None")
        self.assertIn("ok", result.stdout)

    def test_an_arabic_message_from_a_child_round_trips(self):
        # The child writes UTF-8 bytes itself, on purpose. On a Windows runner
        # whose code page is cp1252 the child's own `print` of Arabic dies with
        # UnicodeEncodeError before it writes anything, and the read comes back
        # empty - which would make this test agree with itself for the wrong
        # reason. What is under test is the reader's decode, so the child writes
        # the bytes and the assertion first insists the child actually wrote.
        text = "تعذر قراءة نسخة المشغّل"
        code = ("import sys; "
                "sys.stdout.buffer.write(%r.encode('utf-8')); "
                "sys.stdout.buffer.flush()" % text)
        try:
            result = run_captured([sys.executable, "-c", code])
        except UnicodeDecodeError as error:
            self.fail("the reader decoded with the locale and died on the Arabic "
                      "bytes the child wrote: %s" % error)
        self.assertEqual(0, result.returncode,
                         "the child did not write: " + (result.stdout or "")
                         + (result.stderr or ""))
        self.assertEqual(text, result.stdout.strip())
