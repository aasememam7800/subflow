# -*- coding: utf-8 -*-
"""بوّابة الرموز: النطاق الصح، والغياب اللي جاي من main مش ضياع.

الحكاية اللي البوّابة اتعملت عشانها لسه هي الحكاية: دمج ضيّع اسم الفرع ضافه
(`set_key_state`) والنتيجة ما كانش فيها، ومفيش حاجة قالت. الاختبار الأول هنا
بيمسكها.

والحكاية اللي كسرت البوّابة في #143: الدمج اللي بينزّل غياب main — main شال
اسم قبل الدمج، والفرع لسه شايله، فالدمج بينزل نسخة main. البوّابة القديمة
عدّت ده ضياع، وطلّعت ٣٠ صف منهم ٢٩ من دمجات main نفسها لأن نقطة البداية
(`--since`) كانت بتحل محل `--base` بدل ما تحجب اللي قبلها.

الاختبارات دي بتمسك الاتنين في نفس الوقت: الغياب الحقيقي يتقال، والموروث
ما يتقالش، ودمجات main ما تتحسبش دمجات فرع، وسطر النتيجة يسمّي الرموز
ويعدّهم.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))

import merge_symbols  # noqa: E402


def _git(repo, *args):
    out = subprocess.run(["git", "-C", repo] + list(args), capture_output=True,
                         text=True, encoding="utf-8", errors="replace")
    assert out.returncode == 0, "git %s: %s" % (" ".join(args), out.stderr)
    return out.stdout.strip()


def _new_repo(tmp):
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(repo, "config", "user.name", "merge-symbols test")
    _git(repo, "config", "user.email", "merge-symbols@example.invalid")
    _git(repo, "config", "commit.gpgsign", "false")
    return repo


def _write(repo, name, text):
    path = os.path.join(repo, name)
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _merge_resolving(repo, other, path, text, message="merge"):
    """دمج حقيقي، والنتيجة بنكتبها بإيدينا — عشان نعمل الدمج اللي بيضيّع اسم."""
    subprocess.run(["git", "-C", repo, "merge", "--no-commit", "--no-ff", other],
                   capture_output=True, text=True)
    _write(repo, path, text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


ENGINE = ("KEY_STATE = {}\n\n\ndef engine_blocker():\n    return None\n")
ENGINE_WITH_WRITER = ENGINE + "\n\ndef set_key_state(state):\n    KEY_STATE.update(state)\n"


def _lost_writer_repo():
    """دمج على main ضيّع الكاتب اللي الفرع ضافه: الغياب الحقيقي."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "engine.py", ENGINE)
    _commit(repo, "fork")
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "engine.py", ENGINE_WITH_WRITER)
    _commit(repo, "feature adds the writer")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "CHANGES-M1.md", "main moved\n")
    main_tip = _commit(repo, "main moved")
    merge = _merge_resolving(repo, "feature", "engine.py", ENGINE)
    return repo, main_tip, merge


def test_a_name_one_parent_had_and_the_merge_dropped_is_reported():
    repo, main_tip, merge = _lost_writer_repo()
    losses = merge_symbols.find_losses(repo, main_tip, merge)
    assert ("engine.py", "set_key_state", merge) in losses, losses
    assert [item[1] for item in losses] == ["set_key_state"], losses


def test_the_scope_is_the_base_and_not_the_watermark():
    """الدمج اللي على main مش دمج فرع، حتى لو نقطة البداية قبله."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", "def x1():\n    return 1\n\n\ndef keep():\n    return 2\n")
    fork = _commit(repo, "fork")
    # فرع شال x1، وmain دمجته وضيّعته: غياب على تاريخ main نفسه
    _git(repo, "checkout", "-q", "-b", "gone")
    _write(repo, "lib.py", "def keep():\n    return 2\n")
    _commit(repo, "gone drops x1")
    _git(repo, "checkout", "-q", "main")
    on_main = _merge_resolving(repo, "gone", "lib.py", "def keep():\n    return 2\n",
                               "main merges gone")
    # فرع تاني اتفرّع قبل كده، ضاف y1، ونزّل main
    _git(repo, "checkout", "-q", "-b", "feature", fork)
    _write(repo, "lib.py", "def x1():\n    return 1\n\n\ndef keep():\n    return 2\n\n\ndef y1():\n    return 3\n")
    _commit(repo, "feature adds y1")
    head = _merge_resolving(repo, "main", "lib.py",
                            "def keep():\n    return 2\n\n\ndef y1():\n    return 3\n",
                            "feature takes main's deletion")

    # النطاق الصح: من main، فدمج main ما بيتحسبش
    assert merge_symbols.merge_commits(repo, on_main, head) == [head]
    assert merge_symbols.merge_commits(repo, on_main, head, fork) == [head]
    assert merge_symbols.find_losses(repo, on_main, head) == []
    assert merge_symbols.find_losses(repo, on_main, head, fork) == []

    # والنطاق القديم (نقطة البداية بدل main) كان بيعدّ دمج main دمج فرع،
    # وبكده بيعدّ نفس الاسم مرتين: مرة في دمج main ومرة في دمج الفرع اللي
    # نزّل نفس الغياب.
    assert on_main in merge_symbols.merge_commits(repo, fork, head)
    old = merge_symbols.find_losses(repo, fork, head)
    assert {item[1] for item in old} == {"x1"}, old
    assert len(old) == 2, old

    # ونفس الحاجة من `main` نفسه: نقطة البداية بتحجب، مش بتحل محل --base
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", on_main,
                                   "--head", head, "--since", fork])
    text = out.getvalue()
    assert code == 0, text
    assert "1 of 1 merge(s)" in text, text
    assert "result: OK" in text, text


def test_a_name_the_base_side_deleted_before_the_merge_is_not_reported():
    """إعادة الرصف اللي بتنزّل غياب main: مش ضياع."""
    repo = _new_repo(tempfile.mkdtemp())
    window = ("SETTINGS_MIN_H = 480\nSETTINGS_MIN_W = 640\n\n\ndef build():\n    return None\n")
    _write(repo, "subflow_qt/window.py", window)
    fork = _commit(repo, "fork")
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "subflow_qt/window.py",
           window + "\n\ndef new_thing():\n    return 1\n")
    _commit(repo, "feature adds new_thing")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "subflow_qt/window.py", "def build():\n    return None\n")
    main_tip = _commit(repo, "main drops both constants")
    _git(repo, "checkout", "-q", "feature")
    merge = _merge_resolving(repo, "main", "subflow_qt/window.py",
                             "def build():\n    return None\n\n\ndef new_thing():\n    return 1\n",
                             "feature restacks on main")

    assert merge_symbols.find_losses(repo, main_tip, merge) == []
    # ونفس الدمج بيتقال لو main ما كانش شاله: الغياب اللي جاي من الفرع
    # ما بيتغطّاش، الغياب اللي جاي من main هو اللي بيتغطّى.
    without = _new_repo(tempfile.mkdtemp())
    _write(without, "subflow_qt/window.py", window)
    _commit(without, "fork")
    _git(without, "checkout", "-q", "-b", "feature")
    _write(without, "subflow_qt/window.py",
           window + "\n\ndef new_thing():\n    return 1\n")
    _commit(without, "feature adds new_thing")
    _git(without, "checkout", "-q", "main")
    _write(without, "README.txt", "main moved, the constants stay\n")
    without_tip = _commit(without, "main moved")
    dropped = _merge_resolving(without, "feature", "subflow_qt/window.py",
                               "def build():\n    return None\n\n\ndef new_thing():\n    return 1\n",
                               "merge drops both constants")
    reported = [(module, name) for module, name, _ in
                merge_symbols.find_losses(without, without_tip, dropped)]
    assert reported == [("subflow_qt/window.py", "SETTINGS_MIN_H"),
                        ("subflow_qt/window.py", "SETTINGS_MIN_W")], reported
    assert fork


def test_a_name_main_still_has_is_reported_even_though_it_is_old():
    """القاعدة ما بتحميش غياب حقيقي: main لسه شايل الاسم والدمج شاله."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "m.py", "def shared():\n    return 1\n")
    _commit(repo, "fork")
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "m.py", "def other():\n    return 2\n")
    _commit(repo, "feature drops shared")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "README.txt", "main moved\n")
    main_tip = _commit(repo, "main moved")
    merge = _merge_resolving(repo, "feature", "m.py", "def other():\n    return 2\n")
    losses = merge_symbols.find_losses(repo, main_tip, merge)
    assert ("m.py", "shared", merge) in losses, losses


def test_the_result_line_names_the_symbols_and_counts_them():
    repo, main_tip, merge = _lost_writer_repo()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", main_tip,
                                   "--head", merge])
    text = out.getvalue()
    assert code == 1, text
    assert "scope: 1 merge(s) in" in text, text
    assert "1 symbol(s) lost across 1 merge(s), 1 occurrence(s)" in text, text
    assert "engine.py:set_key_state" in text, text
    assert "LOST  engine.py:set_key_state" in text, text


def test_the_watermark_hides_older_merges_and_says_so():
    repo, main_tip, merge = _lost_writer_repo()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", main_tip,
                                   "--head", merge, "--since", merge])
    text = out.getvalue()
    assert code == 0, text
    assert "0 of 1 merge(s)" in text, text
    assert "1 at or before the watermark" in text, text
    # نقطة البداية مش في تاريخ main: النطاق اللي كان زمان بيتحسب كان مختلف
    assert "warning: the watermark" in text, text


def test_a_watermark_that_is_not_in_the_clone_still_fails():
    repo, main_tip, merge = _lost_writer_repo()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", main_tip,
                                   "--head", merge, "--since", "0123456789abcdef"])
    text = out.getvalue()
    assert code == 1, text
    assert "not in this clone" in text, text

def _two_branches_repo():
    """دمج فرعين في بعض، وmain مش أب فيه: الحالة اللي البوّابة ما تعرفش تحكم فيها."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n")
    fork = _commit(repo, "fork")
    _git(repo, "checkout", "-q", "-b", "one", fork)
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n"
                          "\n\ndef one():\n    return 3\n")
    _commit(repo, "one adds one()")
    _git(repo, "checkout", "-q", "-b", "two", fork)
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef two():\n    return 4\n")
    _commit(repo, "two drops beta and adds two()")
    _git(repo, "checkout", "-q", "one")
    head = _merge_resolving(repo, "two", "lib.py",
                            "def alpha():\n    return 1\n\n\ndef one():\n    return 3\n"
                            "\n\ndef two():\n    return 4\n",
                            "one merges two, dropping beta")
    return repo, fork, head


def test_a_merge_with_no_parent_on_the_base_is_refused_not_judged():
    """--base مش أب في الدمج: البوّابة بتقول إنها مش عارفة، وبتمتنع."""
    repo, fork, head = _two_branches_repo()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", fork, "--head", head])
    text = out.getvalue()
    assert code == 1, text
    assert "blind %s" % head[:7] in text, text
    assert "no parent in the history of --base" in text, text
    assert "LOST" not in text, text


def test_the_same_merge_is_judged_once_the_base_names_the_side_that_dropped_it():
    """نفس الدمج، والـbase هو الأب اللي شال الاسم: الغياب موروث ومش بيتقال."""
    repo, fork, head = _two_branches_repo()
    dropping = _git(repo, "rev-parse", "%s^2" % head)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", dropping, "--head", head])
    text = out.getvalue()
    assert code == 0, text
    assert "result: OK" in text, text
    assert "blind" not in text, text

def _ci_shape_repo(order="branch-first"):
    """الدمج اللي بيحصل فعلًا في CI: main مشى بعد نقطة التفرّع، والفرع دمج main.

    main عنده M1 (شال beta) وM2 بعده، والفرع دمج M1. الـbase في CI هو tip
    origin/main، يعني M2 - أحدث من الأب اللي في الدمج. `order` بيحدد مين الأب
    الأول في الدمج، عشان الحارس ما يعتمدش على الترتيب.
    """
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n")
    fork = _commit(repo, "fork")
    _git(repo, "checkout", "-q", "-b", "feature", fork)
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n"
                          "\n\ndef delta():\n    return 4\n")
    _commit(repo, "feature adds delta()")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef gamma():\n    return 3\n")
    m1 = _commit(repo, "main drops beta and adds gamma()")
    _write(repo, "README.txt", "main moved on\n")
    m2 = _commit(repo, "main moves on")

    resolved = "def alpha():\n    return 1\n\n\ndef gamma():\n    return 3\n\n\ndef delta():\n    return 4\n"
    if order == "main-first":
        # الدمج اتعمل على M1: الأب الأول هو main، والتاني هو الفرع
        _git(repo, "checkout", "-q", m1)
        head = _merge_resolving(repo, "feature", "lib.py", resolved, "main merges feature")
    else:
        # الدمج اتعمل على الفرع: الأب الأول هو الفرع، والتاني هو main
        _git(repo, "checkout", "-q", "feature")
        head = _merge_resolving(repo, m1, "lib.py", resolved, "feature merges main")
    return repo, fork, m1, m2, head


def _run(repo, base, head):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", base, "--head", head])
    return code, out.getvalue()


def test_a_parent_that_is_exactly_the_base_is_attributed():
    """الأب اللي في الدمج هو الـbase نفسه: الدمج بيتحكم فيه، والغياب الموروث ما بيتقالش."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    code, text = _run(repo, m1, head)
    assert code == 0, text
    assert "blind" not in text, text
    assert "result: OK" in text, text


def test_a_parent_that_is_an_ancestor_of_a_newer_base_is_attributed():
    """شكل CI: الـbase هو tip origin/main، أحدث من الأب اللي في الدمج."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    code, text = _run(repo, m2, head)
    assert code == 0, text
    assert "blind" not in text, text
    assert "result: OK" in text, text


def test_the_guard_does_not_depend_on_the_parent_order():
    """الفرع هو الأب الأول وmain هو التاني: الحارس بيتحكم، مش بيعمى.

    الترتيب ده هو اللي بيمسك أي تنفيذ بيفترض إن الأب الأول هو main.
    """
    repo, fork, m1, m2, head = _ci_shape_repo()
    code, text = _run(repo, m2, head)
    assert code == 0, text
    assert "blind" not in text, text
    assert "result: OK" in text, text
    assert _git(repo, "rev-parse", "%s^2" % head) == m1, \
        "the main-side parent is not the second one in this fixture"


def test_the_guard_also_works_when_main_is_the_first_parent():
    """main هو الأب الأول: نفس الحكم، فالترتيب مش اللي بيقرر."""
    repo, fork, m1, m2, head = _ci_shape_repo(order="main-first")
    code, text = _run(repo, m2, head)
    assert code == 0, text
    assert "blind" not in text, text
    assert "result: OK" in text, text
    assert _git(repo, "rev-parse", "%s^1" % head) == m1, \
        "the main-side parent is not the first one in this fixture"


def test_a_blind_merge_names_its_sha_and_both_parents_and_says_nothing_else():
    """مفيش أب في تاريخ الـbase: بيتسمّى الدمج وأبواه، ومفيش LOST ولا OK."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    code, text = _run(repo, fork, head)
    first = _git(repo, "rev-parse", "%s^1" % head)
    second = _git(repo, "rev-parse", "%s^2" % head)
    assert code == 1, text
    assert "blind %s" % head[:7] in text, text
    assert first[:7] in text and second[:7] in text, text
    assert "--base" in text and "narrow the range" in text, text
    assert "LOST" not in text, text
    assert "result: OK" not in text, text
