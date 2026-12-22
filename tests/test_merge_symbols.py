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
import json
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


def _is_sha(text):
    return isinstance(text, str) and len(text) == 40 and all(c in "0123456789abcdef" for c in text)


def _base_ref(repo, base, name="base"):
    """الـbase بقى مرجع، مش sha عريان: بنعمل فرع عند الكوميت ونمرّر اسمه."""
    if not _is_sha(base):
        return base
    _git(repo, "branch", "-f", name, base)
    return name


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
    losses = _losses(repo, main_tip, merge)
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
    _git(repo, "branch", "-f", "trusted-main", on_main)
    assert _losses(repo, on_main, head, trusted="trusted-main") == []
    assert _losses(repo, on_main, head, fork, trusted="trusted-main") == []

    # والنطاق القديم (نقطة البداية بدل main) كان بيعدّ دمج main دمج فرع،
    # وبكده بيعدّ نفس الاسم مرتين: مرة في دمج main ومرة في دمج الفرع اللي
    # نزّل نفس الغياب.
    assert on_main in merge_symbols.merge_commits(repo, fork, head)
    old = _losses(repo, fork, head, trusted="trusted-main")
    assert {item[1] for item in old} == {"x1"}, old
    # الدمج اللي على main والدمج اللي نزّل غيابه بيتقالوا مرة واحدة، مش مرتين:
    # الغياب اللي جاي من ناحية main المثبتة موروث، فمفيش عدّ مزدوج.
    assert len(old) == 1, old

    # ونفس الحاجة من `main` نفسه: نقطة البداية بتحجب، مش بتحل محل --base
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, on_main),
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

    assert _losses(repo, main_tip, merge) == []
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
                _losses(without, without_tip, dropped)]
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
    losses = _losses(repo, main_tip, merge)
    assert ("m.py", "shared", merge) in losses, losses


def test_the_result_line_names_the_symbols_and_counts_them():
    repo, main_tip, merge = _lost_writer_repo()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, main_tip),
                                   "--head", merge])
    text = out.getvalue()
    assert code == 1, text
    assert "scope: 1 merge(s) in" in text, text
    assert "1 symbol(s) lost across 1 merge(s), 1 occurrence(s)" in text, text
    assert "engine.py:set_key_state" in text, text
    assert "LOST  engine.py:set_key_state" in text, text


def test_the_watermark_hides_older_merges_and_says_so():
    """دمج أقدم من النقطة ودمج أحدث: القديم بيتحجب ويتقال، والجديد بيتحكم."""
    repo, m0, m1, m2, head = _serial_history_repo()
    older = _git(repo, "rev-list", "--merges", "--reverse", "main..%s" % head).splitlines()[0]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main",
                                   "--base", _base_ref(repo, m1), "--head", head,
                                   "--since", older])
    text = out.getvalue()
    assert code == 1, text
    assert "1 of 2 merge(s)" in text, text
    assert "1 at or before the watermark" in text, text
    assert "1 judged" in text, text
    assert all(older[:7] not in line for line in text.splitlines()
               if line.startswith("LOST")), text


def test_a_watermark_that_is_not_in_the_clone_still_fails():
    repo, main_tip, merge = _lost_writer_repo()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, main_tip),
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
        _git(repo, "branch", "-f", "trusted-at-the-fork", fork)
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "trusted-at-the-fork",
                                   "--base", _base_ref(repo, fork), "--head", head])
    text = out.getvalue()
    assert code == 1, text
    assert "blind %s" % head[:7] in text, text
    assert "neither is" in text and "first-parent line" in text, text
    assert "LOST" not in text, text


def test_the_same_merge_is_judged_once_the_base_names_the_side_that_dropped_it():
    """نفس الدمج، والـbase هو الأب اللي شال الاسم: الغياب موروث ومش بيتقال."""
    repo, fork, head = _two_branches_repo()
    dropping = _git(repo, "rev-parse", "%s^2" % head)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        _git(repo, "branch", "-f", "trusted-at-the-dropper", dropping)
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "trusted-at-the-dropper",
                                   "--base", _base_ref(repo, dropping), "--head", head])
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


def _losses(repo, base, head, since="", trusted="main"):
    """find_losses بالسقف الجديد: المرجع بيتحل، والخط بيتقرا منه."""
    ref = _base_ref(repo, base)
    _name, base_sha = merge_symbols.resolve_base(repo, ref)
    trusted_name, trusted_sha = merge_symbols.resolve_base(repo, trusted)
    line = merge_symbols.first_parent_line(repo, trusted_name)
    return merge_symbols.find_losses(repo, base_sha, trusted_sha, line, head, since)


def _run(repo, base, head, trusted="main"):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--base", _base_ref(repo, base),
                                   "--trusted-ref", trusted, "--head", head])
    text = out.getvalue()
    # الحارس الميكانيكي: أي اختبار بيشوف خروج 0 لازم يكون النطاق فيه حكم فعلي.
    # النطاق الفاضي مش نطاق نضيف، وأي اختبار بيفوت عليه بيبان هنا.
    if code == 0:
        assert "nothing was judged" not in text, text
        assert " 0 judged" not in text, text
        assert "result: OK" in text, text
    return code, text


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
    _git(repo, "branch", "-f", "trusted-at-the-fork", fork)
    code, text = _run(repo, fork, head, trusted="trusted-at-the-fork")
    first = _git(repo, "rev-parse", "%s^1" % head)
    second = _git(repo, "rev-parse", "%s^2" % head)
    assert code == 1, text
    assert "blind %s" % head[:7] in text, text
    assert first[:7] in text and second[:7] in text, text
    # الرسالة بتقول إيه اللي كان هيخليها تحكم، ومش بتوعد إن العلم يحلّها:
    # العلم ما بيكسرش التعادل، فالحالة دي محتاجة أب واحد على الخط.
    assert "exactly one parent is on" in text, text
    assert "LOST" not in text, text
    assert "result: OK" not in text, text


def _inversion_repo():
    """الشكل اللي طلّع OK واسم main لسه شايله: الفرع دمج فرع، وأبو الفرع ده
    main كان دمجه قبله، فبقى «ناحية main» بالوصول وهو ناحية الفرع."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n")
    m0 = _commit(repo, "M0 alpha and beta")
    _git(repo, "checkout", "-q", "-b", "feature", m0)
    _write(repo, "lib.py", "def alpha():\n    return 1\n")
    f_tip = _commit(repo, "feature drops beta")
    _git(repo, "checkout", "-q", "main")
    m1 = _merge_resolving(repo, "feature", "lib.py",
                          "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n",
                          "main merges feature and keeps beta")
    _git(repo, "checkout", "-q", "-b", "other", m0)
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n"
                          "\n\ndef omicron():\n    return 3\n")
    o_tip = _commit(repo, "other keeps beta and adds omicron")
    _git(repo, "checkout", "-q", "feature")
    head = _merge_resolving(repo, "other", "lib.py",
                            "def alpha():\n    return 1\n\n\ndef omicron():\n    return 3\n",
                            "feature merges other and drops beta")
    return repo, m0, f_tip, m1, o_tip, head


def test_the_false_ok_from_the_inversion_is_now_refused():
    """الحالة اللي اتصلحت: اسم main لسه شايله والدمج شاله، والوصول كان بيقول OK."""
    repo, m0, f_tip, m1, o_tip, head = _inversion_repo()
    code, text = _run(repo, "main", head)
    assert code == 1, text
    assert "blind %s" % head[:7] in text, text
    assert "result: OK" not in text, text
    assert "LOST" not in text, text


def _both_parents_on_the_line_repo():
    """دمج أبواه الاتنين على خط الأب الأول: مفيش ناحية تانية، فالضياع مالوش معنى."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n")
    a = _commit(repo, "A alpha and beta")
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n"
                           "\n\ndef gamma():\n    return 3\n")
    b = _commit(repo, "B adds gamma")
    tree = _git(repo, "rev-parse", "%s^{tree}" % b)
    merge = _git(repo, "commit-tree", tree, "-p", b, "-p", a,
                 "-m", "a merge whose two parents are both main's")
    _git(repo, "branch", "review", merge)
    _write(repo, "README.txt", "main moved on\n")
    _commit(repo, "main moves on")
    return repo, a, b, merge


def test_two_eligible_parents_are_blind_and_both_shas_are_named():
    """الأبوان الاتنين على الخط: البوّابة بتقول كده، بتسمّي الاتنين، ومابتاخدش الأول."""
    repo, a, b, merge = _both_parents_on_the_line_repo()
    code, text = _run(repo, "main", "review")
    assert code == 1, text
    assert "both-main %s" % merge[:7] in text, text
    assert a[:7] in text and b[:7] in text, text
    assert "1 with both parents on" in text, text
    assert "result: OK" not in text, text
    assert "LOST" not in text, text
    # والسبب في الـJSON له اسمه هو: both_main، والأبوان المؤهلان الاتنين
    # مكتوبين، ومفيش رفض تاني متلبّس عليه.
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        json_code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", "main",
                                        "--head", "review", "--json"])
    blob = [line for line in out.getvalue().splitlines()
            if line.startswith("{") and "both_main" in line]
    assert len(blob) == 1, out.getvalue()
    data = json.loads(blob[0])
    assert json_code == 1, data
    assert data["ok"] is False, data
    assert [entry["merge"] for entry in data["both_main"]] == [merge], data
    assert set(data["both_main"][0]["qualifying"]) == {a, b}, data
    assert data["blind"] == [] and data["conflict"] == [], data
    assert data["no_proof"] == [] and data["not_a_parent"] == [], data


def test_a_flag_that_is_not_a_parent_is_refused():
    """التسمية لكوميت مش أب في الدمج: رفض برسالته، مش صمت ومش both-main."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    merge = head
    outsider = _git(repo, "rev-parse", "main")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, m2),
                                   "--head", head, "--main-parent", outsider])
    text = out.getvalue()
    assert code == 1, text
    assert "not-a-parent %s" % merge[:7] in text, text
    assert "is not a parent of this merge" in text, text
    assert outsider[:7] in text, text
    assert "both-main" not in text, text
    assert "result: OK" not in text, text
    assert "LOST" not in text, text


def test_a_declaration_cannot_break_a_tie_between_two_proven_parents():
    """الأبوان الاتنين على الخط: العلم ما بيكسرش التعادل، والرفض واحد في الحالتين."""
    repo, a, b, merge = _both_parents_on_the_line_repo()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", "main",
                                   "--head", "review", "--main-parent", b])
    text = out.getvalue()
    assert code == 1, text
    assert "both-main %s" % merge[:7] in text, text
    assert "does not break the tie" in text, text
    assert "result: OK" not in text, text
    assert "LOST" not in text, text
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        json_code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", "main",
                                        "--head", "review", "--main-parent", b, "--json"])
    blob = [line for line in out.getvalue().splitlines()
            if line.startswith("{") and "both_main" in line]
    assert len(blob) == 1, out.getvalue()
    data = json.loads(blob[0])
    assert json_code == 1, data
    assert data["ok"] is False, data
    assert [entry["merge"] for entry in data["both_main"]] == [merge], data
    assert data["blind"] == [] and data["conflict"] == [], data
    assert data["no_proof"] == [] and data["not_a_parent"] == [], data
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        plain = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", "main",
                                    "--head", "review"])
    assert plain == 1, out.getvalue()
    assert "both-main %s" % merge[:7] in out.getvalue(), out.getvalue()


def test_a_declaration_that_contradicts_the_proof_is_refused_and_names_both():
    """الدليل بيثبت أب والمنادي سمّى التاني: رفض، والرسالة بتسمّي الاتنين."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    declared = _git(repo, "rev-parse", "%s^1" % head)
    assert declared != m1, "the fixture must prove a parent other than the declared one"
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, m2),
                                   "--head", head, "--main-parent", declared])
    text = out.getvalue()
    assert code == 1, text
    assert "conflict %s" % head[:7] in text, text
    assert "proves %s" % m1[:7] in text, text
    assert "names %s" % declared[:7] in text, text
    assert "disagree" in text, text
    assert "result: OK" not in text, text
    assert "LOST" not in text, text


def test_a_declaration_with_no_proof_has_its_own_message():
    """مفيش أب على الخط والمنادي سمّى أب: no-proof، رسالة تانية غير conflict."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    _git(repo, "branch", "-f", "trusted-at-the-fork", fork)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "trusted-at-the-fork",
                                   "--base", _base_ref(repo, fork), "--head", head,
                                   "--main-parent", m1])
    text = out.getvalue()
    assert code == 1, text
    assert "no-proof %s" % head[:7] in text, text
    assert "neither is on" in text, text
    assert "conflict" not in text, text
    assert "result: OK" not in text, text
    assert "LOST" not in text, text


def test_a_declaration_that_agrees_with_the_proof_leaves_the_result_alone():
    """إعلان يوافق الدليل ما بيغيرش الحكم: نفس النتيجة زي من غير العلم."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    without, text_without = _run(repo, m2, head)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, m2),
                                   "--head", head, "--main-parent", m1])
    text = out.getvalue()
    assert code == without == 0, text
    assert "result: OK" in text, text
    assert "1 judged" in text, text
    assert "conflict" not in text and "no-proof" not in text, text
    assert "declared:" not in text, text


def test_base_side_names_each_declaration_case():
    """المكتبة نفسها: كل حالة ليها اسمها، والقواعد مستقلة عن الـCLI."""
    line = ["L2", "L1"]
    assert merge_symbols.base_side("L2", line, ["L2", "S"]) == ("L2", "exact", ["L2"])
    assert merge_symbols.base_side("L1", line, ["L2", "S"])[1] == "chain"
    assert merge_symbols.base_side("L2", line, ["L1", "L2"], "L1") == (None, "both-main", ["L1", "L2"])
    assert merge_symbols.base_side("L2", line, ["L1", "L2"])[1] == "both-main"
    assert merge_symbols.base_side("L2", line, ["S1", "S2"])[1] == "blind"
    assert merge_symbols.base_side("L2", line, ["L2", "S"], "S")[1] == "conflict"
    assert merge_symbols.base_side("L2", line, ["S1", "S2"], "S1")[1] == "no-proof"
    assert merge_symbols.base_side("L2", line, ["L2", "S"], "Z")[1] == "not-a-parent"
    # والإعلان اللي يوافق الدليل ما بيغيّرش الحالة
    assert merge_symbols.base_side("L2", line, ["L2", "S"], "L2") == ("L2", "exact", ["L2"])


def test_a_base_that_is_the_head_itself_is_refused():
    """الـbase هو اللي بنحكم عليه: مفيش حكم، وبيتقول كده."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    _git(repo, "branch", "-f", "review", head)
    code, text = _run(repo, "review", head)
    assert code == 1, text
    assert "audited head itself" in text, text
    assert "result: OK" not in text, text


def test_a_base_that_contains_the_head_is_refused():
    """الـbase جوّاه الدمج اللي بنحكم عليه: ده الفرع نفسه، مش الأساس."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    _git(repo, "checkout", "-q", "-b", "ahead", head)
    _write(repo, "README.txt", "ahead of the merge\n")
    _commit(repo, "ahead of the merge")
    code, text = _run(repo, "ahead", head)
    assert code == 1, text
    assert "contains the audited head" in text, text
    assert "result: OK" not in text, text


def test_an_octopus_merge_is_refused_with_its_sha_and_parent_count():
    """دمج بتلات أبوين: بيتسمّى بعدد أبويه، ومفيش قراية لأول اتنين بس."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", "def alpha():\n    return 1\n")
    base = _commit(repo, "base")
    _git(repo, "branch", "root", base)
    for name in ("one", "two"):
        _git(repo, "checkout", "-q", "-b", name, base)
        _write(repo, name + ".py", "def %s_name():\n    return 1\n" % name)
        _commit(repo, name + " adds a name")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", "octopus", "one", "two")
    head = _git(repo, "rev-parse", "HEAD")
    code, text = _run(repo, "root", head)
    assert code == 1, text
    assert "octopus %s" % head[:7] in text, text
    assert "3 parents" in text, text
    assert "LOST" not in text, text
    assert "result: OK" not in text, text


def _import_repo(before, after):
    """main مشى، والفرع دمج main، والدمج كتب lib.py من جديد."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", before)
    _commit(repo, "main has lib.py")
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "feature.txt", "feature\n")
    _commit(repo, "feature moves")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "README.txt", "main moved on\n")
    main_tip = _commit(repo, "main moves on")
    _git(repo, "checkout", "-q", "feature")
    head = _merge_resolving(repo, main_tip, "lib.py", after, "feature merges main")
    return repo, main_tip, head


def test_a_name_kept_only_as_an_import_is_not_reported_lost():
    """الاسم اتحفظ باستيراد: مش ضايع، حتى لو مابقاش تعريف."""
    repo, main_tip, head = _import_repo(
        "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n",
        "from other import alpha\n\n\ndef beta():\n    return 2\n")
    code, text = _run(repo, main_tip, head)
    assert code == 0, text
    assert "alpha" not in text, text
    assert "result: OK" in text, text


def test_a_name_a_parent_reexported_by_import_and_the_merge_dropped_is_reported():
    """الاسم كان بيتبعت من الوحدة باستيراد، والدمج شاله: ده ضياع."""
    repo, main_tip, head = _import_repo(
        "from other import beta\n\n\ndef alpha():\n    return 1\n",
        "def alpha():\n    return 1\n")
    code, text = _run(repo, main_tip, head)
    assert code == 1, text
    assert "lib.py:beta" in text, text


def _counts_repo():
    """دمج واحد بيضيّع اسمين في تلات ملفات: ٢ أسماء، ١ دمج، ٣ وقائع."""
    repo = _new_repo(tempfile.mkdtemp())
    for name in ("a.py", "b.py"):
        _write(repo, name, "def alpha():\n    return 1\n")
    _write(repo, "c.py", "def beta():\n    return 2\n")
    _commit(repo, "main has the three files")
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "feature.txt", "feature\n")
    _commit(repo, "feature moves")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "README.txt", "main moved on\n")
    main_tip = _commit(repo, "main moves on")
    _git(repo, "checkout", "-q", "feature")
    subprocess.run(["git", "-C", repo, "merge", "--no-commit", "--no-ff", main_tip],
                   capture_output=True, text=True)
    _write(repo, "a.py", "# gone\n")
    _write(repo, "b.py", "# gone\n")
    _write(repo, "c.py", "# gone\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "feature merges main and drops both names")
    head = _git(repo, "rev-parse", "HEAD")
    return repo, main_tip, head


def test_the_result_line_keeps_names_merges_and_occurrences_apart():
    """٢ أسماء، ١ دمج، ٣ وقائع: التلات أرقام مختلفة، فتبديل الوسيطين بيفشل."""
    repo, main_tip, head = _counts_repo()
    code, text = _run(repo, main_tip, head)
    assert code == 1, text
    assert "3 symbol(s) lost across 1 merge(s), 3 occurrence(s)" in text, text


def test_the_result_line_still_reads_when_the_three_counts_coincide():
    """حالة زيادة مش مميزة: ١ و١ و١ — موجودة عشان الشكل يبان فيها كمان."""
    repo, main_tip, head = _import_repo(
        "from other import beta\n\n\ndef alpha():\n    return 1\n",
        "def alpha():\n    return 1\n")
    code, text = _run(repo, main_tip, head)
    assert code == 1, text
    assert "1 symbol(s) lost across 1 merge(s), 1 occurrence(s)" in text, text


def test_a_name_dropped_and_later_restored_is_not_reported():
    """الغياب بيتقاس على الرأس: اسم رجع بعد الدمج مش ناقص النهاردة."""
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n")
    _commit(repo, "main has both names")
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "feature.txt", "feature\n")
    _commit(repo, "feature moves")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "README.txt", "main moved on\n")
    main_tip = _commit(repo, "main moves on")
    _git(repo, "checkout", "-q", "feature")
    _merge_resolving(repo, main_tip, "lib.py", "def alpha():\n    return 1\n",
                     "feature merges main and drops beta")
    _write(repo, "lib.py", "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n")
    head = _commit(repo, "beta comes back")
    code, text = _run(repo, main_tip, head)
    assert code == 0, text
    assert "beta" not in text, text
    assert "result: OK" in text, text


def test_the_result_line_separates_names_merges_and_occurrences():
    """الشكل نفسه: ٢ أسماء، ١ دمج، ٣ وقائع — تبديل أي وسيط في السطر بيفشل هنا."""
    unnamed = [{"module": "a.py", "name": "alpha", "merge": "m1"},
               {"module": "a.py", "name": "alpha", "merge": "m1"},
               {"module": "b.py", "name": "beta", "merge": "m1"}]
    line = merge_symbols.result_line(unnamed)
    assert "2 symbol(s) lost across 1 merge(s), 3 occurrence(s)" in line, line


def _serial_history_repo():
    """تاريخ متسلسل: main بيمشي، الفرع بيدمج، main بيمشي تاني، الفرع بيدمج تاني.

    كل دمج وأبوه من ناحية main على خط الأب الأول للمرجع، فالاتنين بيتحكموا،
    والغياب بيتعدّ عبر الدمجين مع بعض.
    """
    repo = _new_repo(tempfile.mkdtemp())
    _write(repo, "a.py", "def alpha():\n    return 1\n")
    _write(repo, "b.py", "def beta():\n    return 2\n")
    m0 = _commit(repo, "M0 alpha and beta")
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "feature.txt", "feature\n")
    _commit(repo, "feature moves")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "g.py", "def gamma():\n    return 3\n")
    m1 = _commit(repo, "M1 adds gamma")
    _git(repo, "checkout", "-q", "feature")
    _merge_resolving(repo, m1, "a.py", "# alpha gone in the first merge\n",
                     "first merge drops alpha")
    _write(repo, "a.py", "def alpha():\n    return 1\n")
    _commit(repo, "alpha comes back")
    _git(repo, "checkout", "-q", "main")
    _write(repo, "d.py", "def delta():\n    return 4\n")
    m2 = _commit(repo, "M2 adds delta")
    _git(repo, "checkout", "-q", "feature")
    head = _merge_resolving(repo, m2, "a.py", "# alpha gone again\n",
                            "second merge drops alpha and beta")
    _write(repo, "b.py", "# beta gone in the second merge\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--amend", "--no-edit")
    head = _git(repo, "rev-parse", "HEAD")
    return repo, m0, m1, m2, head


def test_a_serial_history_judges_both_merges_and_counts_across_them():
    """دمجين متحكم فيهم في نطاق واحد: ٢ أسماء، ٢ دمجات، ٣ وقائع."""
    repo, m0, m1, m2, head = _serial_history_repo()
    code, text = _run(repo, "main", head)
    assert code == 1, text
    assert "2 symbol(s) lost across 2 merge(s), 3 occurrence(s)" in text, text


def test_a_range_with_no_merges_says_so_instead_of_reporting_ok():
    """نطاق مفيهوش دمج: البوّابة بتقول إن مفيش حكم، مش OK كأنها فحصت."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    code, text = _run(repo, m1, m2)
    assert code != 0, text
    assert "nothing was judged" in text, text
    assert "result: OK" not in text, text
    assert "every public name a merge parent defined is still there" not in text, text


def test_a_range_with_one_judged_and_one_blind_merge_fails_with_both_counted():
    """دمج مثبت ودمج مش مثبت في نفس النطاق: الاتنين بيتعدّوا، والخروج فشل."""
    repo, m0, m1, m2, head = _serial_history_repo()
    _git(repo, "checkout", "-q", "-b", "unrelated", m0)
    _write(repo, "u.py", "def upsilon():\n    return 5\n")
    _commit(repo, "unrelated moves")
    _git(repo, "checkout", "-q", "feature")
    _merge_resolving(repo, "unrelated", "u.py", "def upsilon():\n    return 5\n",
                     "feature merges an unrelated branch")
    merged_head = _git(repo, "rev-parse", "HEAD")
    code, text = _run(repo, "main", merged_head)
    assert code == 1, text
    assert "1 not judged" in text, text
    assert "2 judged" in text, text
    assert "blind" in text, text
    assert "result: FAIL" in text, text


def test_find_losses_judges_nothing_for_a_merge_with_no_proven_side():
    """المكتبة مش الـCLI: find_losses لوحدها لازم ترفض دمج مش مثبت."""
    repo, m0, f_tip, m1, o_tip, head = _inversion_repo()
    _git(repo, "branch", "-f", "base-at-main", m1)
    base_sha = _git(repo, "rev-parse", "main")
    trusted_name, trusted_sha = merge_symbols.resolve_base(repo, "main")
    line = merge_symbols.first_parent_line(repo, trusted_name)
    assert merge_symbols.find_losses(repo, base_sha, trusted_sha, line, head) == []


def _json_run(argv):
    """تشغيل كامل: stdout و stderr منفصلين، عشان المستند يتفكّ كله مش جزء منه."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = merge_symbols.main(argv)
    return code, out.getvalue(), err.getvalue()


def test_json_stdout_is_one_document_on_a_clean_run():
    """stdout في وضع --json = مستند واحد، والكلام الإنساني على stderr."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    code, out, err = _json_run(["--repo", repo, "--trusted-ref", "main",
                                "--base", _base_ref(repo, m2), "--head", head, "--json"])
    data = json.loads(out)  # المستند كله: لو فيه بانر قبله أو تعليق بعده، ده بيقع
    assert code == 0, out
    assert data["ok"] is True, data
    assert data["reason"] is None, data
    assert data["judged"] == 1 and data["not_judged"] == 0, data
    assert data["merges"] == [head], data
    assert data["trusted"]["ref"] == "refs/heads/main", data
    assert data["range"]["head_sha"] == head, data
    assert "trusted:" not in out and "result:" not in out, out
    assert "trusted:" in err and "result: OK" in err, err


def test_json_refusals_are_one_document_each_with_their_own_reason():
    """كل رفض: مستند واحد على stdout، وسبب باسمه، وok false، ورقم الحكم."""
    cases = []

    repo, fork, m1, m2, head = _ci_shape_repo()
    declared_other = _git(repo, "rev-parse", "%s^1" % head)
    cases.append(("conflict",
                  ["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, m2),
                   "--head", head, "--main-parent", declared_other],
                  "unjudged_merges", "conflict", 0))

    repo, fork, m1, m2, head = _ci_shape_repo()
    _git(repo, "branch", "-f", "trusted-at-the-fork", fork)
    cases.append(("no_proof",
                  ["--repo", repo, "--trusted-ref", "trusted-at-the-fork",
                   "--base", _base_ref(repo, fork), "--head", head, "--main-parent", m1],
                  "unjudged_merges", "no_proof", 0))

    repo, fork, m1, m2, head = _ci_shape_repo()
    cases.append(("not_a_parent",
                  ["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, m2),
                   "--head", head, "--main-parent", m2],
                  "unjudged_merges", "not_a_parent", 0))

    repo, a, b, merge = _both_parents_on_the_line_repo()
    cases.append(("both_main declared",
                  ["--repo", repo, "--trusted-ref", "main", "--base", "main",
                   "--head", "review", "--main-parent", b],
                  "unjudged_merges", "both_main", 0))
    cases.append(("both_main undeclared",
                  ["--repo", repo, "--trusted-ref", "main", "--base", "main",
                   "--head", "review"],
                  "unjudged_merges", "both_main", 0))

    repo, fork, m1, m2, head = _ci_shape_repo()
    cases.append(("empty range",
                  ["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, m1),
                   "--head", m2],
                  "empty_range", None, 0))

    repo, fork, m1, m2, head = _ci_shape_repo()
    _git(repo, "branch", "-f", "trusted-at-the-fork", fork)
    cases.append(("all blind",
                  ["--repo", repo, "--trusted-ref", "trusted-at-the-fork",
                   "--base", _base_ref(repo, fork), "--head", head],
                  "unjudged_merges", "blind", 0))

    repo, main_tip, merge = _lost_writer_repo()
    cases.append(("unnamed losses",
                  ["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, main_tip),
                   "--head", merge],
                  "unnamed_losses", "unnamed", 1))

    for label, argv, reason, key, judged in cases:
        code, out, err = _json_run(argv + ["--json"])
        data = json.loads(out)
        assert code == 1, (label, out)
        assert data["ok"] is False, (label, data)
        assert data["reason"] == reason, (label, data["reason"])
        assert data["judged"] == judged, (label, data["judged"])
        if key is not None:
            assert data[key], (label, key, data)
        # الكلام الإنساني مش على stdout
        assert "trusted:" not in out and "result:" not in out, (label, out)
        assert "trusted:" in err, (label, err)


def test_json_usage_errors_also_emit_a_document():
    """خطأ في الحجج: مستند بسبب usage وخروج 2، مش stdout فاضي واستخدام على stderr."""
    code, out, err = _json_run(["--json", "--nope"])
    data = json.loads(out)
    assert code == 2, out
    assert data["ok"] is False and data["reason"] == "usage", data
    assert data["message"], data
    # ومن غير --json مفيش مستند أصلًا: الاستخدام بيروح stderr زي المعتاد
    code, out, err = _json_run(["--nope"])
    assert code == 2, out
    assert out == "", out
    assert "usage" in err.lower(), err


def test_json_resolution_failures_emit_a_document():
    """--base أو --head أو --trusted-ref مش بيتحل: مستند بردو، وسبب باسمه."""
    repo, fork, m1, m2, head = _ci_shape_repo()
    base = _base_ref(repo, m2)
    checks = [
        (["--repo", repo, "--trusted-ref", "main", "--base", "no-such-ref", "--head", head],
         "base_unresolved"),
        (["--repo", repo, "--trusted-ref", "main", "--base", base, "--head", "no-such-ref"],
         "head_unresolved"),
        (["--repo", repo, "--trusted-ref", "no-such-ref", "--base", base, "--head", head],
         "trusted_ref_unresolved"),
        (["--repo", repo, "--trusted-ref", head, "--base", base, "--head", head],
         "trusted_ref_not_a_ref"),
    ]
    for argv, reason in checks:
        code, out, err = _json_run(argv + ["--json"])
        data = json.loads(out)
        assert code == 1, (reason, out)
        assert data["reason"] == reason, (reason, data)
        assert data["ok"] is False, (reason, data)
        assert "trusted:" not in out, (reason, out)
        assert "result: FAIL" in err, (reason, err)


# ---- ملف الغياب: قارئ بيرفض الصف اللي مش مقروء

REAL_ALLOWLIST = os.path.join(HERE, "tools", "merge_symbols_allowlist.txt")


def _allowlist_text():
    with open(REAL_ALLOWLIST, encoding="utf-8") as handle:
        return handle.read()


def _parse_allowlist_text(text, name="allowlist.txt"):
    """نفس القارئ على نص، في ملف مؤقت: الرفض بيقول مسار ورقم سطر."""
    folder = tempfile.mkdtemp()
    _write(folder, name, text)
    return merge_symbols.parse_allowlist(os.path.join(folder, name))


def _refused(text):
    """رسالة الرفض للنص ده، أو None لو اتقرا."""
    try:
        _parse_allowlist_text(text)
    except merge_symbols.AllowlistError as exc:
        return str(exc)
    return None


def _allowlist_without_the_first_blank_line():
    """(السطور بعد حذف أول سطر فاضي بين صفين، رقم سطرين module في اللي اتقرا)"""
    lines = _allowlist_text().split("\n")
    first = next(i for i, line in enumerate(lines) if line.startswith("module: "))
    blank = next(i for i in range(first, len(lines)) if not lines[i].strip())
    second = next(i for i in range(blank, len(lines)) if lines[i].startswith("module: "))
    # أرقام السطور في الملف بعد الحذف: الأول زي ما هو، والتاني بيقدم سطر
    return lines[:blank] + lines[blank + 1:], (first + 1, second)


def test_the_real_allowlist_parses_into_one_entry_per_decision():
    """الملف الحقيقي بيتقرا: ١٩ صف، وكل صف ليه وحدة وسبب، ومفيش صف مكرر."""
    entries = merge_symbols.parse_allowlist(REAL_ALLOWLIST)
    assert len(entries) == 19, len(entries)
    assert all(entry.get("module") and entry.get("reason") for entry in entries), entries
    assert all(entry.get("decision") in merge_symbols.ALLOWLIST_DECISIONS
               for entry in entries), entries
    pairs = [(entry["module"], entry.get("name")) for entry in entries]
    assert len(pairs) == len(set(pairs)), pairs
    drop_zone = merge_symbols.allowed(entries, "subflow_qt/widgets.py", "DropZone")
    assert drop_zone is not None and drop_zone["decision"] == "dropped", entries


def test_a_deleted_blank_line_is_refused_and_names_both_module_lines():
    """السطر الفاضي اللي اتشال: رفض، والرسالة بتسمّي السطرين - مش صف اتقرا ناقص."""
    lines, (first, second) = _allowlist_without_the_first_blank_line()
    message = _refused("\n".join(lines))
    assert message is not None, "the missing blank line was read as one entry"
    assert "`module:` is already set at line %d" % first in message, message
    assert "missing blank line" in message, message
    # والسطر اللي فيه التكرار هو التاني، مش الأول
    assert ":%d:" % second in message, message


# الصفّين اللي تحت لنفس الوحدة، والتاني هو الأوسع: الأول بيحدّد اسم واحد
# بـ`name:`، والتاني `scope: module` فبيسمح بكل اسم في الوحدة.
WIDENING_ENTRIES = (
    "# الأول: اسم واحد بس في الوحدة دي مسموح إنه يغيب\n"
    "module: engine.py\n"
    "name: set_key_state\n"
    "decision: renamed\n"
    "reason: the stored key state moved to settings_io.py, which writes it now.\n"
    "\n"
    "# التاني: الوحدة كلها، يعني كل اسم فيها\n"
    "module: engine.py\n"
    "scope: module\n"
    "decision: deleted\n"
    "reason: what was left of engine.py went with the one-workspace shell.\n"
)

# صف واحد للوحدة كلها، مكتوب بالنطاق صريح: ده الشكل اللي الملف الحقيقي بقى
# فيه ١٣ صف.
MODULE_WIDE_ENTRY = (
    "module: engine.py\n"
    "scope: module\n"
    "decision: deleted\n"
    "reason: the module went with the one-workspace shell, and every name in it.\n"
)


def test_a_missing_blank_line_is_refused_when_the_later_entry_is_the_more_permissive():
    """الاتجاه التاني: الصف التاني هو الأوسع، والقارئ بيرفض برضه ويسمّي السطرين.

    الصفّين هنا لنفس الوحدة. الأول بيحدّد اسم واحد (`name:` بيقفل السماح على
    الاسم ده)، والتاني من غير `name:` فبيسمح بكل اسم في الوحدة - يعني التاني
    هو الأوسع، واللي الأول حدّده التاني بيسمح بيه. لو السطر الفاضي بينهم اتشال
    وقارئ سكت، الاتنين بيتلخبطوا في صف واحد بياخد الوحدة والقرار والسبب من
    التاني، و`name:` بتاع الأول بيفضل فيه: صف واحد بيقول `engine.py` /
    `set_key_state` / `deleted`. يعني السماح اللي كان للوحدة كلها بيضيع، وقرار
    الوحدة كلها بيلزق على اسم واحد - الملف بيقول حاجة محدش كتبها، وفي اتجاه
    السماح الأوسع مش في اتجاه التشديد.

    الاختبار اللي فوق بيغطي الاتجاه المضاد: هناك الصف اللي بيضيع هو اللي
    بيشدّ الملف، والبوّابة بتفشل بصوت عالي، فقارئ بيرفض الشكل ده بس - أو
    بيرفض لما الصف التاني يكون الأضيق - كان هيعدّي الاختبار ده. الاختبار ده
    هو الضابط على الاتجاه التاني، فمش تكرار لللي فوق وما يتشالش.
    """
    lines = WIDENING_ENTRIES.split("\n")
    # زي ما هما مكتوبين: صفّين، والتاني بيسمح باسم الأول ماسمحش بيه
    entries = _parse_allowlist_text(WIDENING_ENTRIES)
    assert len(entries) == 2, entries
    narrow = merge_symbols.allowed(entries, "engine.py", "set_key_state")
    assert narrow is not None and narrow["decision"] == "renamed", entries
    wider = merge_symbols.allowed(entries, "engine.py", "engine_blocker")
    assert wider is not None and wider["decision"] == "deleted", entries

    blank = lines.index("")
    without = lines[:blank] + lines[blank + 1:]
    first, second = [number for number, line in enumerate(without, 1)
                     if line.startswith("module: ")]
    message = _refused("\n".join(without))
    assert message is not None, "the missing blank line was read as one entry"
    assert "`module:` is already set at line %d" % first in message, message
    assert "missing blank line" in message, message
    assert ":%d:" % second in message, message


# ---- النطاق: صف اسم أو صف وحدة، والوحدة بتتكتب صريح


def test_a_symbol_entry_with_no_name_is_refused_not_read_as_the_whole_module():
    """الصف من غير `name:` مش صف للوحدة: رفض، والرسالة بتقول البديل المكتوب.

    ده الشكل اللي كان بيوسّع السماح في صمت: صف اسم بيتشال منه `name:` كان
    بيتقري صف للوحدة كلها.
    """
    lines = WIDENING_ENTRIES.split("\n")
    without_name = [line for line in lines if not line.startswith("name: ")]
    message = _refused("\n".join(without_name))
    assert message is not None, "a symbol entry with no name was read as the whole module"
    assert "needs a `name:` line" in message, message
    assert "`scope: module`" in message, message


def test_an_empty_name_is_refused_and_names_its_line():
    """`name:` فاضي مش معناها الوحدة كلها: رفض، والرسالة بتسمّي السطر."""
    lines = WIDENING_ENTRIES.split("\n")
    empty = ["name:   " if line.startswith("name: ") else line for line in lines]
    number = empty.index("name:   ") + 1
    message = _refused("\n".join(empty))
    assert message is not None, "an empty name was read as the whole module"
    assert "`name:` at line %d is empty" % number in message, message


def test_a_module_wide_entry_says_so_and_still_covers_every_name():
    """`scope: module` بيتقرا، وبيعمل اللي الصف القديم من غير اسم كان بيعمله."""
    entries = _parse_allowlist_text(MODULE_WIDE_ENTRY)
    assert len(entries) == 1, entries
    assert entries[0]["scope"] == "module", entries
    assert "name" not in entries[0], entries
    for name in ("engine_blocker", "KEY_STATE", "a name nobody wrote down"):
        assert merge_symbols.allowed(entries, "engine.py", name) is entries[0], name
    assert merge_symbols.allowed(entries, "other.py", "engine_blocker") is None


def test_a_module_entry_that_names_a_symbol_is_refused():
    """صف وحدة بيسمّي اسم: النطاقين متعارضين، والرفض بيسمّي سطر الاسم."""
    text = MODULE_WIDE_ENTRY.replace("scope: module\n", "scope: module\nname: KEY_STATE\n")
    number = text.split("\n").index("name: KEY_STATE") + 1
    message = _refused(text)
    assert message is not None, "a whole-module entry named a symbol and was read anyway"
    assert "names no symbol" in message, message
    assert "line %d" % number in message, message


def test_a_scope_outside_the_two_is_refused():
    """`scope:` تالت: رفض، مش قراءة على مزاج القارئ."""
    message = _refused(MODULE_WIDE_ENTRY.replace("scope: module", "scope: everything"))
    assert message is not None, "an unknown scope was read as an entry"
    assert "`scope:` must be one of" in message, message


def test_the_real_allowlist_writes_every_module_wide_entry_out():
    """الملف الحقيقي: ١٩ صف، ١٣ منهم `scope: module`، والستة التانية بأسماء.

    العدد ١٣ هو الترحيل نفسه: الصفوف اللي كانت من غير `name:` بقت مكتوبة
    بالنطاق صريح، وما اتغيرش فيها حاجة تانية.
    """
    entries = merge_symbols.parse_allowlist(REAL_ALLOWLIST)
    assert len(entries) == 19, len(entries)
    wide = [entry for entry in entries if entry.get("scope") == "module"]
    named = [entry for entry in entries if "name" in entry]
    assert len(wide) == 13, [entry["module"] for entry in wide]
    assert len(named) == 6, [entry["module"] for entry in named]
    def scope_of(entry):
        return entry.get("scope") or "symbol"

    assert all(scope_of(entry) in merge_symbols.ALLOWLIST_SCOPES
               for entry in entries), entries
    assert all(scope_of(entry) == "symbol" for entry in named), named
    assert all("name" not in entry for entry in wide), wide


# ---- صف واحد لكل (وحدة، اسم)


# نفس الوحدة والاسم مرتين: قرار واحد مكتوب مرتين، وده رفض.
DOUBLE_ENTRY = (
    "module: engine.py\n"
    "name: set_key_state\n"
    "decision: renamed\n"
    "reason: the stored key state moved to settings_io.py, which writes it now.\n"
    "\n"
    "module: engine.py\n"
    "name: set_key_state\n"
    "decision: deleted\n"
    "reason: and the module went after it, which is a second decision on the same name.\n"
)

# نفس الوحدة تلات مرات بقرارات مختلفة: ده مش تكرار، وبيتقرا.
SAME_MODULE_ENTRIES = (
    "module: engine.py\n"
    "name: set_key_state\n"
    "decision: renamed\n"
    "reason: the stored key state moved to settings_io.py, which writes it now.\n"
    "\n"
    "module: engine.py\n"
    "name: KEY_STATE\n"
    "decision: renamed\n"
    "reason: the same move, written under the constant's own name this time.\n"
    "\n"
    "module: engine.py\n"
    "scope: module\n"
    "decision: deleted\n"
    "reason: what was left of the module went with the one-workspace shell.\n"
)


def test_a_repeated_entry_is_refused_and_both_lines_are_named():
    """صفين لنفس (وحدة، اسم): رفض، والرسالة بتسمّي سطرين الصفين.

    التكرار ما بيتسابش لاختبار على الملف الحقيقي: القارئ نفسه بيرفضه، عشان
    ملف فيه قرارين متعارضين على نفس الاسم ما يتقريش واحد منهم على مزاجه.
    """
    cases = [
        ("the same symbol twice", DOUBLE_ENTRY, "with `name: set_key_state`"),
        ("the same module twice as a whole module",
         MODULE_WIDE_ENTRY + "\n" + MODULE_WIDE_ENTRY, "(whole module)"),
    ]
    for label, text, expected in cases:
        lines = text.split("\n")
        first, second = [number for number, line in enumerate(lines, 1)
                         if line.startswith("module: ")][:2]
        message = _refused(text)
        assert message is not None, "%s was read as two entries" % label
        assert ":%d:" % second in message, (label, message)
        assert "already written at line %d" % first in message, (label, message)
        assert expected in message, (label, message)


def test_the_same_module_with_two_symbols_or_a_whole_module_entry_is_not_a_duplicate():
    """نفس الوحدة مسموحة طول ما الصفين مش نفس الحاجة: تلات صفوف، تلات قرارات."""
    entries = _parse_allowlist_text(SAME_MODULE_ENTRIES)
    assert len(entries) == 3, entries
    assert [entry.get("name") for entry in entries] == ["set_key_state", "KEY_STATE", None], entries
    assert merge_symbols.allowed(entries, "engine.py", "engine_blocker") is entries[2], entries


# ---- الترميز: UTF-8، وBOM مسموح، والباقي رفض عادي


def test_a_bom_is_dropped_and_the_file_reads_the_same():
    """BOM في أول الملف بيتشال: نفس الصفوف، مش مفتاح غريب في أول سطر."""
    entries = _parse_allowlist_text("\ufeff" + _allowlist_text())
    assert entries == merge_symbols.parse_allowlist(REAL_ALLOWLIST), entries


def test_a_file_that_is_not_utf8_is_refused_not_raised_out_of_the_reader():
    """بايت بره UTF-8: AllowlistError بمساره وبايته، مش UnicodeDecodeError."""
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "allowlist.txt")
    with open(path, "wb") as handle:
        handle.write(b"module: engine.py\nscope: module\ndecision: deleted\n"
                     b"reason: caf\xe9 - the module went with the shell.\n")
    try:
        merge_symbols.parse_allowlist(path)
    except merge_symbols.AllowlistError as exc:
        message = str(exc)
    except UnicodeDecodeError as exc:  # the point of the test: this must not happen
        raise AssertionError("an invalid byte escaped the reader as %r" % exc)
    else:
        raise AssertionError("a file that is not UTF-8 was read as entries")
    assert "not valid UTF-8" in message, message
    assert "byte" in message and path in message, message


def test_the_gate_reports_a_file_that_is_not_utf8_like_any_malformed_one():
    """البوّابة: نفس مسار الفشل، مستند JSON واحد، ومفيش حكم على نطاق."""
    repo, main_tip, merge = _lost_writer_repo()
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "allowlist.txt")
    with open(path, "wb") as handle:
        handle.write(b"module: engine.py\nscope: module\ndecision: deleted\n"
                     b"reason: caf\xe9 - the module went with the shell.\n")
    argv = ["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, main_tip),
            "--head", merge, "--allowlist", path]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(argv)
    text = out.getvalue()
    assert code == 1, text
    assert "result: FAIL" in text and "not valid UTF-8" in text, text
    assert "LOST" not in text and "result: OK" not in text, text

    code, doc, err = _json_run(argv + ["--json"])
    data = json.loads(doc)
    assert code == 1, doc
    assert data["ok"] is False and data["reason"] == "allowlist_malformed", data
    assert "not valid UTF-8" in data["allowlist_problem"], data
    assert data["judged"] == 0 and data["unnamed"] == [], data
    assert "result:" not in doc, doc


# ---- القارئين: الفرق بينهم مكتوب في الهيدر


# صف من ملف القدرات، عشان الفرق يتقاس على القارئ التاني نفسه.
PARITY_BLOCK = (
    "capability: ui-control:save_btn\n"
    "decision: replaced\n"
    "decided-by: a person\n"
    "replaced-by: ui-control:other\n"
    "reason: one two three four five\n"
)


def _parity_parse(text):
    """قارئ ملف القدرات على نص: (الصفوف، المشاكل)."""
    import capability_parity

    folder = tempfile.mkdtemp()
    _write(folder, "parity_allowlist.txt", text)
    return capability_parity.parse_allowlist(os.path.join(folder, "parity_allowlist.txt"))


def test_the_two_allowlist_readers_differ_only_where_the_header_says_they_do():
    """التلات فروق اللي في الهيدر، والرابع اللي متساوي: كل واحد ليه سطر هنا.

    القارئين بيقروا شكلين متشابهين، واللي بيقرا ملف الغياب ده لازم يعرف إن
    قواعد ملف القدرات مش قواعده. الاختبار ده بيثبت إن المكتوب هو اللي بيحصل،
    فلو حد غيّر قاعدة في قارئ وما غيّرش الهيدر، يبان هنا.
    """
    # ١. الحروف: هنا المفتاح حساس لحالة الحرف، وهناك بيتحوّل لصغير
    message = _refused(MODULE_WIDE_ENTRY.replace("module:", "Module:"))
    assert message is not None and "unknown key `Module:`" in message, message
    entries, problems = _parity_parse(PARITY_BLOCK.replace("capability:", "Capability:"))
    assert problems == [] and len(entries) == 1, problems

    # ٢. المفتاح المتكرر: هنا بيرفض الملف كله، وهناك بيتقال وبيتحفظ الأول
    message = _refused(MODULE_WIDE_ENTRY + "decision: deleted\n")
    assert message is not None and "already set at line" in message, message
    entries, problems = _parity_parse(PARITY_BLOCK + "decision: replaced\n")
    assert len(entries) == 1, entries
    assert any("already set at line" in problem for problem in problems), problems

    # ٣. المفتاح اللي القارئ ما يعرفهوش: هنا رفض، وهناك بيتحفظ وما بيتقراش
    message = _refused(MODULE_WIDE_ENTRY + "owner: nobody\n")
    assert message is not None and "unknown key `owner:`" in message, message
    entries, problems = _parity_parse(PARITY_BLOCK + "owner: nobody\n")
    assert problems == [] and len(entries) == 1, problems

    # ٤. النص بعد `#` جزء من القيمة في الاتنين: `#` مش تعليق في آخر السطر
    message = _refused(MODULE_WIDE_ENTRY.replace("decision: deleted",
                                                 "decision: deleted # not a comment"))
    assert message is not None and "must be one of" in message, message
    entries, problems = _parity_parse(PARITY_BLOCK.replace("decision: replaced",
                                                           "decision: replaced # not a comment"))
    assert any("decision must be one of" in problem for problem in problems), problems


# صف اسم بـ`scope:` مكتوب وفاضي: الشكل اللي كان بيعدي على إنه صف اسم عادي.
EMPTY_SCOPE_ENTRY = (
    "module: engine.py\n"
    "scope: \n"
    "name: set_key_state\n"
    "decision: renamed\n"
    "reason: the stored key state moved to settings_io.py, which writes it now.\n"
)


def test_an_explicit_empty_scope_is_refused_not_read_as_the_symbol_default():
    """`scope:` فاضي مش زي ما يكون مش مكتوب: رفض بسطره، والسكوت لوحده هو الافتراضي.

    السكوت عن `scope:` معناه صف اسم وده مقصود؛ إنما سطر مكتوب وفاضي ده غلطة،
    وقراءته على إنه السكوت بتحوّل الغلطة لنطاق محدش اختاره. الصف ده ليه `name:`
    عشان الغلطة تبان لوحدها: من غير اسم، قاعدة الاسم نفسها بتمسك الصف وبتقول
    رسالة تانية، والغلطة الحقيقية بتفضل مستخبية ورا رسالة مش بتاعتها.
    """
    number = EMPTY_SCOPE_ENTRY.split("\n").index("scope: ") + 1
    message = _refused(EMPTY_SCOPE_ENTRY)
    assert message is not None, "an empty scope was read as the symbol default"
    assert "`scope:` at line %d is empty" % number in message, message

    # والسكوت نفسه بيفضل صف اسم
    entries = _parse_allowlist_text(WIDENING_ENTRIES.split("\n\n")[0] + "\n")
    assert len(entries) == 1, entries
    assert (entries[0].get("scope") or "symbol") == "symbol", entries


def test_an_empty_decision_or_reason_is_refused_with_its_own_line():
    """`decision:` أو `reason:` فاضيين: رفض بسطرهم، ومش زي السطر اللي مش موجود."""
    reason = ("reason: the module went with the one-workspace shell, and every name "
              "in it.")
    cases = [
        ("decision", MODULE_WIDE_ENTRY.replace("decision: deleted", "decision: "),
         "`decision:` at line %d is empty", "decision:"),
        ("reason", MODULE_WIDE_ENTRY.replace(reason, "reason: "),
         "`reason:` at line %d is empty", "reason:"),
    ]
    for label, text, expected, written in cases:
        number = next(position for position, line in enumerate(text.split("\n"), 1)
                      if line.strip() == written)
        message = _refused(text)
        assert message is not None, "an empty %s was read as an entry" % label
        assert expected % number in message, (label, message)

    # والسطر اللي مش موجود خالص ليه رسالته التانية
    for label, lines, expected in [
            ("decision", [line for line in MODULE_WIDE_ENTRY.split("\n")
                          if not line.startswith("decision: ")], "no `decision:` line"),
            ("reason", [line for line in MODULE_WIDE_ENTRY.split("\n")
                        if not line.startswith("reason: ")], "no `reason:` line")]:
        message = _refused("\n".join(lines))
        assert message is not None, "an entry with no %s was read" % label
        assert expected in message, (label, message)


def test_an_empty_module_is_refused_with_its_line_and_a_missing_one_keeps_its_own():
    """`module:` فاضي مش زي السطر اللي مش موجود: لكل واحد رسالته وسطره."""
    lines = MODULE_WIDE_ENTRY.split("\n")
    empty = ["module: " if line.startswith("module: ") else line for line in lines]
    number = empty.index("module: ") + 1
    message = _refused("\n".join(empty))
    assert message is not None, "an empty module was read as an entry"
    assert "`module:` at line %d is empty" % number in message, message

    without = [line for line in lines if not line.startswith("module: ")]
    message = _refused("\n".join(without))
    assert message is not None, "an entry with no module was read"
    assert "no `module:` line" in message, message


def test_every_malformed_shape_is_refused_with_its_line():
    """كل شكل مش مقروء: رفض بالمسار والسطر، مش صف بيتقري ناقص."""
    lines = _allowlist_text().split("\n")
    module_at = next(i for i, line in enumerate(lines) if line.startswith("module: "))
    reason_at = next(i for i, line in enumerate(lines) if line.startswith("reason: "))
    cases = [
        ("a line with no colon",
         lines[:reason_at] + ["see docs/merge-symbol-audit.md row 4"] + lines[reason_at:],
         "expected `key: value`"),
        ("a wrapped reason that happens to carry a colon",
         lines[:reason_at] + ["see docs/merge-symbol-audit.md: row 4"] + lines[reason_at:],
         "unknown key"),
        ("an entry with no reason",
         lines[:reason_at] + lines[reason_at + 1:],
         "no `reason:` line"),
        ("an entry with no module",
         lines[:module_at] + lines[module_at + 1:],
         "no `module:` line"),
        ("a key that is a typo",
         [line.replace("reason:", "reasn:", 1) if line.startswith("reason:") else line
          for line in lines],
         "unknown key `reasn:`"),
        ("a decision outside the three",
         [line.replace("decision: dropped", "decision: gone", 1)
          if line.startswith("decision:") else line for line in lines],
         "must be one of"),
    ]
    for label, mutated, expected in cases:
        message = _refused("\n".join(mutated))
        assert message is not None, "%s was read as an entry" % label
        assert expected in message, (label, message)
        assert "allowlist.txt:" in message, (label, message)


def test_the_gate_refuses_a_malformed_allowlist_before_it_judges_anything():
    """البوّابة بتفشل على الملف نفسه، وما بتحكمش على نطاق، والمستند بيقول السبب."""
    repo, main_tip, merge = _lost_writer_repo()
    lines, (first, _second) = _allowlist_without_the_first_blank_line()
    folder = tempfile.mkdtemp()
    _write(folder, "allowlist.txt", "\n".join(lines))
    allowlist = os.path.join(folder, "allowlist.txt")
    argv = ["--repo", repo, "--trusted-ref", "main", "--base", _base_ref(repo, main_tip),
            "--head", merge, "--allowlist", allowlist]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = merge_symbols.main(argv)
    text = out.getvalue()
    assert code == 1, text
    assert "result: FAIL" in text, text
    assert "`module:` is already set at line %d" % first in text, text
    assert "LOST" not in text and "result: OK" not in text, text

    code, doc, err = _json_run(argv + ["--json"])
    data = json.loads(doc)
    assert code == 1, doc
    assert data["ok"] is False and data["reason"] == "allowlist_malformed", data
    assert data["judged"] == 0 and data["unnamed"] == [], data
    assert "already set at line %d" % first in data["allowlist_problem"], data
    assert "result:" not in doc, doc
