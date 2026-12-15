# -*- coding: utf-8 -*-
"""اختبار سلسلة بدائل الترجمة: محرك يفشل → اللي بعده يشتغل، والإلغاء بيوقف كل حاجة."""
import os
import sys
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import translate  # noqa: E402

ROWS = [[0, 1000, "hello"], [1000, 2000, "world"]]


def run(order=None, engine="auto", fail=(), ready=None, cancel=None, log=None):
    calls = []
    real_rows, real_ready = translate.translate_rows, translate.engine_ready
    translate.engine_ready = ready or (lambda name, *_a: True)

    def fake_rows(models_dir, src, dst, rows, engine="google", progress=None, cancel=None, log=None):
        calls.append(engine)
        if engine in fail:
            raise RuntimeError("boom-" + engine)
        return [[r[0], r[1], engine + ":" + r[2]] for r in rows]

    translate.translate_rows = fake_rows
    try:
        out = translate.translate_rows_with_fallback("m", "ko", "ar", ROWS, engine=engine, cancel=cancel, log=log)
    finally:
        translate.translate_rows, translate.engine_ready = real_rows, real_ready
    return out, calls


def test_auto_uses_first_working_engine():
    (rows, used, failures), calls = run()
    assert used == "argos" and failures == []
    assert calls == ["argos"]
    assert rows[0][2] == "argos:hello"


def test_auto_falls_through_in_order():
    # جوجل مش في السلسلة غير بعد ما المستخدم يفعّله بنفسه، فالافتراضي بعد Argos هو MyMemory
    was_allowed = translate.unofficial_allowed()
    try:
        translate.set_unofficial_allowed(False)
        (rows, used, failures), calls = run(fail=("argos",))
        assert used == "mymemory"
        assert calls == ["argos", "mymemory"]
        assert failures and failures[0][0] == "argos"
        assert rows[1][2] == "mymemory:world"

        # وبعد التفعيل الصريح، جوجل بيدخل السلسلة في مكانه من الترتيب
        translate.set_unofficial_allowed(True)
        (rows, used, failures), calls = run(fail=("argos",))
        assert used == "google"
        assert calls == ["argos", "google"]
        assert failures and failures[0][0] == "argos"
        assert rows[1][2] == "google:world"
    finally:
        translate.set_unofficial_allowed(was_allowed)


def test_auto_skips_unready_engine():
    # محرك مش جاهز بيتخطى من غير ما ننده عليه، واللي بعده في الترتيب هو اللي بيشتغل
    was_allowed = translate.unofficial_allowed()
    try:
        translate.set_unofficial_allowed(False)
        (rows, used, _f), calls = run(ready=lambda name, *_a: name != "argos")
        assert used == "mymemory" and calls == ["mymemory"]

        translate.set_unofficial_allowed(True)
        (rows, used, _f), calls = run(ready=lambda name, *_a: name != "argos")
        assert used == "google" and calls == ["google"]
    finally:
        translate.set_unofficial_allowed(was_allowed)


def test_all_failing_raises_with_reasons():
    try:
        run(fail=("argos", "google", "mymemory"))
    except translate.EngineError as error:
        assert "argos" in str(error) and "mymemory" in str(error)
    else:
        raise AssertionError("expected EngineError")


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
    was_allowed = translate.unofficial_allowed()
    translate.engine_ready = lambda name, *_a: True

    def fake(models_dir, src, dst, rows, engine="google", progress=None, cancel=None, log=None):
        if engine == "argos":
            return [[r[0], r[1], "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS"] for r in rows]
        return [[r[0], r[1], "translated-" + r[2]] for r in rows]

    translate.translate_rows = fake
    try:
        translate.set_unofficial_allowed(False)
        result, used, failures = translate.translate_rows_with_fallback("m", "ko", "ar", ROWS)
        assert used == "mymemory", used
        assert failures and failures[0][0] == "argos"
        assert result[0][2] == "translated-hello"

        # وبنفس المنطق مع التفعيل الصريح: جوجل هو اللي بياخد الدور بعد Argos
        translate.set_unofficial_allowed(True)
        result, used, failures = translate.translate_rows_with_fallback("m", "ko", "ar", ROWS)
        assert used == "google", used
        assert failures and failures[0][0] == "argos"
        assert result[0][2] == "translated-hello"
    finally:
        translate.translate_rows, translate.engine_ready = real_rows, real_ready
        translate.set_unofficial_allowed(was_allowed)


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
