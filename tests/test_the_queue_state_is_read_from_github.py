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

    def test_the_rest_of_the_file_is_untouched(self):
        text = "# The queue\n\nSome prose about the order.\n\n## NOW\n\n1. An item. #497\n"
        self.assertEqual("# The queue\n\nSome prose about the order.\n\n## NOW\n\n"
                         "1. An item. #497 **MERGED #497**\n",
                         self.refresh(text, {497: "MERGED #497"}))


if __name__ == "__main__":
    unittest.main()
