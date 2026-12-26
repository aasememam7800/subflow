# -*- coding: utf-8 -*-
"""حالة البند في QUEUE.md بتتقرا من الـpull request، مش بتتكتب بالإيد.

الملف بيقول عن نفسه إنه الحقيقة عن حالة كل بند. لما الحالة كانت بتتكتب بالإيد،
#499 اتدمج والسطر فضل OPEN. التست ده بيسأل السؤال اللي بيمنع ده: لو الـPR
مفتوح، هل السطر بيقول مفتوح؟ ولو اتقفل، هل بيتغيّر؟ واللي مش من شغل السكربت -
السطر الأحمر - بيفضل زي ما هو.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import queue_state  # noqa: E402


class TheStateComesFromThePullRequest(unittest.TestCase):
    def refresh(self, text, table):
        return queue_state.refresh(text, lambda number: table[number])

    def test_a_line_with_a_number_takes_the_state_github_gives(self):
        text = "1. A merged item. #497\n2. An open item. #505\n3. A closed item. #501\n"
        table = {497: "MERGED #497", 505: "OPEN PR #505", 501: "CLOSED #501"}
        self.assertEqual(
            "1. A merged item. #497 **MERGED #497**\n"
            "2. An open item. #505 **OPEN PR #505**\n"
            "3. A closed item. #501 **CLOSED #501**\n",
            self.refresh(text, table))

    def test_a_line_with_no_number_reads_queued(self):
        self.assertEqual("7. Nothing started yet. **QUEUED**\n",
                         self.refresh("7. Nothing started yet.\n", {}))

    def test_a_hand_written_red_is_left_alone(self):
        text = "9. A red one. **RED (the cancel test hangs on close)**\n"
        self.assertEqual(text, self.refresh(text, {}))

    def test_a_stale_state_is_replaced_and_running_twice_changes_nothing(self):
        once = self.refresh("4. A stale line. #499\n", {499: "MERGED #499"})
        self.assertEqual("4. A stale line. #499 **MERGED #499**\n", once)
        self.assertEqual(once, self.refresh(once, {499: "MERGED #499"}))

    def test_the_number_survives_when_it_is_inside_the_state(self):
        """سطر مكتوب عليه حالة بالإيد: الرقم جوه الحالة، ولازم يفضل."""
        asked = []

        def lookup(number):
            asked.append(number)
            return "CLOSED #%d" % number

        self.assertEqual("5. Typed by hand. **CLOSED #499**\n",
                         queue_state.refresh("5. Typed by hand. **MERGED #499**\n", lookup))
        self.assertEqual([499], asked)

    def test_it_asks_about_the_number_on_the_line(self):
        asked = []

        def lookup(number):
            asked.append(number)
            return "OPEN PR #%d" % number

        queue_state.refresh("1. One. #497\n2. Two. #505\n3. Three.\n", lookup)
        self.assertEqual([497, 505], asked)

    def test_two_numbers_on_one_line_are_refused(self):
        """سطر فيه رقمين مش سطر: الحالة اللي هتتكتب عليه مش معروفة."""
        with self.assertRaises(ValueError) as caught:
            self.refresh("3. Wait for #498 before landing #505.\n", {498: "MERGED #498"})
        self.assertIn("#498", str(caught.exception))
        self.assertIn("#505", str(caught.exception))

    def test_one_number_anywhere_on_the_line_is_the_item_s(self):
        self.assertEqual("4. Landing #506 next. **OPEN PR #506**\n",
                         self.refresh("4. Landing #506 next.\n", {506: "OPEN PR #506"}))

    def test_the_rest_of_the_file_is_untouched(self):
        text = "# The queue\n\nSome prose about the order.\n\n## NOW\n\n1. An item. #497\n"
        self.assertEqual("# The queue\n\nSome prose about the order.\n\n## NOW\n\n"
                         "1. An item. #497 **MERGED #497**\n",
                         self.refresh(text, {497: "MERGED #497"}))


class GithubIsAskedAndAnswered(unittest.TestCase):
    """الوظيفة الوحيدة اللي بتكلم GitHub - متختبرة على ردود مسجلة.

    refresh() بتاخد جدول جاهز، فكل التستات اللي فوق بتعدي لو github() نفسها
    بتغلط. الفرق بين مقفول ومتدمج موجود هنا وبس، والملف ده اللي بيفضل أمين
    على حالة القائمة - فلازم يتسأل عن الحالتين.
    """

    class Response(object):
        def __init__(self, payload):
            import json
            self.payload = json.dumps(payload).encode("utf-8")

        def read(self):
            return self.payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def ask(self, issue, pull=None, token="t"):
        import queue_state
        asked = []

        def urlopen(request, timeout=None):
            asked.append(request.full_url)
            if request.full_url.endswith("/pulls/1") or "/pulls/" in request.full_url:
                return self.Response(pull or {})
            return self.Response(issue)

        original = queue_state.urllib.request.urlopen
        queue_state.urllib.request.urlopen = urlopen
        try:
            answer = queue_state.github("owner/repo", 1, token)
        finally:
            queue_state.urllib.request.urlopen = original
        return answer, asked

    def test_an_open_pull_request_reads_open(self):
        answer, asked = self.ask({"state": "open", "pull_request": {"url": "x"}})
        self.assertEqual("OPEN PR #1", answer)
        self.assertEqual(1, len(asked), "an open pull request does not need the second question")

    def test_a_merged_pull_request_reads_merged(self):
        answer, _ = self.ask({"state": "closed", "pull_request": {"url": "x"}},
                             {"merged": True})
        self.assertEqual("MERGED #1", answer)

    def test_a_pull_request_closed_without_merging_reads_closed(self):
        """الحالة اللي مالهاش سابقة في تاريخ المستودع: مقفول من غير دمج."""
        answer, _ = self.ask({"state": "closed", "pull_request": {"url": "x"}},
                             {"merged": False})
        self.assertEqual("CLOSED #1", answer)

    def test_a_closed_issue_that_is_not_a_pull_request_is_refused(self):
        with self.assertRaises(SystemExit) as caught:
            self.ask({"state": "open"})
        self.assertIn("not a pull request", str(caught.exception))

    def test_no_token_is_refused_before_anything_is_asked(self):
        import os
        import queue_state
        kept = {name: os.environ.get(name) for name in ("GITHUB_TOKEN", "GH_TOKEN")}
        try:
            for name in kept:
                os.environ.pop(name, None)
            with self.assertRaises(SystemExit) as caught:
                queue_state.main([])
            self.assertIn("token", str(caught.exception))
        finally:
            for name, value in kept.items():
                if value is not None:
                    os.environ[name] = value


if __name__ == "__main__":
    unittest.main()
