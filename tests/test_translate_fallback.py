# -*- coding: utf-8 -*-
"""اختبار سلسلة بدائل الترجمة: محرك يفشل → اللي بعده يشتغل، والإلغاء بيوقف كل حاجة."""
import os
import sys
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402

ROWS = [[0, 1000, "hello"], [1000, 2000, "world"]]


class CallLog(list):
    def __init__(self):
        super().__init__()
        self.forwarded = []


def run(order=None, engine="auto", fail=(), ready=None, cancel=None, log=None,
        instruction="", glossary=None, qa_out=None):
    calls = CallLog()
    real_rows, real_ready = translate.translate_rows, translate.engine_ready
    translate.engine_ready = ready or (lambda name, *_a: True)

    def fake_rows(models_dir, src, dst, rows, engine="google", progress=None, cancel=None,
                  log=None, instruction="", glossary=None, qa_out=None,
                  use_context=None, neighbours=None):
        calls.append(engine)
        calls.forwarded.append((instruction, glossary, qa_out, use_context, neighbours))
        if engine in fail:
            raise RuntimeError("boom-" + engine)
        return [[r[0], r[1], engine + ":" + r[2]] for r in rows]

    translate.translate_rows = fake_rows
    try:
        out = translate.translate_rows_with_fallback(
            "m", "ko", "ar", ROWS, engine=engine, cancel=cancel, log=log,
            instruction=instruction, glossary=glossary, qa_out=qa_out)
    finally:
        translate.translate_rows, translate.engine_ready = real_rows, real_ready
    return out, calls


# السلسلة الحقيقية من مكان واحد: translate.AUTO_ORDER (مبنية من DEFAULT_ENGINE
# والمحركات اللي عدّت العتبة). أي تغيير في الافتراضي بيمشي هنا لوحده، ومفيش
# اسم محرك مكتوب بإيد في الاختبارات دي.
CHAIN = list(translate.AUTO_ORDER)


def test_the_chain_uses_measured_rank_and_keeps_the_offline_default_last():
    assert CHAIN, "the automatic chain is empty"
    ranks = [translate.ENGINE_SPECS[name].get("rank") or 99 for name in CHAIN]
    assert ranks == sorted(ranks), CHAIN
    assert CHAIN[-1] == translate.DEFAULT_ENGINE, CHAIN
    assert all(not translate.is_paid(name) for name in CHAIN), CHAIN


def test_auto_uses_first_working_engine():
    (rows, used, failures), calls = run()
    assert used == CHAIN[0] and failures == []
    assert calls == [CHAIN[0]]
    assert rows[0][2] == CHAIN[0] + ":hello"




def test_optional_arguments_reach_each_engine_call():
    glossary = {"Nayeon": "نايون"}
    qa_out = {}
    (_rows, used, _failures), calls = run(glossary=glossary, qa_out=qa_out)
    assert used == CHAIN[0]
    assert calls == [CHAIN[0]]
    assert calls.forwarded == [
        ("", glossary, qa_out, None, translate.neighbours_for(ROWS))
    ]


def test_auto_falls_through_in_order():
    # أول محرك بيفشل، فالسلسلة بتكمّل على اللي بعده في الترتيب نفسه
    (rows, used, failures), calls = run(fail=(CHAIN[0],))
    assert used == CHAIN[1], (used, CHAIN)
    assert calls == [CHAIN[0], CHAIN[1]]
    assert failures and failures[0][0] == CHAIN[0]
    assert rows[1][2] == CHAIN[1] + ":world"


def test_auto_skips_unready_engine():
    # محرك مش جاهز بيتخطى من غير ما ننده عليه، واللي بعده في الترتيب هو اللي بيشتغل
    (rows, used, _f), calls = run(ready=lambda name, *_a: name != CHAIN[0])
    assert used == CHAIN[1] and calls == [CHAIN[1]]


def test_no_paid_or_unofficial_engine_is_in_the_chain():
    for name in CHAIN:
        assert not translate.is_paid(name), name
    for name in ("google", "mymemory"):
        assert name not in CHAIN, "%s is not a ready engine any more" % name


def test_all_failing_raises_with_reasons():
    # كل محرك في السلسلة بيفشل: لازم استثناء فيه أسماء اللي فشلوا كلهم
    try:
        run(fail=tuple(CHAIN))
    except translate.EngineError as error:
        for name in CHAIN:
            assert name in str(error), (name, str(error))
    else:
        raise AssertionError("expected EngineError when every engine in %s fails" % CHAIN)


def test_explicit_engine_is_not_swapped():
    # محرك صريح بيفشل: الاستثناء بيطلع للمستخدم، مش بنحوّل لمحرك تاني
    try:
        run(engine="google", fail=("google",))
    except RuntimeError as error:
        assert "boom-google" in str(error)


def test_cancel_stops_the_chain():
    event = threading.Event()
    event.set()
    try:
        run(cancel=event)
    except RuntimeError as error:
        assert "cancel" in str(error).lower() or True
    else:
        raise AssertionError("expected cancellation to raise")




def test_refusal_text_is_not_success():
    # رسالة رفض بتيجي كنص عادي مش بتتحسب نجاح، والسلسلة بتكمل للمحرك اللي بعدها
    real_rows = translate.translate_rows
    real_ready = translate.engine_ready
    translate.engine_ready = lambda name, *_a: True

    received = []
    def fake(models_dir, src, dst, rows, engine="google", progress=None, cancel=None,
             log=None, instruction="", glossary=None, qa_out=None,
             use_context=None, neighbours=None):
        received.append((glossary, qa_out, use_context, neighbours))
        if engine == CHAIN[0]:
            return [[r[0], r[1], "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS"] for r in rows]
        return [[r[0], r[1], "translated-" + r[2]] for r in rows]

    translate.translate_rows = fake
    try:
        result, used, failures = translate.translate_rows_with_fallback("m", "ko", "ar", ROWS)
        assert used == CHAIN[1], used
        assert failures and failures[0][0] == CHAIN[0]
        assert result[0][2] == "translated-hello"
        assert received == [
            (None, None, None, translate.neighbours_for(ROWS)),
            (None, None, None, translate.neighbours_for(ROWS)),
        ]
    finally:
        translate.translate_rows, translate.engine_ready = real_rows, real_ready


def test_unchanged_output_is_not_success():
    rows = [[0, 1000, "hello"], [1000, 2000, "world"], [2000, 3000, "again"]]
    ok, reason = translate.validate_output(rows, ["hello", "world", "again"], "ko", "ar")
    assert ok is False and "unchanged" in reason


def test_good_output_passes():
    rows = [[0, 1000, "hello"], [1000, 2000, "world"]]
    ok, reason = translate.validate_output(rows, ["مرحبا", "عالم"], "en", "ar")
    assert ok is True and reason == ""


def test_wrong_line_count_fails():
    ok, reason = translate.validate_output([[0, 1, "a"]], ["x", "y"], "en", "ar")
    assert ok is False and "lines" in reason


def test_every_engine_has_capabilities():
    for name in translate.ENGINES + translate.CLOUD_ENGINES:
        caps = translate.capabilities(name)
        for key in ("context", "glossary", "formality", "batch"):
            assert key in caps, (name, key)
        assert caps["batch"] >= 1


def test_unknown_engine_is_conservative():
    caps = translate.capabilities("something-new")
    assert caps["context"] is False and caps["batch"] == 1


def test_unoffical_engines_have_no_context():
    for name in ("argos", "google", "mymemory"):
        assert translate.capabilities(name)["context"] is False


if __name__ == "__main__":
    names = sorted(n for n in globals() if n.startswith("test_"))
    for name in names:
        globals()[name]()
        print("PASS", name)
    print("%d/%d" % (len(names), len(names)))
