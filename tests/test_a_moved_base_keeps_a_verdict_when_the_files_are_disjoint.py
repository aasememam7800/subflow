# -*- coding: utf-8 -*-
"""قاعدة الريكورد: القاعدة اتحركت، والملفات اللي اتحركت مش ملفات الـPR.

البوابة كانت بتشد `base_sha` في الريكورد على tip القاعدة بالظبط، فكل دمج
بيحرّك main وبيبطّل كل ريكورد على كل head - حتى head ملفاته ما اتلمستش.
القاعدة اللي اتقررت: الريكورد بيفضل ساري لما الملفات اللي اتحركت بين
القاعدة اللي اسمها والـtip ما تتقاطعش مع ملفات الـPR.

الاختبارات دي بتقيس الاتجاهين على `bind()` نفسه، وعلى الحاسبة اللي بتجاوب
السؤال (`FilesThatMoved`): تقاطع = رفض، انفصال = قبول.

والحد مكتوب في الكود ومقصود: انفصال الملفات مش استقلال سلوكي. تغيير في
القاعدة ممكن يضيف اختبار الكود ده بيفشل فيه، أو يغيّر معنى دالة مساعدة، من
غير ما يلمس نفس الملف - واللي بيمسك ده هو shards على الـhead المدمج، مش
الريكورد.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "tools"))
sys.path.insert(0, HERE)

import verdict_gate  # noqa: E402
import verdict_record as vr  # noqa: E402

HEAD = "a" * 40
OLD_BASE = "b" * 40
TIP = "c" * 40
TRIAL = "d" * 40


def _record(**overrides):
    record = {"schema": "subflow.verdict/v1", "pr": 7, "layer": "code",
              "verdict": "approve", "issuer": "aasememam7800",
              "issued_at": "2026-12-26T07:00:00Z", "head_sha": HEAD,
              "base_sha": OLD_BASE, "tested_merge_sha": TRIAL,
              "scope": "tools/verdict_record.py and its tests",
              "evidence": ["a moved base with disjoint files keeps the verdict"],
              "not_tested": ["behavioural independence: disjoint files are not that"]}
    record.update(overrides)
    return record


def _ctx(disjoint, lands=(False, "the merge tree is not the head tree")):
    import datetime
    moment = datetime.datetime(2026, 12, 26, 7, 1, tzinfo=datetime.timezone.utc)
    return {"pr": 7, "head_sha": HEAD, "base_tip": TIP,
            "lands": lambda head, tip: lands,
            "disjoint": lambda base, tip: disjoint,
            "merge_parents": {TRIAL: [OLD_BASE, HEAD]},
            "author": "aasememam7800", "comment_at": moment,
            "issuers": {"aasememam7800"}}


def test_a_moved_base_with_disjoint_files_keeps_the_verdict():
    validated = vr.validate(dict(_record(), **_normalised()))
    outcome = vr.bind(validated, _ctx((True, "2 files moved, none of them here")))
    assert outcome["ok"] is True, outcome


def test_a_moved_base_with_an_overlapping_file_refuses_the_verdict():
    validated = vr.validate(dict(_record(), **_normalised()))
    outcome = vr.bind(validated, _ctx(
        (False, "the files that moved include subflow_qt/theme.py")))
    assert outcome["ok"] is False, outcome
    assert "subflow_qt/theme.py" in outcome["reason"], outcome
    assert "not disjoint" in outcome["reason"], outcome


def test_the_old_rule_still_applies_when_nothing_moved():
    """tip == القاعدة اللي في الريكورد: مفيش سؤال ملفات أصلًا."""
    validated = vr.validate(dict(_record(base_sha=TIP, tested_merge_sha=None),
                                 **_normalised()))
    ctx = _ctx((False, "asked anyway"))
    outcome = vr.bind(validated, ctx)
    assert outcome["ok"] is True, outcome


def _normalised():
    """الحقول اللي `validate` بيرجّعها معوّضة، عشان الريكورد يبقى كامل."""
    return {}


class _FakeApi(object):
    repo = "owner/name"

    def __init__(self, files):
        self.files = files
        self.asked = []

    def get(self, path):
        self.asked.append(path)
        if "/files" not in path:
            raise AssertionError("unexpected path %r" % path)
        page = int(path.rsplit("page=", 1)[1])
        return self.files if page == 1 else []


def _mover(files, diff_text, code=0):
    mover = verdict_gate.FilesThatMoved(_FakeApi(files), 7, root="/tmp")
    mover._git = lambda *args: (code, diff_text, "")
    return mover


def test_files_that_moved_and_are_not_in_the_pull_request_are_disjoint():
    mover = _mover([{"filename": "subflow_qt/theme.py"}],
                   "tools/verdict_gate.py\ntests/test_verdict_gate.py\n")
    separate, why = mover(OLD_BASE, TIP)
    assert separate is True, why
    assert "none of them" in why, why


def test_a_file_the_pull_request_touches_makes_the_base_move_refuse():
    mover = _mover([{"filename": "subflow_qt/theme.py"},
                    {"filename": "tools/verdict_gate.py"}],
                   "tools/verdict_gate.py\n")
    separate, why = mover(OLD_BASE, TIP)
    assert separate is False, why
    assert "tools/verdict_gate.py" in why, why


def test_a_pull_request_with_no_file_list_proves_nothing():
    mover = _mover([], "tools/verdict_gate.py\n")
    separate, why = mover(OLD_BASE, TIP)
    assert separate is False, why
    assert "no files" in why, why


def test_a_base_that_is_not_an_ancestor_of_the_tip_is_refused_even_when_disjoint():
    """قاعدة من فرع تاني مش قاعدة الـPR ده قعد عليها، والانفصال ما بيثبتش حاجة.

    الانفصال بين كوميتين مالهمش علاقة ببعض بيقول إن مفيش ملف مشترك، مش إن
    اللي بينهم حصل قبل الريكورد. عشان كده الأنساب بتترفض لوحدها، قبل سؤال
    الملفات - وإلا كان تخفيف `lands` شال الرفض معاه.
    """
    mover = verdict_gate.FilesThatMoved(_FakeApi([{"filename": "subflow_qt/theme.py"}]),
                                        7, root="/tmp")
    calls = []

    def fake_git(*args):
        calls.append(args)
        if args[:1] == ("merge-base",):
            return 1, "", "not an ancestor"
        return 0, "tools/verdict_gate.py\n", ""

    mover._git = fake_git
    separate, why = mover(OLD_BASE, TIP)
    assert separate is False, why
    assert "not an ancestor" in why, why
    assert not any(args[:1] == ("diff",) for args in calls), (
        "the diff was read for a base that is not behind the tip")
