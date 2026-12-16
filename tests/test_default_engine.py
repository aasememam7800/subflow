"""الافتراضي auto: Hy-MT3 عند الجاهزية وArgos fallback فقط (FLORES-200)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import translate


def test_default_is_auto_hymt3_first():
    assert translate.DEFAULT_ENGINE == "auto"
    assert translate.AUTO_ORDER == ("hy-mt3", "index", "argos")
    assert translate.ENGINES[0] == "auto"


def test_auto_picks_hymt3_when_ready(monkeypatch):
    calls = []
    monkeypatch.setattr(translate, "engine_ready", lambda e, m, s, d: e in ("hy-mt3", "argos"))
    real = translate.translate_rows
    def fake(models_dir, src, dst, rows, engine="auto", **kw):
        if engine == "auto":
            return real(models_dir, src, dst, rows, engine="auto", **kw)
        calls.append(engine)
        return [[r[0], r[1], "x"] for r in rows]
    monkeypatch.setattr(translate, "translate_rows", fake)
    rows = [[0, 1, "hello"]]
    out, engine_id, _ = translate.translate_rows_with_fallback("m", "en", "ar", rows)
    assert engine_id == "hy-mt3" and calls == ["hy-mt3"]


def test_auto_falls_back_to_argos_only(monkeypatch):
    monkeypatch.setattr(translate, "engine_ready", lambda e, m, s, d: e == "argos")
    real = translate.translate_rows
    def fake(models_dir, src, dst, rows, engine="auto", **kw):
        if engine == "auto":
            return real(models_dir, src, dst, rows, engine="auto", **kw)
        return [[r[0], r[1], "x"] for r in rows]
    monkeypatch.setattr(translate, "translate_rows", fake)
    out, engine_id, _ = translate.translate_rows_with_fallback(
        "m", "en", "ar", [[0, 1, "hello"]])
    assert engine_id == "argos"
