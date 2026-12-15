# -*- coding: utf-8 -*-
"""اختبار تمريرة جودة القراءة: التقسيم، المدة، سرعة القراءة، ومنع التراكب."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import qc  # noqa: E402
import subtitles  # noqa: E402


def texts(rows):
    return [row[2] for row in rows]


def plain(text):
    return " ".join(str(text or "").replace("\n", " ").split())


import unittest  # noqa: E402


class TestLimits(unittest.TestCase):
    def test_defaults_come_from_the_subtitle_rules(self):
        info = qc.limits("arabic")
        self.assertEqual(info["max_seconds"], 7.0)
        self.assertEqual(info["max_lines"], 2)
        self.assertEqual(info["max_chars"], subtitles.limits_for("arabic")["max_chars"])
        self.assertEqual(info["cps"], subtitles.limits_for("arabic")["cps"])

    def test_overrides_are_respected(self):
        info = qc.limits("arabic", {"max_seconds": 5, "cps": 14})
        self.assertEqual(info["max_seconds"], 5.0)
        self.assertEqual(info["cps"], 14.0)


class TestSplitting(unittest.TestCase):
    def test_a_long_card_is_split_at_punctuation(self):
        rows = [[0.0, 12.0, "هذا كلام طويل جدا في كارت واحد، ويحتاج يتقسم على أكتر من كارت "
                            "عشان القراءة تبقى مريحة"]]
        fixed, report = qc.fix(rows, "arabic")
        self.assertGreater(len(fixed), 1)
        self.assertTrue(any(row["action"] == "split" for row in report))

    def test_no_words_are_lost(self):
        original = ("هذا كلام طويل جدا في كارت واحد، ويحتاج يتقسم على أكتر من كارت "
                    "عشان القراءة تبقى مريحة")
        fixed, _report = qc.fix([[0.0, 12.0, original]], "arabic")
        self.assertEqual(plain(" ".join(texts(fixed))), plain(original))

    def test_no_card_is_longer_than_the_limit(self):
        rows = [[0.0, 20.0, " ".join(["كلمة"] * 40)]]
        fixed, _report = qc.fix(rows, "arabic")
        for start, end, text in fixed:
            self.assertLessEqual(end - start, 7.01)
            self.assertLessEqual(text.count("\n") + 1, 2)

    def test_a_short_card_is_not_split(self):
        rows = [[0.0, 2.0, "أهلا بيك"]]
        fixed, report = qc.fix(rows, "arabic")
        self.assertEqual(len(fixed), 1)
        self.assertEqual(report[0]["action"], "kept")


class TestTiming(unittest.TestCase):
    def test_cards_never_overlap(self):
        rows = [[0.0, 5.0, "أول كارت طويل شوية في المدة"],
                [0.5, 6.0, "تاني كارت بيبدأ قبل ما الأول يخلص"],
                [6.2, 9.0, "تالت كارت"]]
        fixed, _report = qc.fix(rows, "arabic")
        previous_end = -1.0
        for start, end, _text in fixed:
            self.assertGreaterEqual(start, previous_end - 0.001)
            previous_end = end

    def test_a_too_short_card_gets_the_minimum_time(self):
        rows = [[0.0, 0.2, "أهلا"], [5.0, 8.0, "كلام بعديه بفترة"]]
        fixed, report = qc.fix(rows, "arabic")
        self.assertGreaterEqual(fixed[0][1] - fixed[0][0], 0.79)
        self.assertIn("short", report[0]["problems"])

    def test_a_split_card_never_ends_after_its_own_span(self):
        """الكارت اللي بيتقسّم ما بيتمدّدش: التمديد كان بيخلي آخر جزء يتقصّ ويخفي كلام."""
        rows = [[0.0, 2.4, "هذا كلام طويل جدا في كارت واحد، ويحتاج يتقسم على أكتر من كارت عشان القراءة"],
                [2.5, 5.0, "كلام تاني"]]
        fixed, _report = qc.fix(rows, "arabic")
        last = max(end for start, end, text in fixed if end <= 2.4 + 0.001)
        self.assertLessEqual(last, 2.4 + 0.001)

    def test_no_degenerate_cards(self):
        rows = [[0.0, 0.6, "كلمة كلمة كلمة كلمة كلمة كلمة كلمة كلمة كلمة"],
                [0.7, 0.8, "أهلا"]]
        fixed, _report = qc.fix(rows, "arabic")
        for start, end, _text in fixed:
            self.assertGreater(end - start, 0.05)

    def test_report_matches_the_final_timings(self):
        rows = [[0.0, 0.2, "أهلا"], [0.5, 3.0, "كلام بعديه"]]
        fixed, report = qc.fix(rows, "arabic")
        for row, card in zip([r for r in report if r["action"] != "dropped"], fixed):
            self.assertAlmostEqual(row["start"], round(card[0], 3), places=2)
            self.assertAlmostEqual(row["end"], round(card[1], 3), places=2)


class TestReport(unittest.TestCase):
    def test_csv_has_a_header_and_one_row_per_card(self):
        rows = [[0.0, 12.0, "هذا كلام طويل جدا في كارت واحد، ويحتاج يتقسم على كتر من كارت"],
                [13.0, 15.0, "قصير"]]
        _fixed, report = qc.fix(rows, "arabic")
        handle = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
        handle.close()
        try:
            qc.write_report(handle.name, report)
            with open(handle.name, encoding="utf-8-sig") as opened:
                lines = [line for line in opened.read().splitlines() if line.strip()]
            self.assertEqual(lines[0].split(","), qc.FIELDS)
            self.assertEqual(len(lines) - 1, len(report))
        finally:
            os.unlink(handle.name)

    def test_stats_counts_the_actions(self):
        rows = [[0.0, 12.0, "هذا كلام طويل جدا في كارت واحد، ويحتاج يتقسم على أكتر من كارت"],
                [13.0, 15.0, "قصير"]]
        _fixed, report = qc.fix(rows, "arabic")
        summary = qc.stats(report)
        self.assertEqual(summary["cards"], len(report))
        self.assertGreaterEqual(summary["split"], 1)
        self.assertGreaterEqual(summary["changed"], 1)

    def test_check_does_not_change_the_rows(self):
        rows = [[0.0, 12.0, "هذا كلام طويل جدا في كارت واحد، ويحتاج يتقسم على أكتر من كارت"]]
        before = [list(row) for row in rows]
        qc.check(rows, "arabic")
        self.assertEqual(rows, before)


class TestModelByLanguage(unittest.TestCase):
    def test_a_known_language_picks_medium_when_it_is_on_the_pc(self):
        self.assertEqual(qc.model_for_language("ar", "small", lambda _m: True), "medium")

    def test_nothing_is_downloaded_behind_the_user(self):
        self.assertEqual(qc.model_for_language("ar", "small", lambda _m: False), "small")

    def test_an_explicit_choice_is_respected(self):
        self.assertEqual(qc.model_for_language("ar", "large", lambda _m: True), "large")
        self.assertEqual(qc.model_for_language("ar", "medium", lambda _m: True), "medium")

    def test_unknown_languages_keep_the_current_model(self):
        self.assertEqual(qc.model_for_language("en", "small", lambda _m: True), "small")
        self.assertEqual(qc.model_for_language("auto", "small", lambda _m: True), "small")
        self.assertEqual(qc.model_for_language("", "small", lambda _m: True), "small")


if __name__ == "__main__":
    unittest.main(verbosity=2)
