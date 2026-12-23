# -*- coding: utf-8 -*-
"""الاكتشاف ما بيتغيّرش بالـcwd اللي الأداة اتشغّلت منه.

`tools/discovery_parity.py` كان بيقارن من الـcwd الحالي، فملف في tests/ بيقرا
مسار نسبي وقت الاستيراد كان بيتحلّ من الفولدر اللي حد شغّل منه الأداة: من الجذر
بيتلاقى، ومن فولدر تاني الاستيراد بيفشل. النتيجة كانت بتتغيّر بالطريقة اللي
اتشغّلت بيها الأداة، مش باللي بتقيسه.

الأداة بقالها `--root` وبتحوّل الـcwd ليه قبل أي استيراد. الاختبار بيشغّلها
مرتين على نفس الجذر من فولدرين مختلفين وبيطلب نفس المخرجات بالظبط، وبيسأل عن
جذر مش موجود فيفشل بالاسم بدل ما يكمل من فولدر تاني.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "discovery_parity.py")


def run(cwd, root):
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.join(tempfile.gettempdir(), "stub"), ROOT, os.path.join(ROOT, "tests")])
    env["QT_QPA_PLATFORM"] = "offscreen"
    return subprocess.run([sys.executable, TOOL, "--root", root],
                          cwd=cwd, capture_output=True, text=True, env=env, timeout=600)


class TheWorkingDirectory(unittest.TestCase):
    def test_two_working_directories_give_the_same_answer(self):
        elsewhere = tempfile.mkdtemp()
        here = run(ROOT, ROOT)
        there = run(elsewhere, ROOT)
        self.assertNotIn("cannot work from", here.stdout + there.stdout)
        self.assertEqual(here.stdout, there.stdout,
                         "the tool answers differently depending on where it was run")
        self.assertEqual(here.returncode, there.returncode)

    def test_the_root_it_used_is_named(self):
        finished = run(tempfile.mkdtemp(), ROOT)
        self.assertIn("root %s (cwd normalised to it)" % os.path.realpath(ROOT),
                      finished.stdout)

    def test_a_root_that_is_not_there_fails_by_name(self):
        missing = os.path.join(tempfile.mkdtemp(), "nope")
        finished = run(ROOT, missing)
        self.assertEqual(finished.returncode, 1)
        self.assertIn("cannot work from", finished.stdout)
        self.assertIn("nope", finished.stdout)


if __name__ == "__main__":
    unittest.main()


def _fixture_tree():
    """جذر مؤقت فيه اختبار بيقرا ملف نسبي وقت الاستيراد.

    الشجرة الحقيقية مفيهاش ملف بالشكل ده، فمقارنة تشغيلين على الجذر الحقيقي
    بتفضل متطابقة حتى لو الأداة مبقتش تحوّل الـcwd: مفيش حاجة في الشجرة
    بتتأثر بالـcwd أصلًا. الفيكستشر ده هو الحاجة الوحيدة اللي بتفرّق.
    """
    base = tempfile.mkdtemp(prefix="parity-cwd-tree-")
    os.makedirs(os.path.join(base, "tests"))
    os.makedirs(os.path.join(base, "data"))
    with open(os.path.join(base, "data", "values.txt"), "w", encoding="utf-8") as handle:
        handle.write("42\n")
    with open(os.path.join(base, "tests", "test_relative.py"), "w",
              encoding="utf-8") as handle:
        handle.write(
            "import pathlib\n\n"
            "_ = pathlib.Path('data/values.txt').read_text(encoding='utf-8')\n\n\n"
            "def test_reads_a_relative_file():\n    assert _\n")
    return base


class AModuleThatReadsARelativePath(unittest.TestCase):
    """الملف اللي بيقرا مسار نسبي وقت الاستيراد لازم يتلاقى من أي فولدر.

    من غير تحويل الـcwd، الاستيراد بيتحلّ من الفولدر اللي الأداة اتشغّلت منه:
    من جذر الفيكستشر بيتلاقى، ومن فولدر تاني بيفشل وبيتسجل «مش متحقق» —
    يعني الإجابة بتتغيّر بالطريقة اللي الأداة اتشغّلت بيها.
    """

    def test_the_same_root_answers_the_same_from_two_directories(self):
        fixture = _fixture_tree()
        here = run(fixture, fixture)
        there = run(tempfile.mkdtemp(prefix="parity-cwd-elsewhere-"), fixture)
        self.assertNotIn("not executed", here.stdout,
                         "the fixture module did not even run from its own root")
        self.assertEqual(here.stdout, there.stdout,
                         "the answer changed with the directory the tool was run from")
        self.assertEqual(here.returncode, there.returncode)
