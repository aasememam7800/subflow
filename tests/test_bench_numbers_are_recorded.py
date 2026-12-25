# -*- coding: utf-8 -*-
"""كل رقم في جدول الترجمة أو في نص بيدّعي قياس، لازم يكون في ملف نتيجة.

العيب اللي الملف ده اتكتب عشانه (issue #391): جملتين في الشجرة قالوا إن
Hy-MT3 اتقاس وإنه أحسن من Argos، ومفيش تشغيل واحد بيرجع لأي رقم منهم -
`table.md` كان بيسيب Hy-MT3 «unmeasured» في الاتجاهين، و`metrics.json` مالوش
نتيجة ليه، وتعليق في كود الشحن كان بيقول رقم ليه علاقة بـFLORES-200 ومكانش
موجود في أي تشغيل. اللي بيقرا التوصية أو التعليق كان بيختار محرك على رقم
مش موجود.

الحارس هنا مش بيمنع القياس، بيمنع الرقم اللي بيدّعي قياس من غير مصدر:

- `table.md` و`README.md` لازم يكونوا بالظبط اللي `table.py` بيطلعه من
  `results/*.json`، فأي رقم مكتوب بالإيد أو جدول ماتعملّوش تحديث بيفشل.
- كل نتيجة في `metrics.json` لازم تقول عدد الـthreads بتاعها أو تقول إنه
  مش متسجل، لأن رقم من غير الجهاز اللي طلعه مش رقم بيتقارن.
- أي `BLEU <n>` أو `chrF2 <n>` في `results/recommendation.md`، وأي كسر عشري
  في تعليق في `translate.py` بيتكلم عن قياس، لازم قيمته تكون موجودة في
  `results/*.json`.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(HERE, "bench", "mt")
RESULTS = os.path.join(BENCH, "results")
TABLE = os.path.join(BENCH, "table.py")

# A score as the documents write it: the metric, then the number.
SCORE = re.compile(r"(?:BLEU|chrF2\+\+|chrF2|chrF)\s+(\d+\.\d+)")
# A decimal that is not part of a version string ("2.6.0") and not a percentage.
DECIMAL = re.compile(r"(?<![\d.])\d+\.\d+(?![\d.])")
# A comment that talks about a measurement is allowed to quote only measured numbers.
MEASURED = ("FLORES", "BLEU", "chrF", "قياس")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def generate(out):
    """Run the real generator, the way the README tells a person to run it."""
    done = subprocess.run([sys.executable, TABLE, "--results", RESULTS, "--out", out],
                          cwd=BENCH, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode != 0:
        raise AssertionError("table.py failed: %s" % done.stderr.decode("utf-8", "replace"))
    return read(out)


def numbers_in_the_results():
    """Every number any results file records, as text, for the prose to cite."""
    found = set()

    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, float):
            found.add("%.2f" % value)
            found.add("%g" % value)
        elif isinstance(value, int) and not isinstance(value, bool):
            found.add(str(value))

    for name in sorted(os.listdir(RESULTS)):
        if name.endswith(".json"):
            walk(json.loads(read(os.path.join(RESULTS, name))))
    return found


def comment_blocks(source):
    """Runs of consecutive comment lines, which is how a note in this file is written."""
    block = []
    for line in source.splitlines():
        if line.strip().startswith("#"):
            block.append(line)
        elif block:
            yield "\n".join(block)
            block = []
    if block:
        yield "\n".join(block)


class TheTablesAreGeneratedNotTyped(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="bench-table-")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_the_committed_table_is_what_the_generator_prints(self):
        generated = generate(os.path.join(self.folder, "table.md"))
        self.assertEqual(generated, read(os.path.join(RESULTS, "table.md")),
                         "results/table.md is not what table.py prints: a number in it "
                         "was typed by hand, or the table was not regenerated")

    def test_the_readme_carries_the_table_the_generator_prints(self):
        generated = generate(os.path.join(self.folder, "table.md"))
        body = read(os.path.join(BENCH, "README.md"))
        self.assertIn("### Table 1", body, "the README has no table to compare")
        self.assertIn("## Online engines", body, "the README's table region has no end")
        region = body[body.index("### Table 1"):body.index("## Online engines")]
        self.assertEqual(generated.rstrip("\n"), region.rstrip("\n"),
                         "bench/mt/README.md carries a table table.py does not print")


class EveryScoreSaysWhatItWasRunOn(unittest.TestCase):
    def setUp(self):
        self.metrics = json.loads(read(os.path.join(RESULTS, "metrics.json")))

    def test_every_entry_states_its_thread_count_or_that_it_does_not(self):
        for name, entry in sorted(self.metrics.items()):
            self.assertIn("threads", entry,
                          "%s records a score without saying how many threads it ran "
                          "on, and the same engine at another thread count measures "
                          "differently" % name)

    def test_every_entry_names_its_engine_pair_and_line_count(self):
        for name, entry in sorted(self.metrics.items()):
            for field in ("engine", "pair", "lines", "bleu", "chrf"):
                self.assertIn(field, entry, "%s has no %r" % (name, field))
            self.assertGreater(entry["lines"], 0,
                               "%s records a score over no lines" % name)


class AQuotedScoreExistsInTheResults(unittest.TestCase):
    def setUp(self):
        self.allowed = numbers_in_the_results()

    def test_the_recommendation_only_quotes_scores_it_can_cite(self):
        path = os.path.join(RESULTS, "recommendation.md")
        quoted = SCORE.findall(read(path))
        self.assertTrue(quoted, "the recommendation quotes no score at all")
        for number in quoted:
            self.assertIn(number, self.allowed,
                          "results/recommendation.md quotes a score of %s that no file "
                          "in results/ records" % number)

    def test_a_comment_about_a_measurement_quotes_only_measured_numbers(self):
        blocks = [block for block in comment_blocks(read(os.path.join(HERE, "translate.py")))
                  if any(word in block for word in MEASURED)]
        self.assertTrue(blocks, "no comment in translate.py talks about a measurement")
        for block in blocks:
            for number in DECIMAL.findall(block):
                self.assertIn(number, self.allowed,
                              "translate.py quotes %s in a comment about a measurement, "
                              "and no file in results/ records that number" % number)


if __name__ == "__main__":
    unittest.main()
