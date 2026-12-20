# -*- coding: utf-8 -*-
"""حراسة شكل البوابة: الشرطين، والـconcurrency، ومسار التعليق اللي ما بيفشلش.

التلاتة دول اتكسروا مرة واحدة على `main` بعد ما البوابة نفسها نزلت:

* الجوبين كانوا مربوطين بقيمة جوب تاني، فلما القيمة ما اتكتبتش بينفذوا على
  run التعليق ويتسجّل فشل على main.
* مسار التعليق كان بيخرج بـ1 لما ما يلاقيش run، وده كمان بيتسجّل على main.
* مسار التعليق ومسار البوابة كانوا في نفس الـconcurrency group، فالتعليق
  بيلغي الـrun اللي هو محتاجه.

الملف ده بيقرا الـworkflow كنص، زي `test_ci_scope.py`، عشان ما يحتاجش YAML
parser ولا شبكة.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(HERE, ".github", "workflows", "verdict-gate.yml")
REHEARSAL = os.path.join(HERE, ".github", "workflows",
                         "verdict-gate-rehearsal.yml")


def read(path=WORKFLOW):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def job_block(text, name):
    """البلوك بتاع جوب واحد، من `  <name>:` لحد أول مفتاح جوب تاني."""
    match = re.search(r"^  %s:\n(.*?)(?=^  [a-z][a-z0-9-]*:\n|\Z)" % re.escape(name),
                      text, re.MULTILINE | re.DOTALL)
    assert match, "no job %r" % name
    return match.group(1)


def concurrency_block(text):
    return text.split("\nconcurrency:", 1)[1].split("\njobs:", 1)[0]


class TheTwoReportingJobs(unittest.TestCase):
    """شرطهم نوع الحدث، مش قيمة جوب تاني."""

    def test_they_are_gated_on_the_event(self):
        text = read()
        for job in ("verdict-code", "verdict-readiness"):
            block = job_block(text, job)
            line = re.search(r"^    if: (.+)$", block, re.MULTILINE)
            self.assertTrue(line, "%s has no condition" % job)
            self.assertEqual("always() && github.event_name != 'issue_comment'",
                             line.group(1).strip(),
                             "%s is gated on something other than the event" % job)

    def test_no_condition_reads_a_value_from_the_deciding_job(self):
        # القيمة اللي مش مكتوبة بتتقري كـ''، فمقارنة عليها بتنجح بالغلط.
        # الـenv بيقرا الـoutputs وده صح؛ الشرط هو اللي ما يصحّش يقراها.
        text = read()
        for job in ("verdict-code", "verdict-readiness"):
            block = job_block(text, job)
            line = re.search(r"^    if: (.+)$", block, re.MULTILINE).group(1)
            self.assertNotIn("needs.", line,
                             "%s decides on an output the gate may never write" % job)

    def test_a_dispatch_still_reports_a_real_decision(self):
        """الـdispatch بياخد ref، فممكن يشتغل على رأس PR.

        و«skipped» بيتحسب مستوفي للمتطلب، فاستبعاد الجوبين منه كان هيخلي
        dispatch على فرع PR يعدّي المتطلب من غير أي حكم. عشان كده ما بيتستبعدش.
        """
        text = read()
        for job in ("verdict-code", "verdict-readiness"):
            block = job_block(text, job)
            line = re.search(r"^    if: (.+)$", block, re.MULTILINE).group(1)
            self.assertNotIn("workflow_dispatch", line,
                             "%s is skipped on a dispatch, and a skipped check "
                             "satisfies a required context" % job)

    def test_a_job_that_cannot_pass_still_fails(self):
        """مسار الـPR لازم يفضل بيفشل لما مفيش قرار — ده الإنفاذ نفسه."""
        text = read()
        for job in ("verdict-code", "verdict-readiness"):
            block = job_block(text, job)
            self.assertIn('if [ "${RESULT:-}" = "pass" ]', block)
            self.assertIn("exit 1", block,
                          "%s no longer fails on a missing decision" % job)


class TheCommentPath(unittest.TestCase):
    """مسار التعليق: بيوقف بتحذير في حالات مسمّاة، وبيفشل بصوت عالي في حالة واحدة."""

    def comment_block(self):
        text = read()
        start = text.index('if [ "$GITHUB_EVENT_NAME" = "issue_comment" ]; then')
        end = text.index("python3 tools/verdict_gate.py", start)
        return text[start:end]

    def warnings(self, block):
        return [l for l in block.splitlines() if "::warning::" in l]

    def test_each_giving_up_warning_says_no_verdict_was_evaluated(self):
        block = self.comment_block()
        giving_up = [l for l in self.warnings(block)
                     if "no verdict was evaluated" in l]
        self.assertEqual(5, len(giving_up),
                         "the named cases that stop are not the five expected")
        for line in giving_up:
            self.assertIn("nothing was published", line,
                          "a warning can be read as a published verdict: %s"
                          % line.strip()[:90])

    def test_the_one_broken_action_fails_and_says_what_it_did_not_send(self):
        block = self.comment_block()
        self.assertEqual(1, block.count("exit 1"),
                         "more than one comment-path branch still fails")
        failing = [l for l in block.splitlines() if "::error::" in l]
        self.assertEqual(1, len(failing))
        self.assertIn("no re-run was sent", failing[0])
        self.assertIn("nothing was published", failing[0])

    def test_the_run_search_is_filtered_by_head_at_the_source(self):
        block = self.comment_block()
        self.assertIn("head_sha=$head_sha", block,
                      "the run list is not filtered by head where it is read")
        self.assertIn("any(.pull_requests[]?; .number == $number)", block,
                      "two pull requests sharing a head are not told apart")

    def test_every_line_written_into_the_job_outputs_is_name_equals_value(self):
        """$GITHUB_OUTPUT بياخد name=value وخلاص.

        سطر حر واحد في الملف ده بيسقّط الخطوة كلها ("Invalid format")،
        فالقرار ما بيوصلش للجوبين اللي بيعرضوه ويفضلوا queued. حصل على
        head حقيقي، والاختبار ده بيقرا البلوكات اللي بتكتب في الملف وينفذها
        على قرار محجوب - الحالة اللي بتحصل كل يوم.
        """
        blocks = output_blocks(job_block(read(), "verdict"))
        self.assertTrue(blocks, "no block writes into the job outputs any more")
        for body in blocks:
            written = run_heredoc(body, blocked_decision())
            for line in written.splitlines():
                self.assertRegex(line, r"^[A-Za-z_][A-Za-z0-9_]*=",
                                 "a line written into the job outputs is not "
                                 "name=value, so Actions rejects the whole block: %r"
                                 % (line,))
            self.assertIn("code=fail", written)
            self.assertIn("readiness=fail", written)

    def test_the_summary_line_reaches_the_log_without_touching_the_outputs(self):
        """سطر «evaluated: ...» بيتكتب على الشاشة، والقرار بيتكتب في الملف."""
        text = read()
        block = job_block(text, "verdict")
        self.assertIn('print("evaluated: PR #%s head %s base %s -> %s"', block)
        logged = [body for body in python_blocks(block) if "evaluated:" in body]
        self.assertTrue(logged, "the summary line is gone from the job")
        for body in logged:
            self.assertNotIn('>> "$GITHUB_OUTPUT"', body)
        # والسطر نفسه بيتطبع فعلًا لما البلوك يشتغل
        written = run_heredoc(logged[0], blocked_decision())
        self.assertIn("-> blocked", written)

    def test_the_run_writes_its_own_result_to_the_summary(self):
        """نتيجة الـwrapper مكتوبة للآلة، مش مستنتجة من جوب أخضر."""
        block = self.comment_block()
        self.assertIn("$GITHUB_STEP_SUMMARY", block)
        notes = [l for l in block.splitlines() if 'result_note "' in l]
        self.assertEqual(7, len(notes),
                         "a way out of the comment path writes no result note")
        self.assertTrue(any("no verdict evaluated" in l for l in notes))
        self.assertTrue(any("re-run requested for $run_id" in l for l in notes))

    def test_the_status_says_which_pair_the_re_run_was_sent_for(self):
        block = self.comment_block()
        self.assertIn("the re-run was sent for PR #$number at head $head_sha", block)
        self.assertIn("this run evaluated no verdict and published nothing", block)

    def test_it_reads_the_head_and_the_base_in_one_reading(self):
        block = self.comment_block()
        line = [l for l in block.splitlines() if ".head.sha" in l]
        self.assertEqual(1, len(line), "the head is read in more than one place")
        self.assertIn(".base.sha", line[0],
                      "the head and the base are not read together")

    def test_it_re_reads_the_pair_and_names_a_move(self):
        block = self.comment_block()
        self.assertIn('if after="$(read_state)"', block)
        self.assertIn("$after_base", block, "a move of the base is not named")
        self.assertIn("whether it still holds is unknown", block)


class TheConcurrencyGroup(unittest.TestCase):
    """المسارين ما بيمسحوش بعض، وكل واحد بيخص PR واحد."""

    def test_the_group_names_the_pull_request(self):
        block = concurrency_block(read())
        self.assertIn("pull_request.number", block)
        self.assertIn("issue.number", block)

    def test_the_group_separates_the_two_paths(self):
        block = concurrency_block(read())
        self.assertIn("github.event_name == 'issue_comment' && 'comment' || 'gate'",
                      block)

    def test_a_dispatch_gets_its_own_group(self):
        # من غير run_id، كل dispatch بياخد group فاضي مشترك ويقطع التاني.
        block = concurrency_block(read())
        self.assertIn("github.run_id", block)

    def test_a_new_run_still_cancels_the_old_one(self):
        block = concurrency_block(read())
        self.assertIn("cancel-in-progress: true", block)

    def test_the_rehearsal_trigger_uses_the_same_group(self):
        def group_line(text):
            return re.search(r"^  group: (.+)$", concurrency_block(text),
                             re.MULTILINE).group(1).strip()
        self.assertEqual(group_line(read()), group_line(read(REHEARSAL)))




def python_blocks(block):
    """كل بلوكات python3 في جوب، بمحتواها."""
    return re.findall(r"python3 -[^\n]*<<'PY'\n(.*?)\n\s*PY\n", block, re.DOTALL)


def output_blocks(block):
    """البلوكات اللي بتكتب في $GITHUB_OUTPUT بس."""
    found = []
    for match in re.finditer(r"python3 -([^\n]*)<<'PY'\n(.*?)\n\s*PY\n", block, re.DOTALL):
        if "GITHUB_OUTPUT" in match.group(1):
            found.append(match.group(2))
    return found


def blocked_decision():
    """قرار محجوب زي اللي على head من غير توقيعين."""
    return {"pull_request": 7,
            "head_sha": "a" * 40,
            "base_sha": "b" * 40,
            "passed": False,
            "layers": {"code": {"passed": False,
                                "reason": "no valid code verdict for head aaaaaaa\nsecond line"},
                       "readiness": {"passed": False,
                                     "reason": "no valid readiness verdict for head aaaaaaa"}}}


def run_heredoc(body, decision):
    """بينفذ بلوك الـheredoc على قرار مكتوب في فولدر مؤقت، وبيرجّع اللي طبع."""
    import json
    import subprocess
    import sys
    import tempfile
    textwrap = "\n".join(line[10:] if line.startswith(" " * 10) else line
                         for line in body.splitlines())
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "verdict-decision.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(decision, handle)
        result = subprocess.run([sys.executable, "-c", textwrap], cwd=folder,
                                capture_output=True, text=True)
        if result.returncode != 0:
            raise AssertionError("the workflow block failed: %s" % result.stderr)
        return result.stdout


if __name__ == "__main__":
    unittest.main()
