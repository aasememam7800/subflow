# -*- coding: utf-8 -*-
"""البناء مش مستني الاختبارات، والاختبارات نفسها ما اتشالتش من البوابة.

المراجعة المستقلة: `needs: [static, tests]` في build-windows.yml بيخلي
البناء يستنى أبطأ شظية (حوالي ٥:٣٠ من تشغيل ١١ دقيقة) وهو محتاج الـcheckout
بس. الكومنت اللي كان فوقه بيقول إن ده «سياسة مقصودة»: البناء ما يحصلش غير
لما كل الاختبارات تنجح. السياسة دي مابتضيفش بوابة: السبعة المطلوبة هي اللي
بتمنع الدمج، والبناء الأخضر ما وقفش يوم مكان نتيجة اختبار. والـartifact
المبني مش بينشر من غير تشغيل متعمّد على main بينجح كله (publish-installer).

الاختبارات دي بتمسك الاتجاهين: البناء ما يرجعش يستنى الاختبارات، والاختبارات
ما تتشالش من الـworkflow عشان الوقت يتحسن.
"""
import os
import re
import shutil
import tempfile

import check_release

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(HERE, ".github", "workflows", "build-windows.yml")


def _read():
    with open(WORKFLOW, "r", encoding="utf-8") as handle:
        return handle.read()


def _job_block(text, name):
    """جسم الوظيفة `name` بس: من سطر اسمها لحد الوظيفة اللي بعدها.

    مفيش YAML في المشروع (ولا مكتبة زيادة)، وبنقرا الشكل اللي الـworkflow
    مكتوب بيه فعلًا: أسماء الوظائف على مستويين من المسافة، وكل حاجة تحتها
    أعمق.
    """
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.rstrip() == "  %s:" % name:
            start = index
            break
    assert start is not None, "no %s job in build-windows.yml" % name
    block = []
    for line in lines[start + 1:]:
        if re.match(r"^  [A-Za-z_][\w-]*:\s*$", line):
            break
        block.append(line)
    return "\n".join(block)


def _needs(text, name):
    block = _job_block(text, name)
    match = re.search(r"^\s{4}needs:\s*(.+)$", block, re.MULTILINE)
    assert match, "the %s job has no needs:" % name
    value = match.group(1).strip()
    if value.startswith("["):
        return [item.strip().strip("'\"") for item in value.strip("[]").split(",") if item.strip()]
    return [value.strip("'\"")]


def test_the_build_does_not_wait_for_the_tests():
    needs = _needs(_read(), "build")
    assert "tests" not in needs, (
        "the build waits for the tests again, which serialises a six-minute "
        "build behind the slowest shard")
    assert "static" in needs, "the build no longer waits for the cheap static gate"


def test_the_tests_are_still_part_of_the_pipeline():
    """توفير الوقت مش سبب كافي إن الاختبارات تختفي من التشغيل."""
    text = _read()
    tests = _job_block(text, "tests")
    assert "matrix" in tests and "shard" in tests, "the sharded tests job is gone"
    assert "tools/run_tests.py" in tests, "the tests job no longer runs the suite"
    # نفس الأسماء المطلوبة في الـruleset: tests (shard N of 4).
    assert "name: tests (shard ${{ matrix.shard }} of 4)" in tests, (
        "the shard job name changed, so the required check would never report")


def test_the_build_still_builds_and_runs_the_installed_app():
    """البناء لسه بيعمل اللي بيعمله: يبني، يثبّت، ويفحص المثبّت من أوله لآخره."""
    build = _job_block(_read(), "build")
    assert "pyinstaller" in build.lower(), "the build job no longer runs pyinstaller"
    assert "End-to-end on the installed app" in build, "the installed-app e2e is gone"


def test_the_timings_check_runs_even_when_a_shard_failed():
    """الفحص مايختفيش بالظبط في الحالة اللي موجود عشانها.

    الوظيفة عندها `needs: [tests]`، وGitHub بيتخطّى الوظيفة التابعة لما اللي
    قبلها يفشل أو يتلغى. يعني في الليلة اللي شارد فيها ماقفلش ومالكتبش ملف،
    الفحص كان بيتخطّى بدل ما يفشل - والسطر اللي بيقول الحقيقة كان هو المفقود.
    """
    block = _job_block(_read(), "timings")
    assert re.search(r"^\s{4}if:\s*always\(\)\s*$", block, re.MULTILINE), (
        "the timings job is skippable again: without `if: always()` it is "
        "skipped exactly when a shard failed and wrote no completion file, "
        "which is the one case it exists to catch")


def _root_with(matrix, expect):
    """A copy of the workflow whose matrix and --expect are what the test says."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, ".github", "workflows"))
    text = _read()
    text = re.sub(r"shard: \[[^\]]*\]", "shard: [%s]" % matrix, text, count=1)
    text = re.sub(r"--expect \d+", "--expect %s" % expect, text, count=1)
    with open(os.path.join(root, ".github", "workflows", "build-windows.yml"),
              "w", encoding="utf-8") as handle:
        handle.write(text)
    return root


def test_the_shard_matrix_and_the_timings_job_agree():
    """الرقمين اللي بيتحكموا في عدد الشظايا لازم يكونوا نفس الرقم."""
    assert check_release.shard_count_problems(HERE) == []


def test_a_fifth_shard_without_the_count_fails_and_names_both():
    """شظية خامسة بلا --expect 5: المقارن يستنى شظية ما بتشتغلش."""
    root = _root_with("1, 2, 3, 4, 5", "4")
    try:
        problems = check_release.shard_count_problems(root)
    finally:
        shutil.rmtree(root)
    assert len(problems) == 1, problems
    assert "5 shard(s)" in problems[0], problems[0]
    assert "expect 4" in problems[0], problems[0]
    assert "build-windows.yml line" in problems[0], problems[0]


def test_a_raised_count_without_the_shard_fails():
    """--expect 5 ومصفوفة من أربعة: المقارن يستنى شظية مش موجودة أصلًا."""
    root = _root_with("1, 2, 3, 4", "5")
    try:
        problems = check_release.shard_count_problems(root)
    finally:
        shutil.rmtree(root)
    assert len(problems) == 1, problems
    assert "4 shard(s)" in problems[0], problems[0]
    assert "expect 5" in problems[0], problems[0]
