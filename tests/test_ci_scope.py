# -*- coding: utf-8 -*-
"""تغيير توثيق بس مش محتاج ١١ دقيقة CI، والبوابة ما تتكسرش بسببه.

المراجعة المستقلة: مفيش path filter ولا concurrency في build-windows.yml،
فتعديل في ملف markdown بيشغّل static وأربع شظايا وbuild وparity (كوميت
1a39fc3 عمل كده لتغيير توثيق).

الحل مش `on.pull_request.paths`: ستة من السبعة المطلوبة في الـruleset
بيجوا من الـworkflow ده، وworkflow ما اشتغلش = checks "Expected" للأبد.
والحل كمان مش `if` على مستوى الوظيفة: GitHub بيبلّغ الوظيفة المتخطية
"Success"، فوظيفة اتخطّت بسبب فشل وظيفة قبلها بتبقى أخضر كدب.

الاختبارات دي بتمسك التلاتة: القرار نفسه، وشكله في الـworkflow، وإن
الخطوات الثقيلة هي اللي بتتخطى مش الوظائف.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import ci_scope  # noqa: E402

WORKFLOW = os.path.join(HERE, ".github", "workflows", "build-windows.yml")
JOBS = ("static", "tests", "build")
# الـworkflows اللي بتلغي التشغيل الأقدم على نفس الـPR.
# verdict-gate.yml مش هنا: ده بيلغي بشكل مطلق عن قصد، ومجموعته مفتاحها نوع
# الحدث كمان، فمش من الشكل اللي بيتحرس هنا.
PER_PULL_REQUEST_WORKFLOWS = (
    "build-windows.yml",
    "capability-parity.yml",
    "preview-pane.yml",
)


def _read():
    with open(WORKFLOW, "r", encoding="utf-8") as handle:
        return handle.read()


def _read_workflow(name):
    path = os.path.join(HERE, ".github", "workflows", name)
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def _concurrency_block(text):
    """بلوك concurrency على مستوى الملف، أو None لو مفيش."""
    if not re.search(r"^concurrency:", text, re.MULTILINE):
        return None
    return text.split("\nconcurrency:", 1)[1].split("\njobs:", 1)[0]


def _triggers(text):
    """أسماء الأحداث اللي الـworkflow بيشتغل عليها."""
    head = text.split("\njobs:", 1)[0]
    if "\non:" not in head:
        return set()
    block = head.split("\non:", 1)[1]
    return {match.group(1) for match in re.finditer(r"^  ([a-z_]+):\s*$", block, re.MULTILINE)}


def _job_block(text, name):
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.rstrip() == "  %s:" % name:
            start = index
            break
    assert start is not None, "no %s job" % name
    block = []
    for line in lines[start + 1:]:
        if re.match(r"^  [A-Za-z_][\w-]*:\s*$", line):
            break
        block.append(line)
    return "\n".join(block)


def _steps(block):
    """الخطوات كقطع منفصلة: كل واحدة من `- name:` لحد اللي بعدها."""
    parts = re.split(r"\n(?=      - )", block)
    return [part for part in parts if part.lstrip().startswith("- ")]


# ---------- القرار نفسه ----------

def test_documentation_only_is_skipped():
    assert ci_scope.classify(["docs/parity-mapping.md", "README.md",
                              "CHANGES-M1.md", "CONFLICTS.md", "DECISIONS.md",
                              "README_BUILD.md"])
    assert ci_scope.classify(["docs/test-harness-notes.md"])
    assert ci_scope.classify(["docs/capabilities/export-burn.md"])


def test_paths_a_guard_reads_are_code_not_documentation():
    """القايمة بيضاء: اللي `check_release.py` بيقراه مش توثيق.

    `licenses/*.txt` و`licenses/README.md` و`THIRD_PARTY_LICENSES.md`
    و`UNIFIED.md` كلهم مدخلات بوابة الترخيص اللي بتشتغل في static. لما
    كانوا بيتصنّفوا توثيق، تعديل فيهم كان بيتخطى static — يعني البوابة
    ما بتشتغلش والـPR بيعدّي أخضر.
    """
    for path in ("licenses/GPL-3.0.txt", "licenses/LGPL-3.0.txt",
                 "licenses/Apache-2.0.txt", "licenses/README.md",
                 "THIRD_PARTY_LICENSES.md", "UNIFIED.md"):
        assert not ci_scope.is_documentation(path), path
        assert not ci_scope.classify([path]), path
    # وأي markdown جديد في الجذر بيتعامل ككود، مش توثيق بالاسم.
    assert not ci_scope.classify(["NEW_NOTES.md"])
    assert not ci_scope.classify(["docs/recurring-errors.json"])


def test_any_code_file_runs_everything():
    assert not ci_scope.classify(["docs/notes.md", "engine.py"])
    assert not ci_scope.classify(["subflow_qt/window.py"])
    assert not ci_scope.classify([".github/workflows/build-windows.yml"])
    assert not ci_scope.classify(["tools/test_baseline.json"])
    assert not ci_scope.classify(["requirements.txt"])


def test_markdown_that_is_test_data_is_not_documentation():
    """tests/ وe2e/ فيهم markdown بيخص الاختبارات، مش توثيق للمستخدم."""
    assert not ci_scope.classify(["tests/asr-no-speech.md"])
    assert not ci_scope.classify(["e2e/CREDITS.md"])


def test_an_empty_change_runs_everything():
    """diff فاضي معناه مش عارفين، مش «مفيش كود اتغيّر»."""
    assert not ci_scope.classify([])
    assert not ci_scope.classify(["", "  "])


def test_no_base_means_run_everything():
    docs_only, reason = ci_scope.decide("")
    assert docs_only is False and "everything" in reason


def test_the_decision_reads_a_real_diff():
    """git حقيقي: كوميت توثيق بس، وبعده كوميت فيه كود."""
    root = tempfile.mkdtemp()

    def run(*args):
        return subprocess.run(["git"] + list(args), cwd=root, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    run("init", "-q")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "t")
    os.makedirs(os.path.join(root, "docs"))
    with open(os.path.join(root, "docs", "notes.md"), "w", encoding="utf-8") as handle:
        handle.write("first\n")
    run("add", "-A")
    run("commit", "-q", "-m", "first")
    base = run("rev-parse", "HEAD").stdout.strip()

    with open(os.path.join(root, "docs", "notes.md"), "a", encoding="utf-8") as handle:
        handle.write("second\n")
    run("add", "-A")
    run("commit", "-q", "-m", "docs only")
    docs_only, reason = ci_scope.decide(base, cwd=root)
    assert docs_only is True, reason

    with open(os.path.join(root, "engine.py"), "w", encoding="utf-8") as handle:
        handle.write("# code\n")
    run("add", "-A")
    run("commit", "-q", "-m", "code")
    docs_only, reason = ci_scope.decide(base, cwd=root)
    assert docs_only is False, reason


# ---------- شكله في الـworkflow ----------

def test_the_workflow_does_not_filter_on_paths():
    """path filter على الـtrigger بيخلّي الـchecks معلّقة للأبد."""
    text = _read()
    on_block = text.split("\njobs:", 1)[0]
    assert "paths:" not in on_block, "the trigger filters on paths again"
    assert "paths-ignore:" not in on_block, "the trigger filters on paths again"


def test_a_new_commit_cancels_the_old_run_on_the_same_pull_request():
    """كل workflow في المجموعة دي بيلغي التشغيل الأقدم على نفس الـPR.

    وكل واحد لازم يكون في مجموعة باسمه هو: مجموعتين بنفس الاسم بيلغوا بعض.
    والـmerge queue بياخد مجموعة بنفسه، لأن دخول متلغي = checks ضايعة.
    """
    for name in PER_PULL_REQUEST_WORKFLOWS:
        text = _read_workflow(name)
        block = _concurrency_block(text)
        assert block is not None, "%s: no top-level concurrency block" % name
        assert "pull_request.number" in block, (
            "%s: the group is not per pull request" % name)
        group = re.search(r"^\s+group:\s*(.+)$", block, re.MULTILINE)
        assert group, "%s: no group" % name
        value = group.group(1).strip()
        assert value.startswith(name[:-len(".yml")] + "-"), (
            "%s: the group is not namespaced to this workflow, so it would "
            "cancel another workflow's run: %r" % (name, value))
        cancel = re.search(r"cancel-in-progress:\s*(.+)", block)
        assert cancel, "%s: no cancel-in-progress" % name
        assert "pull_request" in cancel.group(1), (
            "%s: cancellation is not limited to pull requests; a cancelled "
            "merge-queue entry loses its checks" % name)
        assert re.sub(r"\s+", "", cancel.group(1)) == (
            "${{github.event_name=='pull_request'}}"), (
            "%s: cancel-in-progress is not the per-pull-request expression, it "
            "is %r: anything else either cancels a merge-queue entry or never "
            "cancels at all" % (name, cancel.group(1).strip()))
        # preview-pane.yml ما بيمشيش على merge_group، فالفرع ده في تعبيره
        # ما بيشتغلش عنده؛ الشرط بيفضل شغال لحظة ما الحدث ده يتضاف له.
        if "merge_group" in _triggers(text):
            assert "merge_group.head_sha" in value, (
                "%s: runs on merge_group, so the group has to separate queue "
                "entries" % name)


def test_every_job_decides_for_itself():
    text = _read()
    for job in JOBS:
        block = _job_block(text, job)
        assert "tools/ci_scope.py" in block, "%s never decides" % job
        assert re.search(r"^\s+id: scope$", block, re.MULTILINE), (
            "%s has no scope step id" % job)


def test_no_job_is_skipped_whole():
    """`if` على مستوى الوظيفة بيتبلّغ "Success" وهو متخطّي — ممنوع هنا."""
    text = _read()
    for job in JOBS:
        block = _job_block(text, job)
        head = block.split("steps:", 1)[0]
        assert not re.search(r"^\s{4}if:", head, re.MULTILINE), (
            "%s is guarded at job level, which GitHub reports as Success when "
            "it is skipped" % job)


def test_every_step_that_reads_the_built_exe_is_skipped_for_a_docs_only_change():
    """A step that consumes the build output must be skipped with the step that makes it.

    The gate on the heavy steps is not enough on its own: a light step that reads
    dist\\Sardoon\\Sardoon.exe runs on a docs-only change, where PyInstaller was
    skipped and the file does not exist, and under shell: pwsh a missing path is a
    terminating error. That turns a documentation-only pull request red - the case
    the workflow comment says these gates exist to keep green. So the rule is about
    who reads the artifact, not about how heavy the step is.
    """
    text = _read()
    steps = _steps(_job_block(text, "build"))
    import brand
    readers = [step for step in steps if "%s.exe" % brand.PRODUCT_NAME in step]
    assert readers, "no step in the build job reads the built exe"
    for step in readers:
        assert "steps.scope.outputs.docs_only" in step, (
            "a step that reads the built exe is not skipped for a docs-only "
            "change:\n%s" % step.strip()[:300])


def test_the_heavy_steps_are_the_ones_skipped():
    text = _read()
    heavy = {
        "static": ["python check_release.py", "python tools/run_tests.py --check-baseline",
                   "python tools/shard_plan.py"],
        "tests": ["tools/run_tests.py --marker", "python -m pip install",
                  "python tools/discovery_parity.py"],
        # The readback is not heavy, and it is here anyway: it reads the exe the
        # PyInstaller step produces, so skipping the producer without skipping the
        # consumer fails a docs-only run on a missing path.
        "build": ["python -m PyInstaller", "End-to-end on the installed app",
                  "tools/version_stamp.py --verify-stamp"],
    }
    for job, markers in heavy.items():
        steps = _steps(_job_block(text, job))
        for marker in markers:
            matches = [step for step in steps if marker in step]
            assert matches, "%s has no step running %r" % (job, marker)
            for step in matches:
                assert "steps.scope.outputs.docs_only" in step, (
                    "the step running %r in %s is not skipped for a docs-only "
                    "change" % (marker, job))
